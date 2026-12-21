"""Collect P0 journeys in order. This queue never grades or updates the round.

python -E -B -X utf8 tools/round_queue.py <private-root>/P0/R01
python -E -B -X utf8 tools/round_queue.py <private-root>/P0/R01 welcome pilot
python -E -B -X utf8 tools/round_queue.py --resume <private-root>/P0/R01

Resume rechecks archived captures and never replaces an attempt. A partial
archive or abandoned lock needs investigation. --continue-business can only
retain a completed layout run with specific interaction findings and normal
device restoration. It returns nonzero even after collecting later journeys.
"""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import time
from uuid import uuid4

import round_capture as rc


# Ordering hint only. Availability and report filenames always come from the capture tool.
PRIORITY = ('welcome','catalog','supply','media','layout','store','choice',
            'compare','receipt','late_receipt','meal_media','recall','feedback','recovery',
            'group','change_recovery','place_reviews','offer_reviews','pilot',
            'choice_boundary','history_boundary','feedback_boundary','guest_compare')
require = rc.require


def order(names):
    require(set(PRIORITY)==set(rc.REPORT),'queue and capture allowlists differ')
    selected = list(names) or list(PRIORITY)
    require(__debug__ and selected and len(set(selected))==len(selected)
            and all(n in rc.REPORT for n in selected),'choose unique allowlisted journeys only')
    return selected


def local(path):
    require(path.resolve()==path and not path.is_symlink(),'redirected queue path')
    return path


def pin(folder,name):
    require(not rc.LOCK.exists() and not rc.LOCK.is_symlink(),'capture lock present')
    head = rc.source(name)
    checkpoint = rc.check_round(folder,head)
    apk = local(rc.ROOT/'app/build/outputs/apk/debug/app-debug.apk')
    cert = local(rc.ROOT/'build/lab/tls/leaf.crt')
    digest = rc.check_apk(apk,cert)
    require(checkpoint.get('apkSha256',digest)==digest,'wrong checkpoint APK')
    return dict(head=head,apkSha256=digest,checkpointSha256=rc.digest(folder/'checkpoint.json'))


@contextmanager
def journal(folder,plan,binding,resume,allow):
    directory = local(folder/'tests/queue')
    directory.mkdir(exist_ok=True)
    lock = directory/'active.lock'
    lock.mkdir()
    try:
        path = directory/f'run-{time.time_ns()}-{uuid4().hex}.json'
        require(not path.exists() and not path.is_symlink(),'duplicate run report')
        state = dict(**binding,round=folder.name,level='P0',plan=plan,resume=resume,continueBusiness=allow,
                     status='RUNNING',current=None,captured=[],reused=[],failures=[],pending=plan.copy(),
                     manualReview='REQUIRED')
        def persist():
            local(directory)
            temp = path.with_suffix('.partial')
            with temp.open('x',encoding='utf8') as stream:
                json.dump(state,stream,ensure_ascii=False,indent=2)
            temp.replace(path)
        persist()
        try:
            yield state,persist
        except BaseException as exc:
            state.update(status='STOPPED',failureType=type(exc).__name__)
            raise
        finally:
            persist()
    finally:
        lock.rmdir()


def archive_files(folder,name,index):
    """Use actual paths as the source of names, never open arbitrary paths from JSON."""
    raw = local(folder/'tests'/name/'raw')
    require(raw.is_dir() and index['files'],'missing raw archive')
    entries = {e['file']:e for e in index['files']}
    require(len(entries)==len(index['files']),'duplicate index entry')
    expected_links = set()
    for path in raw.rglob('*'):
        if local(path).is_dir():
            continue
        entry = entries.pop(path.relative_to(folder).as_posix(),None)
        require(entry and path.is_file() and path.stat().st_size==entry['bytes']
                and rc.digest(path)==entry['sha256'],'missing, modified or unindexed evidence')
        kind = {'.png':'screens','.mp4':'video'}.get(path.suffix)
        if kind:
            dest = folder/kind/name
            if path.parent!=raw/kind:
                dest = dest/'extra'/path.parent.relative_to(raw)
            link = local(dest/path.name)
            require(entry.get('link')==link.relative_to(folder).as_posix() and link.is_file()
                    and link.samefile(path),'missing or replaced archive link')
            expected_links.add(link)
    actual = {p for kind in ('screens','video') for p in local(folder/kind/name).rglob('*') if not local(p).is_dir()}
    require(not entries and expected_links==actual,'archive contents differ from index')
    return raw


