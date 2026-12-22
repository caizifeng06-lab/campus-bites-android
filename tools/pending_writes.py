"""P0 targeted receipt recovery and #9, one fresh disposable primary AVD.

python tools/pending_writes.py NEW_PRIVATE_OUTPUT
Uses an isolated fixed catalog. No credentials, request IDs or raw bodies in the report.
"""
import argparse
from contextlib import closing
from pathlib import Path
from threading import Event

from client_lab import APK,CERT,find,findtap,launch,requests,sandbox,server,settled
from device_record import Recording
from device_ui import UI
import entry_ui as entry
from frame_check import rendered_shot
from guest_compare import install
from lab import PRIMARY,Blocked,avd_name,devices,read_screen
from layout_journey import button,guard,parents
from storage_ui import identity,offline
from supply_journey import check_apk,installed_hashes
from verify import ROOT,isolated,save
from welcome_journey import (SAVE,SKIP,TITLE,clip,controls,new_name,option_active,
                             public_page,require_motion,shot,view)

NAME=entry.FIXTURE[0][0]
OFFER=entry.OFFER_IDS[NAME]
PROFILE='/v2/me/profile'
MARKS='/v2/me/marks'
LOOKUP='/v2/me/requests/'
UNKNOWN='未确认保存结果，请核对后再操作'
RETRY='核对并重试'
CHANGED='菜品已变更，¥10 → ¥11，请重新选择'


class Lost:
    """Allow the commit, drop its reply and the first automatic lookup, then recover."""
    def __init__(self,path):
        self.path=path
        self.committed=Event()
        self.release=Event()
        self.dropped=self.timeout=False

    def __call__(self,app,env,respond):
        reply=app(env,respond)
        path=env['PATH_INFO']
        if path==self.path and not self.committed.is_set():
            self.committed.set()
            self.timeout=not self.release.wait(6)
            return [b'{']
        if path.startswith(LOOKUP) and self.committed.is_set() and not self.dropped:
            self.dropped=True
            return [b'{']
        return reply


def key_for(db,user,base,path):
    with closing(server.connect(db)) as c:
        rows=c.execute("""SELECT r.request_id,r.resource,r.revision FROM ledger_requests r
            JOIN users u USING(uid) WHERE u.name=? AND r.revision>?""",(user,base)).fetchall()
    assert len(rows)==1 and rows[0][1]==path.rsplit('/',1)[1] and rows[0][2]==base+1
    return rows[0][0]


def prove(events,path,key,mode):
    expected={'lost':[('write',200),('lookup',200),('lookup',200)],
              'offline':[('lookup',404),('write',200)],'setup':[('write',200)]}
    actual=[]
    for row in events:
        route,method=row['path'],row['method']
        if route.startswith(LOOKUP):
            assert route==LOOKUP+key and method=='GET' and row['auth']
            actual.append(('lookup',row['status']))
        elif method!='GET' and route not in ('/v2/selection','/v2/selection/inspect','/v2/directory'):
            assert route==path and method=='POST' and row['auth']
            actual.append(('write',row['status']))
    assert actual==expected[mode], 'unexpected receipt order or repeated ledger write'
    return dict(mode=mode,writes=1,sameRequest=True,lookups=[code for kind,code in actual if kind=='lookup'])


def locked(rows,label):
    fields=[n for n in rows if n['text']==label]
    assert len(fields)==1, 'missing or ambiguous pending action'
    field,=fields
    assert not button(rows,label) and any(n['enabled']=='false' for n in parents(rows,field)), 'action not locked'


def profile_change(before,after):
    assert after==dict(before,revision=before['revision']+1,
                       profile=dict(before['profile'],budget=12,onboardingState='completed'))


def lost_submit(ui,proxy,path,label):
    fault=Lost(path)
    assert proxy.inject is None
    proxy.inject=fault
    try:
        ui.tap(label,True)
        assert fault.committed.wait(5)
        # The first request is still in flight. Tap its actual disabled label.
        locked(ui.nodes(),label)
        ui.tap(label,True)
        fault.release.set()
        ui.wait(UNKNOWN,20,True)
        assert fault.dropped and not fault.timeout
    finally:
        fault.release.set()
        proxy.inject=None


