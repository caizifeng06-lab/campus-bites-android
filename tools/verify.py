"""Run from the project root. All evidence paths are relative to build/acceptance."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import sys
import time
from urllib.parse import urlsplit

import gate

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / 'build/acceptance'
PY = sys.executable
STAGES = {s['id']: {c['id']: c['expect'] for c in s['checks']} for s in gate.CONTRACT}
ORDER = [key for stage in STAGES.values() for key in stage]
PROGRAM = {
    'BASE': ('baseline','trace'), 'DESIGN': ('design',), 'RUNNER': ('runner_checks',),
    **dict.fromkeys('MIG MEDIA BOOT CONSIST'.split(), ('verify_catalog',)),
    **dict.fromkeys('AUTH PRIVATE RACE RANK REVIEW'.split(), ('verify_service',)),
    **dict.fromkeys('UPGRADE ENTRY GUEST NODISK PREF SWAP RECORD EMPTY UI PAIR FAULT'.split(), ('verify_android',)),
    'SUITE': ('suite',), 'HANDOFF': ('handoff',)
}
if list(PROGRAM) != ORDER or len(set(ORDER)) != 25:
    raise ValueError('contract mapping mismatch')


class Blocked(RuntimeError):
    pass


def isolated(url):
    addr = urlsplit(url)
    if addr.scheme != 'https' or addr.hostname != '127.0.0.1' or not addr.port or addr.username:
        raise Blocked('requires isolated HTTPS on loopback')


def pair(ids):
    if sorted(ids) != ['emulator-5582', 'emulator-5584']:
        raise Blocked('need two dedicated test emulators, ports 5582 and 5584')


def guard(env):
    if any(k.upper().startswith(('CAMPUS_', 'CAMPUSBITES_')) and v for k,v in env.items()):
        raise Blocked('unset external CampusBites variables before testing')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def cmd(*args):
    return sp.check_output(args, cwd=ROOT, stderr=sp.STDOUT).decode('utf-8', 'replace').strip()


def source():
    head = cmd('git','rev-parse','HEAD')
    h = hashlib.sha256()
    names = sp.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'], cwd=ROOT)
    for name in sorted(set(names.split(b'\0')) - {b''}):
        file = ROOT / name.decode()
        h.update(name+b'\0')
        h.update((gate.digest(file) if file.is_file() else 'deleted').encode())
    return head, h.hexdigest()


def environment():
    sdk = Path(os.environ.get('ANDROID_HOME', os.environ.get('ANDROID_SDK_ROOT','')))
    if not (sdk/'platform-tools').exists():
        raise Blocked('ANDROID_HOME is required')
    java = Path(os.environ.get('JAVA_HOME',''))/'bin/java'
    adb = sdk / 'platform-tools/adb'
    os.environ['PATH'] = os.pathsep.join([str(adb.parent),str(sdk/'emulator'),os.environ['PATH']])
    return dict(python=platform.python_version(), java=cmd(str(java),'-version'),
                sdk=cmd(str(adb),'version'), platforms=sorted(p.name for p in (sdk/'platforms').iterdir()),
                tools=sorted(p.name for p in (sdk/'build-tools').iterdir()),
                git=cmd('git','--version'), status=cmd('git','status','--short','--branch'))


def artifact(ev, path):
    path = path.resolve(strict=True)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('empty evidence: ' + str(path))
    return {'file':path.relative_to(ev.resolve()).as_posix(),'sha256':gate.digest(path)}


def valid_result(key, r):
    if (r['id'] != key or type(r['count']) != int or r['count'] <= 0 or
            type(r['skipped']) != int or r['skipped'] != 0 or not isinstance(r['observed'],str)
            or not r['observed'].strip() or r.get('errors',0) or r.get('failed',0)):
        raise ValueError(key + ': invalid count, failed, skipped or missing observation')
    if key == 'PAIR':
        pair(r['devices'])
        isolated(r['endpoint'])


def record(key, d, ev, command, code, elapsed):
    if code:
        raise ValueError(f'{key} exited {code}')
    result = read(d/'result.json')
    valid_result(key, result)
    files = [artifact(ev,p) for p in sorted(d.rglob('*')) if p.is_file() and p.stat().st_size]
    return dict(id=key, status='PASS', exit=code, command=command, elapsed=elapsed, skipped=0,
                observed=result['observed'], count=result['count'], artifacts=files,
                **({k:result[k] for k in ('devices','endpoint')} if key=='PAIR' else {}))


def write_stage(ev, stage, head, signature, checks):
    data = dict(stage=stage,commit=head,source=signature,status='PASS',checks=checks)
    if stage == 'S5':
        data['apk'] = artifact(ev,ev/'artifacts/candidate.apk')
    save(ev/(stage+'.json'),data)


def prefix(ev, head, signature):
    """Only fully completed stages survive interruption. Revalidate all upstream evidence."""
    done = 0
    try:
        progress = read(ev/'progress.json') if (ev/'progress.json').exists() else {}
        for stage in STAGES:
            if progress.get('stage') == stage and progress['status'] != 'PASS':
                break
            data = read(ev/(stage+'.json'))
            if data['source'] != signature:
                break
            with contextlib.redirect_stdout(io.StringIO()):
                gate.verify(ev,head,stage)
            for row in data['checks']:
                key = row['id']
                valid_result(key,row)
                result = ev/'artifacts'/key/'result.json'
                if artifact(ev,result) not in row['artifacts']:
                    return done
                raw = read(result)
                valid_result(key,raw)
                if any(raw[k]!=row[k] for k in ['count','skipped','observed']):
                    return done
            done += 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        pass
    return done


def sequence(ev, head, signature, target):
    n = prefix(ev,head,signature)
    end = list(STAGES).index(target) if target else len(STAGES)-1
    return list(STAGES)[min(n,end) if target else n:end+1]


def commands(key,d):
    return [[PY, 'tools/'+name+'.py', str(d)] + ([] if key in STAGES['S0'] else [key])
            for name in PROGRAM[key]]


def execute(calls, log):
    with log.open('wb') as out:
        for args in calls:
            out.write(('$ '+sp.list2cmdline(args)+'\n').encode())
            out.flush()
            proc = sp.run(args,cwd=ROOT,stdout=out,stderr=sp.STDOUT)
            if proc.returncode:
                return proc.returncode
    return 0


def archive(path):
    if path.exists():
        dest = ROOT / 'build' / 'acceptance-archive' / str(time.time_ns())
        dest.mkdir(parents=True)
        path.rename(dest/path.name)


def main():
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--stage',choices=STAGES)
    group.add_argument('--all',action='store_true')
    group.add_argument('--resume',action='store_true')
    args = ap.parse_args()
    if not __debug__ or os.getenv('PYTHONOPTIMIZE'):
        raise RuntimeError('assertions required')
    os.environ.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1')
    head,sig = source()
    if args.all:
        archive(EV)
    progress = EV/'progress.json'
    scope = args.stage or ('all' if args.all else 'resume')
    info = dict(scope=scope,head=head,source=sig,environment={},stage='S0',case='BASE',
                status='RUNNING',attempt=1,elapsed=0,failed_reason='',evidence=[],next='BASE')
    try:
        guard(os.environ)
        info['environment'] = environment()
        if args.all and cmd('git','status','--porcelain'):
            raise ValueError('--all requires a clean checkout')
        pending = sequence(EV,head,sig,args.stage)
        if not pending:
            gate.verify(EV,head,'S5')
            return 0
        for stale in list(STAGES)[list(STAGES).index(pending[0]):]:
            archive(EV/(stale+'.json'))
        counters = EV/'attempts.json'
        counts = read(counters) if counters.exists() else {}
        for stage in pending:
            rows = []
            for key, expected in STAGES[stage].items():
                output = EV/'artifacts'/key
                archive(output)
                output.mkdir(parents=True)
                calls = commands(key,output)
                command = ' && '.join(map(sp.list2cmdline,calls))
                counts[key] = counts.get(key,0)+1
                save(counters,counts)
                info.update(stage=stage,case=key,attempt=counts[key],expected=expected,status='RUNNING',
                            elapsed=0,command=command,evidence=[],next=key,exit=None,observed='')
                save(progress,info)
                print(stage,key,expected,flush=True)
                start = time.monotonic()
                log = output/'command.log'
                info['exit'] = code = execute(calls,log)
                info['elapsed'] = round(time.monotonic()-start,3)
                info['evidence'] = [str(log.relative_to(EV))]
                if code:
                    print(log.read_text(encoding='utf-8',errors='replace')[-2400:],file=sys.stderr)
                    raise (Blocked if code==75 else RuntimeError)(f'{key} exit {code} see {log}')
                row = record(key,output,EV,command,code,info['elapsed'])
                row.update(expected=expected,attempt=counts[key])
                rows.append(row)
                index = ORDER.index(key)+1
                info.update(next=ORDER[index] if index<len(ORDER) else 'independent review',
                            observed=row['observed'],evidence=row['artifacts'],status='PASS')
                save(progress,info)
                save(EV/'history'/f"{key}-{counts[key]}.json",info)
                print(row['observed'],flush=True)
            if source() != (head,sig):
                raise ValueError('source changed during verification')
            write_stage(EV,stage,head,sig,rows)
            gate.verify(EV,head,stage)
        return 0
    except Exception as e:
        info.update(status='BLOCKED' if isinstance(e,Blocked) else 'FAIL',failed_reason=str(e),
                    next='python tools/verify.py --resume')
        save(progress,info)
        save(EV/'history'/f"{info['case']}-{time.time_ns()}-failure.json",info)
        print(info['status'], e,file=sys.stderr)
        return 75 if isinstance(e,Blocked) else 1


if __name__ == '__main__':
    sys.exit(main())
