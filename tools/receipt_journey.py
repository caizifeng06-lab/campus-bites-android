"""P0 US08. Exercise Android quick receipts against the isolated HTTPS fixture.

Use an already built loopback debug APK and a new private evidence directory.
This journey neither replaces RECORD-01..08 nor counts as a delivery round.
Credentials are entered between recordings. Only the app's own synthetic dish
name is put on the disposable device's clipboard.
"""
import argparse
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
from threading import Event
import time
from uuid import uuid4

from client_lab import (APK, CERT, PASSWORD, find, findtap, launch, login,
                        requests, sandbox, server, settled)
from device_record import Recording
from demo_catalog import DISHES
from device_ui import UI
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import button, guard, reach
from storage_ui import identity, installed, offline
from supply_journey import check_apk
from test_ranking import SCOPE, uid
from verify import ROOT, isolated, save


A, B = 'studenta','studentb'
QUICK = '吃过了，记一餐'
PREVIEW = '记餐并反馈'
NAME, PASTE = '番茄滑蛋饭','宫保鸡丁饭'
TARGET = uid(1)
MEALS, RECEIPTS = '/v2/me/meals','/v2/me/requests/'
SELECT, HISTORY = '/v2/selection','/v2/me/history'
STAMP = SCOPE['day']+' · 午餐 · '


def wire(events,key,mode):
    """Check exact call order. Never copy request IDs or unfiltered HTTP logs."""
    assert mode in ('normal','lost','offline','double')
    calls = []
    for e in events:
        path = e['path']
        assert path not in ('/v2/preview','/v2/selection'), 'unexpected trial or next recommendation'
        if path.startswith(RECEIPTS):
            assert path==RECEIPTS+key and e['method']=='GET' and e['auth'], 'wrong receipt lookup'
            calls.append(('lookup',e['status']))
        if e['method']=='POST' and path.startswith('/v2/me/'):
            assert path==MEALS and e['auth'], 'unexpected ledger mutation'
            calls.append(('write',e['status']))
    expected = [('write',200)]
    if mode=='offline':
        expected.insert(0,('lookup',404))
    if mode=='lost':
        expected.append(('lookup',200))
    assert calls==expected, 'wrong number or order of writes/receipt reads'
    return calls


def receipt_key(db,user,revision):
    with closing(server.connect(db)) as c:
        row = c.execute("""SELECT r.request_id FROM ledger_requests r
                        JOIN users u ON u.uid=r.uid WHERE u.name=? AND r.revision=?
                        AND r.resource='meals'""",(user,revision)).fetchone()
        assert row, 'the committed ledger receipt is missing'
        return row[0]


def one_added(before,after):
    new = [row for row in after['meals'] if row['id'] not in {m['id'] for m in before['meals']}]
    assert len(new)==1
    meal = new[0]
    assert (meal['offer'],meal['name'],meal['priceCents'],meal['spec'],meal['source'])==(
        TARGET,NAME,1000,'份','推荐')
    assert (meal['period'],meal['day'])==(SCOPE['period'],SCOPE['day'])
    assert not any(meal[k] for k in ('rating','note','action','comment'))
    assert [m for m in after['meals'] if m!=meal]==before['meals']
    assert after==dict(before,revision=before['revision']+1,meals=after['meals'])
    return meal


def undone(before,after):
    assert after==dict(before,revision=before['revision']+2), 'undo changed previous account data'


class Delivery:
    """Perturb the first response only, after the real app has committed the meal."""
    def __init__(self,mode):
        self.mode = mode
        self.committed = Event()
        self.release = Event()
        self.timeout = False

    def __call__(self,app,env,start):
        reply = app(env,start)
        if env['PATH_INFO']==MEALS and not self.committed.is_set():
            self.committed.set()
            if self.mode=='lost':
                return [b'{']
            if self.mode=='double':
                self.timeout = not self.release.wait(6)
        return reply


def tap(ui,*labels):
    for label in labels:
        findtap(ui,label)


def see(ui,*labels):
    for label in labels:
        find(ui,label)