def profile(ui,out,db,proxy,name):
    launch(ui)
    entry._welcome(ui)
    ui.tap('注册',True)
    sign=entry._submit(ui,name,register=True)
    ui.wait(TITLE,25,True)
    assert not entry._wait_call(sign,'/v1/register',200)['auth']
    before=identity(db,name)
    assert before['revision']==0
    start=len(requests)
    with clip(ui,out,'pending-profile',TITLE,'平时在哪吃') as rec:
        shot(ui,rec,'blank',TITLE,'平时在哪吃')
        ui.tap(SAVE,True)
        ui.wait('还没有填写口味',10,True)
        shot(ui,rec,'empty-confirm','还没有填写口味','继续填写')
        ui.tap('继续填写',True)
        ui.tap('12 元',True)
        assert option_active(view(ui,TITLE),'12 元')
        assert identity(db,name)==before and not requests[start:]
        shot(ui,rec,'choice',TITLE,'平时在哪吃')
        lost_submit(ui,proxy,PROFILE,SAVE)
        prompt='上次提交结果待确认，核对后才能修改。'
        ui.wait(prompt,10,True)
        for attempt in (True,False):
            rows=view(ui,TITLE,RETRY,UNKNOWN,prompt)
            assert all(n['text']!=SAVE for n in rows)
            for label in ('12 元','15 元',SKIP):
                locked(rows,label)
            controls(rows,(RETRY,))
            if attempt:
                at=len(requests)
                ui.tap('15 元',True)
                ui.tap(SKIP,True)
                assert not requests[at:]
        profile_change(before,identity(db,name))
        shot(ui,rec,'pending',TITLE,prompt)
        ui.tap(RETRY,True)
        ui.wait('本餐条件',20,True)
        rows=view(ui,'本餐条件','12 元 · 常用预算',NAME)
        assert all(n['text'] not in (RETRY,UNKNOWN) for n in rows)
        shot(ui,rec,'recovered','本餐条件','12 元 · 常用预算')
    profile_change(before,identity(db,name))
    return prove(requests[start:],PROFILE,key_for(db,name,0,PROFILE),'lost')


def pending_mark(ui,out,db,proxy,user,remove):
    label,confirm,heading,done=('已收藏','确认取消收藏','移除标记','已取消收藏') if remove else (
                               '避雷','确认避雷','核对菜品','已避雷')
    before=identity(db,user)
    findtap(ui,NAME+' · '+label)
    ui.wait(confirm,15,True)
    start=len(requests)
    with clip(ui,out,'pending-'+('remove' if remove else 'block'),heading,NAME) as rec:
        controls(view(ui,NAME,heading),(confirm,))
        shot(ui,rec,'ready',heading,NAME)
        if remove:
            guard(ui.serial,ui.avd)
            with offline(ui):
                ui.tap(confirm,True)
                ui.wait(UNKNOWN,24,True)
                assert not requests[start:] and identity(db,user)==before
        else:
            lost_submit(ui,proxy,MARKS,confirm)
        at=len(requests)
        for attempt in (True,False):
            rows=view(ui,NAME,UNKNOWN,RETRY,heading)
            locked(rows,confirm)
            controls(rows,(RETRY,))
            assert all(n['text'] not in ('取消',done) for n in rows)
            if attempt:
                ui.tap(confirm,True)
        assert not requests[at:]
        shot(ui,rec,'pending',heading,NAME)
        if remove:
            # Back must not claim cancellation or drop the pending request.
            ui.back()
            ui.wait(UNKNOWN,12,True)
            ui.wait(NAME+' · 已收藏',12,True)
            assert not requests[start:] and identity(db,user)==before
            assert all(n['text']!=confirm for n in view(ui,NAME,RETRY))
            shot(ui,rec,'left-pending',UNKNOWN,NAME)
        ui.tap(RETRY,True)
        ui.wait(done,20,True)
        settled(ui)
        rows=view(ui,done,'本餐条件')
        assert all(n['text'] not in (UNKNOWN,RETRY,confirm) for n in rows)
        shot(ui,rec,'resolved',done,'本餐条件')
    assert identity(db,user)==dict(before,revision=before['revision']+1,
                                   favorites=[],blocked=[] if remove else [OFFER])
    return prove(requests[start:],MARKS,key_for(db,user,before['revision'],MARKS),
                 'offline' if remove else 'lost')


