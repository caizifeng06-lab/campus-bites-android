"""P0 US02-04 and US03-02. Isolated APK, two temporary lab AVDs, synthetic lunch only.

Run python tools/choice_boundary.py NEW_PRIVATE_OUTPUT after building the loopback
debug APK. Keep raw captures private. No external target, device or database inputs.
"""
import argparse
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from choices_ui import Journey, primary_card
from client_lab import APK, CERT, PACKAGE, find, launch, login, requests, sandbox, server
from device_record import Recording
from device_ui import UI, bounds
from journal_ui import _fixture, _state
from lab import PRIMARY, Blocked, adb, devices, read_screen
from layout_journey import button, guard
from supply_journey import check_apk, installed_hashes, owners
from test_ranking import FIXTURE, SCOPE, uid
from verify import ROOT, read, save
import catalog_store as store


A,B='studenta','studentb'
PRIOR=(date.fromisoformat(SCOPE['day'])-timedelta(days=1)).isoformat()
SAME='同窗口替换'
OTHER='换到其他窗口'


def prepare(db):
    """The prior day is fixture data, not a recording of a real previous visit."""
    _fixture(db,A,'meals',day=PRIOR,period='午餐',name=FIXTURE[0][0],source='手填')
    _fixture(db,A,'history',day=PRIOR,period='午餐',ids=[uid(3)],chosen=uid(3))
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        old=next(store.select_items(c,**SCOPE,uid=uid(7)))
        assert old['priceCents']==1600 and old['stall']=='03 号窗口'
        item={k:old[k] for k in ('id','name','place','stall','campus','spec','revision','checked','period')}
        item.update(price=14,ingredientMode='omit')
        proposal=dict(id=str(uuid4()),operation='价格变更',item=item,proof='隔离同窗同价')
        change=store.create(c,dict(name='rankauthor',role='maintainer'),proposal)
        assert change['result']=='待审核'
        vote=store.review(c,dict(name='rankreviewer',role='maintainer'),change['id'],
                          dict(ok=True,reason='核对隔离同窗样例'))
        assert vote['result']=='已采纳'
        first,second,last=[next(store.select_items(c,**SCOPE,uid=uid(n))) for n in (1,2,7)]
        assert first['windowId']==second['windowId']==last['windowId']
        assert second['priceCents']==last['priceCents']==1400 and second['id']<last['id']
    meal,=_state(db,A)['meals']
    history,=_state(db,A)['history']
    assert (meal['day'],meal['name'],history['day'],history['chosen'])==(PRIOR,FIXTURE[0][0],PRIOR,uid(3))
    assert not _state(db,B)['meals'] and not _state(db,B)['history']


def snapshot(db):
    """Only compare these in memory. Never export either account's ledger."""
    with closing(server.connect(db)) as c:
        menu={row['id']:row for row in store.select_items(c,**SCOPE)}
        return store.current(c),menu,_state(db,A),_state(db,B)


def check(event,expected,budget,*,yesterday=False,skips=()):
    f=event['effective']
    assert all(event[k]==v for k,v in SCOPE.items())
    assert f['budget']==budget and f['yesterday'] is yesterday
    assert not any(f[k] for k in ('seen','avoids','light','strict','place','profileLikes'))
    assert f['skipped']==[uid(i) for i in skips]
    assert event['ids']==[uid(i) for i in expected]
    assert event['state']==('ok' if expected else 'filtered')
    assert event['failures'].get('昨天已吃过',0)==int(yesterday)
    assert event['failures'].get('本餐已跳过',0)==len(skips)
    assert event['total']==(6-len(skips) if budget==15 else len(expected))
    if expected:
        first=event['first']
        n=expected[0]
        assert first['rank']==1 and first['name']==FIXTURE[n-1][0]
        assert first['priceCents']==(1400 if n==7 else FIXTURE[n-1][2]*100)
        if skips:
            assert event['reasons'][0:1]==[OTHER if len(skips)==3 else SAME]
    else:
        assert event['first'] is None


def read_only(events):
    selections=[e for e in events if e['method']=='POST']
    assert selections and all(e['path']=='/v2/selection' and e['auth'] for e in selections)
    assert all(e['method'] in ('GET','POST') and e['status']==200 for e in events)


