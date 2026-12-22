"""P0 US01. Two Android clients on a private temporary HTTPS database.

Run with python tools/supply_journey.py <new-private-folder>. Build the current
isolated debug APK first. No device, endpoint, account or DB path arguments.
The fixed menu, synthetic accounts, TTL and clock are fixtures. The receipt,
three requests and three approvals must come from the Android UI.
"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from client_lab import APK, CERT, find, findtap, launch, login, requests, sandbox, server, settled
from device_record import Recording
from device_ui import UI, bounds
from journal_ui import _state
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import guard
from storage_ui import installed
from verify import ROOT, pair, save
from test_ranking import SCOPE, uid
from test_support import NOON
import catalog_store as store
import policy
import public_api


A, B = 'studenta', 'reviewer'
TARGET, NAME = uid(1), '番茄滑蛋饭'
STEPS = {'价格变更':11, '售罄':None, '重新供应':12}
TTL = 1800
RECEIPT = '一食堂 · 03 号窗口 · 份 · ¥10'


def check_apk(path, cert):
    local = False
    with ZipFile(path) as apk:
        for name in apk.namelist():
            if name.endswith('.dex'):
                dex = apk.read(name)
                if b'api.qianban.cloud' in dex:
                    raise Blocked('unexpected non-lab endpoint')
                local |= b'https://127.0.0.1:9443/' in dex
        if not local or apk.read('res/raw/lab_leaf.crt').strip() != cert.read_bytes().strip():
            raise Blocked('rebuild the loopback debug APK with the current lab leaf')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def installed_hashes(expected,*clients):
    """Check every installed base.apk against the pinned digest on its original lab AVD."""
    hashes = {}
    for ui in clients:
        guard(ui.serial,ui.avd)
        actual = installed(ui,APK)
        port = ui.serial.removeprefix('emulator-')
        if actual!=expected or port in hashes:
            raise ValueError('unexpected installed APK or repeated device')
        hashes[port] = actual
    return hashes


def owners(ids):
    pair(ids)
    names = {s:avd_name(s) for s in ids}
    for serial,name in names.items():
        guard(serial,name)
        if read_screen(serial) != PRIMARY:
            raise Blocked('primary display required')
    return names


def configure(db):
    # A period-end cap would conceal a wrongly renewed ingredient deadline.
    with closing(server.connect(db)) as c,c:
        base = policy.get(c,SCOPE['campus'])['config_version']
        draft = policy.draft(c,'rankauthor',SCOPE['campus'],base,dict(ttlSeconds=TTL))
        policy.publish(c,'rankreviewer',draft)


def snapshot(db):
    with closing(server.connect(db)) as c:
        c.execute('BEGIN')
        _,meta = public_api.context(c,SCOPE['campus'])
        return {k:meta[k] for k in public_api.PINS} | dict(
            offer=next(store.select_items(c,**SCOPE,uid=TARGET)),
            sibling=next(store.select_items(c,**SCOPE,uid=uid(2))))


def note(op):
    return '隔离午餐证据 · '+op


def reason(op):
    return '已复核午餐 · '+op


def pending(db, before, op):
    with closing(server.connect(db)) as c:
        rows = c.execute("SELECT id,record FROM menu_changes WHERE owner=? AND reviewer IS NULL",(A,)).fetchall()
    assert len(rows)==1, 'expected exactly one pending student request'
    key,raw = rows[0]
    entry = json.loads(raw)
    assert entry['requestId']==entry['traceId']==key and entry['baseRevision']==before['offer']['revision']
    assert entry['author']=='学生' and entry['operation']==op and entry['proof']==note(op)
    assert entry['result']=='待审核' and entry['item']['id']==TARGET and entry['ingredients']['mode']=='omit'
    assert entry['old']==before['offer'] and snapshot(db)==before, 'published before approval'
    return key


def transition(before, after, op):
    old,new = before['offer'],after['offer']
    assert after['catalog_version']==before['catalog_version']+1
    assert all(before[k]==after[k] for k in ('config_version','media_version','sibling'))
    assert old['id']==TARGET and new['revision']>old['revision']
    assert all(old[k]==new[k] for k in ('id','name','spec','campus','placeId','place','windowId','stall',
                                       'media','referencePriceCents','period','checked'))
    assert (new['campus'],new['checked'],new['period'])==(SCOPE['campus'],SCOPE['day'],SCOPE['period'])
    price = STEPS[op]
    assert new['price']==price and new['priceCents']==(None if price is None else price*100)
    if op=='价格变更':
        assert old['priceCents']==1000 and old['tags'] and old['knownFree']
        assert new['ingredientState']=='verified' and old['verifiedAt']<new['verifiedAt']
        assert old['ingredientExpiresAt']==NOON+TTL < new['expiresAt']
        assert all(old[k]==new[k] for k in ('ingredientExpiresAt','ingredientVerifiedAt','tags','knownFree'))
    else:
        assert not new['tags'] and not new['knownFree'] and new['ingredientState']=='unknown'
        assert new['ingredientVerifiedAt']==new['ingredientExpiresAt']==0
    if op=='售罄':
        assert old['status']=='供应' and new['status']=='售罄' and new['supplyState']=='unavailable'
        assert new['expiresAt']==NOON+3*3600, 'fixed lunch ends at 15:00'
    else:
        if op=='重新供应':
            assert old['status']=='售罄'
        assert new['status']=='供应' and new['supplyState']=='verified'


def accepted(db, key, before, after, op):
    with closing(server.connect(db)) as c:
        owner,reviewer,version,raw = c.execute(
            "SELECT owner,reviewer,version,record FROM menu_changes WHERE id=?",(key,)).fetchone()
    entry = json.loads(raw)
    assert (owner,reviewer)==(A,B) and owner!=reviewer
    assert version==after['catalog_version'] and entry['result']=='已采纳'
    assert entry['id']==entry['requestId']==entry['traceId']==key and entry['explanation']==reason(op)
    assert entry['item']==after['offer'] and entry['old']==before['offer']
    transition(before, after, op)


class Watch:
    """Observe only selections and ingredient field presence, never keep raw bodies."""
    def __init__(self):
        self.events = []
        self.omitted = []

    def __call__(self, app, env, start):
        path = env['PATH_INFO']
        if path=='/v1/changes' and env['REQUEST_METHOD']=='POST':
            raw = env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
            env['wsgi.input'] = BytesIO(raw)
            body = json.loads(raw)
            if body['operation']=='价格变更':
                item = body['item']
                self.omitted.append(item.get('ingredientMode')=='omit' and
                                    not {'tags','knownFree','ingredientProof'}.intersection(item))
        response = app(env,start)
        if path!='/v2/selection':
            return response
        data = b''.join(response)
        value = json.loads(gzip.decompress(data) if data.startswith(b'\x1f\x8b') else data)
        if 'items' in value:
            self.events.append(dict(version=value['catalog_version'],count=len(value['items']),
                                    prices=[x['priceCents'] for x in value['items'] if x['id']==TARGET]))
        return [data]

    def check(self, index, version, cents):
        observed = self.events[index:]
        assert len(observed)==1, 'missing or ambiguous client refresh'
        event = observed[0]
        assert event['count'] and event['version']==version
        assert event['prices']==([] if cents is None else [cents]), 'unexpected selection membership / price'
        return event


def tap(ui, *steps):
    for step in steps:
        findtap(ui,step)


def writes(start, path):
    rows = [r for r in requests[start:] if r['path']==path and r['method']=='POST']
    assert len(rows)==1 and rows[0]['auth'] and rows[0]['status']==200, 'expected one authenticated write'


def stamp(seconds, day=True):
    local = datetime.fromtimestamp(seconds,timezone(timedelta(hours=8)))
    return local.strftime('%m-%d %H:%M' if day else '%H:%M')


def refresh(ui, watch, state):
    tap(ui,'选餐')
    start = len(watch.events)
    tap(ui,'刷新')
    find(ui,'本餐条件')
    price = state['offer']['priceCents']
    if price is not None:
        find(ui,NAME)
    return watch.check(start,state['catalog_version'],price)


def detail(ui, rec, label, row):
    tap(ui,'发现')
    ui.wait('周边商家',15,True)
    ui.field(0,NAME[:-1])
    ui.wait(NAME,15,True)
    if row['status']=='售罄':
        find(ui,'售罄')
        rec.shot(label+'-search')
    tap(ui,NAME)
    ui.wait('菜品详情',15,True)
    find(ui,NAME)
    find(ui,'一食堂 · 03 号窗口')
    if row['status']=='供应':
        find(ui,'¥'+str(row['priceCents']//100))
        find(ui,'份')
        find(ui,'价格与供应有效至 '+stamp(row['expiresAt']))
        if row['ingredientState']=='verified':
            find(ui,'配料核实有效至 '+stamp(row['ingredientExpiresAt']))
            for tag in row['tags']:
                find(ui,tag)
        else:
            find(ui,'配料未核实，不能确认不含忌口食材')
        rec.shot(label+'-detail')
        find(ui,'就吃这个')
        find(ui,'已核实不含 · '+('、'.join(row['knownFree']) or '暂无证据'))
    else:
        find(ui,'待核价')
        find(ui,'份')
        find(ui,'尚未核实为本餐供应')
        find(ui,'本餐售罄至 '+stamp(row['expiresAt'],False))
        rec.shot(label+'-detail')
        find(ui,'加入对比')
        # Positive anchors on both sides prevent an offscreen CTA passing.
        check_unselectable(ui.nodes())
        rec.shot(label+'-actions')


def check_unselectable(nodes):
    visible = {n[k] for n in nodes for k in ('text','content-desc')}
    assert {'纠错','加入对比'} <= visible, 'missing action area'
    assert '就吃这个' not in visible, 'sold item can be selected'


def check_comparison(nodes):
    # At the guarded 411 dp width the two cards sit side by side. An action
    # on the sold-out card would be wrong even if only one CTA were present.
    def side(text):
        match, = [n for n in nodes if n['text']==text]
        left,_,right,_ = bounds(match)
        assert right<=PRIMARY.width//2 or left>=PRIMARY.width//2
        return left>=PRIMARY.width//2
    assert sum(n['text']=='选这道' for n in nodes)==1
    assert side(NAME)!=side('宫保鸡丁饭')==side('选这道')


def compare_sold(ui, rec):
    tap(ui,'加入对比')
    ui.wait('周边商家',15)
    ui.field(0,'宫保鸡丁')
    ui.wait('宫保鸡丁饭',15,True)
    tap(ui,'宫保鸡丁饭','查看对比')
    ui.wait('价格待核实，暂不计算差价',15,True)
    find(ui,NAME)
    find(ui,'宫保鸡丁饭')
    find(ui,'售罄 · 参考资料',False)
    find(ui,'选这道')
    check_comparison(ui.nodes())
    rec.shot('sold-compare')
    tap(ui,'结束对比')


def record_meal(ui, rec, db):
    assert not _state(db,A)['meals']
    start = len(requests)
    tap(ui,'就吃这个')
    find(ui,'本餐已选')
    find(ui,NAME)
    tap(ui,'记餐并反馈','预览就餐记录')
    ui.wait('核对这餐',15,True)
    find(ui,RECEIPT)
    assert not _state(db,A)['meals']
    rec.shot('meal-preview')
    tap(ui,'确认保存')
    ui.wait('已记入就餐记录',20)
    writes(start,'/v2/me/meals')
    meal, = _state(db,A)['meals']
    assert (meal['offer'],meal['priceCents'],meal['source'])==(TARGET,1000,'推荐')
    find(ui,'已记录')
    assert not any(n["text"]=="就吃这个" for n in ui.nodes())
    rec.shot('meal-saved')
    tap(ui,'继续选餐')
    find(ui,'本餐条件')
    return meal


def check_history(ui, rec, db, meal):
    tap(ui,'记录',NAME)
    find(ui,'记录详情')
    find(ui,RECEIPT)
    find(ui,'菜名、规格和金额保留确认当时的快照。')
    assert _state(db,A)['meals']==[meal]
    rec.shot('original-receipt')


def submit(ui, rec, db, op, before, watch):
    tap(ui,'纠错')
    price = STEPS[op]
    if op=='售罄':
        tap(ui,'更换类型','售罄')
        find(ui,'审核后对所有人标为本餐售罄。若只想自己换菜，请返回选餐页。')
        ui.field(0,note(op))
    else:
        find(ui,op)
        ui.field(0,str(price))
        ui.field(1,note(op))
        if op=='价格变更':
            find(ui,'仅改价格。原有配料证据保留至原期限，过期视为未知。')
        else:
            find(ui,'没有新证据的配料按未知处理。')
    find(ui,'提交审核')
    rec.shot('correction')
    start = len(requests)
    tap(ui,'提交审核')
    ui.wait('待审核',20,True)
    find(ui,note(op))
    writes(start,'/v1/changes')
    if op=='价格变更':
        assert watch.omitted==[True], 'price-only correction must omit both ingredient arrays'
    rec.shot('pending')
    return pending(db,before,op)


def review(ui, out, db, op, key, before, watch, prefix):
    # Never capture profile/account navigation. Start once the review screen is loaded.
    tap(ui,'我的','审核')
    ui.wait('仅可审核他人提交的申请',15)
    find(ui,note(op))
    with Recording(ui.serial,out,prefix+'-review',ui=ui) as rec:
        find(ui,NAME+' · '+op)
        find(ui,{'价格变更':'¥10 → ¥11','售罄':'供应 → 售罄','重新供应':'待核价 → ¥12'}[op])
        if op=='价格变更':
            find(ui,'仅改价格，配料核实期限不变')
        find(ui,'采纳')
        ui.field(0,reason(op))
        tap(ui,'采纳')
        find(ui,'确认采纳')
        assert pending(db,before,op)==key
        rec.shot('confirm')
        start = len(requests)
        tap(ui,'确认采纳')
        find(ui,reason(op))
        settled(ui)
        writes(start,'/v1/changes/'+key+'/review')
        after = snapshot(db)
        accepted(db,key,before,after,op)
        rec.shot('accepted')
        visible = refresh(ui,watch,after)
        rec.shot('updated-rank')
    return after,visible


def exercise(a,b,out,db,clock,watch,result):
    report = out/'tests'/'supply.json'
    def stage(name):
        result['stage'] = name
        save(report,result)

    stage('login-outside-capture')
    for ui,user in ((a,A),(b,B)):
        launch(ui)
        login(ui,user)
        find(ui,NAME)
        settled(ui)
    before = snapshot(db)
    assert before['offer']['priceCents']==1000
    stage('personal-skip')
    initial = _state(db,A)
    with Recording(a.serial,out,'student-skip',ui=a) as rec:
        rec.shot('initial')
        start = len(requests)
        offset = len(watch.events)
        tap(a,'卖完了，换一道')
        find(a,'已跳过 1 道')
        result['studentSkip'] = watch.check(offset,before['catalog_version'],None)
        assert not any(r['path']=='/v1/changes' for r in requests[start:])
        assert snapshot(db)==before and _state(db,A)==initial
        rec.shot('skipped')
    with Recording(b.serial,out,'peer-skip',ui=b) as rec:
        result['peerAfterSkip'] = refresh(b,watch,before)
        rec.shot('still-offered')
    stage('student-receipt')
    with Recording(a.serial,out,'student-meal',ui=a) as rec:
        index = len(watch.events)
        tap(a,'撤销跳过')
        find(a,NAME)
        watch.check(index,before['catalog_version'],1000)
        meal = record_meal(a,rec,db)
        result['meal'] = dict(source='Android UI', originalCents=meal['priceCents'])
    for i,op in enumerate(STEPS,1):
        prefix = f'supply-{i}'
        clock.return_value = NOON+i*120
        stage(prefix+'-student')
        with Recording(a.serial,out,prefix+'-student',ui=a) as rec:
            tap(a,'选餐','刷新')
            detail(a,rec,'before',before['offer'])
            key = submit(a,rec,db,op,before,watch)
            if op=='售罄':
                # Keep a live selection for this meal across the peer's approval.
                tap(a,'选餐','刷新')
                detail(a,rec,'pending',before['offer'])
                tap(a,'就吃这个')
                find(a,'本餐已选')
                find(a,NAME)
                rec.shot('chosen-before-approval')
        stage(prefix+'-peer')
        with Recording(b.serial,out,prefix+'-peer',ui=b) as rec:
            old_rank = refresh(b,watch,before)
            detail(b,rec,'pending',before['offer'])
            assert snapshot(db)==before
        stage(prefix+'-review')
        after,new_rank = review(b,out,db,op,key,before,watch,prefix)
        stage(prefix+'-reread')
        with Recording(a.serial,out,prefix+'-reread',ui=a) as rec:
            if op=='售罄':
                start = len(requests)
                tap(a,'记餐并反馈')
                a.wait('菜品已变更',20)
                assert not any(r['path']=='/v2/me/meals' for r in requests[start:])
                assert _state(db,A)['meals']==[meal]
                find(a,'菜品已变更，售罄，请重新选择')
                assert not any(n['text'] in ('本餐已选','吃过了，记一餐','记餐并反馈') for n in a.nodes())
                rec.shot('stale-blocked')
            tap(a,'选餐','刷新')
            detail(a,rec,'after',after['offer'])
            if op=='售罄':
                compare_sold(a,rec)
            check_history(a,rec,db,meal)
        row = after['offer']
        result['changes'].append(dict(operation=op,distinctReviewer=True,
            peerBefore=old_rank,peerAfter=new_rank,historicalCents=meal['priceCents'],
            pins={k:after[k] for k in public_api.PINS},
            offer={k:row[k] for k in ('revision','priceCents','status','expiresAt','verifiedAt',
                                       'ingredientState','ingredientExpiresAt','ingredientVerifiedAt')},
            evidencePrefix=prefix))
        before = after
    stage('capture-complete')


def run(out):
    if not __debug__:
        raise Blocked('assertions must be enabled')
    out = out.resolve()
    if out==ROOT or ROOT in out.parents:
        raise Blocked('use a new private directory outside the repository')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    result = dict(status='INCOMPLETE',stage='setup',apkSha256=digest,scope=SCOPE,
                  fixture='fixed synthetic lunch, isolated HTTPS, synthetic accounts',
                  ttlSeconds=TTL,changes=[],visualReview='REQUIRED',field='FIELD_PENDING',
                  clients='Android × 2',formalRound=False)
    report = out/'tests'/'supply.json'
    save(report,result)
    try:
        with devices(out/'avd.log',2,screen=PRIMARY) as ids:
            names = owners(ids)
            for serial,name in names.items():
                guard(serial,name)
                adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
                adb(serial,'shell','svc','wifi','disable')
                adb(serial,'shell','svc','data','disable')
                guard(serial,name)
                if 'Success' not in adb(serial,'install',str(APK)):
                    raise Blocked('installation failed')
            if check_apk(APK,CERT)!=digest:
                raise Blocked('APK changed during installation')
            with sandbox(ids) as (db,_,proxy,clock), UI(ids[0],out) as a, UI(ids[1],out) as b:
                for client in (a,b):
                    guard(client.serial,names[client.serial])
                result['installedSha256'] = installed_hashes(digest,a,b)
                configure(db)
                proxy.inject = Watch()
                try:
                    exercise(a,b,out,db,clock,proxy.inject,result)
                finally:
                    proxy.inject = None
                installed_hashes(digest,a,b)
        result['status'] = 'CAPTURED'
    except BaseException as exc:
        result['failureType'] = type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
