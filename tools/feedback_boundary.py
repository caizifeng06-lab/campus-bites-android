"""US04/US06. Two primary temporary AVDs and a fresh fixed HTTPS sandbox.

Run python tools/feedback_boundary.py OUTPUT with the paired debug APK/TLS key.
Two prior meals are deterministic setup. The third meal, suggestion, account
changes, two undos and all re-logins run through Android. Synthetic data only.
"""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import time

from client_lab import APK,CERT,PACKAGE,find,launch,login,requests,sandbox,settled
from choices_ui import primary_card
from device_ui import UI
from feedback_journey import A,B,assert_applied,assert_meal,assert_pending,ranked,safe_view,writes
from frame_check import visible_pair
from journal_ui import _fixture
from lab import PRIMARY,Blocked,adb,devices
from layout_journey import guard
from pilot_journey import Trace,capture,shot
from receipt_journey import see,tap
from storage_ui import identity
from supply_journey import check_apk,installed_hashes,owners
from test_ranking import SCOPE,uid
from verify import ROOT,isolated,save
from welcome_journey import frame,regions

# Independent expectations on the fixed seven-offer fixture, not on live dishes.
TOP={'two':(5,1,2),'pending':(1,2,5),'applied':(2,1,5),'edit':(6,2,7),
     'restored':(7,6,1),'clear':(3,4,1),'other':(1,3,4)}
AVOID='长期避花生'
PENDING='待确认建议 · 以后少油（来自 3 条记录）'


def record_fixture(db):
    rank=ranked(db)
    item=rank['items'][0]
    context=dict(SCOPE,revision=item['revision'])
    context.update({k:rank[k] for k in ('catalog_version','config_version','media_version')})
    _fixture(db,A,'history',day=SCOPE['day'],period=SCOPE['period'],chosen=item['id'],
             ids=[r['id'] for r in rank['items']],context=context)
    _fixture(db,A,'meals',offer=item['id'],context=context,note='太油',action='仅记录')


def seed(db):
    assert identity(db,A)['revision']==0
    _fixture(db,A,'profile',avoids=['花生'],budget=15,onboardingState='completed')
    for _ in range(2):
        record_fixture(db)
    check_rank(identity(db,A),ranked(db),'two')


def projection(state,snap,user):
    assert snap['user']==user and snap['revision']==state['revision']
    assert snap['profile']==dict({'strictNoSpice':False,'onboardingState':''},**state['profile'])
    assert all(snap[k]==state[k] for k in ('favorites','blocked','history'))
    # HTTPS reads add today's image and location metadata. The original meal
    # fields, including the per-meal feedback, must still match verbatim.
    assert len(snap['meals'])==len(state['meals'])
    for source,served in zip(state['meals'],snap['meals']):
        assert all(served[k]==v for k,v in source.items())


def check_rank(state,page,stage):
    profile=state['profile']
    chosen=stage in ('applied','edit')
    default=stage in ('clear','other')
    budget=18 if stage in ('edit','restored') else 15
    avoids=[] if default else ['花生']
    eff=page['effective']
    assert all(page[k]==v for k,v in SCOPE.items())
    assert profile['budget']==(None if default else budget)
    assert profile['avoids']==eff['profileAvoids']==eff['avoids']==avoids
    assert eff['budget']==budget and eff['budgetSource']==('default' if default else 'profile')
    assert [row['id'] for row in page['items']]==[uid(i) for i in TOP[stage]]
    for row in page['items']:
        assert 0<row['priceCents']<=budget*100 and row['supplyState']=='verified'
        if avoids:
            assert row['ingredientState']=='verified' and '花生' in row['knownFree']
    sources=[m['id'] for m in state['meals'] if m['action']=='以后少油']
    assert eff['lessOilSources']==sources and len(sources)==int(chosen)
    if chosen:
        assert page['feedbackSuggestion'] is None
        assert '按反馈优先少油' in page['items'][0]['shortReason']
    elif stage in ('pending','restored','clear'):
        assert_pending(state,page)
    elif stage=='two':
        assert len(state['meals'])==2 and all(m['action']=='仅记录' for m in state['meals'])
    else:
        assert not state['meals'] and not state['history'] and not page['feedbackSuggestion']
    return dict(revision=state['revision'],budget=budget,budgetSource=eff['budgetSource'],
                first=page['items'][0]['name'],avoids=avoids,activeSources=len(sources),
                suggestionMeals=len((page['feedbackSuggestion'] or {}).get('sources',[])))


