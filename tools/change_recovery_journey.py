"""US05 on two disposable Android clients. Supply a new private output directory.

Each case uses a fresh synthetic HTTPS database. The student, reviewer and
original ¥10 receipt are driven by the APK. Only the competing ¥14 update is
a server fixture. No device, server URL, credential or database arguments.
"""
import argparse
from contextlib import closing
from dataclasses import dataclass, field
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from threading import Event
from uuid import uuid4

import supply_journey as sj
from client_lab import APK, CERT, PACKAGE, find, launch, login, requests, sandbox, server, settled
from device_record import Recording
from device_ui import UI
from lab import PRIMARY, Blocked, adb, devices
from layout_journey import guard, reach
from storage_ui import identity, installed
from verify import ROOT, save
import catalog_store as store
import public_api


PATH = '/v1/changes'
OP = '价格变更'
REJECT = '本餐证据不足，请补充后重报'
MISSING = '申请结果未确认，请按原编号重试'
CONFLICT = '目录已更新，原申请未采纳，请核对后重新提交。'
CASES = dict(accepted='已采纳', rejected='已驳回', conflict='版本冲突')
READS = {'/v2/selection':'selection', '/v2/offers/'+sj.TARGET:'detail', '/v2/compare':'compare'}


def proposal(source, price, key, proof):
    item = {k:source[k] for k in ('id','kind','name','place','stall','campus','spec','revision','checked','period')}
    return dict(id=key,operation=OP,proof=proof,item=dict(item,price=price,ingredientMode='omit'))


def assert_absent(db, before):
    with closing(server.connect(db)) as c:
        assert not c.execute('SELECT 1 FROM menu_changes WHERE owner=?',(sj.A,)).fetchone()
    assert sj.snapshot(db)==before


def compete(db, before):
    """A second real publication through the isolated store, after the peer opens confirmation."""
    key = str(uuid4())
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        other = proposal(before['offer'],14,key,'隔离竞争申请')
        store.create(c,dict(name='rankauthor',role='maintainer'),other)
        reply = store.review(c,dict(name='rankreviewer',role='maintainer'),key,dict(ok=True,reason='先核实14元'))
        assert reply['result']=='已采纳'
    winner = sj.snapshot(db)
    assert winner['catalog_version']==before['catalog_version']+1
    assert all(winner[k]==before[k] for k in ('media_version','config_version','sibling'))
    old,new = before['offer'],winner['offer']
    assert old['priceCents']==1000 and new['priceCents']==1400 and new['revision']>old['revision']
    assert all(old[k]==new[k] for k in ('id','tags','knownFree','ingredientVerifiedAt','ingredientExpiresAt'))
    return winner


def explanation(case):
    return REJECT if case=='rejected' else sj.reason(OP)


def audit(db, key, before, case, winner=None):
    with closing(server.connect(db)) as c:
        rows = c.execute('SELECT id,reviewer,record,version FROM menu_changes WHERE owner=?',(sj.A,)).fetchall()
    assert len(rows)==1, 'expected exactly one student request'
    saved,reviewer,raw,version = rows[0]
    row = json.loads(raw)
    assert saved==row['id']==row['requestId']==row['traceId']==key
    assert reviewer==sj.B!=sj.A and row['author']=='学生' and row['reviewer']=='维护者'
    assert row['operation']==OP and row['proof']==sj.note(OP) and row['ingredients']['mode']=='omit'
    assert row['old']==before['offer'] and row['baseRevision']==before['offer']['revision']
    assert row['item']['id']==sj.TARGET and row['item']['priceCents']==1100
    assert 0<row['at']<=row['reviewed'] and row['explanation']==explanation(case)
    assert row['result']==CASES[case]
    after = sj.snapshot(db)
    if case=='accepted':
        sj.accepted(db,key,before,after,OP)
    else:
        assert version is None, 'a non-acceptance must not publish'
        if case=='rejected':
            assert after==before
        else:
            assert after==winner and after['offer']['priceCents']==1400
            assert after['catalog_version']==before['catalog_version']+1
    return after


