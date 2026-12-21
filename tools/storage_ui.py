"""S3 storage evidence on fresh, synthetic, disposable acceptance devices only."""
from contextlib import closing, contextmanager
import hashlib
import io
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import tarfile
import time

from client_lab import launch, login, findtap, find, PACKAGE, PASSWORD, requests
from lab import adb, avd_name
import server
import catalog_store as store
import ledger
import media
from test_ranking import uid, SCOPE


def require(value, context):
    if not value:
        raise AssertionError(context)


def guard(ui, db):
    serial = ui.serial
    require(serial in ('emulator-5582','emulator-5584') and avd_name(serial) == ui.avd and
            ui.avd.startswith('CB050_' + serial[9:] + '_'), 'not the disposable test AVD')
    require(PACKAGE == 'cn.campusbites' and Path(db).name == 'isolated.sqlite' and Path(db).is_file(),
            'not the isolated fixture')


def backup(apk):
    aapt = Path(os.environ['ANDROID_HOME'])/'build-tools/35.0.0/aapt2.exe'
    def read(entry):
        return sp.check_output([aapt,'dump','xmltree','--file',entry,apk]).decode('utf-8')
    manifest = read('AndroidManifest.xml')
    for name in ('allowBackup','fullBackupContent'):
        require(re.search(r':'+name+r'\(0x\w+\)=false',manifest), name+' must be disabled')
    require(re.search(r':dataExtractionRules\(0x\w+\)=@0x\w+',manifest), 'missing backup exclusions')
    rules = read('res/xml/data_rules.xml')
    domains = {'root','file','database','sharedpref','external','device_root',
               'device_file','device_database','device_sharedpref'}
    result = {'allowBackup':False,'fullBackupContent':False}
    for kind in ['cloud-backup','device-transfer']:
        section = rules.split('E: '+kind,1)[1].split('\n    E: ',1)[0]
        paths = re.findall(r'A: path="(.*?)"',section)
        excluded = re.findall(r'A: domain="(.*?)"',section)
        require('E: include' not in section and len(excluded)==section.count('E: exclude')==len(domains)
                and set(excluded)==domains and paths==['.']*len(domains), kind+' exclusions incomplete')
        result[kind] = sorted(excluded)
    return result


def installed(ui, apk):
    output = adb(ui.serial,'shell','pm','path',PACKAGE)
    require(output.startswith('package:') and output.endswith('/base.apk'), 'unexpected package path')
    actual = adb(ui.serial,'shell','sha256sum',output[8:]).split()[0]
    require(hashlib.sha256(Path(apk).read_bytes()).hexdigest()==actual, 'unexpected installed APK digest')
    return actual


def files(ui):
    """Read this package only. Keep raw sandbox contents in memory, never in evidence."""
    result = {}
    for prefix, folder in [('', '.'), ('device/', '/data/user_de/0/'+PACKAGE)]:
        if prefix:
            adb(ui.serial,'shell','run-as',PACKAGE,'ls','-d',folder)
        raw = adb(ui.serial,'exec-out','run-as',PACKAGE,'tar','-cf','-','-C',folder,'.',raw=True)
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                require(entry.isfile(), 'unexpected non-file in app sandbox')
                result[prefix+entry.name.removeprefix('./')] = archive.extractfile(entry).read()
    return result


def logcheck(ui, markers):
    ids = adb(ui.serial,'shell','pm','list','packages','-U',PACKAGE)
    match = re.search(r'package:'+re.escape(PACKAGE)+r' uid:(\d+)',ids)
    require(match,'could not resolve application UID')
    log = adb(ui.serial,'logcat','--uid='+match[1],'-d','-v','brief',raw=True)
    no_leak(log,markers)
    return {'bytesInspected':len(log),'appUid':match[1],'markerHits':0}


def no_leak(data, markers):
    for value in markers:
        require(value and value.encode() not in data and value.encode('utf-16-le') not in data,
                'synthetic marker in private app storage or logcat')


