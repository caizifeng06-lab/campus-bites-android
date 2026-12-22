"""US12 actual APK journey, synthetic menu only. Credentials entered outside recordings.

Run python tools/compare_journey.py <new private folder> against the debug APK
and its loopback test certificate. Does not read the host clipboard, enter an
order or retain an account. See discover_ui.py for the separate 7-dish regression.
"""
import argparse
from contextlib import closing
from supply_journey import check_apk
from client_lab import CERT
from storage_ui import installed
from layout_journey import guard
from pathlib import Path
import time
from urllib.parse import urlencode

from client_lab import APK,find,findtap,launch,login,requests,sandbox,server,settled
from demo_catalog import DISHES,NOON_SCOPE
from device_record import Recording
from device_ui import UI,bounds
from journal_ui import _fixture,_state as identity
from lab import PRIMARY,adb,devices
from verify import ROOT,environment,isolated,save
import public_api as api
import ranking

USER='studenta'
RESTRICTED='studentb'
CHECK='/v2/selection/inspect'
# Real price differences are signed in the API but absolute in the UI.
PAIRS=[
    ('三丝汤面','炸酱面',-100,'同规格 · 差价 ¥1','同一窗口 · 三丝汤面 更便宜'),
    ('香菇滑鸡饭','地三鲜',100,'同规格 · 差价 ¥1','不同窗口 · 地三鲜 更便宜'),
    ('手撕包菜','三丝汤面',0,'同规格 · 差价 ¥0','不同窗口 · 价格相同'),
    ('烧鸭套餐','清汤抄手',None,'规格不同，暂不计算差价',''),
    ('炸酱面','鲜虾云吞',None,'价格待核实，暂不计算差价','')]
MATCH='符合条件 · '
NO_MATCH='不符合本餐 · '
NOTES={
    '三丝汤面':MATCH+'比预算少 4.5 元',
    '炸酱面':MATCH+'比预算少 3.5 元',
    '香菇滑鸡饭':MATCH+'比预算少 1 元',
    '地三鲜':MATCH+'比预算少 2 元',
    '手撕包菜':MATCH+'比预算少 4.5 元',
    '烧鸭套餐':MATCH+'比预算少 4 元',
    '清汤抄手':MATCH+'比预算少 5.5 元',
    '川味回锅肉':MATCH+'刚好到预算上限',
    '酸菜鱼':NO_MATCH+'超预算'}
PERSONAL={
    '香菇滑鸡饭':MATCH+'偏好清淡 · 已筛除忌口和配料未知项 · 已确认不辣 · 比预算少 1 元',
    '麻婆豆腐':NO_MATCH+'未确认不辣',
    '辣子鸡':NO_MATCH+'忌口冲突或配料未知'}


def setup_profile(db):
    _fixture(db,RESTRICTED,'profile',strictNoSpice=True,likes=['清淡'],avoids=['花生'])


def dish(name):
    item,=(d for d in DISHES if d.name==name)
    return item


def offer(c,name):
    return api.detail(c,**NOON_SCOPE,uid=dish(name).uid)


def context(c):
    _,meta=api.context(c,NOON_SCOPE['campus'])
    return NOON_SCOPE|{k:meta[k] for k in api.PINS}


def inspect(c,state,scope,items):
    refs=[dict(id=r['id'],revision=r['revision']) for r in items]
    facts=ranking.inspect_offers(c,state,dict(context=scope,offers=refs))['items']
    assert [dict(id=f['id'],revision=f['revision']) for f in facts]==refs
    return facts


def preflight(db):
    with closing(server.connect(db)) as c:
        scope=context(c)
        plain=identity(db,USER)
        top=[x['name'] for x in ranking.select(c,plain,scope)['items']]
        assert len(top)==3 and not set(top).intersection(PAIRS[0][:2]+PAIRS[1][:2])
        for user,expected in [(USER,NOTES),(RESTRICTED,PERSONAL)]:
            state=identity(db,user)
            for name,note in expected.items():
                fact,=inspect(c,state,scope,[offer(c,name)])
                assert (MATCH if fact['matches'] else NO_MATCH)+fact['matchReason']==note
        deltas=[]
        for left,right,delta,_,window in PAIRS:
            query=urlencode(dict(scope,left=dish(left).uid,right=dish(right).uid))
            data=api.read(c,'/v2/compare',query)
            a,b=data['items']
            assert [a['name'],b['name']]==[left,right]
            assert data['differenceCents']==delta
            if window:
                assert a['windowId'] and b['windowId']
                assert (a['windowId']==b['windowId'])==window.startswith('同一窗口')
            deltas.append(delta)
    return dict(top=top,deltaCents=deltas)


