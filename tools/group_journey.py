"""US05. Two disposable Android clients, a fixed lunch, and local HTTPS only.

Run python tools/group_journey.py <new-private-folder> with the matching lab APK.
The app creates the group, joins, submits twice, withdraws, reviews, reads and
leaves. Independent API probes check permissions and projections. No profile
or login pages are recorded and no raw HTTP traffic is saved.
"""
import argparse
from contextlib import closing
from http.client import HTTPSConnection
import json
from pathlib import Path
import ssl
from urllib.parse import urlencode, urlsplit

from client_lab import APK, CERT, PASSWORD, find, launch, login, requests, sandbox, server, settled
from device_record import Recording
from device_ui import UI
from lab import PRIMARY, Blocked, adb, devices
from layout_journey import guard
from receipt_journey import A, B, QUICK, choose, one_added, receipt_page, see, tap
from storage_ui import identity, installed
import supply_journey as supply
from verify import ROOT, isolated, save


CAMPUS, GROUP = '粤海', '午餐核价组'
GROUPS, CHANGES = '/v2/groups', '/v1/changes'
OP, REVIEWER = '价格变更', supply.B
TITLE = supply.NAME+' · '+OP
PROOFS = ('隔离午餐证据甲','隔离午餐证据乙')
PRIVATE = (A,B,REVIEWER,*PROOFS,supply.reason(OP))


def safe_summary(data):
    """Fail without echoing any private value into the assertion or report."""
    assert data['campus']==CAMPUS
    def check(obj):
        if isinstance(obj,dict):
            assert not obj.keys() & {'proof','author','owner','uid','reviewer','explanation','old',
                                     'item','ingredients','requestId','traceId','founderId','token'}
            for value in obj.values():
                check(value)
        elif isinstance(obj,list):
            for value in obj:
                check(value)
        elif isinstance(obj,str):
            assert not any(p in obj for p in PRIVATE)
    check(data)


def peer_view(nodes):
    for node in nodes:
        for field in ('text','content-desc'):
            text = node.get(field,'')
            assert not any(p in text for p in PRIVATE), 'private data in peer view'
            assert not any(label in text for label in ('撤回申请','确认撤回','标为已读','申请编号')), 'private control'
            assert text not in ('采纳','驳回','确认采纳','确认驳回'), 'unauthorized action'


def mutations(events):
    return [e for e in events if e['method']!='GET' and e['path'].startswith((GROUPS,CHANGES,'/v2/me/'))]


def wrote(events,path):
    rows = mutations(events)
    assert len(rows)==1, 'expected exactly one write'
    row = rows[0]
    assert row['method']=='POST' and row['auth'] and row['status']==200 and row['path']==path


class Probe:
    def __init__(self,url,cert):
        isolated(url)
        self.port = urlsplit(url).port
        self.tls = ssl.create_default_context(cafile=str(cert))
        self.tokens = {}
        for who in (A,B,REVIEWER):
            self.tokens[who] = self.call(None,'/v1/login',dict(user=who,password=PASSWORD))['token']

    def call(self,who,path,body=None,code=200):
        headers = {'Content-Type':'application/json'}
        if who:
            headers['Authorization'] = 'Bearer '+self.tokens[who]
        data = None if body is None else json.dumps(body).encode()
        with closing(HTTPSConnection('127.0.0.1',self.port,context=self.tls,timeout=15)) as c:
            c.request('GET' if data is None else 'POST',path,data,headers)
            res = c.getresponse()
            assert res.status==code, (code,res.status)
            assert res.getheader('Cache-Control')=='no-store'
            return json.loads(res.read())

    def summary(self,who):
        data = self.call(who,GROUPS+'?'+urlencode(dict(campus=CAMPUS)))
        safe_summary(data)
        return data

    def member(self,who,count,joined):
        row, = self.summary(who)['items']
        assert (row['name'],row['campus'],row['members'])==(GROUP,CAMPUS,count)
        assert row['joined'] is joined and row['founder'] is (who==A and joined)
        return row

    def activity(self,who,gid,key,status,unread=False):
        data = self.summary(who)
        assert data['unread']==int(unread)
        entry = data['changes'][0]
        assert entry['id']==key and entry['groupId']==gid and entry['groupName']==GROUP
        assert (entry['name'],entry['place'],entry['stall'],entry['operation'])==(
            supply.NAME,'一食堂','03 号窗口',OP)
        assert (entry['campus'],entry['checked'],entry['period'])==(CAMPUS,supply.SCOPE['day'],'午餐')
        assert entry['result']==status and entry['mine'] is (who==A)
        assert entry['unread'] is unread and entry['canWithdraw'] is (who==A and status=='待审核')

    def protected(self,key):
        path = CHANGES+'/'+key
        assert self.call(A,path)['proof'] in PROOFS
        assert not self.call(B,CHANGES)['items']
        self.call(B,path,code=404)
        for action in ('withdraw','read'):
            self.call(B,path+'/'+action,{},404)
        self.call(B,path+'/review',dict(ok=True,reason=supply.reason(OP)),403)