def public_listing(rows):
    # The only permitted editable field is the fixed dish search from open_tomato.
    fields=[n for n in rows if n.get('editable')=='true']
    if len(fields)>1 or any(n.get('password')=='true' or n.get('text','') not in ('','番茄滑蛋')
                            or n.get('hint','') not in ('','搜食堂、窗口、商家或菜名')
                            or n.get('content-desc','') not in ('','搜食堂、窗口、商家或菜名') for n in fields):
        raise Blocked('unexpected input on the public menu')
    public_page([n for n in rows if n not in fields])
    if not {CHANGED,NAME}<={n.get('text') for n in rows}:
        raise Blocked('missing changed offer')


def changed_guest(ui,out,db):
    entry._restart(ui)
    start=len(requests)
    assert entry._guest_home(ui)==NAME
    with clip(ui,out,'pending-guest-before','本餐条件',NAME) as rec:
        shot(ui,rec,'guest-home','本餐条件',NAME)
        assert entry._detail(ui)==NAME
        find(ui,'¥10')
        find(ui,'份')
        entry._check_guest_reads(requests[start:])
        shot(ui,rec,'old-detail','菜品详情',NAME)
    at=len(requests)
    findtap(ui,'收藏')
    entry._guard(ui,'收藏',at)
    difference=entry._reprice(db,NAME)
    sign=entry._submit(ui,'studenta')
    ui.wait(CHANGED,20,True)
    entry._wait_call(sign,'/v1/login',200)
    ui.wait(NAME,20,True)
    settled(ui)
    public_listing(ui.nodes())
    rendered_shot(ui,'guest-price-updated',(CHANGED,NAME))
    public_listing(ui.nodes())
    with Recording(ui.serial,out,'pending-reselect',ui=ui) as rec:
        rec.shot('updated')
        entry.reselect(ui,db,NAME,difference,sign)
        shot(ui,rec,'cancelled','菜品详情',NAME)
    require_motion(rec.info)
    for label in ('guest-price-updated','guest-updated-detail','guest-recheck-cancelled'):
        img=out/(label+'.png')
        img.rename(out/'screens'/img.name)
    assert not any(e['path'].startswith('/v2/me/') and e['method']!='GET' for e in requests[start:])
    return dict(oldCents=difference['oldCents'],newCents=difference['newCents'],
                publicOffer=200,sessionInspect=200,cancelled=True,writes=0)


def exercise(ui,out,db,proxy,result):
    initial={u:identity(db,u) for u in ('studenta','studentb')}
    name=new_name()
    result['stage']='profile'
    result['profile']=profile(ui,out,db,proxy,name)
    result['stage']='favorite-setup'
    start=len(requests)
    first=identity(db,name)
    findtap(ui,NAME+' · 收藏')
    findtap(ui,'确认收藏')
    ui.wait(NAME+' · 已收藏',20,True)
    assert identity(db,name)==dict(first,revision=first['revision']+1,favorites=[OFFER])
    result['favoriteSetup']=prove(requests[start:],MARKS,key_for(db,name,first['revision'],MARKS),'setup')
    for remove,label in ((True,'favoriteRemoval'),(False,'block')):
        result['stage']=label
        result[label]=pending_mark(ui,out,db,proxy,name,remove)
    final=identity(db,name)
    result['stage']='guest-reselect'
    result['guest']=changed_guest(ui,out,db)
    assert identity(db,name)==final and all(identity(db,u)==s for u,s in initial.items())
    result.update(revisions=final['revision'],unchangedOtherAccounts=2,meals=0)


def run(out):
    out=Path(out).resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private folder outside this checkout')
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report=out/'tests'/'pending-writes.json'
    result=dict(status='INCOMPLETE',stage='setup',apkSha256=digest,formalRound=False,
                visualReview='REQUIRED',fixture='fixed isolated lunch')
    save(report,result)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as ids:
            if list(ids)!=['emulator-5582']:
                raise Blocked('expected only the temporary primary')
            serial,=ids
            owner=avd_name(serial)
            install(serial,owner)
            guard(serial,owner)
            with sandbox(ids) as (db,url,proxy,_),UI(serial,out) as ui:
                isolated(url)
                assert ui.avd==owner and check_apk(APK,CERT)==digest
                result['installedSha256']=installed_hashes(digest,ui)
                assert result['installedSha256']=={'5582':digest} and proxy.inject is None
                exercise(ui,out,db,proxy,result)
                guard(serial,owner)
                assert read_screen(serial)==PRIMARY and check_apk(APK,CERT)==digest
                assert installed_hashes(digest,ui)==result['installedSha256']
        result.update(status='CAPTURED',stage='manual-review-required')
    except BaseException as exc:
        result['failureType']=type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
