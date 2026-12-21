"""python tools/round_capture.py <private-root>/P0/R01 pilot

One clean checkout, one new journey, one process at a time. Private files stay in
tests/<journey>/raw. Never fill cases, checkpoint, Issue logs or acceptance results.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import delivery_matrix as dm
from delivery_matrix import require
from device_record import check_png, video_info
from lab import PRIMARY, Screen
from supply_journey import check_apk


ROOT = dm.ROOT
LOCK = Path(tempfile.gettempdir())/'campusbites-p0-capture.lock'
# Explicit CLI allowlist and expected JSON filenames. Never discover executable files by glob.
REPORT = dict(catalog='catalog', change_recovery='change-recovery', choice='choices',
              compare='compare', feedback='feedback', group='group', late_receipt='late-receipts',
              layout='layout', meal_media='meal-media', media='media', offer_reviews='offer-reviews',
              pilot='pilot', place_reviews='place-reviews', recall='recall', receipt='receipts', recovery='recovery',
              store='stores', supply='supply')


def source(name):
    def git(*args):
        return subprocess.check_output(['git','--no-optional-locks',*args],cwd=ROOT,text=True).strip()
    require(Path(git('rev-parse','--show-toplevel')).resolve()==ROOT, 'unexpected checkout')
    require(not git('status','--porcelain','--untracked-files=all'), 'use a clean committed checkout')
    git('ls-files','--error-unmatch','--','tools/'+name+'_journey.py')
    return git('rev-parse','--verify','HEAD')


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


def validate(raw,name,apk):
    report = read(raw/'tests'/(REPORT[name]+'.json'))
    require(report.get('apkSha256',report.get('apk'))==apk,'unexpected journey APK')
    if name in ('media','compare'):
        require(report.get('complete') is True,'incomplete report')
    elif name not in ('catalog','store'):
        require(report.get('status')=='CAPTURED','incomplete report')
    files = set()
    screens = set()
    versions = set()
    manifests = sorted((raw/'tests').glob('*-device.json'))
    require(manifests,'missing device records')
    for manifest in manifests:
        info = read(manifest)
        require(info['port'] in (5582,5584) and info['api']=='35' and info['package']=='cn.campusbites'
                and info['status']=='CAPTURED' and info['version'] and type(info['code']) is int
                and info['code']>0 and info['video'],'unexpected device, version or partial recording')
        versions.add((info['version'],info['code']))
        screen = display(info['display'])
        for kind,ext in [('screens','.png'),('video','.mp4')]:
            for entry in info[kind]:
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
    if name=='layout':
        from layout_journey import SCREENS
        require(screens==set(SCREENS),'missing layout presets')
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
    script = ROOT/'tools'/(name+'_journey.py')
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
                    child = subprocess.run(args,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,shell=False)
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
