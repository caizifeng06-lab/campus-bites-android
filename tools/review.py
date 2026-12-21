"""Launch a disposable only-on-this-computer review environment. Never install onto existing AVDs."""
import argparse, os, shutil, subprocess as sp, sys
from pathlib import Path
from verify import environment,ROOT,gate,guard,Blocked
from lab import devices,adb,create_tls
from client_lab import APK, CERT, PASSWORD, PACKAGE, sandbox
from verify_android import build

def certificate():
    openssl=shutil.which('openssl') or 'C:/Program Files/Git/usr/bin/openssl.exe'
    if CERT.is_file() and CERT.with_suffix('.key').is_file():
        if sp.run([openssl,'x509','-in',CERT,'-checkend','3600','-noout'],stdout=sp.DEVNULL).returncode==0:
            return
    create_tls(CERT.parent)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choice=parser.add_mutually_exclusive_group()
    choice.add_argument('--check',action='store_true')
    choice.add_argument('--server',action='store_true')
    choice.add_argument('--smoke',action='store_true')
    args=parser.parse_args()
    os.chdir(ROOT)
    guard(os.environ)
    environment()
    if args.check:
        sp.run(['emulator','-accel-check'],check=True)
        return
    certificate()
    if args.server:
        with sandbox([]) as (_,url,_,_):
            print('Temporary HTTPS development server:',url,flush=True)
            print('Use the local public certificate',CERT,flush=True)
            input('Press Enter to remove the synthetic database and exit. ')
        return
    candidate=ROOT/'build/acceptance/artifacts/candidate.apk'
    if candidate.is_file():
        from zipfile import ZipFile
        with ZipFile(candidate) as z:
            if not any(n.endswith('/lab_leaf.crt') and z.read(n).strip()==CERT.read_bytes().strip() for n in z.namelist()):
                candidate=APK
    else:
        candidate=APK
    if candidate==APK:
        build()
    gate.checkapk(candidate)
    print('Review build SHA-256',gate.digest(candidate),flush=True)
    with devices(ROOT/'build/lab/demo-avd.log',1,visible=not args.smoke) as ids, sandbox(ids) as (db,url,_,_):
        serial=ids[0]
        if 'Success' not in adb(serial,'install',str(candidate)):
            raise RuntimeError('install failed')
        result=adb(serial,'shell','am','start','-W','-n',PACKAGE+'/.MainActivity')
        if 'Status: ok' not in result: raise RuntimeError(result)
        if args.smoke:
            from device_ui import UI
            with UI(serial,ROOT/'build/lab/launch-check') as ui:
                ui.tap('游客访问',True)
                ui.wait('本餐条件',20)
                ui.wait('番茄滑蛋饭')
                ui.shot('launch')
            print('Isolated Android smoke passed')
            return
        print('Temporary HTTPS sandbox. Synthetic data at 2026-12-21 noon. Do not use real credentials.')
        print('Temporary student: studenta   reviewer: reviewer   password:',PASSWORD)
        input('Press Enter to close this emulator and discard the temporary database. ')

if __name__=='__main__':
    try: main()
    except (Blocked,KeyboardInterrupt) as e:
        print(e,file=sys.stderr)
        sys.exit(1)