FRAMEWORK = re.compile(
    r'^(?:device/)?(?:(?:cache|code_cache)/(?:com\.android\.(?:opengl|skia)\.shaders_cache|'
    r'com\.android\.skia\.shaders_cache\.tmp|.*\.shader_cache)|'
    r'files/(?:profileInstalled|profileinstaller_profileWrittenFor_lastUpdateTime\.dat)|'
    r'code_cache/\.overlay/.*\.dex)$'
)
SENTINEL = 'files/upgrade-control.txt'
CONTROL = b'non-business preservation control'


def audit(ui, markers, *, control=False):
    sandbox = files(ui)
    if control:
        require(sandbox.pop(SENTINEL,None)==CONTROL,'unrelated sentinel changed')
    for path, content in sandbox.items():
        no_leak(path.encode()+content,markers)
        require(FRAMEWORK.fullmatch(path),'unexpected private file '+path)
        require(not content.startswith((b'SQLite format 3',b'\x89PNG',b'\xff\xd8\xff')),
                'unexpected database or image content')
    return {'frameworkFiles':{name:len(b) for name,b in sandbox.items()},
            'businessFiles':0,'markerHits':0,'logcat':logcheck(ui,markers)}


def make_old_files(ui, marker):
    # A regular debug upgrade, no login or launch of the old public-service client.
    preferences = ('<map><string name="me:@guest">'+marker+'</string>'
                   '<string name="me:studenta">'+marker+'</string></map>').encode()
    payload = dict.fromkeys([
        'shared_prefs/capsule-v2.xml','shared_prefs/capsule-v2.xml.bak',
        'shared_prefs/sync_versions.xml','shared_prefs/sync_versions.xml.tmp',
    ], preferences)
    payload.update(dict.fromkeys([
        'files/public-menu-v1-12345678-1234-1234-1234-123456789abc.json',
        'files/public-menu-978654.tmp','files/images/blocked/canary.jpg',
        'cache/http-cache/entry','cache/coil_image_cache/journal',
        'cache/public-menu-345.tmp',
    ],marker.encode()))
    payload[SENTINEL]=CONTROL
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as archive:
        for path, data in payload.items():
            info = tarfile.TarInfo(path)
            info.size,info.mode=int(len(data)),0o600
            archive.addfile(info,io.BytesIO(data))
    command = ['adb','-s',ui.serial,'shell','-T','run-as',PACKAGE]
    parents = sorted({path.rsplit('/',1)[0] for path in payload})
    sp.run(command+['mkdir','-p',*parents],check=True,timeout=15)
    sp.run(command+['tar','-xf','-'],input=buf.getvalue(),check=True,timeout=20)
    return payload


def visible(ui):
    return '\n'.join(n['text']+'\n'+n['content-desc'] for n in ui.nodes())


def entry(ui, markers):
    for label in ('登录','注册','游客访问'):
        ui.wait(label,timeout=12,exact=True)
    page = visible(ui)
    require(not any(x in page for x in (*markers,'本餐条件','本机模式','账号与同步','示例菜单')),
            'old or private content visible before identification')


