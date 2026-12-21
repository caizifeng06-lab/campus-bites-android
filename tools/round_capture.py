"""python tools/round_capture.py <private-root>/P0/R01 pilot

One clean checkout, one new journey, one process at a time. Private files stay in
tests/<journey>/raw. Never fill cases, checkpoint, Issue logs or acceptance results.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile

import delivery_matrix as dm
import migrate
from delivery_matrix import require
from device_record import check_png, video_info
from lab import PRIMARY, Screen
from supply_journey import check_apk
from verify import guard


ROOT = dm.ROOT
LOCK = Path(tempfile.gettempdir())/'campusbites-p0-capture.lock'
# Explicit CLI allowlist and expected JSON filenames. Never discover executable files by glob.
REPORT = dict(catalog='catalog', change_recovery='change-recovery', choice='choices',
              compare='compare', feedback='feedback', group='group', late_receipt='late-receipts',
              layout='layout', meal_media='meal-media', media='media', offer_reviews='offer-reviews',
              pilot='pilot', place_reviews='place-reviews', recall='recall', receipt='receipts', recovery='recovery',
              store='stores', supply='supply', welcome='welcome')
# These four commands take the same output-only argument, without the legacy
# _journey filename suffix. Never try the other spelling if a script is absent.
EXTRA_PORTS = dict(choice_boundary=(5582,5584),history_boundary=(5582,),
                   feedback_boundary=(5582,5584),guest_compare=(5582,))
REPORT.update({name:name.replace('_','-') for name in EXTRA_PORTS})

# Exact recorder ownership. Hashes for both APKs alone do not prove that
# the two sides of a cross-device interaction were actually captured.
BOUNDARY = {
    'choice_boundary': {'yesterday':5582,'same-window':5584,'unaffected-peer':5582},
    'history_boundary': {'boundary-'+s:5582 for s in ('select','history','same-name','delete','restart')},
    'feedback_boundary': {
        'boundary-third-meal':5582,'boundary-suggestion':5582,
        'boundary-later-edit':5584,'boundary-edit-readback':5584,
        'boundary-undo-feedback':5582,'boundary-clear':5584,'boundary-clear-readback':5582,
        'boundary-undo-clear':5584,'boundary-undo-readback':5582,'boundary-different-account':5584,
    },
}


def script_path(name):
    require(name in REPORT,'unrecognized journey')
    return 'tools/'+name+('.py' if name in EXTRA_PORTS else '_journey.py')


def source(name):
    path = script_path(name)
    def git(*args):
        return subprocess.check_output(['git','--no-optional-locks',*args],cwd=ROOT,encoding='utf8').strip()
    require(Path(git('rev-parse','--show-toplevel')).resolve()==ROOT, 'unexpected checkout')
    require(not git('status','--porcelain','--untracked-files=all'), 'use a clean committed checkout')
    git('ls-files','--error-unmatch','--',path)
    return git('rev-parse','--verify','HEAD')


def check_history():
    # The fixture reads exact blobs from a historical commit, not the current worktree.
    for name,_,expected in migrate.FILES:
        ref = f'{migrate.PIN}:app/src/main/assets/{name}.json'
        try:
            blob = subprocess.check_output(['git','--no-optional-locks','show',ref],cwd=ROOT,
                                           env=dict(os.environ,GIT_NO_LAZY_FETCH='1'),stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            raise ValueError('missing offline fixture history for '+name) from None
        require(hashlib.sha256(blob).hexdigest()==expected,'wrong fixture history for '+name)


def check_tls(cert):
    key = cert.with_suffix('.key')
    require(all(p.is_file() and p.resolve()==p for p in (cert,key)),'missing or redirected lab TLS pair')
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert,key,password='')
    except (OSError,ValueError):
        raise ValueError('invalid or mismatched lab TLS pair') from None


def child_env():
    env = os.environ.copy()
    guard(env)
    sdk, java = Path(env.get('ANDROID_HOME','')),Path(env.get('JAVA_HOME',''))
    files = ('platform-tools/adb.exe','emulator/emulator.exe','cmdline-tools/latest/bin/avdmanager.bat',
             'platforms/android-35/android.jar','system-images/android-35/default/x86_64/system.img',
             'build-tools/35.0.0/aapt.exe','build-tools/35.0.0/d8.bat','build-tools/35.0.0/apksigner.bat')
    require(sdk.is_absolute() and all((sdk/f).is_file() for f in files),'incomplete Android 35 SDK')
    require(java.is_absolute() and all((java/'bin'/f).is_file() for f in ('javac.exe','keytool.exe')),
            'missing JDK tools')
    env['PATH'] = os.pathsep.join((str(sdk/'platform-tools'),str(sdk/'emulator'),env.get('PATH','')))
    env['GIT_NO_LAZY_FETCH'] = '1'
    return env


def check_links(folder):
    try:
        with ExitStack() as stack:
            def scratch(sub):
                return Path(stack.enter_context(tempfile.TemporaryDirectory(dir=folder/sub)))
            original = scratch('tests')/'probe'
            original.touch(exist_ok=False)
            for sub in ('screens','video'):
                link = scratch(sub)/'link'
                link.hardlink_to(original)
                require(link.samefile(original),'invalid hard links')
    except OSError:
        raise ValueError('archive folders must support hard links') from None


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def check_round(folder,head):
    require(folder.resolve()==folder and folder.is_dir() and not folder.is_relative_to(ROOT)
            and not any((parent/'.git').exists() for parent in (folder,*folder.parents)),
            'use a private directory outside any checkout')
    for f in ('screens','video','tests','checkpoint.json','cases.csv','template.csv','summary.md','issues.csv'):
        p = folder/f
        require(p.resolve()==p and (p.is_dir() if f in ('screens','video','tests') else p.is_file()),
                'missing or redirected '+f)
    cp = read(folder/'checkpoint.json')
    require(folder.parent.name==cp['级别']=='P0' and folder.name==cp['轮次'] and
            re.fullmatch(dm.SHA,head) and cp['HEAD']==head, 'wrong round, priority or HEAD')
    expected = dm.cases(dm.compile_plan(),'P0',folder.name,head)
    current = dm.read_csv(folder/'cases.csv')
    require(expected==dm.read_csv(folder/'template.csv') and len(current)==len(expected),
            'round template has changed')
    for template,row in zip(expected,current):
        require(all(template[k]==row[k] for k in ('优先级','轮次','条件编号','提交','预期','关联场景','原稿来源')),
                'case identity changed')
    return cp


def display(row):
    return Screen(**{k:row[k] for k in ('width','height','dpi','font_scale')})


def check_layout(report,records):
    from layout_journey import SCREENS
    jobs = [('demo',s) for s in SCREENS]+[('fixed',PRIMARY)]
    require(report.get('fullMatrix') is True and report.get('restored') and display(report['restored'])==PRIMARY
            and report.get('planned')==len(report['cases'])==len(records)==len(jobs),
            'layout needs every preset, fixed no-image case and restored primary display')
    by_id = {row['id']:row for row in report['cases']}
    for mode,screen in jobs:
        key = f'layout-{mode}-{screen.width}-{round(screen.font_scale*10)}'
        manifest = 'tests/'+key+'-device.json'
        row,info = by_id.get(key),records.get(manifest)
        require(row and info and row['catalog']==mode and row['recording']==manifest and row['findings']==[]
                and display(row['expected'])==display(row['actual'])==display(info['display'])==screen
                and row['files'] and row['files']==[entry['file'] for entry in info['screens']],
                'missing or inconsistent layout evidence for '+key)


def check_extra(name,report,apk,records):
    ports = EXTRA_PORTS[name]
    require(report.get('apkSha256')==apk and report.get('visualReview')=='REQUIRED'
            and report.get('installedSha256')=={str(p):apk for p in ports}
            and 'failureType' not in report,'incomplete extra capture or incorrect installed APK')
    require({info['port'] for info in records.values()}==set(ports)
            and all(info['screens'] for info in records.values()),'missing display or wrong device coverage')
    if name not in BOUNDARY:
        return
    expected = BOUNDARY[name]
    require(report.get('formalRound') is False and len(records)==len(expected),'unexpected boundary recordings')
    key = {'choice_boundary':'captures','feedback_boundary':'sessions'}.get(name)
    if key:
        require(isinstance(report.get(key),list) and len(report[key])==len(expected),'missing session index')
    for i,(stem,port) in enumerate(expected.items()):
        filename = stem+'-device.json'
        info = records.get('tests/'+filename)
        require(info and info['port']==port,'missing or misassigned boundary recording')
        for group in ('screens','video'):
            require(all(e['file'].startswith(group+'/'+stem+'-') for e in info[group]),
                    'media assigned to another recording')
        if key:
            row = report[key][i]
            actions = info.get('actions')
            require(row.get('manifest')==filename and actions and row.get('actions')==actions
                    and all(type(actions.get(k)) is int and actions[k]>=0 for k in ('tap','swipe','back'))
                    and (key!='sessions' or row.get('label')==stem.removeprefix('boundary-')),
                    'inconsistent boundary session index')


def validate(raw,name,apk):
    require(name in REPORT,'unrecognized journey')
    path = raw/'tests'/(REPORT[name]+'.json')
    require(path.is_file() and path.resolve()==path,'missing or redirected report')
    report = read(path)
    require(report.get('apkSha256',report.get('apk'))==apk,'unexpected journey APK')
    if name in ('catalog','store','media','supply','welcome'):
        ports = ('5582','5584') if name in ('media','supply') else ('5582',)
        require(report.get('installedSha256')==dict.fromkeys(ports,apk),'missing or wrong installed APK')
    if name in ('media','compare'):
        require(report.get('complete') is True,'incomplete report')
    elif name not in ('catalog','store'):
        require(report.get('status')=='CAPTURED','incomplete report')
    files = set()
    screens = set()
    versions = set()
    records = {}
    manifests = sorted((raw/'tests').glob('*-device.json'))
    require(manifests,'missing device records')
    for manifest in manifests:
        require(manifest.is_file() and manifest.resolve()==manifest,'redirected recording manifest')
        info = read(manifest)
        records[manifest.relative_to(raw).as_posix()] = info
        require(type(info['port']) is int and info['port'] in (5582,5584) and info['api']=='35' and info['package']=='cn.campusbites'
                and info['status']=='CAPTURED' and info['version'] and type(info['code']) is int
                and info['code']>0 and info['video'],'unexpected device, version or partial recording')
        versions.add((info['version'],info['code']))
        screen = display(info['display'])
        for kind,ext in [('screens','.png'),('video','.mp4')]:
            for entry in info[kind]:
                require(re.fullmatch(kind+r'/[a-zA-Z0-9_-]+'+re.escape(ext),entry['file']),'unexpected media path')
                path = raw/entry['file']
                require(path.parent==raw/kind and path.suffix==ext and path.resolve()==path
                        and path.is_file() and path not in files and digest(path)==entry['sha256'],
                        'missing, duplicate, redirected or changed media')
                files.add(path)
                if kind=='screens':
                    require(display(entry)==screen,'display differs from device record')
                    check_png(path.read_bytes(),screen)
                    screens.add(screen)
                else:
                    require(video_info(path)=={k:entry[k] for k in ('width','height','frames')},
                            'video metadata mismatch')
    actual = {path for sub in ('screens','video') for path in (raw/sub).rglob('*') if path.is_file()}
    require(files==actual and len(versions)==1,'untracked media or mixed app versions')
    if name in EXTRA_PORTS:
        check_extra(name,report,apk,records)
    if name=='layout':
        from layout_journey import SCREENS
        require(screens==set(SCREENS),'missing layout presets')
        check_layout(report,records)
    else:
        require(screens=={PRIMARY},'expected raw 1440x3200, 560 dpi, font scale 1.0')
    version,code = versions.pop()
    build=(ROOT/'app/build.gradle').read_text(encoding='utf8')
    require(re.findall(r"(?m)^\s*versionName\s+'([^']+)'\s*$",build)==[version]
            and re.findall(r'(?m)^\s*versionCode\s+(\d+)\s*$',build)==[str(code)],
            'installed version differs from this checkout')
    return dict(version=version,code=code,recordings=len(manifests))


def archive(folder,name,raw,index):
    """Index original files even on a failing run; link, never rewrite, images and videos."""
    for path in sorted(raw.rglob('*')):
        require(path.resolve()==path and not path.is_symlink(),'redirected journey file')
        if path.is_dir():
            continue
        require(path.is_file(),'unexpected evidence type')
        entry = dict(file=path.relative_to(folder).as_posix(),bytes=path.stat().st_size,sha256=digest(path))
        index['files'].append(entry)
        kind = {'.png':'screens','.mp4':'video'}.get(path.suffix)
        if kind:
            dst = folder/kind/name
            if path.parent!=raw/kind:
                # Additional UI.shot captures from legacy journeys have no recorder action counts.
                dst = dst/'extra'/path.parent.relative_to(raw)
            dst.mkdir(parents=True,exist_ok=True)
            require(dst.resolve()==dst,'redirected archive folder')
            link = dst/path.name
            link.hardlink_to(path)
            entry['link'] = link.relative_to(folder).as_posix()


def capture(folder,name):
    require(__debug__ and name in REPORT,'only an allowlisted P0 journey with assertions enabled')
    folder = Path(folder).absolute()
    script = ROOT/script_path(name)
    require(script.resolve()==script and script.is_file(),'missing or redirected journey script')
    LOCK.mkdir()
    try:
        head = source(name)
        checkpoint = check_round(folder,head)
        work = folder/'tests'/name
        for target in (work,folder/'screens'/name,folder/'video'/name):
            require(not target.exists() and not target.is_symlink(),'do not overwrite a previous attempt')
        apk = ROOT/'app/build/outputs/apk/debug/app-debug.apk'
        cert = ROOT/'build/lab/tls/leaf.crt'
        env = child_env()
        check_tls(cert)
        check_history()
        check_links(folder)
        digest_before = check_apk(apk,cert)
        require(checkpoint.get('apkSha256',digest_before)==digest_before,'checkpoint APK differs')
        for past in (folder/'tests').glob('*/capture.json'):
            previous = read(past)
            require(previous['head']==head and previous['apkSha256']==digest_before,'mixed round builds')
        work.mkdir()
        raw = work/'raw'
        index = dict(journey=name,head=head,apkSha256=digest_before,level='P0',round=folder.name,
                     status='INCOMPLETE',exitCode=None,files=[],manualReview='REQUIRED')
        try:
            args = [sys.executable,'-E','-B','-X','utf8',str(script),str(raw)]
            try:
                with (work/'command.log').open('xb') as log:
                    child = subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,shell=False)
                index['exitCode'] = child.returncode
            finally:
                index['apkAfter'] = digest(apk)
                index['headAfter'] = source(name)
            require(index['headAfter']==head and index['apkAfter']==digest_before,'source or APK drift')
            require(check_round(folder,head)==checkpoint,'checkpoint changed during capture')
            require(not child.returncode,'journey failed, private command.log retained')
            require(raw.is_dir() and raw.resolve()==raw,'missing or redirected journey directory')
            index['device'] = validate(raw,name,digest_before)
            index['status'] = 'REVIEW_REQUIRED'
        except BaseException as exc:
            index['failureType'] = type(exc).__name__
            raise
        finally:
            try:
                if raw.is_dir() and raw.resolve()==raw:
                    archive(folder,name,raw,index)
            except BaseException as exc:
                index.update(status='INCOMPLETE',archiveError=type(exc).__name__)
                raise
            finally:
                with (work/'capture.json').open('x',encoding='utf8') as f:
                    json.dump(index,f,ensure_ascii=False,indent=2)
        return index
    finally:
        LOCK.rmdir()


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('journey',choices=sorted(REPORT))
    args = parser.parse_args()
    result = capture(args.folder,args.journey)
    print(result['status'], 'tests/'+args.journey+'/capture.json', len(result['files']), 'files')