def wire(events, key, review, lookup):
    """Count writes and same-number detail lookups, excluding list and menu refreshes."""
    detail = PATH+'/'+key
    expected = [('POST',detail+'/review' if review else PATH,True,200)]
    if lookup is not None:
        expected.append(('GET',detail,True,lookup))
    actual = [(r['method'],r['path'],r['auth'],r['status']) for r in events
              if r['path'].startswith(PATH+'/') or (r['method']!='GET' and
              r['path'] not in ('/v2/selection','/v2/selection/inspect'))]
    assert actual==expected, 'unexpected write count, lookup, authentication or status'


def assert_reads(observations, state):
    """Do not accept a stale read followed by a good one, or a mismatched sign."""
    assert {r['read'] for r in observations}==set(READS.values())
    offer = state['offer']
    for event in observations:
        assert all(event[k]==state[k] for k in public_api.PINS)
        assert event['item']==dict(id=sj.TARGET,priceCents=offer['priceCents'],revision=offer['revision'])
        if event['read']=='compare':
            assert event['differenceCents']==offer['priceCents']-1200


@dataclass
class Fault:
    path: str
    mode: str
    committed: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)
    timeout: bool = False


class Probe:
    """One-shot damage in the lab proxy. Retain no headers, raw bodies or login data."""
    def __init__(self):
        self.watch = sj.Watch()
        self.fault = None
        self.submissions = []
        self.verdicts = []
        self.reads = []

    def arm(self, path, mode):
        assert self.fault is None and mode in ('missing','lost')
        assert path==PATH or (path.startswith(PATH+'/') and path.endswith('/review'))
        self.fault = Fault(path,mode)
        return self.fault

    def check_submission(self, key, retried):
        assert len(self.submissions)==1+int(retried) and self.submissions[0][0]==key
        assert len(set(self.submissions))==1, 'retry changed request id or fields'
        assert self.watch.omitted==[True], 'expected only one forwarded price-only submission'

    def observe(self, path, reply):
        if path not in READS:
            self.verdicts.append(reply['result'])
            return
        read = READS[path]
        if read=='detail':
            item = reply['item']
        else:
            matches = [r for r in reply['items'] if r['id']==sj.TARGET]
            item = matches[0] if len(matches)==1 else None
        event = {k:reply[k] for k in public_api.PINS}
        event.update(read=read,item={k:item[k] for k in ('id','priceCents','revision')} if item else None)
        if read=='compare':
            left,right = reply['items']
            assert left['id']==sj.TARGET and right['id']==sj.uid(3) and right['priceCents']==1200
            event['differenceCents'] = reply['differenceCents']
        self.reads.append(event)

    def __call__(self, app, env, start):
        path,post = env['PATH_INFO'],env['REQUEST_METHOD']=='POST'
        if post and path==PATH:
            raw = env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
            env['wsgi.input'] = BytesIO(raw)
            body = json.loads(raw)
            digest = sha256(json.dumps(body,sort_keys=True).encode()).digest()
            self.submissions.append((body['id'],digest))
        fault = self.fault if post and self.fault and self.fault.path==path else None
        if fault:
            self.fault = None
        if not fault and path not in READS and not (post and path.startswith(PATH+'/') and path.endswith('/review')):
            return self.watch(app,env,start)
        if not fault or fault.mode=='lost':
            meta = []
            response = self.watch(app,env,lambda status,headers:meta.append((status,headers)))
            data = b''.join(response)
            (status,headers), = meta
            if status.startswith('200 ') and path!=PATH:
                self.observe(path,json.loads(gzip.decompress(data) if data.startswith(b'\x1f\x8b') else data))
            if not fault:
                start(status,headers)
                return [data]
            assert status.startswith('200 '), 'real write did not succeed before response loss'
            fault.committed.set()
            fault.timeout = not fault.release.wait(6)
        # Missing never reaches the application. Lost corrupts only the response after a real commit.
        start('200 OK',[('Content-Type','application/json'),('Cache-Control','no-store'),('Content-Length','1')])
        return [b'{']



def double_tap(ui, label, hook):
    """Hold the first real reply until both gestures have been sent to the same target."""
    find(ui,label)
    x,y = reach(ui,label,PRIMARY)
    count = ui.actions.get('tap',0)
    try:
        ui.tap_xy(x,y)
        assert hook.committed.wait(5), 'no commit before second tap'
        ui.tap_xy(x,y)
    finally:
        hook.release.set()
    settled(ui)
    assert ui.actions['tap']==count+2 and not hook.timeout