def install(serial,name):
    guard(serial,name)
    if read_screen(serial)!=PRIMARY or adb(serial,'shell','pm','path',PACKAGE,check=False):
        raise Blocked('expected a clean primary-size lab device')
    for command in [('cmd','connectivity','airplane-mode','enable'),('svc','wifi','disable'),('svc','data','disable')]:
        guard(serial,name)
        adb(serial,'shell',*command)
    guard(serial,name)
    if 'Success' not in adb(serial,'install',str(APK)):
        raise Blocked('isolated APK install failed')


def primary(nodes,n):
    if n!=7:
        return primary_card(nodes,n,PRIMARY)
    # Offer 7 was repriced from 16 to 14 for this particular fixture.
    names={row[0] for row in FIXTURE}
    cards=[node for node in nodes if node['text'] in names]
    assert cards and cards[0]['text']==FIXTURE[6][0]
    _,top,right,bottom=bounds(cards[0])
    assert any(x>=right and y<bottom and b>top for x,y,_,b in
               (bounds(node) for node in nodes if node['text']=='¥14'))
    choose,swap=[button(nodes,key) for key in ('就吃这个','换一道')]
    assert choose and swap and choose[2]<=swap[0] and max(choose[1],swap[1])<min(choose[3],swap[3])
    for left,y,x,b in (choose,swap):
        assert 0<=left<x<=PRIMARY.width and bottom<=y<b<=PRIMARY.height
        assert min(x-left,b-y)>=48*PRIMARY.dpi/160-1
        assert all(b<=bounds(other)[1] for other in cards[1:])
    return dict(name=cards[0]['text'],price='¥14',choosePx=choose,swapPx=swap)


def present(j,result,label,expected,budget,*,yesterday=False,skips=()):
    event=j.events[-1]
    check(event,expected,budget,yesterday=yesterday,skips=skips)
    origin='默认预算' if budget==15 else '仅本餐'
    observed=j.see('本餐条件',f'{budget} 元 · {origin}')
    if yesterday:
        observed+=j.see('排除昨天已吃')
    else:
        assert all(n['text']!='排除昨天已吃' for n in j.ui.nodes())
    if skips:
        observed+=j.see(f'已跳过 {len(skips)} 道',OTHER if len(skips)==3 else SAME)
    card=None
    if expected:
        n=expected[0]
        observed+=j.see(FIXTURE[n-1][0],'一食堂 · '+FIXTURE[n-1][1]+' 号窗口','就吃这个','换一道')
        card=primary(j.ui.nodes(),n)
    else:
        observed+=j.see('没有符合全部条件的菜，忌口保持不变。')
        observed.append(find(j.ui,'昨天已吃过 1',False)['text'])
    if len(expected)<2:
        assert all(x['text'] not in ('其他选择','换一批') for x in j.ui.nodes())
        if not expected:
            assert not button(j.ui.nodes(),'就吃这个')
    path=j.recorder.shot(label)
    result['observations'].append(dict(screen=path.name,labels=observed,primary=card,
        ids=event['ids'],total=event['total'],state=event['state'],failures=event['failures'],
        skipped=event['effective']['skipped'],excludeYesterday=event['effective']['yesterday'],
        budget=event['effective']['budget'],reasons=event['reasons']))


def validate_record(manifest,serial,name):
    assert manifest['status']=='CAPTURED' and manifest['actions']['tap']>0
    assert serial=='emulator-'+str(manifest['port'])
    for group in ('screens','video'):
        assert manifest[group] and all(
            item['file'].startswith(group+'/'+name+'-') for item in manifest[group])
    for row in [manifest['display'],*manifest['screens']]:
        assert all(row[k]==v for k,v in asdict(PRIMARY).items())


@contextmanager
def record(j,proxy,out,name,result):
    assert proxy.inject is None
    guard(j.ui.serial,j.ui.avd)
    result['stage']=name
    save(out/'tests'/'choice-boundary.json',result)
    start=len(requests)
    offset=len(j.events)
    proxy.inject=j.observe
    try:
        with Recording(j.ui.serial,out,name,ui=j.ui) as rec:
            j.recorder=rec
            yield
            events=requests[start:]
            read_only(events)
            assert sum(e['path']=='/v2/selection' for e in events)==len(j.events)-offset
        manifest=read(rec.manifest)
        validate_record(manifest,j.ui.serial,name)
        result['captures'].append(dict(manifest=rec.manifest.name,actions=manifest['actions'],
                                        selections=len(j.events)-offset,writes=0))
    finally:
        j.recorder=None
        proxy.inject=None


