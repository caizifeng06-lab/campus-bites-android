"""Isolated acceptance infrastructure. No production URL, DB, emulator or shared AVD."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
from socketserver import ThreadingMixIn
import ssl
import subprocess as sp
import tempfile
import threading
import time
from wsgiref.simple_server import make_server, WSGIServer, WSGIRequestHandler

from verify import Blocked, guard, isolated, pair


@dataclass(frozen=True)
class Screen:
    """Portrait pixels, Android display density and system type scale."""
    width: int = 780
    height: int = 1688
    dpi: int = 320
    font_scale: float = 1.0

    def __post_init__(self):
        if not all(type(v) is int and v > 0 for v in (self.width,self.height,self.dpi)):
            raise ValueError('invalid screen size or density')
        if not 0.5 <= self.font_scale <= 3.0:
            raise ValueError('invalid font scale')


PRIMARY = Screen(1440,3200,560)


def read_screen(serial):
    """wm prints the physical size first and an optional active override last."""
    size = adb(serial,'shell','wm','size').split()[-1]
    dpi = adb(serial,'shell','wm','density').split()[-1]
    scale = adb(serial,'shell','settings','get','system','font_scale')
    return Screen(*map(int,size.split('x')),int(dpi),float(scale))


def create_tls(directory):
    """Leaf trust restricted to 127.0.0.1. Keep the private key outside evidence."""
    directory.mkdir(parents=True,exist_ok=True)
    key = directory/'leaf.key'
    cert = directory/'leaf.crt'
    openssl = shutil.which('openssl') or 'C:/Program Files/Git/usr/bin/openssl.exe'
    if not Path(openssl).exists():
        raise Blocked('install OpenSSL 3 for isolated HTTPS')
    sp.run([openssl,'req','-x509','-newkey','rsa:2048','-nodes','-days','30','-sha256',
            '-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1',
            '-addext','extendedKeyUsage=serverAuth','-addext','basicConstraints=critical,CA:FALSE',
            '-keyout',key,'-out',cert],check=True,stderr=sp.PIPE)
    return cert


class Quiet(WSGIRequestHandler):
    def log_message(self,*args):
        pass

    def get_environ(self):
        env = super().get_environ()
        env['HTTPS'] = 'on'
        return env


class Server(ThreadingMixIn, WSGIServer):
    def process_request_thread(self, sock, addr):
        try:
            sock.settimeout(15)
            with self.tls.wrap_socket(sock,server_side=True) as conn:
                self.finish_request(conn,addr)
        except (ConnectionError,TimeoutError,ssl.SSLError):
            pass
        finally:
            self.shutdown_request(sock)


@contextmanager
def https(app, cert, port=0):
    guard(os.environ)
    if not cert.is_file() or not cert.with_suffix('.key').is_file():
        raise Blocked('missing isolated TLS key pair')
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert,cert.with_suffix('.key'))
    with make_server('127.0.0.1',port,app,server_class=Server,handler_class=Quiet) as srv:
        srv.tls = ctx
        url = f'https://127.0.0.1:{srv.server_port}/'
        isolated(url)
        thread = threading.Thread(target=srv.serve_forever,args=(0.1,))
        thread.start()
        try:
            yield url,ssl.create_default_context(cafile=str(cert))
        finally:
            srv.shutdown()
            thread.join()


def adb(serial,*args,timeout=45,check=True,raw=False):
    if serial not in ['emulator-5582','emulator-5584']:
        raise Blocked('unmanaged device')
    # A fresh Android 15 radio service can exit 20 after boot_completed.
    # Never retry gestures, app operations or writes to the sandbox.
    radio_off = args==('shell','svc','data','disable')
    owner = avd_name(serial) if radio_off else None
    if radio_off and not re.fullmatch(r'CB050_'+serial[9:]+'_[a-f0-9]{8}',owner):
        raise Blocked('radio command requires the temporary device owner')
    for attempt in range(3):
        if attempt:
            time.sleep(attempt)
            if avd_name(serial)!=owner:
                raise Blocked('device changed during radio shutdown')
        try:
            result = sp.run(['adb','-s',serial,*args],timeout=timeout,stdout=sp.PIPE,stderr=sp.PIPE,
                            check=check or radio_off)
            break
        except sp.CalledProcessError as failure:
            if not radio_off or failure.returncode!=20 or attempt==2:
                raise
    return result.stdout if raw else result.stdout.decode('utf-8',errors='replace').strip()


def avd_name(serial):
    try:
        return adb(serial,'emu','avd','name',timeout=5,check=False).splitlines()[0].strip()
    except (IndexError, sp.TimeoutExpired):
        return ''


@contextmanager
def _on_exit(label,release):
    """Cleanup cannot turn a failed launch, test or interruption into another result."""
    first = None
    try:
        yield
    except BaseException as exc:
        first = exc
        raise
    finally:
        try:
            release()
        except Exception as error:
            detail = type(error).__name__
            code = getattr(error,'winerror',None)
            if code is not None:
                detail += f' (WinError {code})'
            note = f'AVD cleanup incomplete for {label}: {detail}. Check the private AVD log.'
            if first is None:
                raise Blocked(note) from None
            first.add_note(note)


@contextmanager
def _private_home(parent):
    # Use explicit ownership, not a TemporaryDirectory finalizer which could
    # later attempt an unguarded removal of an already replaced directory.
    parent = parent.resolve(strict=True)
    home = Path(tempfile.mkdtemp(dir=parent,prefix='cb050-avd-'))
    original = home.lstat()
    if home.parent!=parent or home.resolve(strict=True)!=home or not original.st_ino:
        raise Blocked('cannot verify temporary AVD directory identity')

    def cleanup():
        # The emulator launcher may exit before QEMU releases its pid lock.
        # Cover its usual 20 s shutdown window. Never relaunch or kill by PID.
        for delay in (0,.25,.5,1,2,3,4,5,5):
            if delay:
                time.sleep(delay)
            try:
                current = home.lstat()
            except FileNotFoundError:
                return
            if not os.path.samestat(original,current) or home.resolve(strict=True)!=home:
                raise Blocked('temporary AVD directory changed')
            try:
                shutil.rmtree(home)
                return
            except OSError as error:
                if getattr(error,'winerror',None) not in (32,33,145):
                    raise
                last = error
        raise last

    with _on_exit(home.name,cleanup):
        yield home


@contextmanager
def device(sdk, home, port, log, visible=False, screen=Screen()):
    if port not in (5582,5584):
        raise Blocked('unmanaged emulator port')
    serial = 'emulator-'+str(port)
    if serial in sp.check_output(['adb','devices']).decode():
        raise Blocked(f'{serial} is in use, refusing to touch it')
    name = f'CB050_{port}_{secrets.token_hex(4)}'
    env = dict(os.environ, ANDROID_AVD_HOME=str(home))
    manager = sdk/'cmdline-tools/latest/bin/avdmanager.bat'
    sp.run([manager,'create','avd','-n',name,'-k','system-images;android-35;default;x86_64'],
           input=b'no\n',env=env,stdout=log,stderr=log,check=True,timeout=90)
    with (home/(name+'.avd')/'config.ini').open('a',encoding='utf-8') as config:
        config.write(f'\nhw.lcd.width={screen.width}\nhw.lcd.height={screen.height}\n'
                     f'hw.lcd.density={screen.dpi}\n'
                     'hw.keyboard=yes\nhw.mainKeys=no\nhw.audioInput=no\n')
    args = [sdk/'emulator/emulator.exe','-avd',name,'-port',str(port),'-no-window','-no-audio',
            '-no-snapshot','-no-boot-anim','-gpu','swiftshader_indirect','-memory','1536',
            '-cores','2','-camera-front','none','-camera-back','none']
    if visible:
        args.remove('-no-window')
    proc = sp.Popen(args,stdout=log,stderr=log,env=env,creationflags=getattr(sp,'CREATE_NO_WINDOW',0))

    def stop_owned():
        if avd_name(serial) == name:
            adb(serial,'emu','kill',check=False)

    def wait_owned():
        try:
            proc.wait(timeout=25)
        except sp.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=15)

    with _on_exit('temporary launcher',wait_owned), _on_exit('owned emulator',stop_owned):
        deadline = time.monotonic()+200
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise Blocked(f'AVD {name} stopped with {proc.returncode}')
            if avd_name(serial) == name and adb(serial,'shell','getprop','sys.boot_completed',check=False) == '1':
                break
            time.sleep(2)
        else:
            raise Blocked(f'AVD {name} boot timeout')
        for k in ('window_animation_scale','transition_animation_scale','animator_duration_scale'):
            adb(serial,'shell','settings','put','global',k,'0')
        adb(serial,'shell','settings','put','system','font_scale',str(screen.font_scale))
        adb(serial,'shell','input','keyevent','82')
        actual = read_screen(serial)
        if actual != screen:
            raise Blocked(f'expected {screen}, device reports {actual}')
        yield serial


@contextmanager
def devices(logfile, count=2,visible=False, *, screen=Screen(), second=None):
    """Provide temporary test AVDs. Existing regressions keep their 390 dp layout."""
    guard(os.environ)
    if count not in (1,2) or (count == 1 and second is not None):
        raise ValueError('expected one screen or a pair')
    sdk = Path(os.environ['ANDROID_HOME'])
    with _private_home(sdk.parent) as temp, \
            logfile.open('wb') as log, ExitStack() as stack:
        ids = [stack.enter_context(device(sdk,temp,port,log,visible,preset))
               for port,preset in ((5582,screen),(5584,second or screen))[:count]]
        if count == 2:
            pair(ids)
        yield ids
