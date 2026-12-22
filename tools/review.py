"""Launch a disposable only-on-this-computer review environment. Never install onto existing AVDs."""
import argparse
from contextlib import closing, contextmanager
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
from zipfile import ZipFile

from verify import environment,ROOT,EV,gate,guard,Blocked,read,save,source
from lab import PRIMARY,devices,adb,create_tls,_private_home,device
from client_lab import APK,CERT,PACKAGE,sandbox,requests
from demo_catalog import MODES,NOON_SCOPE,coverage
from device_record import Recording
from device_ui import UI
import ranking
import server
from verify_android import build


def certificate():
    openssl=shutil.which('openssl') or 'C:/Program Files/Git/usr/bin/openssl.exe'
    if CERT.is_file() and CERT.with_suffix('.key').is_file():
        if sp.run([openssl,'x509','-in',CERT,'-checkend','3600','-noout'],stdout=sp.DEVNULL).returncode==0:
            return
    create_tls(CERT.parent)


def current_candidate(folder):
    """A still-valid development certificate alone does not prove a current build."""
    candidate=folder/'artifacts/candidate.apk'
    if not candidate.is_file() or not (folder/'S5.json').is_file():
        return None
    report=read(folder/'S5.json')
    if ((report.get('commit'),report.get('source'))!=source() or report.get('status')!='PASS'
            or report.get('apk',{}).get('sha256')!=gate.digest(candidate)):
        return None
    with ZipFile(candidate) as z:
        if any(n.endswith('/lab_leaf.crt') and z.read(n).strip()==CERT.read_bytes().strip() for n in z.namelist()):
            return candidate
    return None


def media_requests(rows):
    """Status only. Never serialize the request list or authentication data."""
    def outcome(photo):
        if not photo:
            return None
        paths={photo['url']} | {v['url'] for v in photo.get('variants',[])}
        codes=[r['status'] for r in requests if r['method']=='GET' and r['path'] in paths]
        return next((code for code in codes if code!=200),200 if codes else None)
    return [outcome(r.get('media')) for r in rows]


def media_widths(rows):
    served={r['path'] for r in requests if r['method']=='GET' and r['status']==200}
    return [sorted({v['width'] for v in row['media']['variants'] if v['url'] in served})
            if row.get('media') else [] for row in rows]


def require_demo_media(rows,status):
    if len(rows)<2 or status[:2]!=[200,200] or any(code not in (None,200) for code in status):
        raise RuntimeError('guest hero and first alternative need successful cloud media responses')


def launch(serial):
    result=adb(serial,'shell','am','start','-W','-n',PACKAGE+'/.MainActivity')
    if 'Status: ok' not in result:
        raise RuntimeError('temporary app launch failed')


def smoke(serial,db,catalog,out,candidate):
    with closing(server.connect(db)) as conn:
        snapshot=coverage(conn)
        ranked=ranking.select(conn,None,NOON_SCOPE)
    rows=ranked['items']
    report=dict(catalog=catalog,apk=gate.digest(candidate),data=snapshot,entry='NOT_VERIFIED')
    try:
        with UI(serial,out/'screens') as ui,Recording(serial,out,'launch',ui=ui) as rec:
            try:
                launch(serial)
                ui.wait('游客访问',20,True)
                rec.shot('welcome')
                ui.tap('游客访问',True)
                if catalog=='history':
                    if rows or ranked['state']!='pending':
                        raise RuntimeError('unverified menu contains live offers')
                    ui.wait(ranked['message'],20)
                elif catalog=='fixed':
                    ui.wait('本餐条件',20)
                    ui.wait('番茄滑蛋饭')
                    if any(row.get('media') for row in rows):
                        raise RuntimeError('fixed guest menu unexpectedly has images')
                else:
                    ui.wait(rows[0]['name'],20)
                    hero=rows[0]['media']
                    ui.wait(hero['kind'],20)
                    ui.wait(hero['author'],15)
                    rec.shot('guest-first')
                    # Capture the initial viewport before scrolling to alternatives.
                    if not any(rows[1]['name'] in n['text'] for n in ui.nodes()):
                        ui.scroll()
                    ui.wait(rows[1]['name'],15)
                    ui.wait(rows[1]['media']['author'],15)
                    require_demo_media(rows,media_requests(rows))
                    if media_widths(rows)[0]!=[1920] or max(media_widths(rows)[1])>500:
                        raise RuntimeError('unexpected hero or thumbnail width on primary display')
                rec.shot('guest')
                report['entry']='SMOKE_ONLY'
            except Exception:
                rec.shot('failure')
                raise
    finally:
        report['mediaHttpStatusByRank']=media_requests(rows)
        report['servedWidthsByRank']=media_widths(rows)
        save(out/'tests/launch.json',report)
    print('Entry smoke complete. Inspect the original PNGs and video before judging the UI.')