def exercise(a,b,db,proxy,out,result):
    prepare(db)
    before=snapshot(db)
    result['catalogVersion']=before[0]
    for ui,user in [(a,A),(b,B)]:
        guard(ui.serial,ui.avd)
        launch(ui)
        login(ui,user)
        find(ui,FIXTURE[0][0])
    assert before==snapshot(db)
    prior,swap=Journey(a,db),Journey(b,db)
    start=len(requests)
    try:
        with record(prior,proxy,out,'yesterday',result):
            for amount,initial,left in [(12,[1,3],[3]),(10,[1],[])]:
                prior.filters(f'{amount} 元')
                present(prior,result,f'budget-{amount}',initial,amount)
                assert '昨天吃过' in prior.events[-1]['reasons']
                prior.apply('排除昨天','排除昨天已吃')
                present(prior,result,f'excluded-{amount}',left,amount,yesterday=True)
                if left:
                    prior.tap('为什么')
                    prior.see('为什么选这道','已按昨天的 1 条就餐记录排除重复',
                              '共 1 道符合条件 · 当前第 1',FIXTURE[2][0]+' · ¥12')
                    prior.shot('one-record-only')
                    prior.tap('收起依据')
                prior.see('取消排除昨天')
                prior.shot(f'cancel-action-{amount}')
                prior.apply('取消排除昨天','本餐条件')
                present(prior,result,f'restored-{amount}',initial,amount)
                assert before==snapshot(db)
        with record(swap,proxy,out,'same-window',result):
            swap.apply('刷新','本餐条件')
            present(swap,result,'baseline',[1,3,4],15)
            for skipped,expected in [([1],[2,7,3]),([1,2],[7,3,4]),([1,2,7],[3,4,5])]:
                swap.apply('卖完了，换一道',f'已跳过 {len(skipped)} 道')
                present(swap,result,f'skip-{len(skipped)}',expected,15,skips=skipped)
                assert before==snapshot(db)
                if len(skipped)==1:
                    swap.see('其他选择',FIXTURE[6][0])
                    swap.shot('second-same-price')
                    swap.tap('为什么')
                    swap.see('卖完换菜先找同窗口，再按价格和编号排序。')
                    swap.shot('priority')
                    swap.tap('收起依据')
        with record(prior,proxy,out,'unaffected-peer',result):
            prior.apply('刷新','本餐条件')
            present(prior,result,'original-still-available',[1],10)
        assert before==snapshot(db)
        read_only(requests[start:])
        result.update(publicUnchanged=True,bothLedgersUnchanged=True)
    finally:
        # Store only methods/statuses for known endpoints, never headers or payloads.
        result['http']=[dict(path=e['path'] if e['path'] in ('/v2/selection','/v2/me','/v2/bootstrap')
                            else 'other',method=e['method'],status=e['status'],auth=e['auth'])
                        for e in requests[start:]]


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private folder outside the repository')
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report=out/'tests'/'choice-boundary.json'
    result=dict(status='INCOMPLETE',stage='install',apkSha256=digest,formalRound=False,
                visualReview='REQUIRED',scope=SCOPE,observations=[],captures=[],
                fixture=dict(temporary=True,priorDay=PRIOR,manualMeal=FIXTURE[0][0],
                             historyOnly=FIXTURE[2][0],tie=[uid(2),uid(7)],tieCents=1400,
                             note='Synthetic history and manual meal seeded before login. Two isolated APKs.'))
    save(report,result)
    try:
        with devices(out/'avd.log',2,screen=PRIMARY) as ids:
            names=owners(ids)
            for serial in ids:
                install(serial,names[serial])
            if check_apk(APK,CERT)!=digest:
                raise Blocked('APK changed during installation')
            with sandbox(ids) as (db,_,proxy,_),UI(ids[0],out) as a,UI(ids[1],out) as b:
                for ui in (a,b):
                    guard(ui.serial,names[ui.serial])
                    assert ui.avd==names[ui.serial]
                result['installedSha256']=installed_hashes(digest,a,b)
                exercise(a,b,db,proxy,out,result)
                assert installed_hashes(digest,a,b)==result['installedSha256']
                for ui in (a,b):
                    guard(ui.serial,names[ui.serial])
                    assert read_screen(ui.serial)==PRIMARY
        assert len(result['captures'])==3 and len(result['observations'])==11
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