def pending(db,before,gid,proof):
    with closing(server.connect(db)) as c:
        rows = c.execute("""SELECT id,record FROM menu_changes WHERE owner=?
                AND json_extract(record,'$.result')='待审核'""",(A,)).fetchall()
    assert len(rows)==1
    key,raw = rows[0]
    entry = json.loads(raw)
    assert entry['id']==entry['requestId']==entry['traceId']==key
    assert entry['groupId']==gid and entry['groupName']==GROUP
    assert entry['baseRevision']==before['offer']['revision']
    assert entry['author']=='学生' and entry['operation']==OP and entry['proof']==proof
    assert entry['ingredients']['mode']=='omit'
    assert entry['item']['id']==supply.TARGET and entry['item']['priceCents']==1100
    assert entry['old']==before['offer'] and supply.snapshot(db)==before
    return key


def sign_in(ui,who):
    launch(ui)
    login(ui,who)
    find(ui,supply.NAME)
    settled(ui)


def enter(ui):
    tap(ui,'我的','维护小组')
    find(ui,'小组名称')
    assert not any(n['text']=='撤销修改' for n in ui.nodes()), 'private meal undo on a public page'


def confirm(ui,rec,action,yes,expected,path):
    start = len(requests)
    tap(ui,action)
    find(ui,yes)
    rec.shot('confirmation')
    tap(ui,'取消')
    find(ui,action)
    assert not mutations(requests[start:]), 'cancelled action wrote data'
    rec.shot('cancelled')
    tap(ui,action,yes)
    find(ui,expected)
    wrote(requests[start:],path)


def submit(ui,out,db,before,gid,idx):
    proof = PROOFS[idx]
    with Recording(ui.serial,out,'group-correct-'+str(idx+1),ui=ui) as rec:
        tap(ui,'选餐','刷新')
        supply.detail(ui,rec,'original',before['offer'])
        tap(ui,'纠错')
        find(ui,OP)
        ui.field(0,'11')
        ui.field(1,proof)
        start = len(requests)
        tap(ui,'关联维护小组',GROUP)
        find(ui,GROUP+' · 仅共享进度')
        if idx==0:
            tap(ui,'取消关联')
            find(ui,'关联维护小组')
            rec.shot('unlinked')
            tap(ui,'关联维护小组',GROUP)
            find(ui,GROUP+' · 仅共享进度')
        find(ui,'提交审核')
        assert not mutations(requests[start:])
        rec.shot('linked')
        tap(ui,'提交审核')
        find(ui,'待审核')
        see(ui,proof,GROUP)
        wrote(requests[start:],CHANGES)
        rec.shot('pending')
        return pending(db,before,gid,proof)


def review(ui,out,db,before,gid,key):
    sign_in(ui,REVIEWER)
    tap(ui,'我的','审核')
    ui.wait('仅可审核他人提交的申请',15)
    find(ui,PROOFS[1])
    with Recording(ui.serial,out,'group-review',ui=ui) as rec:
        see(ui,TITLE,'¥10 → ¥11','仅改价格，配料核实期限不变',GROUP,'采纳')
        ui.field(0,supply.reason(OP))
        tap(ui,'采纳')
        find(ui,'确认采纳')
        assert pending(db,before,gid,PROOFS[1])==key
        rec.shot('confirm')
        start = len(requests)
        tap(ui,'确认采纳')
        find(ui,supply.reason(OP))
        settled(ui)
        wrote(requests[start:],CHANGES+'/'+key+'/review')
        after = supply.snapshot(db)
        supply.accepted(db,key,before,after,OP)
        rec.shot('accepted')
        return after


