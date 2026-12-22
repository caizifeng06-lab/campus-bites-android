"""P0 US08. Post-commit races and invalidated one-tap meals on one new lab AVD.

Run python tools/late_receipt_journey.py <new-private-folder> with the current
loopback debug APK. Each case gets an isolated HTTPS fixture and a fresh login.
The competing writer uses a second synthetic session via the real server route.
Only aggregate transactions and revisions go into the private JSON summary.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
from uuid import uuid4

from receipt_journey import (A,B,MEALS,NAME,PASSWORD,QUICK,RECEIPTS,SCOPE,TARGET,
                             choose,one_added,quick_center,receipt_key,see,tap)
from client_lab import APK,CERT,launch,login,requests,sandbox,server,settled
from device_record import Recording
from device_ui import UI
from lab import PRIMARY,Blocked,adb,avd_name,devices,read_screen
from layout_journey import guard,reach
from storage_ui import identity,installed
import supply_journey as supply
from verify import ROOT,isolated,save

ME='/v2/me'
INVALID=('sold','expired')
RACES=('late','stale','deleted')
RETRY='核对并重试'
UNCHANGED='未确认保存结果，请核对后再操作'
REMOVED='申请已处理，当前记录已变化，请核对记录。'


def wire(events,key,mode):
    """A stale read needs another lookup, never a second meal POST."""
    assert mode in RACES
    calls=[]
    for event in events:
        path=event['path']
        if path=='/v2/bootstrap':
            assert event['method']=='GET' and event['status']==200
            continue
        assert event['auth'] and event['status']==200
        if path==MEALS:
            assert event['method']=='POST'
            calls.append('write')
        elif path==ME:
            assert event['method']=='GET'
            calls.append('snapshot')
        else:
            assert path==RECEIPTS+key and event['method']=='GET'
            calls.append('lookup')
    expected=['write']+(['snapshot'] if mode=='late' else ['lookup','snapshot']*(2 if mode=='stale' else 1))
    assert calls==expected, 'unexpected replay, snapshot, or mutation'
    return calls


def rejected(events):
    assert not any(e['path'].startswith(RECEIPTS) or e['path']=='/v2/preview' for e in events)
    entry,=[e for e in events if e['method']=='POST' and e['path'].startswith(ME+'/')]
    assert entry['path']==MEALS and entry['auth'] and entry['status']==409
    return entry['status']


def invalidate(db,clock,mode):
    before=supply.snapshot(db)
    offer=before['offer']
    assert mode in INVALID and offer['id']==TARGET and offer['status']=='供应'
    if mode=='sold':
        item={k:offer[k] for k in ('id','revision','name','place','stall','campus','spec','checked','period')}
        key=str(uuid4())
        with closing(server.connect(db)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            supply.store.create(c,dict(name=A,role='student'),dict(id=key,operation='售罄',
                                proof=supply.note('售罄'),item=item))
        assert supply.pending(db,before,'售罄')==key
        with closing(server.connect(db)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            supply.store.review(c,dict(name=supply.B,role='maintainer'),key,
                                dict(ok=True,reason=supply.reason('售罄')))
        after=supply.snapshot(db)
        supply.accepted(db,key,before,after,'售罄')
    else:
        clock.return_value=offer['expiresAt']-1
        assert supply.snapshot(db)['offer']['status']=='供应'
        clock.return_value+=1
        after=supply.snapshot(db)
        assert after['catalog_version']==before['catalog_version']
        assert after['offer']['supplyState']=='expired'
    assert after['offer']['priceCents'] is None
    return after['offer']


class Interleave:
    """Release the original response only after another session changes this ledger."""
    def __init__(self,mode,db,clock,before):
        assert mode in RACES and not before['meals']
        self.mode,self.db,self.clock,self.before=mode,db,clock,before
        self.key=None
        self.stale=None
        self.reads=[]
        self.lookups=[]
        self.final=None

    def advance(self,original,auth):
        first=identity(self.db,A)
        meal=one_added(self.before,first)
        assert original['result']['id']==meal['id']
        self.key=receipt_key(self.db,A,first['revision'])
        assert self.key==original['requestId']
        self.meal=meal
        with closing(server.connect(self.db)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if self.mode=='stale':
                # Use a genuine earlier snapshot of the SAME account. It includes
                # this meal but predates currentRevision on the recovery receipt.
                self.stale=server.route(c,'GET',ME,auth,{})
                assert self.stale['revision']==first['revision']
            other='Bearer '+server.login(c,A,PASSWORD)['token']
            assert other!=auth
            def write(base,**data):
                payload=dict(requestId=uuid4().hex,base=base,data=data)
                return server.route(c,'POST',MEALS,other,payload)['revision']
            # Newest meal has the same dish name but a different origin and price.
            self.clock.return_value+=1
            head=write(first['revision'],source='手填',name=NAME,day=SCOPE['day'],
                       period='午餐',spec='另一份',priceCents=770)
            if self.mode=='deleted':
                head=write(head,id=meal['id'],delete=True)
            server.route(c,'POST','/v1/logout',other,{})
        self.final=identity(self.db,A)
        decoy=self.final['meals'][0]
        assert decoy['name']==NAME and not decoy['offer'] and decoy['priceCents']==770
        assert decoy['source']=='手填' and decoy['id']!=meal['id'] and decoy['at']>meal['at']
        rows=[decoy] if self.mode=='deleted' else [decoy,meal]
        assert head==first['revision']+(2 if self.mode=='deleted' else 1)
        assert self.final==dict(first,revision=head,meals=rows)

    def __call__(self,app,env,start):
        path=env['PATH_INFO']
        if path not in (MEALS,ME) and not path.startswith(RECEIPTS):
            return app(env,start)
        status=[]
        def capture(code,headers):
            status.append((code,headers))
        raw=b''.join(app(env,capture))
        (code,headers),=status
        assert code.startswith('200 ')
        value=json.loads(raw)
        if path==MEALS:
            assert self.key is None and env['REQUEST_METHOD']=='POST'
            self.advance(value,env['HTTP_AUTHORIZATION'])
            if self.mode!='late':
                raw=b'{'  # A partial response after commit triggers a real receipt GET.
        elif path==ME:
            if self.stale is not None:
                value,self.stale=self.stale,None
                raw=json.dumps(value).encode()
            self.reads.append(value['revision'])
        else:
            assert self.key and path==RECEIPTS+self.key and value['requestId']==self.key
            assert value['replay'] and 'result' not in value
            assert value['revision']==self.before['revision']+1
            assert value['currentRevision']==self.final['revision']
            if self.mode=='deleted':
                assert 'liveMealId' not in value
            else:
                assert value['liveMealId']==self.meal['id']
            self.lookups.append(value['currentRevision'])
        start(code,[(k,str(len(raw)) if k.lower()=='content-length' else v) for k,v in headers])
        return [raw]

    def check(self,events):
        assert self.key and self.final==identity(self.db,A) and self.stale is None
        calls=wire(events,self.key,self.mode)
        head=self.final['revision']
        assert self.lookups==[head]*calls.count('lookup')
        assert self.reads==([self.before['revision']+1,head] if self.mode=='stale' else [head])
        return dict(calls=calls,snapshotRevisions=self.reads,lookupHeads=self.lookups,
                    currentCount=len(self.final['meals']),targetPresent=self.mode!='deleted')


def assert_no_receipt(nodes,*,retry=False):
    forbidden={'已记录','已记入就餐记录','撤销记餐','撤销修改','补充反馈','继续选餐'}
    if not retry:
        forbidden.add(RETRY)
    assert not any(n.get(k) in forbidden for n in nodes for k in ('text','content-desc'))

def quick(ui,rec):
    reach(ui,QUICK,PRIMARY)
    x,y=quick_center(ui)
    rec.shot('selected')
    return x,y


def final_screen(ui,rec,mode):
    if mode=='deleted':
        ui.wait(REMOVED,22,True)
        settled(ui)
        see(ui,'用餐记录','近 7 天 · 1 餐',NAME,'另一份','¥7.70')
        assert_no_receipt(ui.nodes())
        rec.shot('other-row-only')
        return
    ui.wait('已记录',22,True)
    settled(ui)
    see(ui,SCOPE['day']+' · 午餐',NAME,'一食堂 · 03 号窗口','份 · ¥10',
        '补充反馈','查看记录','继续选餐')
    texts={n['text'] for n in ui.nodes()}
    # Both sides of the undo slot are in view. A newer write prevents stale undo.
    assert {'份 · ¥10','补充反馈'}<=texts
    assert not texts.intersection({'撤销记餐','撤销修改',RETRY,'就吃这个','另一份 · ¥7.7','另一份','¥7.70'})
    rec.shot('resolved')


def race(ui,rec,mode,db,proxy,clock,before):
    point=quick(ui,rec)
    hook=Interleave(mode,db,clock,before)
    assert proxy.inject is None
    proxy.inject=hook
    start=len(requests)
    taps=ui.actions.get('tap',0)
    try:
        ui.tap_xy(*point)
        if mode=='stale':
            ui.wait(UNCHANGED,22,True)
            settled(ui)
            see(ui,RETRY)
            assert_no_receipt(ui.nodes(),retry=True)
            assert hook.reads==[before['revision']+1] and hook.lookups==[before['revision']+2]
            assert hook.final==identity(db,A)
            rec.shot('stale-snapshot')
            tap(ui,RETRY)
        final_screen(ui,rec,mode)
        count=ui.actions.get('tap',0)-taps
        assert count==(2 if mode=='stale' else 1)
        result=hook.check(requests[start:])
    finally:
        proxy.inject=None
        hook.stale=None
    if mode!='deleted':
        tap(ui,'查看记录')
        see(ui,'近 7 天 · 2 餐','另一份','¥7.70','一食堂 · 03 号窗口 · 份','¥10')
        assert all(n['text']!='撤销修改' for n in ui.nodes())
        rec.shot('two-prices')
    assert identity(db,A)==hook.final
    return dict(result,taps=count,competingPriceCents=770,staleUndo=False)


def invalid(ui,rec,mode,db,clock,before):
    point=quick(ui,rec)
    row=invalidate(db,clock,mode)
    assert row['status']==('售罄' if mode=='sold' else '待核实')
    start=len(requests)
    ui.tap_xy(*point)
    ui.wait('菜品已变更，'+row['status']+'，请重新选择',22,True)
    settled(ui)
    see(ui,'本餐条件')
    assert_no_receipt(ui.nodes())
    assert all(n['text'] not in ('本餐已选',QUICK,'取消选定') for n in ui.nodes())
    rec.shot('unavailable')
    events=requests[start:]
    code=rejected(events)
    failed=next(i for i,e in enumerate(events) if e['path']==MEALS)
    assert any(e['path']=='/v2/selection' and e['status']==200 for e in events[failed+1:])
    assert identity(db,A)==before
    tap(ui,'记录')
    see(ui,'近 7 天 · 0 餐','还没有符合条件的就餐记录。')
    assert_no_receipt(ui.nodes())
    rec.shot('no-bill')
    assert identity(db,A)==before
    return dict(rejected=code,supply=row['supplyState'],count=0,unchanged=True)


def scenario(ui,out,mode):
    guard(ui.serial,ui.avd)
    with sandbox([ui.serial]) as (db,url,proxy,clock):
        isolated(url)
        other=identity(db,B)
        launch(ui)
        login(ui,A)
        with Recording(ui.serial,out,'late-receipt-'+mode,ui=ui) as rec:
            choose(ui,db,A)
            before=identity(db,A)
            assert not before['meals']
            if mode in INVALID:
                result=invalid(ui,rec,mode,db,clock,before)
            else:
                result=race(ui,rec,mode,db,proxy,clock,before)
        assert identity(db,B)==other
        return result


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('assertions and new private evidence directory required')
    digest=supply.check_apk(APK,CERT)
    out.mkdir(exist_ok=False,parents=True)
    dest=out/'tests'/'late-receipts.json'
    report=dict(status='INCOMPLETE',stage='setup',formalRound=False,
                visualReview='REQUIRED',apkSha256=digest,cases={})
    save(dest,report)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as (serial,):
            owner=avd_name(serial)
            guard(serial,owner)
            assert read_screen(serial)==PRIMARY
            adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
            adb(serial,'shell','svc','wifi','disable')
            adb(serial,'shell','svc','data','disable')
            guard(serial,owner)
            assert 'Success' in adb(serial,'install',str(APK))
            with UI(serial,out) as ui:
                assert ui.avd==owner and installed(ui,APK)==digest
                for mode in RACES+INVALID:
                    print('US08',mode,flush=True)
                    report['stage']=mode
                    save(dest,report)
                    report['cases'][mode]=scenario(ui,out,mode)
                    save(dest,report)
                assert installed(ui,APK)==digest
        report.update(status='CAPTURED',stage='capture-complete')
    except BaseException as failure:
        report['failureType']=type(failure).__name__
        raise
    finally:
        save(dest,report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
