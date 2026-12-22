"""P0 #60. One Android client and an independent session for the same store reviewer.
Run python tools/target_review_conflict.py NEW_PRIVATE_DIRECTORY. Local lab only.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path

import place_reviews_journey as p
from device_ui import bounds
from guest_compare import install
from journeys import emit
from lab import avd_name,devices,read_screen
from layout_journey import button
from supply_journey import installed_hashes

OLD='当时取餐等了几分钟'
MINE='我的评价 · 已公开'
LOCKED='旧稿已暂停，请先刷新评价。'
SERVICE='服务暂不可用，请稍后重试'
FINAL=p.BASE+(3,)
FLOW=(('PUT',409),('GET',503),('GET',200),('PUT',200),('GET',200))


class Trace:
    """Reject only the first store reload. Retain two synthetic writes in memory."""
    def __init__(self,path):
        self.path=path
        self.writes=[]
        self.failed=False

    def __call__(self,app,env,start):
        if env['PATH_INFO']==self.path:
            if env['REQUEST_METHOD']=='PUT':
                raw=env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
                env['wsgi.input']=BytesIO(raw)
                self.writes.append(json.loads(raw))
            elif env['REQUEST_METHOD']=='GET' and not self.failed:
                self.failed=True
                return emit(start,503,dict(error='synthetic_fault'))
        return app(env,start)


def check(events,trace,original,updated,step):
    assert step in (1,2,3,5)
    calls=[]
    for row in events:
        if row['method']=='GET' and not row['path'].startswith(p.REVIEWS):
            continue
        assert row['path']==trace.path and row['auth'], 'unexpected target, private write or anonymous read'
        calls.append((row['method'],row['status']))
    assert calls==list(FLOW[:step]) and trace.failed==(step>=2), 'unexpected request sequence'
    assert len(trace.writes)==(2 if step==5 else 1)
    expected=((original,1,OLD),(updated,3,p.COMMENT))
    for body,(source,stars,text) in zip(trace.writes,expected):
        assert body==dict(baseRevision=source['revision'],stars=stars,comment=text,tags=[],requestId=body['requestId'])
        assert body['requestId']
    assert len({row['requestId'] for row in trace.writes})==len(trace.writes)
    return calls


def prepare(api,path,other):
    assert path!=other and path.startswith(p.REVIEWS+'place/')
    for user,stars in zip(p.SEEDS,p.BASE):
        api.call(user,path,'PUT',p.payload(0,stars=stars))
    api.call(p.A,path,'PUT',p.payload(0,stars=2,comment=OLD))
    api.page(path,p.LOW)
    api.page(other,())
    row=api.owner(path,'visible')
    assert row['stars']==2 and row['comment']==OLD
    return row


def peer(api,path,original):
    api.call(p.A,path,'PUT',p.payload(original['revision'],stars=5,comment=p.COMMENT))
    row=api.owner(path,'visible')
    assert row['id']==original['id'] and row['revision']==original['revision']+1
    assert row['stars']==5 and row['comment']==p.COMMENT
    api.page(path,p.HIGH)
    return row


def completed(api,path,other,updated):
    row=api.owner(path,'visible')
    assert row['id']==updated['id'] and row['revision']==updated['revision']+1
    assert row['stars']==3 and row['comment']==p.COMMENT
    page=api.page(path,FINAL)
    assert len({x['id'] for x in page['items']})==len(page['items'])==5
    assert [x['comment'] for x in page['items'] if x['comment']]==[p.COMMENT]
    assert not api.call(p.B,path).get('mine')
    api.page(other,())
    return row


def own_card(rows,stars,comment):
    # A matching star elsewhere on the public list is not proof of the author's state.
    def top(label):
        locations=[bounds(r)[1] for r in rows if r['text']==label]
        assert len(locations)==1, 'missing or repeated author field'
        return locations[0]
    start,end=top(MINE),top('修改评价')
    assert start<top(comment)<end and button(rows,'修改评价')
    labels=[r['text'] for r in rows if start<bounds(r)[1]<end and r['text'].endswith(' 星')]
    assert labels==[f'{stars} 星']
    assert not {LOCKED,'确认发布',SERVICE} & {r['text'] for r in rows}


def failed_page(rows):
    # PublicReviews drops the entire stale page when refreshing. After a failed
    # load only refresh is available, not even a disabled copy of the old editor.
    labels={r['text'] for r in rows}
    assert {'店铺口碑',SERVICE,'刷新评价'}<=labels and button(rows,'刷新评价')
    assert not {'确认发布','发布评价','修改评价','保存修改','写评价','撤回评价',OLD,p.COMMENT,MINE} & labels
    assert all(n.get('editable')!='true' for n in rows)


def readback(ui,rec,stars,comment,label):
    p.see(ui,p.caption(stars),MINE,comment,'修改评价')
    own_card(ui.nodes(),stars[-1],comment)
    p.shot(rec,ui,label)


def preview(ui,rec,stars,text,label):
    p.tap(ui,'修改评价',f'{stars} 星','保存修改')
    p.see(ui,f'确认匿名公开 {stars} 星评价？',text,'确认发布')
    assert button(ui.nodes(),'确认发布')
    p.shot(rec,ui,label)


def exercise(ui,out,db,proxy,api,result):
    path,other=p.fixture(db)
    before=p.ledgers(db)
    original=prepare(api,path,other)
    p.sign_in(ui,p.A)
    result['stage']='original-draft'
    with p.welcome.clip(ui,out,'store-conflict','本餐条件',p.NAME) as rec:
        start=len(p.requests)
        p.enter(ui,rec,path,p.NAME,p.LOW)
        readback(ui,rec,p.LOW,OLD,'original')
        preview(ui,rec,1,OLD,'stale-preview')
        p.only_write(p.requests[start:])
        updated=peer(api,path,original)
        trace=Trace(path)
        assert proxy.inject is None
        start=len(p.requests)
        proxy.inject=trace
        def expect(n):
            return check(p.requests[start:],trace,original,updated,n)
        try:
            result['stage']='stale-draft'
            p.tap(ui,'确认发布')
            p.find(ui,'评价已变化，请刷新评价并核对后再提交')
            p.see(ui,LOCKED,'确认发布')
            assert button(ui.nodes(),'确认发布') is None
            expect(1)
            p.shot(rec,ui,'conflict')
            ui.tap('确认发布',True)
            p.see(ui,LOCKED,'确认发布')
            assert button(ui.nodes(),'确认发布') is None
            expect(1)
            p.shot(rec,ui,'retry-blocked')
            result['stage']='failed-reload'
            p.tap(ui,'刷新评价')
            ui.wait(SERVICE,20,True)
            p.settled(ui)
            failed_page(ui.nodes())
            expect(2)
            p.shot(rec,ui,'failed-refresh')
            result['stage']='current-page'
            p.refresh(ui,path,p.HIGH)
            readback(ui,rec,p.HIGH,p.COMMENT,'current-five')
            expect(3)
            result['stage']='new-confirmation'
            preview(ui,rec,3,p.COMMENT,'fresh-preview')
            expect(3)
            p.tap(ui,'确认发布')
            readback(ui,rec,FINAL,p.COMMENT,'saved-three')
            observed=expect(5)
        finally:
            proxy.inject=None
    last=completed(api,path,other,updated)
    assert p.ledgers(db)==before
    result.update(authorStars=[original['stars'],updated['stars'],last['stars']],
                  publicLabels=[p.caption(s) for s in (p.LOW,p.HIGH,FINAL)],
                  authorRevisions=[r['revision'] for r in (original,updated,last)],
                  staleRepeatWrites=len(trace.writes)-2,authenticatedAndroidRequests=observed,
                  confirmedEdits=observed.count(('PUT',200)),
                  sameNameOtherCount=0,privateLedgerUnchanged=True,frames=[v['frames'] for v in rec.info['video']])


def run(out):
    out=Path(out).resolve()
    if not __debug__ or out==p.ROOT or p.ROOT in out.parents or out.exists():
        raise p.Blocked('use assertions and a new private folder outside the repository')
    digest=p.check_apk(p.APK,p.CERT)
    report=out/'tests'/'target-review-conflict.json'
    result=dict(status='INCOMPLETE',stage='setup',formalRound=False,visualReview='REQUIRED',
                apkSha256=digest,fixture='fixed, five store authors, peer update via loopback API')
    out.mkdir(parents=True,exist_ok=False)
    p.save(report,result)
    try:
        with devices(out/'avd.log',1,screen=p.PRIMARY) as ids:
            if list(ids)!=['emulator-5582']:
                raise p.Blocked('expected only the temporary primary')
            serial,=ids
            owner=avd_name(serial)
            install(serial,owner)
            p.guard(serial,owner)
            with p.sandbox(ids) as (db,url,proxy,_),p.UI(serial,out) as ui:
                p.isolated(url)
                assert ui.avd==owner and p.check_apk(p.APK,p.CERT)==digest
                result['installedSha256']=installed_hashes(digest,ui)
                assert result['installedSha256']=={'5582':digest}
                exercise(ui,out,db,proxy,p.Probe(url,p.CERT),result)
                p.guard(serial,owner)
                assert read_screen(serial)==p.PRIMARY and p.check_apk(p.APK,p.CERT)==digest
                assert installed_hashes(digest,ui)==result['installedSha256']
        result.update(status='CAPTURED',stage='manual-review-required')
    except BaseException as exc:
        result['failureType']=type(exc).__name__
        raise
    finally:
        p.save(report,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