def submit(ui, rec, db, before, case, probe):
    sj.tap(ui,'纠错')
    find(ui,OP)
    ui.field(0,'11')
    ui.field(1,sj.note(OP))
    find(ui,'仅改价格。原有配料证据保留至原期限，过期视为未知。')
    find(ui,'提交审核')
    rec.shot('draft')
    offset = len(requests)
    if case=='rejected':
        hook = probe.arm(PATH,'missing')
        sj.tap(ui,'提交审核')
        ui.wait(MISSING,20,True)
        assert not hook.committed.is_set() and len(probe.submissions)==1
        wire(requests[offset:],probe.submissions[0][0],False,404)
        assert_absent(db,before)
        find(ui,'11')
        find(ui,sj.note(OP))
        rec.shot('retained')
        offset = len(requests)
    if case=='accepted':
        double_tap(ui,'提交审核',probe.arm(PATH,'lost'))
    else:
        sj.tap(ui,'提交审核')
    ui.wait('待审核',20,True)
    find(ui,sj.note(OP))
    find(ui,'¥10 → ¥11')
    rec.shot('pending')
    key = sj.pending(db,before,OP)
    wire(requests[offset:],key,False,200 if case=='accepted' else None)
    probe.check_submission(key,retried=case=='rejected')
    return key


def outcome(ui, rec, case):
    find(ui,CASES[case])
    if case=='conflict':
        find(ui,CONFLICT)
        find(ui,"冲突时 · ¥14")
    find(ui,sj.note(OP))
    find(ui,'¥10 → ¥11')
    find(ui,explanation(case))
    rec.shot('outcome')


def review(ui, rec, db, before, case, probe, key):
    find(ui,sj.NAME+' · '+OP)
    find(ui,'¥10 → ¥11')
    find(ui,'仅改价格，配料核实期限不变')
    vote = '驳回' if case=='rejected' else '采纳'
    find(ui,vote)
    ui.field(0,explanation(case))
    sj.tap(ui,vote)
    find(ui,'确认'+vote)
    assert sj.pending(db,before,OP)==key
    rec.shot('confirm')
    winner = compete(db,before) if case=='conflict' else None
    offset = len(requests)
    if case=='accepted':
        double_tap(ui,'确认'+vote,probe.arm(PATH+'/'+key+'/review','lost'))
    else:
        sj.tap(ui,'确认'+vote)
    outcome(ui,rec,case)
    wire(requests[offset:],key,True,200 if case=='accepted' else None)
    assert probe.verdicts==[CASES[case]], 'unexpected server verdict'
    return audit(db,key,before,case,winner)