@contextmanager
def ai_device():
    """Keep the student's non-AI demo and its session on 5582 untouched."""
    sdk=Path(os.environ["ANDROID_HOME"])
    logfile=ROOT/"build/lab/assistant-avd.log"
    logfile.parent.mkdir(parents=True,exist_ok=True)
    with _private_home(sdk.parent) as home, logfile.open("wb") as log, \
            device(sdk,home,5584,log,visible=True,screen=PRIMARY) as serial:
        yield [serial]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choice=parser.add_mutually_exclusive_group()
    choice.add_argument('--check',action='store_true')
    choice.add_argument('--server',action='store_true')
    choice.add_argument('--smoke',action='store_true')
    parser.add_argument('--catalog',choices=MODES,default='demo')
    parser.add_argument('--evidence',type=Path,help='new, private directory for --smoke outside the repository')
    parser.add_argument('--deepseek',action='store_true',help='Enable explicit, consent-only suggestions for signed-in users in a private demo')
    args=parser.parse_args()
    if args.deepseek and (args.catalog!="demo" or args.smoke or args.server or args.check):
        parser.error('This opt-in is for the local interactive demo only.')
    os.chdir(ROOT)
    guard(os.environ)
    environment()
    if args.evidence and not args.smoke:
        parser.error('--evidence requires --smoke')
    if args.check:
        sp.run(['emulator','-accel-check'],check=True)
        return
    certificate()
    print('Isolated sandbox:',args.catalog,'at 2026-12-21 noon. No live supply. Use only synthetic accounts.',flush=True)
    if args.server:
        with sandbox([],catalog=args.catalog) as (_,url,_,_):
            print('Temporary HTTPS development server:',url,flush=True)
            print('Use the local public certificate',CERT,flush=True)
            input('Press Enter to remove the temporary database and exit. ')
        return
    candidate=current_candidate(EV)
    if candidate is None:
        build()
        candidate=APK
        print('Rebuilt local debug APK')
    else:
        print('Current S5 candidate APK')
    gate.checkapk(candidate)
    print('Review build SHA-256',gate.digest(candidate),flush=True)
    if args.smoke:
        if args.evidence:
            out=args.evidence.resolve()
            if out==ROOT or ROOT in out.parents:
                raise Blocked('keep review evidence outside the repository')
            out.mkdir(parents=True,exist_ok=False)
        else:
            out=Path(tempfile.mkdtemp(prefix='cb-review-'))
        print('Private review evidence:',out,flush=True)
    if args.deepseek:
        from assistant_key import load_key
        import meal_assistant
        meal_assistant.engine=meal_assistant.Assistant(load_key())
    target=ai_device() if args.deepseek else devices(ROOT/'build/lab/demo-avd.log',1,visible=not args.smoke,screen=PRIMARY)
    with target as ids,sandbox(ids,catalog=args.catalog) as (db,_,_,_):
        serial=ids[0]
        if 'Success' not in adb(serial,'install',str(candidate)):
            raise RuntimeError('install failed')
        if args.smoke:
            smoke(serial,db,args.catalog,out,candidate)
            return
        launch(serial)
        if args.deepseek:
            print("点底栏中央的 AI 选餐，登录或注册临时账号，点示例或直接发送选餐要求。")
            print("首次发送要确认授权。每句话最多两次模型请求，本次服务合计上限 30 次。")
        print('Visit as guest or register a disposable account inside the app.')
        input('Press Enter to close this emulator and discard the temporary database. ')


if __name__=='__main__':
    try:
        main()
    except (Blocked,KeyboardInterrupt) as e:
        print(e,file=sys.stderr)
        sys.exit(1)