def upgrade(ui, db, apk, old):
    guard(ui,db)
    require('Success' in adb(ui.serial,'install',str(old)), 'cannot install 0.4 baseline')
    report = {'baselineApk':installed(ui,old),'backup':backup(apk)}
    marker = 'OLD'+secrets.token_hex(9)
    payload = make_old_files(ui, marker)
    require(payload.items()<=files(ui).items(), 'legacy fixture was not installed')
    report['oldFiles'] = sorted(payload)
    require('Success' in adb(ui.serial,'install','-r',str(apk)), 'in-place upgrade rejected')
    report['candidateApk'] = installed(ui,apk)
    inherited = files(ui)
    require(payload.items()<=inherited.items(), 'update did not preserve original fixture')
    launch(ui)
    ui.wait('升级前核对资料')
    ui.wait('游客资料不会自动并入账号')
    require('检测到 10 项' in visible(ui) and marker not in visible(ui),'wrong count or value on upgrade screen')
    ui.shot('upgrade-risk')
    findtap(ui,'放弃旧资料')
    ui.wait('未上传')
    ui.shot('upgrade-confirm')
    findtap(ui,'取消')
    ui.wait('升级前核对资料')
    findtap(ui,'取消')
    require(not any(x in visible(ui) for x in ('本餐条件','游客访问')), 'cancel bypassed migration gate')
    launch(ui)
    ui.wait('升级前核对资料')
    require(payload.items()<=files(ui).items(), 'cancel modified legacy data')
    report['preservedOnCancel'] = len(payload)
    # Induce a real partial cleanup. A read-only test folder prevents deleting its child.
    protected = 'files/images/blocked'
    adb(ui.serial,'shell','run-as',PACKAGE,'chmod','500',protected)
    try:
        findtap(ui,'放弃旧资料')
        findtap(ui,'确认清理')
        time.sleep(1)
        partial = files(ui)
        require('shared_prefs/capsule-v2.xml' not in partial and protected+'/canary.jpg' in partial,
                'failed to induce interrupted cleanup')
        require('游客访问' not in visible(ui),'partial cleanup bypassed gate')
        report['remainingAfterInterrupt'] = sorted(set(partial)&set(payload))
        ui.shot('upgrade-interrupted')
    finally:
        adb(ui.serial,'shell','run-as',PACKAGE,'chmod','700',protected)
    launch(ui)
    ui.wait('升级前核对资料')
    findtap(ui,'放弃旧资料')
    findtap(ui,'确认清理')
    entry(ui,[marker])
    ui.shot('upgrade-recovered')
    launch(ui)
    entry(ui,[marker])
    report['afterRestart'] = audit(ui,[marker,PASSWORD],control=True)
    report['preservedControl'] = SENTINEL
    require(not any(r['method']!='GET' for r in requests), 'unexpected private write during cleanup')
    with closing(server.connect(db)) as c:
        require(c.execute('SELECT count(*) FROM ledger_requests').fetchone()[0]==0, 'unrequested upload')
    report['cloudWrites'] = 0
    return report


def marked_cloud(db):
    marker = 'CB'+secrets.token_hex(4)
    private = 'ME'+secrets.token_hex(5)
    with closing(server.connect(db)) as c, c:
        c.execute('BEGIN IMMEDIATE')
        item = c.execute('SELECT dish_id FROM menu_offers WHERE id=?',(uid(1),)).fetchone()
        require(item, 'missing synthetic fixture')
        c.execute('UPDATE menu_dishes SET name=? WHERE id=?', ('番茄滑蛋饭'+marker, item[0]))
        c.execute('UPDATE menu_offers SET revision=? WHERE id=?',(store.bump(c),uid(1)))
        # A licensed tomato-and-egg reference, served by the test HTTPS service.
        media.change(c,'rankreviewer',uid(1),'ref_9_0',media.version(c),'test-only image cache probe')
        image = media.lookup(c,uid(1))
        owner = c.execute("SELECT uid FROM users WHERE name='studenta'").fetchone()[0]
        for area,data in [('profile',dict(campus='粤海',likes=['家常'],budget=15)),
                          ('meals',dict(source='手填',day=SCOPE['day'],period='早餐',name=private))]:
            ledger.mutate(c,owner,area,dict(requestId=secrets.token_hex(16),base=ledger.revision(c,owner),data=data))
        return marker, private, image


def identity(db, name):
    with closing(server.connect(db)) as c:
        owner = c.execute('SELECT uid FROM users WHERE name=?',(name,)).fetchone()[0]
        return ledger.state(c,owner)


@contextmanager
def offline(ui):
    routes = adb(ui.serial,'reverse','--list').splitlines()
    target = [r.split()[-1] for r in routes if r.split()[-2:-1]==['tcp:9443']]
    require(len(target)==1 and re.fullmatch(r'tcp:\d+',target[0]), 'expected isolated reverse tunnel')
    adb(ui.serial,'reverse','--remove','tcp:9443')
    try:
        require('tcp:9443 ' not in adb(ui.serial,'reverse','--list'), 'tunnel still active')
        yield
    finally:
        adb(ui.serial,'reverse','tcp:9443',target[0])