def compare(ui, rec, cents):
    sj.tap(ui,'加入对比')
    ui.wait('周边商家',15)
    ui.field(0,'宫保鸡丁')
    ui.wait('宫保鸡丁饭',15,True)
    sj.tap(ui,'宫保鸡丁饭','查看对比')
    find(ui,'同规格 · 差价 ¥'+str(abs(cents-1200)//100))
    find(ui,'不同窗口 · '+(sj.NAME if cents<1200 else '宫保鸡丁饭')+' 更便宜')
    find(ui,sj.NAME)
    find(ui,'¥'+str(cents//100)+' · 份')
    find(ui,'宫保鸡丁饭')
    find(ui,'¥12 · 份')
    rec.shot('compare')


def exercise(a, b, out, db, clock, case, probe, stage):
    stage('login-outside-recording')
    for ui,user in ((a,sj.A),(b,sj.B)):
        launch(ui)
        login(ui,user)
        find(ui,sj.NAME)
        settled(ui)
    before = sj.snapshot(db)
    assert before['offer']['priceCents']==1000
    stage('receipt')
    with Recording(a.serial,out,case+'-receipt',ui=a) as rec:
        meal = sj.record_meal(a,rec,db)
    clock.return_value = sj.NOON+120
    ledgers = [identity(db,user) for user in (sj.A,sj.B)]
    stage('submit')
    with Recording(a.serial,out,case+'-submit',ui=a) as rec:
        sj.tap(a,'选餐','刷新')
        sj.detail(a,rec,'before',before['offer'])
        key = submit(a,rec,db,before,case,probe)
    stage('before-approval')
    with Recording(b.serial,out,case+'-pending',ui=b) as rec:
        old_rank = sj.refresh(b,probe.watch,before)
        rec.shot('unpublished')
    stage('open-review-outside-recording')
    sj.tap(b,'我的','审核')
    b.wait('仅可审核他人提交的申请',15)
    find(b,sj.note(OP))
    stage('review')
    with Recording(b.serial,out,case+'-review',ui=b) as rec:
        after = review(b,rec,db,before,case,probe,key)
    stage('peer-readback')
    cents = after['offer']['priceCents']
    with Recording(b.serial,out,case+'-peer',ui=b) as rec:
        pos = len(probe.reads)
        new_rank = sj.refresh(b,probe.watch,after)
        rec.shot('updated-rank')
        sj.detail(b,rec,'current',after['offer'])
        compare(b,rec,cents)
        observed = probe.reads[pos:]
        assert_reads(observed,after)
    stage('student-readback')
    with Recording(a.serial,out,case+'-student',ui=a) as rec:
        offset = len(requests)
        sj.tap(a,'重查进度')
        outcome(a,rec,case)
        assert any(r['path']==PATH and r['method']=='GET' and r['auth'] and r['status']==200
                   for r in requests[offset:])
        sj.tap(a,'选餐','刷新')
        sj.detail(a,rec,'published',after['offer'])
        sj.check_history(a,rec,db,meal)
    assert [identity(db,user) for user in (sj.A,sj.B)]==ledgers
    assert probe.fault is None and probe.verdicts==[CASES[case]]
    probe.check_submission(key,retried=case=='rejected')
    assert sj.snapshot(db)==after
    return dict(case=case,evidencePrefix=case,reviewHttp=200,verdict=CASES[case],
                studentPostCount=len(probe.submissions),reviewPostCount=len(probe.verdicts),
                recovery={'accepted':'two taps per write, malformed replies, two same-ID GET 200',
                          'rejected':'undelivered, GET 404, same-ID same-body retry',
                          'conflict':'competing 1400 cents accepted by isolated store fixture'}[case],
                distinctReviewer=True,peerBefore=old_rank,peerAfter=new_rank,
                originalReceiptCents=meal['priceCents'],ledgersUnchanged=True,
                currentCents=cents,revision=after['offer']['revision'],
                readback=[{k:v for k,v in r.items() if k!='item'} for r in observed])


def run(out, only=None):
    out = out.resolve()
    if not __debug__ or only is not None and only not in CASES:
        raise Blocked('assertions and a known case are required')
    if out==ROOT or ROOT in out.parents:
        raise Blocked('use a new private directory outside the repository')
    digest = sj.check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report = out/'tests'/'change-recovery.json'
    selected = [only] if only else list(CASES)
    result = dict(status='INCOMPLETE',apkSha256=digest,scope=sj.SCOPE,selected=selected,cases=[],
                  fixture='fixed synthetic lunch, separate HTTPS database per case, two Android clients',
                  visualReview='REQUIRED',formalRound=False)

    def stage(name):
        result['stage'] = name
        save(report,result)

    stage('setup')
    try:
        with devices(out/'avd.log',2,screen=PRIMARY) as ids:
            names = sj.owners(ids)
            for serial,name in names.items():
                guard(serial,name)
                if adb(serial,'shell','pm','path',PACKAGE,check=False):
                    raise Blocked('expected clean lab device')
                adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
                adb(serial,'shell','svc','wifi','disable')
                adb(serial,'shell','svc','data','disable')
                guard(serial,name)
                if 'Success' not in adb(serial,'install',str(APK)):
                    raise Blocked('installation failed')
            with UI(ids[0],out) as a, UI(ids[1],out) as b:
                for case in selected:
                    result['currentCase'] = case
                    stage('check-install')
                    for client in (a,b):
                        guard(client.serial,names[client.serial])
                        if installed(client,APK)!=digest:
                            raise Blocked('APK changed during installation')
                    with sandbox(ids) as (db,_,proxy,clock):
                        sj.configure(db)
                        proxy.inject = Probe()
                        try:
                            result['cases'].append(exercise(a,b,out,db,clock,case,proxy.inject,stage))
                        finally:
                            proxy.inject = None
        result['status'] = 'CAPTURED' if only is None else 'SINGLE_CASE_CAPTURED'
        stage('capture-complete')
    except BaseException as exc:
        result['failureType'] = type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--case',choices=CASES)
    args = parser.parse_args()
    run(args.out,args.case)
