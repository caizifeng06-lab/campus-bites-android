"""Private, synthetic-only evidence for temporary lab AVDs. Never upload raw files.

Use lab.devices(..., screen=lab.PRIMARY), install the isolated APK and start
device_ui.UI beforehand. Start one context per task, before the first action.

    with Recording(serial, round_dir, 'guest', ui=ui) as rec:
        launch(serial)
        ui.wait('游客')
        rec.shot('welcome')
        ui.tap('游客')
        rec.shot('home')

Each shot and the final manifest contain only cumulative successful UI tap,
back and swipe counts, never arguments, field values, labels or the UI tree.
Use synthetic aliases and dummy credentials. Raw videos and PNGs remain private.
The script entry point is a Settings-only dry run, never an app test.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import secrets
import struct
import subprocess as sp
import threading
import time

from lab import Blocked, PRIMARY, adb, avd_name, devices, read_screen
from verify import ROOT, environment


def content_rect(display,width,height):
    """Unobscured area [left, top, right, bottom] in portrait display pixels."""
    bars = re.findall(r'InsetsSource .*?type=(statusBars|navigationBars|ime) '
                      r'frame=\[(-?\d+),(-?\d+)]\[(-?\d+),(-?\d+)] '
                      r'(?:visibleFrame=\[(-?\d+),(-?\d+)]\[(-?\d+),(-?\d+)] )?'
                      r'visible=(true|false)',display)
    if not {'statusBars','navigationBars'} <= {item[0] for item in bars}:
        raise Blocked('missing system bar evidence')
    top, bottom = 0, height
    for kind,x,y,right,edge,vx,vy,vr,ve,shown in bars:
        if shown == 'true':
            if int(x)>0 or int(right)<width:
                raise Blocked('expected portrait insets')
            # Android 15 may report visibleFrame before the visibility flag. Keep
            # the stricter boundary if the rendered and layout frames differ.
            if vx and int(vr)>int(vx) and int(ve)>int(vy):
                if int(vx)>0 or int(vr)<width:
                    raise Blocked('expected full-width visible insets')
                y,edge = min(int(y),int(vy)),max(int(edge),int(ve))
            if kind=='statusBars':
                top = max(top,int(edge))
            else:
                bottom = min(bottom,int(y))
    if not 0 <= top < bottom <= height:
        raise Blocked('invalid content area')
    return [0,top,width,bottom]


def check_png(png,screen):
    if (not png.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR')
            or png[16:24] != struct.pack('>II',screen.width,screen.height)
            or not png.endswith(b'\0\0\0\0IEND\xaeB\x60\x82')):
        raise Blocked('invalid or resized screenshot')


def video_info(path):
    """Check finalized Android MP4, including video dimensions and actual samples."""
    size = path.stat().st_size
    moov = b''
    media = False
    with path.open('rb') as f:
        while f.tell()<size:
            header = f.read(8)
            if len(header)<8:
                raise Blocked('truncated MP4')
            length,kind = struct.unpack('>I4s',header)
            if length == 1:  # Android 15 writes the media size as a 64-bit integer.
                extended = f.read(8)
                if len(extended)<8:
                    raise Blocked('truncated extended MP4 box')
                payload = int.from_bytes(extended,'big')-16
            else:
                payload = length-8
            if payload<0 or f.tell()+payload>size:
                raise Blocked('invalid MP4 box')
            if kind == b'moov':
                moov = f.read(payload)
            else:
                if kind == b'mdat' and payload:
                    media = True
                f.seek(payload,1)
    # AOSP screenrecord produces a single video track with no audio.
    track = moov.find(b'tkhd')
    samples = moov.find(b'stsz')
    if not media or track<4 or samples<4 or samples+16>len(moov) or b'vide' not in moov:
        raise Blocked('missing MP4 video track')
    end = track-4+struct.unpack_from('>I',moov,track-4)[0]
    if not track+8 <= end <= len(moov):
        raise Blocked('invalid video header')
    width,height = struct.unpack_from('>II',moov,end-8)
    frames = struct.unpack_from('>I',moov,samples+12)[0]
    if not (frames and width and height):
        raise Blocked('empty video')
    if frames == 1:
        raise Blocked('single frame does not demonstrate a user interaction')
    return dict(frames=frames,width=width>>16,height=height>>16)


def _name(value):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}',value):
        raise ValueError('use a short non-identifying evidence ID')
    return value


def _artifact(root,path):
    with path.open('rb') as f:
        return dict(file=path.relative_to(root).as_posix(),sha256=hashlib.file_digest(f,'sha256').hexdigest())


class Recording:
    def __init__(self,serial,out,name,*,ui=None,seconds=150,settings_only=False):
        if not isinstance(seconds,int) or not 5<=seconds<=180:
            raise ValueError('segment length must be 5..180 seconds')
        self.serial = serial
        self.out = Path(out).resolve()
        self.name = _name(name)
        self.ui = ui
        self.seconds = seconds
        self.settings_only = settings_only
        self.done = threading.Event()
        self.ready = threading.Event()
        self.failure = None
        self.manifest = self.out/'tests'/(self.name+'-device.json')

    def _check_device(self):
        if avd_name(self.serial) != self.owner:
            raise Blocked('test AVD changed during capture')

    def _counts(self):
        if self.ui is None:
            return None
        return {key:self.ui.actions.get(key,0)-self.initial.get(key,0) for key in ('tap','swipe','back')}

    def _elapsed(self):
        return round(time.monotonic()-self.started,3)

    def _display(self):
        screen = read_screen(self.serial)
        display = adb(self.serial,'shell','dumpsys','window','displays')
        rect = content_rect(display,screen.width,screen.height)
        return screen,dict(**asdict(screen),content_px=rect)

    def __enter__(self):
        if self.serial not in ('emulator-5582','emulator-5584'):
            raise Blocked('unmanaged device')
        self.owner = avd_name(self.serial)
        if not re.fullmatch('CB050_'+self.serial[9:]+'_[a-f0-9]{8}',self.owner):
            raise Blocked('not a disposable acceptance AVD')
        if self.ui is not None and (self.ui.serial!=self.serial or self.ui.avd!=self.owner):
            raise Blocked('wrong UI probe')
        for directory in ('screens','video','tests'):
            dest = self.out/directory
            if ROOT in dest.resolve().parents or dest.resolve()!=dest:
                raise Blocked('use a private directory outside the repository')
            dest.mkdir(parents=True,exist_ok=True)
        sdk = adb(self.serial,'shell','getprop','ro.build.version.sdk')
        if sdk != '35':
            raise Blocked('expected API 35')
        package = 'com.android.settings' if self.settings_only else 'cn.campusbites'
        app = adb(self.serial,'shell','dumpsys','package',package)
        version = re.search(r'\bversionName=([\w.+-]+)',app)
        code = re.search(r'\bversionCode=(\d+)',app)
        if not version or not code:
            raise Blocked('install expected package before recording')
        screen,display = self._display()
        self.initial = {} if self.ui is None else self.ui.actions.copy()
        self.started = time.monotonic()
        self.info = dict(api=sdk,package=package,version=version[1],code=int(code[1]),display=display,
                         port=int(self.serial[9:]),screens=[],video=[],status='RECORDING')
        with self.manifest.open('x',encoding='utf8') as f:
            json.dump(self.info,f,indent=2)
        self.thread = threading.Thread(target=self._record,daemon=True)
        self.thread.start()
        try:
            if not self.ready.wait(15):
                raise Blocked('recorder did not start')
            if self.failure:
                raise self.failure
        except BaseException:
            self.done.set()
            self.thread.join(30)
            raise
        return self

    def _segment(self,index):
        self._check_device()
        path = self.out/'video'/f'{self.name}-{index:03d}.mp4'
        if path.exists():
            raise FileExistsError(path)
        remote = '/data/local/tmp/cb-'+secrets.token_hex(8)+'.mp4'
        # SW AVC can reject 1440x3200. Keep PNGs native and record at 720x1600.
        command = f'echo $$; exec screenrecord --size 720x1600 --bit-rate 4000000 --time-limit {self.seconds} {remote}'
        start = self._elapsed()
        with sp.Popen(['adb','-s',self.serial,'shell',command],stdout=sp.PIPE,stderr=sp.DEVNULL) as proc:
            try:
                pid = proc.stdout.readline().strip().decode('ascii')
                if not pid.isdigit():
                    raise Blocked('screenrecord failed to launch')
                time.sleep(0.8)
                if proc.poll() is not None:
                    raise Blocked('encoder rejected requested video size')
                self.ready.set()
                while proc.poll() is None:
                    if self.done.wait(.2):
                        self._check_device()
                        # Only signal our exact process and random capture path.
                        adb(self.serial,'shell',f'grep -Fq {remote} /proc/{pid}/cmdline && kill -2 {pid}',
                            timeout=5,check=False)
                        break
                    if self._elapsed()-start>self.seconds+15:
                        raise Blocked('screenrecord timeout')
                if proc.wait(timeout=12)!=0:
                    raise Blocked('screenrecord failed')
            finally:
                if proc.poll() is None:
                    proc.kill()
        end = self._elapsed()
        self._check_device()
        adb(self.serial,'pull',remote,str(path),timeout=90)
        # Preserve the private original even if validation rejects the clip.
        adb(self.serial,'shell','rm','-f',remote)
        result = video_info(path)
        self.info['video'].append(dict(**_artifact(self.out,path),**result,start=start,end=end))

    def _record(self):
        try:
            while not self.done.is_set():
                self._segment(len(self.info['video'])+1)
        except Exception as exc:
            self.failure = exc
            self.ready.set()

    def shot(self,label):
        """Raw PNG from acceptance display. Keep private, even for synthetic data."""
        if self.failure:
            raise self.failure
        self._check_device()
        path = self.out/'screens'/f'{self.name}-{_name(label)}.png'
        screen,display = self._display()
        png = adb(self.serial,'exec-out','screencap','-p',raw=True)
        with path.open('xb') as f:
            f.write(png)
        check_png(png,screen)
        self.info['screens'].append(dict(**_artifact(self.out,path),**display,
                                         actions=self._counts(),elapsed=self._elapsed()))
        return path

    def __exit__(self,kind,error,tb):
        self.done.set()
        self.thread.join(120)
        if self.thread.is_alive():
            self.failure = Blocked('recorder did not stop')
        self.info.update(actions=self._counts(),elapsed=self._elapsed(),
                         status='INTERRUPTED' if kind or self.failure else 'CAPTURED')
        self.manifest.write_text(json.dumps(self.info,indent=2)+'\n',encoding='utf8')
        if self.failure and not kind:
            raise self.failure


def preflight(out):
    environment()
    out.mkdir(parents=True,exist_ok=False)
    with devices(out/'avd.log',count=1,screen=PRIMARY) as (serial,):
        adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
        adb(serial,'shell','svc','wifi','disable')
        adb(serial,'shell','svc','data','disable')
        with Recording(serial,out,'dry',seconds=6,settings_only=True) as rec:
            adb(serial,'shell','am','start','-W','-a','android.settings.SETTINGS')
            time.sleep(1)
            rec.shot('settings')
            deadline = time.monotonic()+18
            while not rec.info['video'] and not rec.failure and time.monotonic()<deadline:
                time.sleep(.2)
            time.sleep(1.5)
            adb(serial,'shell','input','swipe','680','2300','680','500','500')
            time.sleep(1)
            rec.shot('scrolled')
        if len(rec.info['video'])<2:
            raise Blocked('segment rotation missing')
        print(rec.manifest.read_text(encoding='utf8'))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description='API 35 dry run using Settings only')
    parser.add_argument('--preflight',type=Path,required=True)
    preflight(parser.parse_args().preflight)