def restart_task(ui):
    """Kill only the isolated package process with its task still in Recents."""
    pid = adb(ui.serial,'shell','pidof',PACKAGE)
    require(pid.isdecimal(), 'unexpected app PID')
    adb(ui.serial,'shell','input','keyevent','KEYCODE_HOME')
    time.sleep(1)
    if adb(ui.serial,'shell','pidof',PACKAGE,check=False)==pid:
        adb(ui.serial,'shell','run-as',PACKAGE,'kill','-9',pid)
    for _ in range(30):
        if not adb(ui.serial,'shell','pidof',PACKAGE,check=False):
            break
        time.sleep(.1)
    else:
        raise AssertionError('process death was not observed')
    adb(ui.serial,'shell','am','start','-W','-a','android.intent.action.MAIN',
        '-c','android.intent.category.LAUNCHER','-n',PACKAGE+'/.MainActivity')
    restarted = adb(ui.serial,'shell','pidof',PACKAGE)
    require(restarted.isdecimal() and pid!=restarted, 'expected new process')
    return {'before':int(pid),'after':int(restarted)}


def nodisk(ui,db,apk,old):
    guard(ui,db)
    report = {'backup':backup(apk),'candidateApk':installed(ui,apk)}
    marker,private,image = marked_cloud(db)
    markers = [marker,private,'studenta','studentb',PASSWORD,image['sha256'],uid(1)]
    report['syntheticMarkerSha256'] = hashlib.sha256(marker.encode()).hexdigest()
    report['beforeLaunch'] = audit(ui,markers)
    launch(ui)
    entry(ui,markers)
    login(ui)
    ui.wait(marker,timeout=12)
    ui.wait(image['author'],timeout=12)
    def requests_for_picture():
        return sum(r['path']==image['url'] and r['status']==200 for r in requests)
    require(requests_for_picture()>0,'missing HTTPS media request')
    ui.shot('nodisk-meal')
    findtap(ui,'收藏')
    findtap(ui,'确认收藏')
    ui.wait('已收藏')
    student = identity(db,'studenta')
    require(student['favorites']==[uid(1)] and student['meals'][0]['name']==private and
            student['profile']['likes']==['家常'],'cloud writes or private fixture mismatch')
    report['afterFavorite'] = audit(ui,markers)
    findtap(ui,'我的')
    ui.wait('studenta')
    ui.shot('nodisk-first-account')
    findtap(ui,'退出登录')
    entry(ui,markers)
    report['afterLogout'] = audit(ui,markers)
    login(ui,'studentb')
    ui.wait(marker)
    require('已收藏' not in visible(ui) and not identity(db,'studentb')['favorites'],'favorite crossed accounts')
    findtap(ui,'我的')
    ui.wait('studentb')
    require('studenta' not in visible(ui) and private not in visible(ui),'previous account visible')
    ui.shot('nodisk-second-account')
    report['processDeath'] = restart_task(ui)
    entry(ui,markers)
    ui.shot('nodisk-after-process-death')
    report['afterProcessDeath'] = audit(ui,markers)
    with offline(ui):
        findtap(ui,'游客访问')
        ui.wait('无法连接',timeout=25)
        ui.wait('重试')
        require(not any(x in visible(ui) for x in markers+['番茄滑蛋饭','已收藏','本机模式','示例菜单']),
                'offline fallback or previous account exposed')
        ui.shot('nodisk-offline')
        report['offline'] = audit(ui,markers)
    before = requests_for_picture()
    findtap(ui,'重试')
    ui.wait(marker,timeout=15)
    ui.wait(image['author'],timeout=12)
    require(requests_for_picture()>before, 'media served without a new network request after process death')
    require('已收藏' not in visible(ui), 'guest inherited a mark')
    launch(ui)
    entry(ui,markers)
    login(ui)
    find(ui,'已收藏')
    find(ui,marker,False)
    ui.shot('nodisk-cloud-return')
    report['afterReauthentication'] = audit(ui,markers)
    report.update(confirmedFavorite=uid(1),mediaRequests=requests_for_picture(),
                  mediaRequestsBeforeRetry=before,cloudProfileRead=student['profile']['likes'],
                  otherAccountFavorites=len(identity(db,'studentb')['favorites']))
    return report