def peer_progress(ui,status):
    see(ui,'小组动态',TITLE,status)
    peer_view(ui.nodes())
    # Check the tail too. The two entries can have identical dish/operation titles.
    for _ in range(3):
        ui.scroll()
        peer_view(ui.nodes())


def refresh_pending(ui,rec):
    # The peer has stayed in the group since joining. Capture the actual
    # change from an empty list to a pending report without revisiting My.
    see(ui,GROUP,'2 人 · 已加入','暂时没有关联申请')
    peer_view(ui.nodes())
    rec.shot('before-refresh')
    tap(ui,'刷新')
    peer_progress(ui,'待审核')
    rec.shot('pending')


def exercise(a,b,out,db,clock,watch,api,result):
    def stage(name):
        result['stage'] = name
        save(out/'tests'/'group.json',result)

    stage('sign-in')
    sign_in(a,A)
    sign_in(b,B)
    before = supply.snapshot(db)
    assert before['offer']['priceCents']==1000 and not api.summary(A)['items']
    stage('personal-receipt')
    with Recording(a.serial,out,'group-meal',ui=a) as rec:
        choose(a,db,A)
        initial = identity(db,A)
        tap(a,QUICK)
        receipt_page(a)
        meal = one_added(initial,identity(db,A))
        rec.shot('original')
        tap(a,'继续选餐')
        find(a,'本餐条件')
    original = [identity(db,u) for u in (A,B)]
    clock.return_value += 120
    stage('create')
    enter(a)
    with Recording(a.serial,out,'group-create',ui=a) as rec:
        see(a,'还没有维护小组','暂时没有关联申请')
        rec.shot('empty')
        a.field(0,GROUP)
        start = len(requests)
        tap(a,'创建小组')
        see(a,GROUP,'1 人 · 我创建的','退出小组')
        wrote(requests[start:],GROUPS)
        gid = api.member(A,1,True)['id']
        rec.shot('owned')
    route = GROUPS+'/'+gid+'/'
    stage('join')
    enter(b)
    with Recording(b.serial,out,'group-join',ui=b) as rec:
        see(b,GROUP,'1 人 · 未加入')
        confirm(b,rec,'加入小组','确认加入','2 人 · 已加入',route+'join')
        api.member(B,2,True)
        api.member(A,2,True)
        rec.shot('joined')
    stage('first-submission')
    key = submit(a,out,db,before,gid,0)
    api.activity(A,gid,key,'待审核')
    api.activity(B,gid,key,'待审核')
    api.protected(key)
    stage('peer-pending')
    with Recording(b.serial,out,'group-peer',ui=b) as rec:
        refresh_pending(b,rec)
    stage('withdraw')
    enter(a)
    with Recording(a.serial,out,'group-withdraw',ui=a) as rec:
        see(a,'小组动态',TITLE,'待审核')
        confirm(a,rec,'撤回申请','确认撤回','已撤回',CHANGES+'/'+key+'/withdraw')
        api.activity(A,gid,key,'已撤回')
        api.activity(B,gid,key,'已撤回')
        assert supply.snapshot(db)==before
        rec.shot('withdrawn')
    stage('resubmit')
    current = submit(a,out,db,before,gid,1)
    assert key!=current and watch.omitted==[True,True]
    api.activity(A,gid,current,'待审核')
    api.activity(B,gid,current,'待审核')
    api.protected(current)
    stage('independent-review')
    after = review(b,out,db,before,gid,current)
    api.activity(A,gid,current,'已采纳',unread=True)
    api.activity(B,gid,current,'已采纳')
    api.protected(current)
    result.update(publicCents=after['offer']['priceCents'],version=after['catalog_version'])
    stage('acknowledge')
    enter(a)
    with Recording(a.serial,out,'group-ack',ui=a) as rec:
        see(a,'小组动态','1 条未读结果',TITLE,'已采纳','标为已读')
        api.activity(A,gid,current,'已采纳',unread=True)
        rec.shot('unread')
        start = len(requests)
        tap(a,'标为已读')
        find(a,'已读')
        wrote(requests[start:],CHANGES+'/'+current+'/read')
        api.activity(A,gid,current,'已采纳')
        rec.shot('read')
        find(a,'已撤回')
        rec.shot('earlier')
    stage('peer-leave')
    sign_in(b,B)
    enter(b)
    with Recording(b.serial,out,'group-peer-leave',ui=b) as rec:
        peer_progress(b,'已采纳')
        find(b,'已撤回')
        peer_view(b.nodes())
        rec.shot('results')
        confirm(b,rec,'退出小组','确认退出','1 人 · 未加入',route+'leave')
        api.member(B,1,False)
        assert not api.summary(B)['changes']
        find(b,'暂时没有关联申请')
        assert not any(n['text'] in (TITLE,'已采纳','已撤回') for n in b.nodes())
        rec.shot('left')
    stage('founder-leave')
    enter(a)
    with Recording(a.serial,out,'group-owner-leave',ui=a) as rec:
        see(a,'1 人 · 我创建的','已读')
        confirm(a,rec,'退出小组','确认退出','0 人 · 未加入',route+'leave')
        api.member(A,0,False)
        api.activity(A,gid,current,'已采纳')
        see(a,'加入小组',TITLE,'已采纳','已读')
        rec.shot('retained')
        start = len(requests)
        tap(a,'加入小组','确认加入')
        see(a,'1 人 · 我创建的','已读')
        wrote(requests[start:],route+'join')
        api.member(A,1,True)
        rec.shot('rejoined')
        start = len(requests)
        tap(a,'退出小组','确认退出')
        find(a,'0 人 · 未加入')
        wrote(requests[start:],route+'leave')
        api.member(A,0,False)
        rec.shot('empty')
    stage('price-vs-receipt')
    with Recording(b.serial,out,'group-peer-price',ui=b) as rec:
        result['peerRank'] = supply.refresh(b,watch,after)
        rec.shot('new-price')
    with Recording(a.serial,out,'group-prices',ui=a) as rec:
        # Keep recent-meal diversity. Constrain the price on this meal only.
        tap(a,'选餐','刷新')
        find(a,'避开近期吃过的菜',exact=False)
        rec.shot('recent-meal')
        tap(a,'调整条件','12 元','应用条件')
        find(a,'12 元 · 仅本餐')
        result['rank'] = supply.refresh(a,watch,after)
        find(a,'12 元 · 仅本餐')
        assert result['peerRank']['prices']==result['rank']['prices']==[1100]
        rec.shot('new-price')
        supply.check_history(a,rec,db,meal)
    assert original==[identity(db,u) for u in (A,B)]
    assert supply.snapshot(db)==after
    result.update(historicalCents=meal['priceCents'],distinctReviewer=True,unchangedLedgers=True,
                  peerDenied=True,results=['已撤回','已采纳'],membersAfterExit=0)
    stage('capture-complete')


