"""Offline evidence preflight. Does not execute commands from submissions."""
import hashlib, json, re, sys, zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
CONTRACT=json.loads((HERE/'contract.json').read_text(encoding='utf-8-sig'))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fail(s):raise ValueError(s)
def checkapk(p):
    with zipfile.ZipFile(p) as z:
        names=z.namelist()
        if not {'AndroidManifest.xml','classes.dex','resources.arsc'}<=set(names) or z.testzip():fail('invalid APK')
        pattern=r'(^|/)(szu|nearby)\.json$|(^|/)ref_[^/]+\.(png|jpg|jpeg|webp)$|(^|/)food_(extra|sheet|more)\.|\.(db|sqlite3?)$'
        bad=[n for n in names if re.search(pattern,n,re.I)]
        if bad:fail(f'{len(bad)} legacy assets: '+str(bad[:4]))
    print('legacy-name scan passed; runtime inspection and signed package verification still required')
def verify(path,commit,upto):
    if not re.fullmatch('[0-9a-f]{40}',commit):fail('full source HEAD required')
    if upto not in [s['id'] for s in CONTRACT]:fail('unknown stage')
    path=path.resolve(strict=True)
    def file(item):
        name=item['file']
        if Path(name).is_absolute():fail('relative file required')
        p=(path/name).resolve(strict=True)
        if path not in p.parents or not p.is_file() or p.stat().st_size==0 or digest(p)!=item['sha256']:fail('artifact mismatch '+name)
        return p
    for s in CONTRACT:
        sid=s['id']
        data=json.loads((path/(sid+'.json')).read_text(encoding='utf-8-sig'))
        if data['stage']!=sid or data['commit']!=commit or data['status']!='PASS':fail(sid+' stale, failed or blocked')
        checks=data['checks']
        if len(checks)!=len(s['checks']) or {x['id'] for x in checks}!={x['id'] for x in s['checks']}:fail(sid+' wrong case set')
        for x in checks:
            if x['status']!='PASS' or type(x['exit'])!=int or x['exit']!=0 or type(x['skipped'])!=int or x['skipped']!=0 or not x['command'].strip() or not x['observed'].strip() or not x['artifacts']:fail(x['id']+' missing or failed')
            for a in x['artifacts']:file(a)
        if sid=='S5':checkapk(file(data['apk']))
        print(sid,'evidence OK')
        if sid==upto:break
    print('EVIDENCE_COMPLETE' if upto=='S5' else 'STAGE_EVIDENCE_OK')
if __name__=='__main__':
    try:
        if len(sys.argv)==3 and sys.argv[1]=='--apk':checkapk(Path(sys.argv[2]))
        elif len(sys.argv) in (3,4):verify(Path(sys.argv[1]),sys.argv[2],sys.argv[3] if len(sys.argv)==4 else 'S5')
        else:fail('usage: gate.py EVIDENCE_DIR FULL_COMMIT [S0..S5] or gate.py --apk PATH')
    except Exception as e:
        print('NOT_READY',e,file=sys.stderr)
        sys.exit(1)