def assert_cancelled(before,after,chosen):
    assert not before['history'] and not before['meals'] and not after['meals']
    assert after==dict(before,revision=before['revision']+1,history=after['history'])
    assert len(after['history'])==1
    event=after['history'][0]
    assert event['chosen']==chosen and event['ids']==[chosen]


def pasted(nodes,expected):
    fields=[n['text'] for n in nodes if n['editable']=='true']
    return bool(fields) and fields[0]==expected


def column(nodes,text,index):
    hits=[]
    for n in nodes:
        if n['text']!=text:
            continue
        l,t,r,b=bounds(n)
        if b-t>=24 and (r<=PRIMARY.width//2 if index==0 else l>=PRIMARY.width//2):
            hits.append(((l+r)//2,(t+b)//2))
    return hits[0] if len(hits)==1 else None

def check_inspection(at):
    assert any(r['path']==CHECK and r['status']==200 and r['auth'] for r in requests[at:])


def detail(ui,name,note=None):
    ui.wait('周边商家',15,True)
    # A distinct prefix prevents a false hit on the editable search value.
    ui.field(0,name[:-1])
    ui.wait(name,15,True)
    at=len(requests)
    findtap(ui,name)
    ui.wait('菜品详情',15,True)
    check_inspection(at)
    item=dish(name)
    find(ui,name)
    find(ui,item.place.replace('·演示','（演示）')+' · '+item.stall)
    if item.asset:
        find(ui,'同款参考')
    else:
        find(ui,item.category+' · 暂无可用图片')
    if item.status=='供应':
        money=str(item.cents//100) if item.cents%100==0 else f'{item.cents/100:.2f}'
        find(ui,'¥'+money)
        find(ui,item.spec)
        find(ui,'午餐 12:00 核实 · '+NOON_SCOPE['day'])
        for tag in item.tags.split():
            find(ui,tag)
        find(ui,note or NOTES[name])
    else:
        find(ui,'尚未核实为本餐供应')
        find(ui,'待核价')
        find(ui,item.spec)
    find(ui,'来源 · 隔离演示 · 非实际在售')


def check_block(ui,db,user):
    at=len(requests)
    before=identity(db,user)
    findtap(ui,'就吃这个')
    time.sleep(.4)
    find(ui,'菜品详情')
    assert not any(r['path'] in ('/v2/selection','/v2/me/history','/v2/me/meals') for r in requests[at:])
    assert identity(db,user)==before


def tap_column(ui,text,index):
    # In the primary 411 dp viewport the cards are side by side. Never
    # silently use the left-hand action when the right card is clipped.
    find(ui,'结束对比')
    point=column(ui.nodes(),text,index)
    if point is None:
        raise AssertionError(f'Cannot reach column {index+1}: '+text)
    ui.tap_xy(*point)
    settled(ui)


def paste(ui,rec,name,tag):
    findtap(ui,'记录')
    findtap(ui,'手填记餐')
    ui.wait('粘贴菜名',15,True)
    assert not any(n['text']==name and n['editable']=='true' for n in ui.nodes())
    findtap(ui,'粘贴菜名')
    ui.wait(name,10,True)
    assert pasted(ui.nodes(),name)
    rec.shot(tag)
    ui.back()
    ui.wait('手填记餐',15,True)
    findtap(ui,'发现')
    ui.wait('周边商家',15,True)


def compare(ui,rec,index):
    left,right,_,price,location=PAIRS[index]
    detail(ui,left)
    findtap(ui,'加入对比')
    detail(ui,right)
    at=len(requests)
    findtap(ui,'查看对比')
    ui.wait('菜品对比',15,True)
    assert any(r['path']=='/v2/compare' and r['status']==200 for r in requests[at:])
    check_inspection(at)
    find(ui,price)
    if location:
        find(ui,location)
    else:
        assert not any('更便宜' in n['text'] or '差价 ¥' in n['text'] for n in ui.nodes())
    rec.shot(f'pair-{index+1}')
    from compare_exit import check_exit
    check_exit(ui.nodes(),PRIMARY.dpi)
    for name in (left,right):
        find(ui,name)
        if name in NOTES:
            find(ui,NOTES[name])
        else:
            find(ui,'尚未核实为本餐供应')
    find(ui,'复制菜名仅供自行搜索，不代表已购买或吃过。')
    rec.shot(f'actions-{index+1}')
    check_exit(ui.nodes(),PRIMARY.dpi)


def journey(ui,db,out,report):
    before=identity(db,USER)
    other=identity(db,RESTRICTED)
    launch(ui)
    login(ui,USER)
    at=len(requests)
    with Recording(ui.serial,out,'copy',ui=ui) as rec:
        rec.shot('initial')
        findtap(ui,'发现')
        detail(ui,'三丝汤面')
        find(ui,'仅供自行搜索，不保证有同款，不会下单、支付或记餐。')
        rec.shot('missing')
        findtap(ui,'复制菜名')
        ui.wait('已复制菜名')
        rec.shot('first')
        ui.back()
        detail(ui,'炸酱面')
        rec.shot('no-copy')
        paste(ui,rec,'三丝汤面','unchanged')
        assert identity(db,USER)==before
        compare(ui,rec,0)
        tap_column(ui,'复制菜名',1)
        ui.wait('已复制菜名')
        findtap(ui,'结束对比')
        ui.wait('周边商家',15,True)
        paste(ui,rec,'炸酱面','right')
        assert identity(db,USER)==before
        report['finished'].append('voluntary_copy_and_same_window')
    with Recording(ui.serial,out,'prices',ui=ui) as rec:
        for i in (2,3,4):
            compare(ui,rec,i)
            findtap(ui,'结束对比')
            ui.wait('周边商家',15,True)
        detail(ui,'川味回锅肉')
        rec.shot('exact-budget')
        ui.back()
        detail(ui,'酸菜鱼')
        rec.shot('over-budget')
        check_block(ui,db,USER)
        ui.back()
        assert identity(db,USER)==before
        report['finished'].append('equal_different_spec_missing_price_and_budget')
    with Recording(ui.serial,out,'choose',ui=ui) as rec:
        compare(ui,rec,1)
        assert identity(db,USER)==before
        tap_column(ui,'选这道',0)
        ui.wait('取消选定',20,True)
        find(ui,'香菇滑鸡饭')
        find(ui,'尚未记餐，吃过后再确认。')
        rec.shot('not-eaten')
        chosen=dish('香菇滑鸡饭').uid
        assert_cancelled(before,identity(db,USER),chosen)
        findtap(ui,'记餐并反馈')
        find(ui,'这餐感觉如何？')
        rec.shot('not-saved')
        ui.back()
        findtap(ui,'取消选定')
        ui.wait('本餐条件',15)
        assert all(n['text']!='取消选定' for n in ui.nodes())
        rec.shot('cancelled')
        assert_cancelled(before,identity(db,USER),chosen)
        assert identity(db,RESTRICTED)==other
        writes=[r for r in requests[at:] if r['path'].startswith('/v2/me/') and r['method']!='GET']
        assert len(writes)==1 and writes[0]['path']=='/v2/me/history' and writes[0]['status']==200
        report['finished'].append('non_top_three_other_window_cancel_no_meal')
    launch(ui)
    login(ui,RESTRICTED)
    with Recording(ui.serial,out,'personal',ui=ui) as rec:
        findtap(ui,'发现')
        for i,(name,note) in enumerate(PERSONAL.items()):
            detail(ui,name,note)
            rec.shot('reason-'+str(i+1))
            if note.startswith(NO_MATCH):
                check_block(ui,db,RESTRICTED)
            ui.back()
        assert identity(db,RESTRICTED)==other
        assert_cancelled(before,identity(db,USER),chosen)
        report['finished'].append('preferences_and_exclusions')


def run(out):
    environment()
    if not __debug__:
        raise RuntimeError('assertions required')
    out=out.resolve()
    if out==ROOT or ROOT in out.parents:
        raise ValueError('private output required')
    out.mkdir(exist_ok=False,parents=True)
    digest=check_apk(APK,CERT)
    with devices(out/'avd.log',count=1,screen=PRIMARY) as ids,sandbox(ids,catalog='demo') as (db,url,proxy,clock):
        isolated(url)
        setup_profile(db)
        report=dict(apk=digest,finished=[],complete=False)
        try:
            report.update(preflight(db))
            serial,=ids
            assert 'Success' in adb(serial,'install',str(APK))
            with UI(serial,out) as ui:
                guard(serial,ui.avd)
                assert installed(ui,APK)==digest
                journey(ui,db,out,report)
                assert installed(ui,APK)==digest
            report['complete']=True
        finally:
            report['inspections']=sum(r['path']==CHECK and r['status']==200 for r in requests)
            save(out/'tests/compare.json',report)
        print('US12',report['finished'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