def run(out):
    out = out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private directory outside the repository')
    digest = supply.check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    result = dict(status='INCOMPLETE',stage='setup',apkSha256=digest,scope=supply.SCOPE,
                  fixture='fixed synthetic lunch, isolated HTTPS, synthetic accounts',
                  visualReview='REQUIRED',field='FIELD_PENDING',clients='Android × 2',formalRound=False)
    report = out/'tests'/'group.json'
    save(report,result)
    try:
        with devices(out/'avd.log',2,screen=PRIMARY) as ids:
            names = supply.owners(ids)
            for serial,name in names.items():
                guard(serial,name)
                adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
                adb(serial,'shell','svc','wifi','disable')
                adb(serial,'shell','svc','data','disable')
                guard(serial,name)
                if 'Success' not in adb(serial,'install',str(APK)):
                    raise Blocked('installation failed')
            with sandbox(ids) as (db,url,proxy,clock), UI(ids[0],out) as a, UI(ids[1],out) as b:
                for ui in (a,b):
                    guard(ui.serial,names[ui.serial])
                    assert installed(ui,APK)==digest
                supply.configure(db)
                api = Probe(url,CERT)
                proxy.inject = supply.Watch()
                try:
                    exercise(a,b,out,db,clock,proxy.inject,api,result)
                finally:
                    proxy.inject = None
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
