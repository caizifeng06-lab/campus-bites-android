"""S5 candidate regression. No release signing, installation or deployment.

    python tools/suite.py build/acceptance/artifacts/SUITE SUITE
    python tools/suite.py OUTSIDE_CHECKOUT/SUITE SUITE --preflight
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess as sp
import sys
import time
import unittest
from xml.etree import ElementTree as ET
import zipfile

from baseline import APK_SHA, require
from verify import ROOT, EV, PROGRAM, cmd, guard, isolated, pair, read, save, source, valid_result
from gate import digest, checkapk


class NegativeControls(unittest.TestCase):
    """Guard against successes based on counts or legacy filenames alone."""

    def test_false_green(self):
        for xml in ('<testsuite tests="0"/>', '<testsuite tests="1" failures="0" errors="0" skipped="0">'
                    '<testcase classname="cn.campusbites.A" name="test"><skipped/></testcase></testsuite>'):
            with self.assertRaises(ValueError):
                test_ids(ET.fromstring(xml))
        with self.assertRaises(ValueError):
            backend_ids("Ran 115 tests in 3s\n\nOK (skipped=3)")

    def test_renamed_payload(self):
        for name, raw in (('assets/font.dat', b'[]'), ('res/raw/data.bin', b'PK\003\004'),
                          ('res/layout/custom_dialog.xml', b'SQLite format 3\x00'),
                          ('res/layout/custom_dialog.xml', b'\x89PNG\r\n\x1a\n'),
                          ('META-INF/androidx.core.version', b'-----BEGIN PRIVATE KEY-----')):
            with self.assertRaises(ValueError, msg=name):
                entry(name, raw, True)

    def test_legacy_dex_data(self):
        for value in ('Lcn/campusbites/SyncClient;', '本机模式', 'https://api.qianban.cloud/campus-bites/',
                      '配置=番茄滑蛋饭', 'szu.json'):
            with self.assertRaises(ValueError, msg=value):
                check_words({LAB, value}, True, {'番茄滑蛋饭'})

    def test_rejected_device(self):
        with self.assertRaises(ValueError):
            device_result('PAIR', dict(id='PAIR', observed='test', skipped=0, count=1, apk='0'*64,
                endpoint='https://127.0.0.1:9999/', devices=['emulator-5582','emulator-5584']), '1'*64)

    def test_closed_trust(self):
        with self.assertRaises(ValueError):
            check_network('E: network-security-config\nE: base-config\nA: cleartextTrafficPermitted=false\n'
                          'E: trust-anchors\nE: certificates\nA: src="system"', '0x12345678')


LAB = 'https://127.0.0.1:9443/'
PROD = 'https://api.qianban.cloud/campus-bites/'
BUILD = ROOT / 'app/build'
APK = BUILD / 'outputs/apk/debug/app-debug.apk'
UNSIGNED = BUILD / 'outputs/apk/release/app-release-unsigned.apk'
CERT = ROOT / 'build/lab/tls/leaf.crt'
CASES = [key for key, program in PROGRAM.items() if program == ('verify_android',)]
PACKAGE = 'cn.campusbites'


def run(out, filename, *args, expected=0):
    start = time.monotonic()
    print('$', sp.list2cmdline(args), flush=True)
    path = out / filename
    with path.open('wb') as log:
        result = sp.run(args, stdout=log, stderr=sp.STDOUT, cwd=ROOT)
    text = path.read_text(encoding='utf-8', errors='replace')
    with (out/'commands.jsonl').open('a', encoding='utf8') as f:
        print(json.dumps(dict(command=sp.list2cmdline(args), exit=result.returncode,
                              seconds=round(time.monotonic()-start,3), output=filename)), file=f)
    require(result.returncode == expected and text.strip(), f'{path} exit {result.returncode}\n{text[-1400:]}')
    return text


def test_ids(xml):
    tests = xml.findall('testcase')
    require(xml.tag=='testsuite' and int(xml.get('tests',0))==len(tests)>0, 'missing or zero JUnit cases')
    for plural, tag in [('skipped','skipped'),('errors','error'),('failures','failure')]:
        require(xml.get(plural)=='0' and not xml.findall('.//'+tag), 'JUnit '+tag)
    return [test.attrib['classname']+'.'+test.attrib['name'] for test in tests]


def backend_ids(text):
    ids = re.findall(r'^test\w+ \(([\w.]+)\) \.\.\. ok$', text, re.M)
    require(len(ids)==len(set(ids))>=112 and
            re.search(rf'\nRan {len(ids)} tests in [\d.]+s\n\nOK\s*\Z',text) and
            set(re.findall(r'test_RANK_(\d\d)',text))=={f'{i:02}' for i in range(1,32)},
            'incomplete or failed server discovery')
    return sorted(ids)


def regressions(out):
    controls = run(out,'negative.log',sys.executable,'-B','-m','unittest','discover','-s','tools','-p','suite.py','-v')
    require('Ran 5 tests in' in controls and controls.rstrip().endswith('\nOK'), 'scanner controls failed')
    # Force test and lint execution only. Repacking the candidate or regenerating
    # the disposable TLS identity after device verification would invalidate it.
    android = run(out,'android.log',str(ROOT/'gradlew.bat'),'--offline','--console=plain',
                  'testDebugUnitTest','--rerun','lintAnalyzeDebug','--rerun',
                  'lintReportDebug','--rerun','lintDebug','assembleDebug','assembleRelease')
    require('BUILD SUCCESSFUL' in android and all(re.search('^> Task :app:'+task+'$',android,re.M)
            for task in ('testDebugUnitTest','lintAnalyzeDebug','lintReportDebug')), 'test or lint not executed')
    results=out/'results'
    results.mkdir()
    ids=[]
    for xml in sorted((BUILD/'test-results/testDebugUnitTest').glob('TEST-*.xml')):
        copied=shutil.copyfile(xml,results/xml.name)
        ids.extend(test_ids(ET.parse(copied).getroot()))
    # Count and identify every test independently from source annotations.
    declared=[]
    for p in sorted((ROOT/'app/src/test').rglob('*.kt')):
        text=p.read_text(encoding='utf8')
        methods=re.findall(r'@Test\s+fun\s+(\w+)\s*\(',text)
        require(len(methods)==text.count('@Test') and '@Ignore' not in text, f'unmapped tests in {p}')
        declared.extend(f'{PACKAGE}.{p.stem}.{name}' for name in methods)
    require(len(set(ids))==len(ids)>=20 and sorted(ids)==sorted(declared), 'JUnit cases differ from source')
    for ext in ('xml','txt'):
        p=BUILD/f'reports/lint-results-debug.{ext}'
        shutil.copyfile(p,out/p.name)
    lint=ET.parse(out/'lint-results-debug.xml').getroot()
    require(lint.tag=='issues' and not list(lint) and
            (out/'lint-results-debug.txt').read_text().strip()=='No issues found.', 'lint not clean')
    backend=backend_ids(run(out,'backend.log',sys.executable,'-m','unittest','discover','-s','server','-v'))
    study=run(out,'study.log',sys.executable,'study/analyze.py','--self-test')
    require('统计脚本自测通过' in study, 'missing study self-test')
    save(out/'test-ids.json',dict(android=sorted(ids), backend=backend))
    return dict(android=len(ids), backend=len(backend), study=1, controls=5, lint=lint.attrib['by'])


def device_result(key, row, apk):
    valid_result(key,row)
    isolated(row['endpoint'])
    require(row['apk']==apk, f'{key}: candidate differs from installed APK')
    if key in ('PAIR','FAULT'):
        pair(row['devices'])
    else:
        require(row['devices']==['emulator-5582'], f'{key} unexpected test devices')


def devices(out, head, signature, apk):
    artifacts = out.parent
    ev = artifacts.parent
    attempts = read(ev/'attempts.json')
    require(len(CASES)==11, 'device coverage changed')
    results = {}
    for key in CASES:
        result=artifacts/key/'result.json'
        row=read(result)
        device_result(key,row,apk)
        history=read(ev/'history'/f'{key}-{attempts[key]}.json')
        require(history['head']==head and history['source']==signature and history['status']=='PASS'
                and history['case']==key and history['exit']==0, f'{key} stale history')
        expected=dict(file=result.relative_to(ev).as_posix(),sha256=digest(result))
        require(expected in history['evidence'], f'unsealed device result {key}')
        results[key]=dict(apk=row['apk'],devices=row['devices'],attempt=attempts[key],result=expected)
    return results


def entry(name, raw, debug):
    require(not name.startswith('/') and '\\' not in name and '..' not in name.split('/'), 'invalid ZIP path')
    require(b'PRIVATE KEY-----' not in raw and not raw.startswith((b'PK\x03\x04',b'SQLite format 3',
            b'\x1f\x8b', b'RIFF', b'GIF8',b'\xff\xd8\xff')), 'embedded database, key, archive or image '+name)
    if re.fullmatch(r'classes\d*\.dex',name):
        require(raw.startswith(b'dex\n'), 'missing DEX header')
        return 'dex'
    if name=='resources.arsc':
        require(raw.startswith(b'\x02\x00') and struct.unpack_from('<I',raw,4)[0]==len(raw), 'invalid table')
        return 'resources'
    if name.endswith('.xml') and (name=='AndroidManifest.xml' or re.fullmatch(
            r'res/(?:drawable|color|layout|xml)(?:-[\w-]+)?/[\w.]+\.xml',name)):
        require(raw.startswith(b'\x03\x00') and struct.unpack_from('<I',raw,4)[0]==len(raw), 'invalid AXML')
        return 'xml'
    if name=='res/raw/lab_leaf.crt' and debug:
        require(raw==CERT.read_bytes().strip()+b'\n', 'wrong TLS certificate')
        return 'cert'
    if re.fullmatch(r'res/drawable[-\w]*/(?:notification_|notify_|ic_call_)[\w.]+\.png',name):
        require(raw.startswith(b'\x89PNG\r\n\x1a\n'), 'invalid AndroidX PNG')
        return 'png'
    if re.fullmatch(r'lib/[\w-]+/libandroidx\.graphics\.path\.so', name):
        return 'native'
    if name.startswith('kotlin/') and name.endswith('.kotlin_builtins'):
        return 'kotlin'
    if name in ('assets/dexopt/baseline.prof','assets/dexopt/baseline.profm') and not debug:
        require(raw.startswith(b'prm\0' if name.endswith('profm') else b'pro\0'), 'invalid Android baseline profile')
        return 'profile'
    if not debug and name=='META-INF/version-control-info.textproto':
        require(len(raw)<1024 and (b'generate_error_reason:' in raw or b'revision:' in raw), 'unexpected VCS metadata')
        return 'metadata'
    if not debug and name=='kotlin-tooling-metadata.json':
        require(len(raw)<4096 and json.loads(raw)['buildSystem']=='Gradle', 'unexpected Kotlin build metadata')
        return 'metadata'
    if re.fullmatch(r'META-INF/(?:(?:androidx|kotlinx)[\w.-]+\.version|androidx/[\w/-]+/LICENSE.txt|'
                    r'com/android/build/gradle/app-metadata.properties|services/kotlinx\.coroutines\.[\w.]+|'
                    r'versions/9/OSGI-INF/MANIFEST.MF)', name) or name=='DebugProbesKt.bin':
        require(len(raw)<15000, 'unexpected metadata size')
        return 'metadata'
    raise ValueError('unapproved APK payload '+name)


def dex_strings(raw):
    """Read every DEX string_id, including MUTF-8 strings absent from printable ASCII dumps."""
    count, start=struct.unpack_from('<II',raw,56)
    require(0<count and 112<=start<=len(raw)-4*count and struct.unpack_from('<I',raw,32)[0]==len(raw),'bad DEX')
    for (pos,) in struct.iter_unpack('<I',raw[start:start+4*count]):
        initial=pos
        while raw[pos]&128:
            pos+=1
        require(pos-initial<5, 'invalid DEX length')
        value=raw[pos+1:raw.index(b'\0',pos+1)]
        yield value.replace(b'\xc0\x80',b'\0').decode('utf8','surrogatepass')


def check_words(words, debug, markers):
    require((LAB if debug else PROD) in words, 'wrong API_ROOT')
    forbidden = re.compile(r'本机模式|本地备份|手动同步|离线菜单|/v1/data/|szu\.json|nearby\.json|'
                           r'Lcn/campusbites/(?:AppState|AccountData|RemoteMenu|PhotoCatalog|Selector|SyncClient|SyncScreen|FoodImage)'
                           r'|[A-Za-z0-9+/=]{240,}|PRIVATE KEY-----|隔离测试|rankreviewer|studenta\b')
    other='api.qianban.cloud' if debug else '127.0.0.1'
    for value in words:
        require(other not in value and not forbidden.search(value), 'legacy mode, synthetic data or mixed environment')
    # Match the full original names, venues and UUIDs against decoded strings, including
    # concatenated JSON and URL literals. Two-character names are included.
    names = re.compile('|'.join(re.escape(s) for s in sorted(markers)))
    for value in words:
        if re.search(r'[\u3400-\u9fff]|[0-9a-f]{8}-|https?://', value):
            require(not names.search(value), 'legacy source value found in APK')



def check_network(xml, cert_id):
    elements=re.findall(r'E: ([\w-]+)',xml)
    attrs=re.findall(r'A: (\S+)',xml)
    require(elements==['network-security-config','base-config','trust-anchors','certificates']
            and attrs==['cleartextTrafficPermitted=false','src=@'+cert_id], 'unexpected debug network trust')


def inspect_manifest(out, aapt, apk, debug):
    def tree(path):
        return run(out,Path(path).name+'.log',aapt,'dump','xmltree','--file',path,apk)

    badge=run(out,'badging.log',aapt,'dump','badging',apk)
    require(badge.startswith("package: name='cn.campusbites' versionCode='6' versionName='0.6.0' ") and
            "minSdkVersion:'26'" in badge and "targetSdkVersion:'35'" in badge and
            "launchable-activity: name='cn.campusbites.MainActivity'" in badge, 'wrong app, version or SDK')
    permissions=set(re.findall(r"uses-permission: name='([^']+)'",badge))
    require(permissions=={'android.permission.INTERNET',PACKAGE+'.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION'},
            'unexpected permission set')
    resources=run(out,'resources.log',aapt,'dump','resources',apk)
    def rid(name):
        ids=re.findall(r'^\s*resource (0x\w+) '+name+r'\s*$',resources,re.M)
        require(len(ids)==1,'unknown resource: '+name)
        return ids[0]

    manifest=tree('AndroidManifest.xml')
    app=manifest.split('E: application (',1)[1].split('E: ',1)[0]
    attr=dict(re.findall(r':(\w+)\(0x\w+\)=(\S+)',app))
    for field in ['usesCleartextTraffic','allowBackup','fullBackupContent']:
        require(attr.get(field)=='false','enabled or missing '+field)
    require(attr.get('dataExtractionRules')=='@'+rid('xml/data_rules') and
            attr.get('debuggable','false')==str(debug).lower(), 'bad extraction rules or build type')
    # AGP release rewrites physical filenames (for example res/eJ.xml).
    # Recover resource identity from the compiled resource table, not its path.
    logical={}
    resource=None
    for line in resources.splitlines():
        token=re.match(r'\s*resource 0x\w+ (\S+)',line)
        if token:
            resource=token[1]
        physical=re.search(r'\(file\) (res/\S+)',line)
        if physical:
            require(resource is not None, 'file without resource ID')
            logical[physical[1]]=resource
    rules_path=[path for path,identity in logical.items() if identity=='xml/data_rules']
    require(len(rules_path)==1,'unknown data extraction rules')
    rules=tree(rules_path[0])
    cloud,device=rules.split('E: device-transfer')
    expected={'root','file','database','sharedpref','external','device_root','device_file',
              'device_database','device_sharedpref'}
    for section in (cloud,device):
        require(set(re.findall(r'A: domain="(\w+)"',section))==expected and
                section.count('A: path="."')==section.count('E: exclude')==len(expected)
                and 'E: include' not in section,'missing cloud or device-transfer exclusion')
    if debug:
        require(attr.get('networkSecurityConfig')=='@'+rid('xml/debug_network'), 'missing debug trust rules')
        check_network(tree('res/xml/debug_network.xml'),rid('raw/lab_leaf'))
    else:
        require('networkSecurityConfig' not in attr and 'debug_network' not in resources and
                'lab_leaf' not in resources, 'release contains lab configuration')
    return dict(application=attr, permissions=sorted(permissions), excludes=sorted(expected)),resources,logical


def verify_signer(out, tools, apk, debug=True):
    text=run(out,'signature.log',tools/'apksigner.bat','verify','--verbose','--print-certs',apk,
             expected=0 if debug else 1)
    if not debug:
        require('DOES NOT VERIFY' in text and 'Missing META-INF/MANIFEST.MF' in text,
                'release signature state unclear')
        return None
    digests=re.findall(r'^Signer #1 certificate SHA-256 digest: ([0-9a-f]{64})$',text,re.M)
    require('Verified using v2 scheme (APK Signature Scheme v2): true' in text
            and 'Number of signers: 1' in text and len(digests)==1, 'expected one v2 signer')
    return digests[0]


# Binary digests cover path + NUL + raw digest, in sorted order. AndroidX
# call/notification raster assets are compared as a multiset of content
# digests because aapt2 optimizes release filenames.
COMPONENTS={
    'png':'156f427c8af68ffd7e6ba58c85762cf0b22c14b667945f062fef5d67273925e3',
    'native':'14d16b0438c722bc408ca527253e13f862775d9588514bb7f65a54f93412bdc8',
    'kotlin':'0dfef795da556e16dec3c7136d04ff7b8b53bd2298c44f73d69e3ec799ab1fd3',
}


def scan(out, tools, apk, debug, markers):
    out.mkdir()
    checkapk(apk)
    signer=verify_signer(out,tools,apk,debug)
    run(out,'alignment.log',tools/'zipalign.exe','-c','-v','4',apk)
    manifest,resources,logical=inspect_manifest(out,tools/'aapt2.exe',apk,debug)
    inventory=[]
    images=[]
    words=set()
    grouped={key:sha256() for key in COMPONENTS}
    with zipfile.ZipFile(apk) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and not z.comment,'ambiguous ZIP members')
        require(('res/raw/lab_leaf.crt' in names)==debug and ('res/xml/debug_network.xml' in names)==debug,
                'lab resources not isolated')
        for name in sorted(names):
            raw=z.read(name)
            identity=name
            if name.startswith('res/'):
                require(name in logical, 'unreferenced resource '+name)
                identity='res/'+logical[name]+Path(name).suffix
            kind=entry(identity,raw,debug)
            checksum=sha256(raw)
            row=dict(name=name, bytes=len(raw), kind=kind, sha256=checksum.hexdigest())
            inventory.append(row)
            if name!=identity:
                row['logical']=identity
            if kind=='png':
                images.append(checksum.digest())
            elif kind in grouped:
                grouped[kind].update(name.encode()+b'\0'+checksum.digest())
            if kind=='dex':
                values=list(dex_strings(raw))
                row['strings']=len(values)
                words.update(values)
            elif kind in ('resources','xml','metadata'):
                # Detect payloads hidden in metadata and either Android string-pool encoding.
                for encoding in ('utf8','utf-16le','utf-16be'):
                    words.update(re.findall(r'[\u3400-\u9fff\w.:/-]{2,}',raw.decode(encoding,'ignore')))
    save(out/'inventory.json',inventory)
    grouped['png'].update(b''.join(sorted(images)))
    components={name:h.hexdigest() for name,h in grouped.items()}
    require(components==COMPONENTS,'unrecognized packed icon or binary: '+str(components))
    check_words(words|set(resources.splitlines()),debug,markers)
    classes=sorted(w for w in words if re.fullmatch('Lcn/campusbites/[^/;]+;',w))
    require({'Lcn/campusbites/'+name+';' for name in ['MainActivity','CloudApi','Upgrade','Bites']}<=set(classes),
            'missing app code')
    save(out/'classes.json',classes)
    return dict(sha256=digest(apk),signed=bool(signer),certificate=signer,
                endpoint=LAB if debug else PROD, manifest=manifest, components=components,
                entries=len(inventory), strings=len(words), appClasses=len(classes),
                legacyMarkers=len(markers), apkBytes=apk.stat().st_size)


def sources(out):
    files={}
    code=ROOT/'app/src'
    pattern=re.compile(r'\b(?:getSharedPreferences|openFileOutput|openOrCreateDatabase|SQLite\w*|'
                       r'DataStore|Room|FileOutputStream|FileWriter|writeText|writeBytes|DiskLruCache|'
                       r'X509TrustManager|setHostnameVerifier|setSSLSocketFactory|hostnameVerifier|'
                       r'Log\.[ivwde]|println|printStackTrace)\b')
    for variant in ['main','debug','release']:
        for p in (code/variant).rglob('*'):
            if p.is_file():
                require(p.suffix in {'.kt','.xml'}, f'unexpected app input: {p.name}')
                text=p.read_text(encoding='utf8')
                require(not pattern.search(text),f'persistence, TLS override or logging API in {p.name}')
                if p.name!='Upgrade.kt':
                    require(not re.search(r'\b(?:sync_versions|public-menu-|capsule-v2|shared_prefs|java\.io\.File)\b',
                                          text), 'legacy data access outside upgrade')
                files[p.relative_to(ROOT).as_posix()]=digest(p)
    require(files and any(p.endswith('/Upgrade.kt') for p in files),'missing upgrade source')
    save(out/'source-inventory.json',files)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('case',choices=['SUITE'])
    parser.add_argument('--preflight',action='store_true')
    args=parser.parse_args()
    out=args.out.resolve()
    require(__debug__ and not os.getenv('PYTHONOPTIMIZE'),'assertions must be enabled')
    guard(os.environ)
    os.environ.update(PYTHONUTF8='1',PYTHONIOENCODING='utf8',PYTHONDONTWRITEBYTECODE='1')
    if args.preflight:
        require(ROOT not in (out,*out.parents), 'preflight requires an external directory')
    else:
        require(out==(EV/'artifacts/SUITE').resolve() and not cmd('git','status','--porcelain'),
                'formal regression requires the clean verification checkout')
    out.mkdir(parents=True,exist_ok=True)
    require(not any(p.name!='command.log' for p in out.iterdir()),'fresh SUITE directory required')
    head,signature=source()
    cert=digest(CERT)
    tested={} if args.preflight else devices(out,head,signature,digest(APK))
    tools=Path(os.environ['ANDROID_HOME'])/'build-tools/35.0.0'
    old=EV/'artifacts/BASE/baseline-040.apk'
    require(digest(old)==APK_SHA,'expected fixed BASE APK')
    sources(out)
    tests=regressions(out)
    require(digest(CERT)==cert,'lab identity changed during regression')
    (out/'baseline').mkdir()
    signer=verify_signer(out/'baseline',tools,old)
    import migrate
    markers={row[field] for row in migrate.rows() for field in ('id','place','name','url') if len(row[field])>=2}
    debug=scan(out/'debug',tools,APK,True,markers)
    require(debug['certificate']==signer,'0.4.0 and 0.6.0 signing identities differ')
    release=scan(out/'release',tools,UNSIGNED,False,markers)
    require(source()==(head,signature),'checkout changed during SUITE')
    audit=dict(commit=head,source=signature,preflight=args.preflight,tests=tests,devices=tested,
               oldCertificate=signer,labCertificateFile=cert,debug=debug,release=release)
    if args.preflight:
        save(out/'preflight.json',audit)
        print('PREFLIGHT ONLY, no device binding or candidate issued',tests)
        return
    require(tested==devices(out,head,signature,debug['sha256']),'device records changed during build')
    candidate=out.parent/'candidate.apk'
    temp=out/'candidate.tmp'
    shutil.copyfile(APK,temp)
    require(digest(temp)==debug['sha256'],'candidate copy mismatch')
    os.replace(temp,candidate)
    save(out/'audit.json',audit)
    observed=(f"Android {tests['android']} + 服务端 {tests['backend']} + 统计自测 + 5 项审计反测通过，"
              f"{tests['lint']} 零问题。0.6.0 (6) 继承 v2 签名，{len(tested)} 个设备用例均为 "
              f"{debug['sha256']}。调试与未签名正式配置、DEX、资源检查通过。")
    save(out/'result.json',dict(id='SUITE',count=sum(n for n in tests.values() if type(n)==int),
                                skipped=0,observed=observed,apk=debug['sha256']))
    print(observed)


if __name__=='__main__':
    main()
