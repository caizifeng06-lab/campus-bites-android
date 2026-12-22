"""Independent, ephemeral API 35 UiAutomation helper for CampusBites acceptance AVDs."""
import atexit
import base64
from contextlib import contextmanager
import functools
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess as sp
import tempfile
import time
import zipfile
import zlib

from lab import adb, avd_name

HELPER = 'school.cb050.uiprobe'
MANIFEST = f'''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{HELPER}">
  <uses-sdk android:minSdkVersion="35" android:targetSdkVersion="35"/>
  <application android:label="CB050 probe" android:allowBackup="false"/>
  <instrumentation android:name=".device_ui" android:targetPackage="{HELPER}"/>
</manifest>'''


@functools.lru_cache(maxsize=1)
def build():
    sdk = Path(os.environ['ANDROID_HOME'])
    java = Path(os.environ['JAVA_HOME'])/'bin'
    tools = sdk/'build-tools/35.0.0'
    jar = sdk/'platforms/android-35/android.jar'
    with tempfile.TemporaryDirectory(dir=sdk.parent,prefix='cb050-driver-') as td:
        root = Path(td)
        env = dict(os.environ, CB050_TEST_KEY=secrets.token_hex(16))
        def run(*args):
            sp.run(args,check=True,cwd=root,timeout=90,env=env,stdout=sp.DEVNULL)
        (root/'AndroidManifest.xml').write_text(MANIFEST,encoding='utf8')
        run(java/'javac','--release','8','-Xlint:-options','-encoding','UTF-8','-cp',jar,'-d',root,
            Path(__file__).resolve().with_suffix('.java'))
        run(tools/'d8.bat','--lib',jar,'--min-api','35','--output',root,
            root/'school/cb050/uiprobe/device_ui.class')
        run(tools/'aapt','package','-f','-M','AndroidManifest.xml','-I',jar,'-F','base.apk')
        with zipfile.ZipFile(root/'base.apk','a') as apk:
            apk.write(root/'classes.dex','classes.dex')
        run(java/'keytool','-genkeypair','-keystore','probe.p12','-alias','test','-keyalg','RSA',
            '-dname','CN=Isolated UI test','-validity','2','-storepass:env','CB050_TEST_KEY')
        run(tools/'apksigner.bat','sign','--ks','probe.p12','--ks-pass','env:CB050_TEST_KEY',
            '--out','probe.apk','base.apk')
        return (root/'probe.apk').read_bytes()


def bounds(node):
    return tuple(map(int,re.findall(r'-?\d+',node['bounds'])))