def interaction_failure(raw,apk):
    """Narrow exception, never infer business failure from exit code or AssertionError alone.

    Never change a failing report to make rc.validate accept it. Independently
    verify the restored full layout run and retain its original failure.
    """
    from layout_journey import SCREENS
    log = local(raw.parent/'command.log').read_bytes().splitlines()
    require(log and log[-1]==b'AssertionError: layout findings: see tests/layout.json'
            and log.count(b'Traceback (most recent call last):')==1
            and any(b'layout_journey.py"' in line and line.endswith(b'in layout') for line in log),
            'unclassified child failure')
    report = rc.read(raw/'tests/layout.json')
    jobs = [('demo',s) for s in SCREENS]+[('fixed',rc.PRIMARY)]
    cases = report['cases']
    manifests = set((raw/'tests').glob('*-device.json'))
    require(report['status']=='FAIL' and report['apkSha256']==apk and report['fullMatrix'] is True
            and report.get('restored') and rc.display(report['restored'])==rc.PRIMARY
            and report['planned']==len(jobs)==len(cases)==len(manifests),'incomplete layout or device restore')
    build = (rc.ROOT/'app/build.gradle').read_text(encoding='utf8')
    tracked = set()
    failures = 0
    for row,(mode,screen) in zip(cases,jobs):
        key = f'layout-{mode}-{screen.width}-{round(screen.font_scale*10)}'
        path = raw/'tests'/(key+'-device.json')
        require(path in manifests and row['id']==key and row['catalog']==mode and row['step']=='complete'
                and row['guestPrivateWrites']==0 and row['recording']==path.relative_to(raw).as_posix()
                and rc.display(row['actual'])==rc.display(row['expected'])==screen,'incomplete layout step')
        require(type(row['focus']) is bool and type(row['selectionTaps']) is int and row['selectionTaps']>=1
                and type(row['first']['actionVisible']) is bool and isinstance(row['imageResponses'],list)
                and bool(row['imageResponses'])==(mode=='demo')
                and all(status==200 for status in row['imageResponses']),'uncertain layout interaction or HTTP error')
        findings = []
        if screen.font_scale==1.0 and row['first']['actionVisible'] is False:
            findings.append('default selection needs scrolling or is clipped')
        if row['focus'] is False:
            findings.append('ACTION_ACCESSIBILITY_FOCUS did not reach the selection action')
        if row['selectionTaps']>1:
            findings.append('selection took more than one tap')
        require(row['findings']==findings,'unexpected layout finding')
        failures += len(findings)
        info = rc.read(path)
        require(info['status']=='CAPTURED' and info['api']=='35' and info['port']==5582
                and info['package']=='cn.campusbites' and rc.display(info['display'])==screen
                and type(info['code']) is int and info['code']>0
                and re.findall(r"(?m)^\s*versionName\s+'([^']+)'\s*$",build)==[info['version']]
                and re.findall(r'(?m)^\s*versionCode\s+(\d+)\s*$',build)==[str(info['code'])]
                and info['screens'] and info['video'] and row['files']==[e['file'] for e in info['screens']],
                'unexpected layout recording')
        for kind,ext in (('screens','.png'),('video','.mp4')):
            for entry in info[kind]:
                media = raw/entry['file']
                require(media.parent==raw/kind and media.suffix==ext and media not in tracked
                        and rc.digest(media)==entry['sha256'],'invalid layout recording')
                tracked.add(media)
                if kind=='screens':
                    require(rc.display(entry)==screen,'wrong layout screen')
                    rc.check_png(media.read_bytes(),screen)
                else:
                    require(rc.video_info(media)=={k:entry[k] for k in ('width','height','frames')},
                            'invalid layout video')
    require(failures and tracked=={p for d in ('screens','video') for p in (raw/d).rglob('*') if p.is_file()},
            'unverified layout media')