def independent(pending,edited,restored):
    assert pending['profile']['budget']==15 and pending['profile']['avoids']==['花生']
    changed=dict(pending['profile'],budget=18)
    assert edited['profile']==changed and edited['revision']==pending['revision']+2
    assert restored==dict(pending,revision=edited['revision']+1,profile=changed)


def profile_cycle(before,cleared,after):
    blank=dict(before['profile'],budget=None,avoids=[],onboardingState='skipped')
    assert cleared==dict(before,profile=blank,revision=before['revision']+1)
    assert after==dict(before,revision=before['revision']+2)


def visible(rows,budget,default):
    labels={n['text'] for n in rows}
    price=str(budget)+' 元 · '+('默认预算' if default else '常用预算')
    assert {'本餐条件',price,'就吃这个','换一道'}<=labels,'profile result not visible without scrolling'
    assert (AVOID in labels)==(not default)


@contextmanager
def segment(ui,out,result,label):
    guard(ui.serial,ui.avd)
    settled(ui)
    safe_view(ui)
    print('US04/06',label,flush=True)
    result['stage']=label
    save(out/'tests/feedback-boundary.json',result)
    # The first camera frame must not catch the outgoing keyboard or account.
    anchors={'suggestion':('反馈来源','待确认 · 以后少油'),
             'undo-feedback':('反馈来源','太油 · 以后少油')}.get(label,('本餐条件','调整条件'))
    time.sleep(.5)
    rects=regions(ui,anchors)
    first=frame(ui)
    time.sleep(.25)
    if not visible_pair(first,frame(ui),rects) or regions(ui,anchors)!=rects:
        raise Blocked('public labels not settled before recording')
    with capture(ui,out,'boundary-'+label) as rec:
        yield rec
    manifest=json.loads(rec.manifest.read_text(encoding='utf8'))
    assert manifest['status']=='CAPTURED' and manifest['screens'] and manifest['video']
    assert manifest['actions']['tap']>0 and all(v['frames']>1 for v in manifest['video'])
    for screen in [manifest['display'],*manifest['screens']]:
        assert all(screen[k]==v for k,v in asdict(PRIMARY).items())
    result['sessions'].append(dict(label=label,actions=manifest['actions'],manifest=rec.manifest.name))


def home(ui,rec,label,stage,page,state,result):
    # Never scroll to hide a stale position after returning from Profile.
    ui.wait('本餐条件',15,True)
    settled(ui)
    info=check_rank(state,page,stage)
    shot(ui,rec,label)
    rows=ui.nodes()
    visible(rows,info['budget'],info['budgetSource']=='default')
    assert page['items'][0]['shortReason'] in [n['text'] for n in rows]
    info.update(primary_card(rows,TOP[stage][0],PRIMARY))
    result['observations'][label]=info
    if label in ('edited-again','cleared-again','undo-again','other'):
        # Reconfirm the actual reason on this device, without filming sign-in.
        start=len(requests)
        default=info['budgetSource']=='default'
        source=('默认预算' if default else '档案预算')+f" {info['budget']} 元 · 午餐"
        tap(ui,'为什么')
        see(ui,'为什么选这道',source,info['name']+' · '+info['price'],'收起依据')
        exclusions=[n['text'] for n in ui.nodes() if n['text'].startswith('已排除含有 ')]
        assert exclusions==(['已排除含有 花生 或配料不明的菜'] if info['avoids'] else [])
        shot(ui,rec,label+'-reason')
        tap(ui,'收起依据')
        ui.wait('本餐条件',15,True)
        settled(ui)
        rows=ui.nodes()
        visible(rows,info['budget'],default)
        assert page['items'][0]['shortReason'] in [n['text'] for n in rows]
        shot(ui,rec,label+'-return')
        writes(requests[start:])


