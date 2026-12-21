"""RECORD-01..08. Real UI writes against the disposable HTTPS fixture, checked independently."""
from contextlib import closing
from datetime import date,timedelta
import time
from uuid import uuid4

from client_lab import launch, login, find, findtap, requests
import server, ledger, ranking, catalog_store as store
from test_ranking import FIXTURE, SCOPE, uid
from test_support import NOON


def _state(db,user):
    with closing(server.connect(db)) as c:
        owner=c.execute("SELECT uid FROM users WHERE name=?",(user,)).fetchone()[0]
        return ledger.state(c,owner)


def _fixture(db,user,area,**data):
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        owner=c.execute("SELECT uid FROM users WHERE name=?",(user,)).fetchone()[0]
        return ledger.mutate(c,owner,area,dict(data=data,base=ledger.revision(c,owner),requestId=uuid4().hex))


def _report(db,user,query=""):
    return ledger.report(_state(db,user),query,SCOPE['day'])


def _top(db,user,**changes):
    with closing(server.connect(db)) as c:
        result=ranking.select(c,_state(db,user),SCOPE|changes)
        return result['items'][0]['id']


def _dinner(db):
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        for index in (1,2,3):
            name,stall,price,tags,contains=FIXTURE[index-1]
            row=next(store.select_items(c,SCOPE['campus'],SCOPE['day'],'晚餐',uid(index)))
            assert row['name']==name
            key=str(uuid4())
            data=dict(row,period='晚餐',checked=SCOPE['day'],price=price,tags=tags,
                      knownFree=[] if contains=='花生' else ['花生'])
            store.create(c,dict(name='rankauthor',role='maintainer'),dict(
                operation='核实供应',item=data,id=key,proof='隔离验收晚餐'))
            assert store.review(c,dict(name='rankreviewer',role='maintainer'),key,
                                dict(ok=True,reason='核对当餐'))['result']=='已采纳'