class UI:
    """Use as a context manager. Only reads cn.campusbites, no field payloads on the command line."""
    def __init__(self,serial,out):
        self.serial = serial
        self.actions = {}
        self.out = Path(out)
        self.out.mkdir(exist_ok=True,parents=True)
        self.proc = self.port = self.sock = self.stream = None
        self.installed = False
        self.avd = avd_name(serial)
        if serial not in ('emulator-5582','emulator-5584') or not self.avd.startswith('CB050_'+serial[9:]+'_'):
            raise RuntimeError('not an acceptance AVD')
        if adb(serial,'shell','pm','path',HELPER,check=False):
            raise RuntimeError('UI probe already running')
        atexit.register(self.close)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/'probe.apk'
                path.write_bytes(build())
                if 'Success' not in adb(serial,'install',str(path)):
                    raise RuntimeError('UI probe install failed')
                self.installed = True
            name = 'cb050-'+secrets.token_hex(16)
            self.port = int(adb(serial,'forward','tcp:0','localabstract:'+name))
            self.proc = sp.Popen(['adb','-s',serial,'shell','am','instrument','-w','-e','channel',name,
                                  HELPER+'/.device_ui'],stdout=sp.DEVNULL,stderr=sp.DEVNULL,
                                 creationflags=getattr(sp,'CREATE_NO_WINDOW',0))
            limit = time.monotonic()+20
            while time.monotonic()<limit and self.proc.poll() is None:
                try:
                    self.sock = socket.create_connection(('127.0.0.1',self.port),timeout=10)
                    self.stream = self.sock.makefile('rb')
                    if self.stream.readline()==b'ready\n':
                        break
                except (ConnectionError,TimeoutError):
                    pass
                self._disconnect()
                time.sleep(.1)
            else:
                raise RuntimeError('UI probe failed to attach')
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()

    def _disconnect(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.sock:
            self.sock.close()
            self.sock = None

    def close(self):
        atexit.unregister(self.close)
        if self.sock:
            try:
                self.sock.sendall(b'close\n')
            except OSError:
                pass
            self._disconnect()
        if self.proc is not None:
            try:
                self.proc.wait(timeout=4)
            except sp.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
            self.proc = None
        if self.port:
            adb(self.serial,'forward','--remove','tcp:'+str(self.port),check=False)
            self.port = None
        if self.installed and avd_name(self.serial)==self.avd:
            adb(self.serial,'uninstall',HELPER,check=False)
            self.installed = False

    def _rpc(self,op,**args):
        try:
            self.sock.sendall((json.dumps(dict(args,op=op))+'\n').encode())
            result=self._reply(op)
        except (OSError,RuntimeError):
            # An incomplete frame cannot delimit the next command. No replay.
            self.stream.close()
            self.sock.close()
            raise
        if 'error' in result:
            raise RuntimeError('UI '+op+' failed: '+result['error'])
        return result['data']

    def _reply(self,op):
        raw = self.stream.readline()
        if not raw.endswith(b'\n'):
            raise RuntimeError('UI probe incomplete reply')
        try:
            result = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeError('UI probe malformed reply') from None
        if not isinstance(result,dict):
            raise RuntimeError('UI probe unexpected reply')
        if 'error' in result:
            return result
        if op=='shot':
            size,crc=result.get('pngBytes'),result.get('crc32')
            if (type(size) is not int or not 20<=size<=32*1024*1024 or
                    type(crc) is not int or not 0<=crc<=0xffffffff):
                raise RuntimeError('UI probe invalid frame header')
            png=self.stream.read(size)
            if (len(png)!=size or zlib.crc32(png)!=crc or
                    not png.startswith(b'\x89PNG\r\n\x1a\n') or
                    not png.endswith(b'\0\0\0\0IEND\xaeB\x60\x82')):
                raise RuntimeError('UI probe incomplete or damaged frame')
            # Maintain the existing host-side screenshot API.
            return {'data':base64.b64encode(png).decode('ascii')}
        if 'data' not in result:
            raise RuntimeError('UI probe missing result')
        return result

    def focus(self,label):
        return self._rpc("focus",label=label)

    @contextmanager
    def reading(self):
        """Keep touch exploration on this probe connection until inspection ends."""
        if not self._rpc('reading',enabled=True):
            raise AssertionError('accessibility session already active')
        try:
            yield
        finally:
            if not self._rpc('reading',enabled=False):
                raise AssertionError('accessibility session did not close')

    def read_focus(self,label,*,button=False):
        return self._rpc('readFocus',label=label,button=button)

    def read_click(self,label):
        return self._rpc('readClick',label=label)

    def nodes(self):
        return self._rpc('nodes')

    def wait(self,text,timeout=10,exact=False):
        limit = time.monotonic()+timeout
        while True:
            for row in self.nodes():
                if any(text==row[k] if exact else text in row[k] for k in ('text','content-desc','hint')):
                    return row
            if time.monotonic()>=limit:
                raise TimeoutError('UI label missing: '+text)
            time.sleep(.08)

    def tap(self,text,exact=False,timeout=10):
        node = self.wait(text,timeout,exact)
        left,top,right,bottom = bounds(node)
        self.tap_xy((left+right)//2,(top+bottom)//2)
        return node

    def tap_xy(self,x,y):
        self._rpc('gesture',x=int(x),y=int(y),endX=int(x),endY=int(y),steps=0)
        self.actions['tap'] = self.actions.get('tap',0)+1
        time.sleep(.15)

    def field(self,index,text):
        limit = time.monotonic()+5
        while time.monotonic()<limit:
            if len([n for n in self.nodes() if n['editable']=='true']) > index:
                if self._rpc('field',index=index,value=text):
                    time.sleep(.12)
                    return
            time.sleep(.1)
        raise TimeoutError('no editable field at index '+str(index))

    def shot(self,name):
        path = self.out / (name if name.endswith('.png') else name+'.png')
        if path.resolve().parent != self.out.resolve():
            raise ValueError('invalid screenshot name')
        png = base64.b64decode(self._rpc('shot'),validate=True)
        if not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('Invalid screenshot')
        path.write_bytes(png)
        return path

    def back(self):
        if not self._rpc('back'):
            raise RuntimeError('back action rejected')
        self.actions['back'] = self.actions.get('back',0)+1
        time.sleep(.2)

    def swipe(self,x,y,end_x,end_y):
        self._rpc('gesture',x=int(x),y=int(y),endX=int(end_x),endY=int(end_y),steps=14)
        self.actions['swipe'] = self.actions.get('swipe',0)+1
        time.sleep(.3)

    def scroll(self,reverse=False):
        nodes = self.nodes()
        if not nodes:
            raise RuntimeError('CampusBites not in foreground')
        left,top,right,bottom = bounds(nodes[0])
        x = (left+right)//2
        low,high = top+(bottom-top)*.75, top+(bottom-top)*.31
        self.swipe(x,high if reverse else low,x,low if reverse else high)