def quick_center(ui):
    def target():
        rect = button(ui.nodes(),QUICK)
        assert rect, 'missing or disabled quick receipt'
        l,t,r,b = rect
        assert 0<=l<r<=PRIMARY.width and 0<=t<b<=PRIMARY.height
        assert min(r-l,b-t)>=48*PRIMARY.dpi/160-1, 'quick receipt tap area is clipped'
        return ((l+r)//2,(t+b)//2)
    first = target()
    time.sleep(.12)
    assert first==target(), 'quick receipt moved during layout'
    return first


def no_meal(events):
    assert not any(e['path'] in (MEALS,'/v2/preview') for e in events)


def choose(ui,db,user):
    start = len(requests)
    before = identity(db,user)
    see(ui,'本餐条件',NAME)
    tap(ui,'就吃这个')
    ui.wait('本餐已选',20,True)
    see(ui,NAME,PREVIEW,QUICK)
    selected = identity(db,user)
    no_meal(requests[start:])
    assert selected['meals']==before['meals']
    assert len(selected['history'])==len(before['history'])+1
    assert any(h['chosen']==TARGET for h in selected['history'])


def receipt_page(ui):
    ui.wait('已记录',22,True)
    settled(ui)
    see(ui,SCOPE['day']+' · 午餐',NAME,'一食堂 · 03 号窗口','份 · ¥10',
        '撤销记餐','补充反馈','查看记录','继续选餐')
    forbidden = {'本餐条件','就吃这个','换一道','核对这餐','确认保存','云端试算 · 尚未保存'}
    assert not any(n['text'] in forbidden for n in ui.nodes()), 'receipt must not push another choice'


def direct(ui,db,user,proxy,rec,mode):
    before = identity(db,user)
    see(ui,'本餐已选',NAME,PREVIEW)
    reach(ui,QUICK,PRIMARY)
    x,y = quick_center(ui)
    rec.shot('selected')
    hook = Delivery(mode)
    assert proxy.inject is None
    proxy.inject = hook
    start = len(requests)
    taps = ui.actions.get('tap',0)
    try:
        if mode=='offline':
            guard(ui.serial,ui.avd)
            with offline(ui):
                ui.tap_xy(x,y)
                ui.wait('未确认保存结果',24)
                assert not requests[start:] and identity(db,user)==before
                assert not any(n['text']=='已记录' for n in ui.nodes())
                rec.shot('unconfirmed')
            tap(ui,'核对并重试')
        else:
            ui.tap_xy(x,y)
            if mode=='double':
                assert hook.committed.wait(5)
                ui.tap_xy(x,y)
                hook.release.set()
        receipt_page(ui)
        count = ui.actions.get('tap',0)-taps
        assert count==(2 if mode in ('offline','double') else 1)
        assert hook.committed.is_set() and not hook.timeout
        after = identity(db,user)
        one_added(before,after)
        key = receipt_key(db,user,after['revision'])
        calls = wire(requests[start:],key,mode)
        rec.shot('saved')
        return dict(taps=count,transactions=calls,previousCount=len(before['meals']),
                    mealCount=len(after['meals']),priceCents=1000,source='推荐')
    finally:
        hook.release.set()
        proxy.inject = None


def guest(ui,out,db):
    launch(ui)
    tap(ui,'游客访问')
    ui.wait('本餐条件',20)
    start = len(requests)
    with Recording(ui.serial,out,'receipt-guest',ui=ui) as rec:
        tap(ui,'就吃这个')
        see(ui,'本餐已选',QUICK)
        rec.shot('selected')
        tap(ui,QUICK)
        ui.wait('登录食间',15)
        tap(ui,'返回')
        see(ui,'本餐已选',NAME,QUICK)
        rec.shot('cancelled')
    assert not any(e['path'].startswith('/v2/me') for e in requests[start:])
    before = identity(db,A)
    assert not before['meals'] and not before['history']
    # Repeating the guest action and authenticating must not retroactively consent.
    tap(ui,QUICK)
    ui.wait('登录食间',15)
    ui.field(0,A)
    ui.field(1,PASSWORD)
    tap(ui,'登录')
    ui.wait('确认吃过',22,True)
    with Recording(ui.serial,out,'receipt-resume',ui=ui) as rec:
        see(ui,NAME,'预览就餐记录')
        rec.shot('explicit-consent')
        no_meal(requests[start:])
        ui.back()
        settled(ui)
    assert identity(db,A)['meals']==before['meals']
    return dict(cancelled=True,loginResumedForm=True,implicitWrites=0)


def first_meal(ui,out,db,proxy):
    launch(ui)
    login(ui,A)
    with Recording(ui.serial,out,'receipt-normal',ui=ui) as rec:
        choose(ui,db,A)
        saved = direct(ui,db,A,proxy,rec,'normal')
        baseline = identity(db,A)
        tap(ui,'补充反馈')
        see(ui,'编辑记录',NAME)
        tap(ui,'喜欢','预览就餐记录')
        see(ui,'核对这餐')
        assert identity(db,A)==baseline
        rec.shot('optional-feedback')
        tap(ui,'确认保存')
        ui.wait('已更新记录',20)
        changed = identity(db,A)
        assert changed['meals']==[dict(baseline['meals'][0],rating='喜欢')]
        tap(ui,'撤销修改')
        ui.wait('已撤销',20)
        undone(baseline,identity(db,A))
    launch(ui)
    login(ui,A)
    with Recording(ui.serial,out,'receipt-restart',ui=ui) as rec:
        tap(ui,'记录')
        see(ui,'近 7 天 · 1 餐',NAME)
        assert len([n for n in ui.nodes() if n['text']==NAME])==1
        rec.shot('single-row')
        tap(ui,NAME)
        see(ui,'记录详情',STAMP+'推荐','一食堂 · 03 号窗口 · 份 · ¥10')
        rec.shot('same-snapshot')
        assert identity(db,A)['meals']==baseline['meals']
    return saved | dict(restartCount=1,optionalEditUndone=True)


def paste(ui,out,db):
    before = identity(db,A)
    # The Mine screen includes a synthetic alias. Do not film it.
    tap(ui,'我的','推荐历史')
    see(ui,'当时选定','当时备选',NAME,PASTE)
    with Recording(ui.serial,out,'receipt-paste',ui=ui) as rec:
        rec.shot('history')
        start = len(requests)
        tap(ui,PASTE)
        ui.wait('详情',15,True)
        tap(ui,'复制菜名')
        ui.wait('已复制菜名',10)
        assert identity(db,A)==before
        tap(ui,'记录','手填记餐')
        see(ui,'粘贴菜名')
        fields = [n for n in ui.nodes() if n['editable']=='true']
        assert fields and PASTE not in fields[0]['text']
        rec.shot('before-paste')
        tap(ui,'粘贴菜名')
        ui.wait(PASTE,10,True)
        fields = [n for n in ui.nodes() if n['editable']=='true']
        assert fields[0]['text']==PASTE
        rec.shot('pasted')
        tap(ui,'预览就餐记录')
        see(ui,'核对这餐',STAMP+'粘贴',PASTE)
        rec.shot('preview')
        tap(ui,'继续修改','预览就餐记录')
        see(ui,STAMP+'粘贴')
        no_meal(requests[start:])
        assert identity(db,A)==before
        tap(ui,'确认保存')
        ui.wait('已记入就餐记录',20)
        added = identity(db,A)
        item, = [m for m in added['meals'] if m['name']==PASTE]
        assert len(added['meals'])==2 and not item['offer']
        assert (item['source'],item['period'],item['day'])==('粘贴','午餐',SCOPE['day'])
        tap(ui,PASTE)
        see(ui,'记录详情',STAMP+'粘贴')
        rec.shot('saved')
        tap(ui,'删除记录','取消')
        assert identity(db,A)==added
        tap(ui,'删除记录','确认删除')
        ui.wait('已删除记录',20)
        assert identity(db,A)['meals']==before['meals']
        tap(ui,'撤销修改')
        ui.wait('已撤销',20)
        undone(added,identity(db,A))
        tap(ui,'记录',PASTE)
        see(ui,'记录详情',STAMP+'粘贴')
        rec.shot('restored')
    return dict(source='粘贴',manualPaste=True,historyWrites=0,cancelledDelete=True,restored=True)


def old_bill(ui,out,db):
    launch(ui)
    login(ui,B)
    with Recording(ui.serial,out,'receipt-manual',ui=ui) as rec:
        tap(ui,'记录','手填记餐')
        see(ui,'粘贴菜名')
        ui.field(0,'手填粥')
        tap(ui,'预览就餐记录')
        see(ui,'核对这餐','手填粥',STAMP+'手填')
        assert not identity(db,B)['meals']
        rec.shot('preview')
        tap(ui,'确认保存')
        ui.wait('已记入就餐记录',20)
        meal, = identity(db,B)['meals']
        assert (meal['source'],meal['name'],meal['period'],meal['day'])==('手填','手填粥','午餐',SCOPE['day'])
        rec.shot('saved')
        tap(ui,'选餐')
        see(ui,'本餐条件',NAME)
    return meal


def recover(ui,out,db,proxy,mode,old):
    with Recording(ui.serial,out,'receipt-'+mode,ui=ui) as rec:
        choose(ui,db,B)
        before = identity(db,B)
        assert before['meals']==[old]
        saved = direct(ui,db,B,proxy,rec,mode)
        if mode=='offline':
            after = identity(db,B)
            start = len(requests)
            tap(ui,'继续选餐')
            see(ui,'本餐条件','就吃这个')
            assert any(r['path']=='/v2/selection' and r['status']==200 for r in requests[start:])
            assert identity(db,B)==after
            rec.shot('continue')
            return saved | dict(continued=True)
        start = len(requests)
        tap(ui,'撤销记餐')
        see(ui,'已撤销记餐','本餐条件',NAME,'就吃这个')
        assert not any(n['text']=='本餐已选' for n in ui.nodes())
        assert [r['status'] for r in requests[start:] if r['path']=='/v2/me/undo']==[200]
        undone(before,identity(db,B))
        rec.shot('undone')
        tap(ui,'记录')
        see(ui,'近 7 天 · 1 餐','手填粥')
        assert not any(n['text']==NAME for n in ui.nodes())
        rec.shot('prior-receipt')
        tap(ui,'选餐')
        return saved | dict(undoRestoredPrevious=True)


def expired(ui,out,db):
    # Expire only the current synthetic session(s) in the sandbox. Real auth
    # middleware should reject the pending mutation and return an HTTP 401.
    launch(ui)
    login(ui,A)
    with Recording(ui.serial,out,'receipt-expired',ui=ui) as rec:
        tap(ui,'就吃这个')
        see(ui,'本餐已选',QUICK)
        before = identity(db,A)
        with closing(server.connect(db)) as c,c:
            update = c.execute('UPDATE sessions SET expires=0 WHERE owner=?',(A,))
            assert update.rowcount>=1
        start = len(requests)
        tap(ui,QUICK)
        ui.wait('会话已过期',22)
        assert [r['status'] for r in requests[start:] if r['path']==MEALS]==[401]
        assert identity(db,A)==before
        tap(ui,'返回')
        ui.wait('游客访问',12)
        rec.shot('cancelled')
    return dict(denied=401,unchanged=True)


class SelectionRace:
    """Commit a real review between history commit and the client's first read."""
    def __init__(self,db,mode):
        assert mode in ('price','photo')
        self.db,self.mode = db,mode
        self.changed = Event()
        self.confirmed = self.snapshot = self.refreshed = False
        # Use a fresh demo database, not the old seven-offer regression catalog.
        assert all(identity(db,u)['revision']==0 for u in (A,B))
        with closing(server.connect(db)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            auth = 'Bearer '+server.login(c,A,PASSWORD)['token']
            old = dict(source='手填',name='手填粥',day=SCOPE['day'],period='午餐',priceCents=600)
            server.route(c,'POST',MEALS,auth,dict(requestId=uuid4().hex,base=0,data=old))
            page = server.route(c,'POST',SELECT,auth,SCOPE)
            server.route(c,'POST','/v1/logout',auth,{})
        self.item = row = page['items'][0]
        assert row['id']==DISHES[0].uid and row['name']=='牛肉炒河粉' and row['priceCents']==900
        self.before,self.peer = identity(db,A),identity(db,B)
        assert len(self.before['meals'])==1 and not self.before['history']
        self.versions = page['media_version'],page['catalog_version']
        photo = row['media']
        assert photo['offerId']==row['id'] and photo['status']=='approved'
        self.urls = {photo['url']} | {v['url'] for v in photo['variants']}
        assert len(self.urls)>=2
        self.credit = ' · '.join(photo[k] for k in ('kind','author','license'))

    def advance(self,receipt):
        row = self.item
        assert self.confirmed and not self.changed.is_set()
        assert receipt['resource']=='history' and not receipt['replay']
        assert receipt['result']['chosen']==row['id'] and receipt['result']['ids'][0]==row['id']
        self.saved = dict(self.before,revision=self.before['revision']+1,history=[receipt['result']])
        assert identity(self.db,A)==self.saved, 'history must already be committed'
        # A separate connection and two real sandbox sessions exercise both
        # permission checks. Do not recursively call the same WSGI listener.
        with closing(server.connect(self.db)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            author = 'Bearer '+server.login(c,B,PASSWORD)['token']
            reviewer = 'Bearer '+server.login(c,'reviewer',PASSWORD)['token']
            def moderate(path,body,field,pending,approved):
                proposed = server.route(c,'POST',path,author,body)
                assert proposed[field]==pending
                vote = dict(ok=True,reason='隔离验证 · 复核本餐变更')
                result = server.route(c,'POST',path+'/'+body['id']+'/review',reviewer,vote)
                assert result[field]==approved
            report = dict(id=str(uuid4()),operation='report',offer=row['id'],base=self.versions[0],
                          revision=row['revision'],reason='隔离验证 · 此供给撤图')
            moderate('/v2/media-changes',report,'state','pending','approved')
            if self.mode=='price':
                item = {k:row[k] for k in ('id','name','place','stall','campus','spec','revision','checked','period')}
                item.update(price=8,ingredientMode='omit')
                proposal = dict(id=str(uuid4()),operation='价格变更',item=item,proof='隔离验证 · 本餐改价')
                moderate('/v1/changes',proposal,'result','待审核','已采纳')
            for key in (author,reviewer):
                server.route(c,'POST','/v1/logout',key,{})
        self.changed.set()

    def __call__(self,app,env,start):
        path = env['PATH_INFO']
        if path not in (SELECT,HISTORY,'/v2/me'):
            return app(env,start)
        if path==SELECT and not self.changed.is_set():
            raw = env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
            env['wsgi.input'] = BytesIO(raw)
            body = json.loads(raw)
            assert body['action']=='confirm' and body['offer']==self.item['id']
            assert body['revision']==self.item['revision']
        status = []
        raw = b''.join(app(env,lambda code,headers:status.append((code,headers))))
        (code,headers), = status
        if code.startswith('200 '):
            data = json.loads(raw)
            if path==HISTORY and env['REQUEST_METHOD']=='POST':
                self.advance(data)
            elif path=='/v2/me' and self.changed.is_set():
                assert data['user']==A and data['revision']==self.saved['revision']
                assert data['media_version']>self.versions[0]
                self.snapshot = True
            elif path==SELECT:
                if not self.changed.is_set():
                    row, = data['items']
                    assert row['id']==self.item['id'] and row['media']==self.item['media']
                    assert row['revision']==self.item['revision'] and row['priceCents']==900
                    self.confirmed = True
                else:
                    assert self.snapshot and data['media_version']>self.versions[0]
                    row = data['items'][0]
                    assert all(row[k]==self.item[k] for k in ('id','windowId','placeId','spec','name'))
                    assert row['media'] is None and row['status']=='供应'
                    if self.mode=='price':
                        assert data['catalog_version']>self.versions[1]
                        assert row['revision']>self.item['revision'] and row['priceCents']==800
                    else:
                        assert row['revision']==self.item['revision'] and row['priceCents']==900
                    self.refreshed = True
        start(code,headers)
        return [raw]

    def check(self,events,nodes):
        assert self.confirmed and self.changed.is_set() and self.snapshot and self.refreshed
        assert identity(self.db,A)==self.saved and identity(self.db,B)==self.peer
        calls = [(e['method'],e['path'],e['auth'],e['status']) for e in events
                 if not e['path'].startswith('/v2/media/')]
        assert calls==[('POST',SELECT,True,200),('POST',HISTORY,True,200),('GET','/v2/me',True,200),
                       ('GET','/v2/bootstrap',False,200),('POST',SELECT,True,200)], 'unexpected selection wire order'
        prefix = '/v2/media/'+self.item['id']+'/'
        assert not any(e['path'] in self.urls or e['path'].startswith(prefix) for e in events), \
            'withdrawn image requested after choice'
        labels = {n['text'] for n in nodes}
        assert self.credit not in {n['content-desc'] for n in nodes}
        assert {self.item['name'],self.item['place']+' · '+self.item['stall'],
                self.item['category']+' · 类别示意'}<=labels
        if self.mode=='price':
            assert {'本餐条件','就吃这个','¥8','菜品已变更，¥9 → ¥8，请重新选择'}<=labels
            assert not labels & {'本餐已选',QUICK,PREVIEW,'¥9','取消选定'}
        else:
            assert {'本餐已选','¥9',QUICK,PREVIEW}<=labels
            assert not labels & {'就吃这个','本餐条件','同款参考'}
        return dict(historyWrites=1,mealWrites=0,previousMeals=1,priceCents=800 if self.mode=='price' else 900,
                    staleFetches=0,choiceRetained=self.mode=='photo',sameOffer=True,
                    transactions=[m+' '+p+' '+str(code) for m,p,_,code in calls])


def selection(ui,out,db,proxy,mode):
    from feedback_journey import safe_view
    hook = SelectionRace(db,mode)
    start = len(requests)
    launch(ui)
    login(ui,A)
    ui.wait(hook.credit,18,True)
    see(ui,hook.item['name'],'¥9','就吃这个')
    safe_view(ui)
    assert any(e['path'] in hook.urls and e['status']==200 and e['method']=='GET' and
               not e['auth'] for e in requests[start:])
    with Recording(ui.serial,out,'selection-'+mode,ui=ui) as rec:
        guard(ui.serial,ui.avd)
        rec.shot('before')
        assert proxy.inject is None
        proxy.inject = hook
        start = len(requests)
        try:
            tap(ui,'就吃这个')
            assert hook.changed.wait(8)
            settled(ui)
            safe_view(ui)
            # Keep the observed frame even if the old app restores its obsolete
            # choice and immediately requests the withdrawn asset again.
            rec.shot('readback')
            nodes = ui.nodes()
            labels = {n['text'] for n in nodes}
            print('selection-readback',mode,'selected=', '本餐已选' in labels,
                  'fallback=', '面食 · 类别示意' in labels,
                  'oldImageRequests=',sum(e['path'] in hook.urls for e in requests[start:]),flush=True)
            hook.check(requests[start:],nodes)
            tap(ui,'记录')
            see(ui,'近 7 天 · 1 餐','手填粥')
            assert not any(n['text']==hook.item['name'] for n in ui.nodes())
            safe_view(ui)
            rec.shot('unchanged')
            return hook.check(requests[start:],nodes)
        finally:
            proxy.inject = None


def run(out,*,selection_only=False):
    if not __debug__:
        raise Blocked('assertions must be enabled')
    out = out.resolve()
    if out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('new private evidence folder outside the repository required')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    result = dict(status='INCOMPLETE',stage='setup',formalRound=False,visualReview='REQUIRED',
                  apkSha256=digest,fixture='isolated synthetic lunch, two synthetic student accounts',cases={})
    report = out/'tests'/('selection-wire.json' if selection_only else 'receipts.json')
    def stage(label,fn,*args):
        result['stage'] = label
        print(label,flush=True)
        save(report,result)
        result['cases'][label] = fn(*args)
        save(report,result)
    save(report,result)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as (serial,):
            owner = avd_name(serial)
            guard(serial,owner)
            if read_screen(serial)!=PRIMARY:
                raise Blocked('expected primary display')
            adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
            adb(serial,'shell','svc','wifi','disable')
            adb(serial,'shell','svc','data','disable')
            guard(serial,owner)
            if 'Success' not in adb(serial,'install',str(APK)):
                raise Blocked('installation failed')
            with UI(serial,out) as ui:
                guard(serial,owner)
                assert ui.avd==owner and installed(ui,APK)==digest
                if not selection_only:
                    with sandbox([serial]) as (db,_,proxy,_):
                        stage('guest',guest,ui,out,db)
                        stage('oneTap',first_meal,ui,out,db,proxy)
                        stage('paste',paste,ui,out,db)
                        account = identity(db,A)
                        result['stage']='manual'
                        save(report,result)
                        old = old_bill(ui,out,db)
                        result['cases']['manual'] = dict(source=old['source'],count=1)
                        for mode in ('double','lost','offline'):
                            stage(mode,recover,ui,out,db,proxy,mode,old)
                        assert identity(db,A)==account
                        stage('expired',expired,ui,out,db)
                        assert installed(ui,APK)==digest
                for mode in ('price','photo'):
                    with sandbox([serial],catalog='demo') as (db,url,proxy,_):
                        isolated(url)
                        stage('selection-'+mode,selection,ui,out,db,proxy,mode)
                assert installed(ui,APK)==digest
        result.update(status='CAPTURED_SUBSET' if selection_only else 'CAPTURED',stage='capture-complete')
    except BaseException as exc:
        result['failureType'] = type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--selection-only',action='store_true',help='Focused repro only, not the full receipt journey')
    args = parser.parse_args()
    run(args.out,selection_only=args.selection_only)