def exercise(a,b,db,proxy,out,result):
    other=identity(db,B)
    seed(db)
    trace=Trace()
    assert proxy.inject is None
    proxy.inject=trace
    events=result['checks']=[]

    def current(user=A):
        return identity(db,user)

    @contextmanager
    def check(label,*areas,read=False,user=A):
        start,previous=len(requests),len(trace.snapshots)
        before=current(user)
        yield
        rows=requests[start:]
        writes(rows,*areas)
        assert all(e['status']==200 for e in rows)
        after=current(user)
        if not areas:
            assert after==before
        assert after['revision']==before['revision']+len(areas)
        if areas or read:
            assert len(trace.snapshots)>previous
            projection(after,trace.snapshots[-1],user)
        events.append(dict(label=label,revision=after['revision'],writes=list(areas),
                           selection200=sum(e['path']=='/v2/selection' for e in rows),
                           personal200=len(trace.snapshots)-previous))

    def sign(ui,label,user=A):
        # Force-stop only this temporary APK. Credentials are outside all recordings.
        guard(ui.serial,ui.avd)
        before=current(user)
        index,prior,start=len(trace.results),len(trace.snapshots),len(requests)
        launch(ui)
        login(ui,user)
        settled(ui)
        rows=requests[start:]
        logins=[e for e in rows if e['path']=='/v1/login']
        assert len(logins)==1 and logins[0]['method']=='POST' and logins[0]['status']==200
        writes([e for e in rows if e['path']!='/v1/login'])
        assert current(user)==before and len(trace.snapshots)>prior
        projection(before,trace.snapshots[-1],user)
        events.append(dict(label=label,login200=1,personal200=len(trace.snapshots)-prior,
                           writes=[],revision=before['revision']))
        return trace.latest(index)

    page=sign(a,'initial')
    with segment(a,out,result,'third-meal') as rec:
        home(a,rec,'two-notes','two',page,current(),result)
        with check('choose','history'):
            tap(a,'就吃这个','记餐并反馈')
            see(a,'确认吃过','黑椒牛柳饭')
        before=current()
        with check('draft'):
            tap(a,'太油','仅记录')
            find(a,'仅记录，不改长期口味。近期吃过的菜会适当少推荐。')
            shot(a,rec,'record-only')
        with check('third-meal','meals'):
            tap(a,'保存这餐')
            see(a,'已记录','黑椒牛柳饭')
            shot(a,rec,'receipt')
        pending=current()
        assert_meal(before,pending,page['items'][0],3)
        with check('next-meal',read=True):
            index=len(trace.results)
            tap(a,'继续选餐')
            a.wait('本餐条件',15,True)
        page=trace.latest(index)
        home(a,rec,'not-applied','pending',page,pending,result)
    source=assert_pending(pending,page)
    with check('source-page',read=True):
        tap(a,'我的','反馈来源')
        see(a,'待确认 · 以后少油','有 3 餐标了太油。确认后优先推荐少油菜，忌口保持不变。')
    with segment(a,out,result,'suggestion') as rec:
        shot(a,rec,'pending')
        with check('cancel'):
            tap(a,'应用少油建议')
            see(a,'将调整关联到「'+source['name']+'」。可从这餐撤回。','确认应用')
            shot(a,rec,'confirm')
            tap(a,'取消')
            see(a,'应用少油建议')
            shot(a,rec,'cancelled')
        assert current()==pending
        index=len(trace.results)
        with check('apply','feedback'):
            tap(a,'应用少油建议','确认应用')
            see(a,'已应用少油建议','太油 · 以后少油')
        applied=current()
        assert assert_applied(pending,applied,trace.latest(index))==source['id']
        shot(a,rec,'confirmed')
        with check('source-detail'):
            tap(a,source['name'])
            see(a,'记录详情',source['name'],'太油 · 以后少油','仅撤回推荐调整')
            shot(a,rec,'applied-source')
            tap(a,'返回列表')
            see(a,'反馈来源')
    page=sign(b,'read-confirmed')
    with segment(b,out,result,'later-edit') as rec:
        home(b,rec,'applied','applied',page,current(),result)
        with check('why'):
            tap(b,'为什么')
            see(b,'已排除含有 花生 或配料不明的菜','已确认的反馈 · 按反馈优先少油 +6 分')
            shot(b,rec,'factor')
            tap(b,'收起依据','口味档案','18 元')
            see(b,AVOID)
            shot(b,rec,'profile-avoid')
            see(b,'近期反馈',source['day']+' · '+source['name']+' · 以后少油')
            shot(b,rec,'source-and-edit')
        index=len(trace.results)
        with check('edit','profile'):
            tap(b,'保存档案')
            b.wait('档案已保存',15,True)
        edited=current()
        assert edited==dict(applied,revision=applied['revision']+1,profile=dict(applied['profile'],budget=18))
        home(b,rec,'edited','edit',trace.latest(index),edited,result)
    page=sign(b,'relogin-after-edit')
    with segment(b,out,result,'edit-readback') as rec:
        home(b,rec,'edited-again','edit',page,current(),result)

    with segment(a,out,result,'undo-feedback') as rec:
        index=len(trace.results)
        with check('refresh-later-edit',read=True):
            tap(a,'刷新')
            see(a,'太油 · 以后少油','撤销修改')
        check_rank(edited,trace.latest(index),'edit')
        shot(a,rec,'before-undo')
        index=len(trace.results)
        with check('undo-suggestion','undo'):
            tap(a,'撤销修改')
            a.wait('已撤销',15,True)
        restored=current()
        independent(pending,edited,restored)
        home(a,rec,'independent','restored',trace.latest(index),restored,result)
        with check('retained-source',read=True):
            tap(a,'口味档案')
            see(a,AVOID,PENDING)
            shot(a,rec,'pending-again')
            tap(a,'查看反馈来源',source['name'])
            see(a,'记录详情',source['name'],'太油 · 仅记录')
            assert not any(n['text']=='仅撤回推荐调整' for n in a.nodes())
            shot(a,rec,'unchanged-meal')
    page=sign(b,'read-independent')
    with segment(b,out,result,'clear') as rec:
        home(b,rec,'independent-again','restored',page,current(),result)
        with check('cancel-clear'):
            tap(b,'口味档案','清除自填档案')
            see(b,'仅清除自填偏好和忌口，保留就餐记录及已确认的反馈。','确认清除')
            shot(b,rec,'confirm')
            tap(b,'取消')
            see(b,AVOID,'清除自填档案')
            shot(b,rec,'cancelled')
        index=len(trace.results)
        with check('clear','profile'):
            tap(b,'清除自填档案','确认清除')
            b.wait('自填档案已清除',15,True)
        cleared=current()
        home(b,rec,'cleared','clear',trace.latest(index),cleared,result)
    page=sign(a,'relogin-after-clear')
    with segment(a,out,result,'clear-readback') as rec:
        home(a,rec,'cleared-again','clear',page,current(),result)
    with segment(b,out,result,'undo-clear') as rec:
        index=len(trace.results)
        with check('undo-clear','undo'):
            tap(b,'撤销修改')
            b.wait('已撤销',15,True)
        profile_cycle(restored,cleared,current())
        home(b,rec,'undo','restored',trace.latest(index),current(),result)
    page=sign(a,'relogin-after-undo')
    with segment(a,out,result,'undo-readback') as rec:
        home(a,rec,'undo-again','restored',page,current(),result)
    page=sign(b,'different-account',B)
    with segment(b,out,result,'different-account') as rec:
        home(b,rec,'other','other',page,current(B),result)
    assert current(B)==other
    profile_cycle(restored,cleared,current())
    recorded={key:sum(s['actions'][key] for s in result['sessions']) for key in ('tap','swipe','back')}
    assert len(result['sessions'])==10 and recorded['tap']>0
    result.update(otherUnchanged=True,mealsRetained=3,avoidAfterUndo=['花生'],budgetAfterUndo=18,
                  recordedActions=recorded)
    proxy.inject=None


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('assertions and a fresh private folder outside the repository required')
    digest=check_apk(APK,CERT)
    out.mkdir(exist_ok=False,parents=True)
    report=out/'tests/feedback-boundary.json'
    result=dict(status='INCOMPLETE',formalRound=False,visualReview='REQUIRED',apkSha256=digest,
                fixture='fixed seven offers; budget 15, avoid peanuts, two earlier notes via isolated ledger',
                omitted='credentials, login and account transitions excluded from video and counts',
                observations={},sessions=[])
    save(report,result)
    try:
        with devices(out/'avd.log',screen=PRIMARY) as ids:
            names=owners(ids)
            for serial in ids:
                guard(serial,names[serial])
                adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
                adb(serial,'shell','svc','wifi','disable')
                adb(serial,'shell','svc','data','disable')
                guard(serial,names[serial])
                assert not adb(serial,'shell','pm','path',PACKAGE,check=False)
                assert 'Success' in adb(serial,'install',str(APK))
            with sandbox(ids) as (db,url,proxy,_),UI(ids[0],out/'screens') as a,UI(ids[1],out/'screens') as b:
                isolated(url)
                result['installedSha256']=installed_hashes(digest,a,b)
                exercise(a,b,db,proxy,out,result)
                assert installed_hashes(digest,a,b)==result['installedSha256']
        result['status']='CAPTURED'
    except BaseException as failure:
        result['failureType']=type(failure).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
