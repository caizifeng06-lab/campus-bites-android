"""UI-03 + D-UI-02. Exercise real Compose controls on the isolated S4 service."""
from contextlib import closing
import json
import time
import uuid

from client_lab import findtap, launch, login, requests, server, PACKAGE
from lab import adb
import catalog_store as store
import media
from test_ranking import SCOPE, uid


def _seed_small(db):
    with closing(server.connect(db)) as c, c:
        c.execute("BEGIN IMMEDIATE")
        item = dict(id=str(uuid.uuid4()), revision=0, name="异规格测试面", price=12,
                    place="一食堂", stall="08 号窗口", spec="小份", campus=SCOPE["campus"],
                    checked=SCOPE["day"], period=SCOPE["period"])
        new = store.create(c,dict(name="rankauthor",role="maintainer"),
                           dict(operation="新增",item=item,proof="隔离测试",id=str(uuid.uuid4())))
        choice = store.review(c,dict(name="rankreviewer",role="maintainer"),new["id"],dict(ok=True,reason="合成"))
        assert choice["result"]=="已采纳"
        credit = next(x for x in store.select_items(c,**SCOPE) if x["name"]=="麻婆豆腐"
                      and x["place"]=="南区二楼餐厅" and not x["stall"])
        return credit["id"], media.lookup(c,credit["id"])


def discover(clients, db, proxy, clock):
    ui = clients[0]
    offer, picture = _seed_small(db)
    start = len(requests)

    def tap(text):
        findtap(ui,text,True)

    def open_list():
        ui.wait("午餐吃什么？",20,True)
        tap("发现")
        ui.wait("周边商家",20,True)

    def search(part, name):
        ui.field(0,part)
        ui.wait(name,10,True)

    def compare(part, name, verdict, screenshot):
        search("番茄滑", "番茄滑蛋饭")
        tap("番茄滑蛋饭")
        ui.wait("菜品详情",15,True)
        tap("加入对比")
        ui.wait("周边商家",15)
        search(part,name)
        tap(name)
        ui.wait("菜品详情",15,True)
        tap("查看对比")
        ui.wait("菜品对比",15,True)
        ui.wait(verdict,10)
        ui.shot(screenshot)
        from compare_exit import check_exit
        check_exit(ui.nodes(),320)
        tap("结束对比")
        ui.wait("周边商家",15)

    launch(ui)
    login(ui)
    open_list()
    ui.wait("进店",20)
    assert any(r["path"]=="/v2/directory" and r["status"]==200 for r in requests[start:])
    ui.shot("discovery-stores")
    search("一食堂","一食堂")
    tap("进店")
    ui.wait("返回发现",15)
    ui.wait("03 号窗口",15)
    ui.shot("discovery-inside")
    ui.back()
    ui.wait("周边商家",15)
    assert any(n["editable"]=="true" and n["text"]=="一食堂" for n in ui.nodes())
    search("咖喱鸡", "咖喱鸡盖浇饭")
    ui.wait("¥15",exact=True)
    ui.shot("discovery-search")
    tap("筛选")
    tap("价格")
    tap("10元内")
    ui.wait("没有符合条件的菜品")
    ui.shot("discovery-price")
    tap("清空条件")
    tap("周边商家")
    tap("外卖线索")
    ui.wait("全校 10 处 · 本校区 7 处")
    ui.shot("discovery-delivery")
    tap("粤海校区")
    tap("丽湖校区")
    ui.wait("丽湖校区",20,True)
    ui.wait("校内食堂",20,True)
    tap("周边商家")
    tap("外卖线索")
    ui.wait("全校 10 处 · 本校区 3 处",20)
    tap("丽湖校区")
    tap("粤海校区")
    ui.wait("粤海校区",20,True)
    ui.wait("校内食堂",20,True)
    compare("香菇滑","香菇滑鸡饭","差价 ¥4","compare-price")
    compare("异规格测","异规格测试面","规格不同","compare-size")
    compare("番茄鸡蛋粿","番茄鸡蛋粿条","价格待核实","compare-unknown")

    search("麻婆豆","麻婆豆腐")
    ui.wait(picture["author"],15)
    tap("筛选")
    tap("列表")
    tap("图文")
    tap("收起筛选")
    ui.wait(picture["author"],15)
    assert any(r["path"]==picture["url"] and r["status"]==200 for r in requests[start:])
    ui.wait("肉沫麻婆豆腐",10,True)
    def missing_labels():
        # Keep the old 1 -> 2 missing count, with an accessible icon instead of a repeated sentence.
        return sum("暂无可用图片" in n["content-desc"] for n in ui.nodes())
    assert missing_labels()==1
    ui.shot("discovery-licensed")
    with closing(server.connect(db)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        media.change(c,"rankreviewer",offer,None,media.version(c),"测试撤图")
        assert not media.lookup(c,offer)
    tap("筛选")
    tap("刷新")
    deadline = time.monotonic()+20
    while missing_labels()!=2:
        if time.monotonic()>deadline:
            raise AssertionError("withdrawn image still bound in the discovery list")
        time.sleep(.1)
    assert not any(picture["author"] in n[k] for n in ui.nodes() for k in ("text","content-desc"))
    ui.shot("discovery-withdrawn")
    search("番茄滑","番茄滑蛋饭")
    tap("番茄滑蛋饭")
    ui.wait("菜品详情",15,True)
    tap("纠错")
    ui.wait("价格变更",15,True)
    ui.field(0,"11")
    ui.field(1,"隔离价格测试")
    ui.shot("correction-draft")
    tap("提交审核")
    ui.wait("待审核",15)
    with closing(server.connect(db)) as c:
        key,raw = c.execute("SELECT id,record FROM menu_changes WHERE owner='studenta' ORDER BY rowid DESC LIMIT 1").fetchone()
        assert json.loads(raw)["result"]=="待审核"
        assert next(store.select_items(c,**SCOPE,uid=uid(1)))["priceCents"] == 1000
    ui.shot("correction-pending")
    launch(ui)
    login(ui,"reviewer")
    adb(ui.serial,"shell","am","start","-W","-a","android.intent.action.VIEW",
        "-d","campusbites://open/review","-p",PACKAGE)
    ui.wait("审核",15,True)
    ui.wait("隔离价格测试",15)
    ui.field(0,"隔离复核")
    tap("采纳")
    tap("确认采纳")
    ui.wait("已采纳",15)
    ui.shot("correction-accepted")
    with closing(server.connect(db)) as c:
        raw,version = c.execute("SELECT record,version FROM menu_changes WHERE id=?",(key,)).fetchone()
        assert json.loads(raw)["result"]=="已采纳"
        assert next(store.select_items(c,**SCOPE,uid=uid(1)))["priceCents"]==1100
        assert not c.execute("SELECT 1 FROM meals").fetchone()
    return dict(searchCents=1500,filteredAt=10,deliveryByCampus=[7,3],
                comparison=["same","different","unknown"],withdrawn=offer,
                pendingPriceCents=1000,publishedPriceCents=1100,publishedVersion=version)