def record(clients,db,proxy,clock):
    ui=clients[0]
    a,b="studenta","studentb"
    checks={}
    def tap(*steps):
        for step in steps:
            # AOS animations and fling can expose a clipped, moving button. Wait
            # for stable bounds before touching it, particularly below the form.
            n=find(ui,step)
            deadline=time.monotonic()+10
            while True:
                time.sleep(.10)
                current=find(ui,step)
                if current['bounds']==n['bounds']:
                    break
                if time.monotonic()>deadline:
                    raise AssertionError("journal layout still moving: "+step)
                n=current
            start=len(requests)
            findtap(ui,step)
            deadline=time.monotonic()+18
            while any('ProgressBar' in n['class'] for n in ui.nodes()):
                if time.monotonic()>deadline:
                    raise AssertionError("journal UI did not settle after "+step)
                time.sleep(.1)
            if step=="预览就餐记录":
                try:
                    ui.wait("核对这餐",1.5,True)
                except TimeoutError:
                    if len(requests)!=start:
                        raise
                    ui.wait(step,1,True)
                    findtap(ui,step)
                    ui.wait("核对这餐",8,True)
    def see(text):
        return find(ui,text,exact=True)
    def note(number,**facts):
        checks['RECORD-%02d'%number]=facts

    # RECORD-01. No private record until the final explicit write.
    _fixture(db,a,'profile',avoids=['花生'])
    launch(ui)
    login(ui,a)
    tap("就吃这个")
    see("确认吃过")
    assert not _state(db,a)['meals']
    tap("记录","手填记餐")
    ui.field(0,"手填粥")
    tap("预览就餐记录")
    see("手填粥")
    assert not _state(db,a)['meals']
    ui.shot("record-manual-preview")
    tap("确认保存")
    ui.wait("已记入就餐记录")
    row=_state(db,a)['meals'][0]
    assert (row['source'],row['day'],row['period'],row['name'])==("手填",SCOPE["day"],"午餐","手填粥")
    tap("手填粥","编辑记录")
    ui.field(0,"手填杂粮粥")
    tap("预览就餐记录","确认保存")
    ui.wait("已更新记录")
    assert _state(db,a)['meals'][0]['name']=="手填杂粮粥"
    tap("选餐")
    see("确认吃过")
    tap("记录","手填杂粮粥","删除记录","确认删除")
    ui.wait("已删除记录")
    assert not _state(db,a)['meals']
    tap("撤销修改")
    ui.wait("已撤销")
    assert _state(db,a)['meals'][0]['name']=="手填杂粮粥"
    launch(ui)
    login(ui,a)
    tap("记录")
    see("手填杂粮粥")
    assert _state(db,a)['profile']['avoids']==['花生']
    ui.shot("record-week")
    note(1,source=row["source"],day=row["day"],confirmed=True,afterUndo=_report(db,a)['count'])

    # RECORD-02. Only the explicitly blocked dish is hidden, removal re-evaluates it.
    tap("选餐","就吃这个","确认吃过","只避开这道菜","预览就餐记录")
    see("确认保存")
    assert _top(db,a)==uid(1)
    tap("确认保存")
    ui.wait("已记入就餐记录")
    blocked=_top(db,a)
    assert blocked!=uid(1)
    tap("记录","番茄滑蛋饭","删除记录","确认删除")
    ui.wait("已删除记录")
    assert _top(db,a)==uid(1)
    note(2,whileBlocked=blocked,afterDelete=uid(1))

    # RECORD-03/08. Temporary exclusion is deliberately distinct from a profile prohibition.
    _fixture(db,a,'profile',avoids=[])
    launch(ui)
    login(ui,a)
    tap("调整条件","12 元","清淡","花生","应用条件")
    see("12 元 · 仅本餐")
    tap("就吃这个","确认吃过","喜欢","太油","以后少油")
    before=_state(db,a)
    tap("预览就餐记录")
    see("结束本餐后 · 香菇滑鸡饭")
    ui.shot("record-keep")
    tap("仅本餐避开")
    see("结束本餐后 · 菌菇汤面")
    assert before==_state(db,a)
    ui.shot("record-release")
    tap("确认保存")
    ui.wait("已记入就餐记录")
    see("菌菇汤面")
    assert _top(db,a)==uid(4)
    assert _top(db,a,exclude=['花生'])==uid(2)
    note(3,afterSave=uid(4),beforeRevision=before['revision'],afterRevision=_state(db,a)['revision'])
    note(8,keep=uid(2),release=uid(4),trialBeforeWrite=True)
    tap("我的","反馈来源","番茄滑蛋饭")
    see("喜欢 · 太油 · 以后少油")
    tap("撤回反馈","确认撤回")
    ui.wait("已撤回反馈")
    assert not any(m["action"] for m in _state(db,a)['meals'])
    assert _state(db,a)['profile']==before['profile']
    note(5,manualKeptChoice=True,feedbackReverted=True,unchangedProfile=True)

    # RECORD-06. Dated and undated records, source/category/reason and explicit likes.
    for days, name, rating, note_text in [
        (0,"午间小炒","喜欢","刚刚好"),(6,"杂粮饭","一般","太油"),(7,"汤面","",""),(None,"旧记录","","")]:
        day="" if days is None else (date.fromisoformat(SCOPE['day'])-timedelta(days=days)).isoformat()
        _fixture(db,b,"meals",source="手填",day=day,period="午餐",name=name,rating=rating,note=note_text,
                 category="饭类" if days in (0,6) else "面食")
    launch(ui)
    login(ui,b)
    tap("收藏","确认收藏")
    assert _state(db,b)["favorites"]==[uid(1)]
    tap("记录","口味报表")
    see("吃过 4 餐")
    see("有反馈 2 餐")
    tap("近 7 天")
    see("吃过 2 餐")
    see("明确喜欢 1 餐")
    tap("近 30 天")
    see("吃过 3 餐")
    tap("日期不明")
    see("吃过 1 餐")
    tap("全部日期","按来源","手填 · 4 条")
    see("午间小炒")
    tap("清除分组","按原因","刚刚好 · 1 条")
    see("午间小炒")
    tap("清除分组","按菜名","午间小炒 · 1 条")
    see("午间小炒")
    tap("清除分组","按日期",SCOPE["day"]+" · 1 条","午间小炒","编辑记录","一般","预览就餐记录","确认保存")
    see("明确喜欢 0 餐")
    assert _report(db,b)['liked']==0
    stats={k:_report(db,b,'range='+k)['count'] for k in ['all','last7','last30','unknown']}
    assert list(stats.values())==[4,2,3,1]
    note(6,counts=stats,afterEditLiked=0)

    # RECORD-04. Six rows, exactly three explicitly liked rice dishes.
    _fixture(db,b,'meals',id=next(m['id'] for m in _state(db,b)['meals'] if m['name']=="午间小炒"),rating="喜欢")
    for name in ['时蔬饭','蒸鱼饭']:
        _fixture(db,b,'meals',source="手填",day=SCOPE['day'],period="晚餐",name=name,rating="喜欢",category="饭类")
    launch(ui)
    login(ui,b)
    tap("记录","口味报表")
    see("吃过 6 餐")
    see("明确喜欢 3 餐")
    tap("只看喜欢","按类别","饭类 · 3 条")
    ui.shot("record-report-three")
    tap("蒸鱼饭","删除记录","确认删除")
    see("明确喜欢 2 餐")
    see("饭类 · 2 条")
    assert _report(db,b)['count']==5 and _report(db,b)['liked']==2
    ui.shot("record-report-two")
    note(4,afterDelete=5,likedRiceBefore=3,likedRiceAfter=2)

    # RECORD-07. Only the clock and the isolated live checks advance to dinner.
    try:
        clock.return_value=NOON+6*3600
        _dinner(db)
        _fixture(db,a,"profile",campus=SCOPE["campus"],place="一食堂",budget=12)
        assert _top(db,a,period="晚餐")==uid(3)
        launch(ui)
        login(ui,a)
        tap("卖完了，换一道")
        see("已跳过 1 道")
        tap("记录","手填记餐")
        ui.field(0,"临时手填")
        tap("预览就餐记录","确认保存")
        ui.wait("已记入就餐记录")
        assert any(m["name"]=="临时手填" and m["period"]=="晚餐" for m in _state(db,a)['meals'])
        tap("撤销修改")
        ui.wait("已撤销")
        see("已跳过 1 道")
        assert not any(m["name"]=="临时手填" for m in _state(db,a)['meals'])
        ui.shot("record-dinner-undo")
        tap("撤销跳过","就吃这个")
        see("本餐已选")
        assert _state(db,a)["history"][0]["chosen"]==uid(3)
        tap("记录","番茄滑蛋饭","编辑记录","一般","预览就餐记录","确认保存")
        ui.wait("已更新记录")
        edited=next(m for m in _state(db,a)["meals"] if m["offer"]==uid(1))
        assert edited["rating"]=="一般" and edited["period"]=="午餐"
        tap("选餐")
        see("本餐已选")
        see("宫保鸡丁饭")
        checks["RECORD-05"].update(editedLunchDuringDinner=True,choice=uid(3))
        tap("收藏","确认收藏")
        assert _state(db,a)["favorites"]==[uid(3)]
        tap("撤销修改")
        ui.wait("已撤销")
        assert not _state(db,a)["favorites"]
        see("本餐已选")
        see("一食堂")
        tap("番茄滑蛋饭 · 详情","避雷","确认避雷")
        assert _state(db,a)["blocked"]==[uid(1)]
        tap("撤销修改")
        ui.wait("已撤销")
        assert not _state(db,a)["blocked"]
        see("本餐已选")
        see("一食堂")
        see("宫保鸡丁饭")
        ui.shot("record-dinner-marks")
        note(7,retainedSkip=1,period="晚餐",undone=True,favoriteUndo=True,blockUndo=True,choice=uid(3),place="一食堂")
    finally:
        clock.return_value=NOON
    reports=[r for r in requests if r['path']=='/v2/me/report' and r['status']==200]
    trials=[r for r in requests if r['path']=='/v2/preview' and r['status']==200]
    assert len(reports)>=8 and len(trials)>=3 and len(checks)==8
    return dict(cases=checks,reportReads=len(reports),previews=len(trials))