def inspect(folder,name,binding,allow):
    require(name in rc.REPORT,'unrecognized prior capture')
    work = local(folder/'tests'/name)
    index = rc.read(local(work/'capture.json'))
    apk = binding['apkSha256']
    require(index['journey']==name and index['head']==index['headAfter']==binding['head']
            and index['apkSha256']==index['apkAfter']==apk and index['level']=='P0'
            and index['round']==folder.name and index['manualReview']=='REQUIRED'
            and 'archiveError' not in index,'wrong build, round or archive failure')
    raw = archive_files(folder,name,index)
    if index['status']=='REVIEW_REQUIRED':
        require(index['exitCode']==0 and 'failureType' not in index
                and rc.validate(raw,name,apk)==index['device'],'inconsistent reviewed archive')
        return True
    require(allow and name=='layout' and index['status']=='INCOMPLETE' and index['exitCode']==1
            and index['failureType']=='ValueError','prior or current attempt requires investigation')
    interaction_failure(raw,apk)
    return False


def run(folder,names=(),*,resume=False,continue_business=False):
    plan = order(names)
    folder = Path(folder).absolute()
    binding = pin(folder,plan[0])
    with journal(folder,plan,binding,resume,continue_business) as (state,persist):
        existing = set()
        for past in (folder/'tests').glob('*/capture.json'):
            require(past.parent.name in rc.REPORT,'unrecognized prior capture')
        for name in rc.REPORT:
            paths = [local(folder/d/name) for d in ('tests','screens','video')]
            if not any(p.exists() for p in paths):
                continue
            state['current'] = name
            require(resume or name not in plan,'previous attempt exists, review it before --resume')
            require(all(p.is_dir() for p in paths),'partial journey folders')
            if not inspect(folder,name,binding,continue_business):
                state['failures'].append(name)
            elif name in plan:
                state['reused'].append(name)
            existing.add(name)
        state['pending'] = [name for name in plan if name not in existing]
        while state['pending']:
            name = state['current'] = state['pending'][0]
            persist()
            require(pin(folder,name)==binding,'source, APK or checkpoint changed before capture')
            try:
                rc.capture(folder,name)
            except ValueError as exc:
                if not (continue_business and name=='layout' and
                        str(exc)=='journey failed, private command.log retained'):
                    raise
                require(not inspect(folder,name,binding,True),'unexpected success after child error')
                state['failures'].append(name)
            else:
                require(inspect(folder,name,binding,False),'unexpected failed capture')
                state['captured'].append(name)
            require(pin(folder,name)==binding,'source, APK or checkpoint changed after capture')
            state['pending'].pop(0)
            persist()
        require(pin(folder,plan[-1])==binding,'source, APK or checkpoint changed during queue')
        state.update(current=None,status='FAILURES_RETAINED' if state['failures'] else 'REVIEW_REQUIRED')
    return state


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('folder',type=Path)
    parser.add_argument('journeys',nargs='*')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--continue-business',action='store_true')
    args = parser.parse_intermixed_args()
    result = run(args.folder,args.journeys,resume=args.resume,continue_business=args.continue_business)
    print(result['status'],'captured',len(result['captured']),'reused',len(result['reused']),
          'failures',len(result['failures']),'tests/queue')
    raise SystemExit(1 if result['failures'] else 0)
