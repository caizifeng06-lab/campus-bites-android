"""S4 PREF/SWAP. Observe the actual isolated selection responses and Android UI independently."""
from contextlib import ExitStack, closing, contextmanager
import gzip
import json
import time

from client_lab import launch, login, find, findtap, server
from test_ranking import FIXTURE, uid
from lab import read_screen
from layout_journey import button
from device_ui import bounds
import ledger


def primary_card(nodes, number, screen):
    """Identify the main card by its actual first row and two separate actions."""
    name, _, yuan, *_ = FIXTURE[number-1]
    price = "¥"+str(yuan)
    cards = [n for n in nodes if n["text"] in {r[0] for r in FIXTURE}]
    assert cards and cards[0]["text"] == name
    _,top,right,bottom = bounds(cards[0])
    assert all(bounds(n)[1] > bottom for n in cards[1:]), "alternate above main choice"
    prices = [bounds(n) for n in nodes if n["text"]==price]
    assert any(x>=right and y<bottom and b>top for x,y,_,b in prices), "missing matching main price"
    choose, swap = [button(nodes,key) for key in ("就吃这个","换一道")]
    assert choose and swap and choose[2]<=swap[0] and max(choose[1],swap[1])<min(choose[3],swap[3])
    for left,y,x,b in (choose,swap):
        assert 0<=left<x<=screen.width and bottom<=y<b<=screen.height
        assert min(x-left,b-y)>=48*screen.dpi/160-1, "clipped main action"
        assert not cards[1:] or b<=bounds(cards[1])[1]
    return dict(name=name,price=price,choosePx=choose,swapPx=swap)


def reason_lines(event):
    item = event["first"]
    assert item["rank"]==1 and 1<=len(event["ids"])<=3
    budget = event["effective"]
    origin = dict(default="默认预算",meal="本餐上限",profile="档案预算")[budget["budgetSource"]]
    lines = [item["name"]+" · ¥"+str(item["priceCents"]//100),
             f"{origin} {budget['budget']} 元 · {event['period']}",
             f"共 {event['total']} 道符合条件 · 当前第 1"]
    labels = dict(profile="口味档案",favorites="收藏",feedback="已确认的反馈",meals="近期记录",campus="校区运营")
    for factor in item["factors"]:
        points = factor["points"]
        lines.append(f"{labels[factor['source']]} · {factor['label']} {points:+d} 分")
        assert factor["promoted"] == (points>0 and factor["withoutRank"]>item["rank"])
        if factor["promoted"]:
            lines.append("去掉这项会排第 "+str(factor["withoutRank"]))
    assert ("因此排到前面" in item["shortReason"])==any(f["promoted"] for f in item["factors"])
    if not item["factors"]:
        lines.append("这道菜没有额外加减分。同分时先选低价，再按供给编号排序。")
    return lines


class Journey:
    def __init__(self, ui, db, capture=None):
        self.ui, self.db = ui, db
        self.events = []
        self.views = []
        self.capture = capture
        self.screen = self.recorder = None
        self.stack = ExitStack()
        self.session = 0
        self.filter_checks = 0

    def restart(self):
        self.stack.close()
        self.recorder = None
        launch(self.ui)
        login(self.ui)
        self.session += 1
        if self.capture:
            self.recorder = self.stack.enter_context(self.capture(self.session))

    def shot(self,label):
        if self.recorder:
            self.recorder.shot(label)
        else:
            self.ui.shot(label)

    def observe(self, app, env, respond):
        response = app(env, respond)
        if env["PATH_INFO"] == "/v2/selection":
            raw = b"".join(response)
            response = [raw]
            data = json.loads(gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw)
            if "effective" in data:
                self.events.append(dict(day=data["day"], campus=data["campus"], period=data["period"],
                                        state=data["state"], effective=data["effective"],
                                        ids=[x["id"] for x in data["items"]],
                                        total=data["total"], failures=data["failures"], trials=data["trials"],
                                        first={k:data["items"][0][k] for k in
                                               ("name","priceCents","shortReason","factors","rank")}
                                               if data["items"] else None,
                                        suggestion=data["suggestion"], reasons=data["reasons"]))
        return response

    def state(self):
        with closing(server.connect(self.db)) as conn:
            key = conn.execute("SELECT uid FROM users WHERE name='studenta'").fetchone()[0]
            return ledger.state(conn, key)

    def tap(self, *targets):
        for target in targets:
            if target == "应用条件":
                # A readable sliver of a label used to count as a completed user action.
                screen = self.screen or read_screen(self.ui.serial)
                rect = button(self.ui.nodes(),target)
                assert rect and 0 <= rect[0] < rect[2] <= screen.width and 0 <= rect[1] < rect[3] <= screen.height, "missing apply action"
                assert min(rect[2]-rect[0],rect[3]-rect[1]) >= 48*screen.dpi/160-1, "clipped apply action"
                self.filter_checks += 1
                self.shot(f"filters-apply-{self.filter_checks:02}")
            findtap(self.ui, target)

    def see(self, *texts):
        return [find(self.ui, text)["text"] for text in texts]

    def apply(self, button, expect):
        start = len(self.events)
        self.tap(button)
        end = time.monotonic() + 24
        while len(self.events) == start:
            if time.monotonic() > end:
                raise AssertionError("no selection after " + button)
            time.sleep(.1)
        self.see(expect)

    def filters(self, *changes):
        self.tap("调整条件", *changes)
        self.apply("应用条件", "本餐条件")

    def edit(self, *changes):
        self.tap("口味档案", *changes)
        self.apply("保存档案", "档案已保存")

    def undo(self):
        self.apply("撤销修改", "已撤销")

    def reset(self, keep=True):
        self.tap("重置本餐")
        self.apply(("保留" if keep else "移除")+"本餐忌口并重置", "本餐条件")

    def check(self, label, budget, source, ids=None, *, texts=(), **expected):
        event = self.events[-1]
        f = event["effective"]
        for key, value in dict(expected, budget=budget, budgetSource=source).items():
            assert f[key] == value, (label, key, value, event)
        price = f"{budget} 元 · " + dict(meal="仅本餐", profile="常用预算", default="默认预算")[source]
        observed = self.see(price, *texts)
        card = None
        if ids is not None:
            assert event["ids"] == [uid(n) for n in ids], (label, ids, event)
            if ids:
                name = FIXTURE[ids[0]-1][0]
                observed += self.see(name)
                self.see("就吃这个","换一道")
                if not self.screen:
                    self.screen = read_screen(self.ui.serial)
                card = primary_card(self.ui.nodes(),ids[0],self.screen)
        self.shot(label)
        self.views.append(dict(step=label, selection=len(self.events)-1, observed=observed,primary=card))
        return event

    def why(self,label,adjust=False):
        before = self.state()
        count = len(self.events)
        event = self.events[-1]
        self.see(event["first"]["shortReason"])
        self.tap("为什么")
        self.ui.wait("为什么选这道",10,True)
        observed = self.see(*reason_lines(event))
        self.shot(label)
        self.views.append(dict(step=label, selection=count-1, observed=observed))
        if adjust:
            self.tap("调整本餐","12 元","取消")
        else:
            self.tap("收起依据")
        self.see("本餐条件",event["first"]["name"])
        assert before==self.state() and len(self.events)==count

    def report(self):
        return dict(views=self.views, selections=self.events, revision=self.state()["revision"])


@contextmanager
def journey(clients, db, proxy, capture=None):
    j = Journey(clients[0], db, capture)
    assert proxy.inject is None
    proxy.inject = j.observe
    try:
        with j.stack:
            j.restart()
            yield j
    finally:
        proxy.inject = None


def pref(clients, db, proxy, clock, *, capture=None):
    with journey(clients, db, proxy, capture) as j:
        j.check("PREF-01-default", 15, "default", [1, 3, 4])
        # Verify the claimed counterfactual against a real ranking with the factor removed.
        initial = j.events[-1]
        j.why("US02-default",adjust=True)
        j.edit("少油")
        promoted = j.check("US02-profile",15,"default",[4,2,1],profileLikes=["少油"])
        assert initial["ids"].index(uid(4))+1==3
        factor, = promoted["first"]["factors"]
        assert (factor["source"],factor["label"],factor["points"],factor["withoutRank"],factor["promoted"]) == (
            "profile","偏好少油",3,3,True)
        j.why("US02-profile-source")
        j.undo()
        restored = j.check("US02-remove-factor",15,"default",[1,3,4],profileLikes=[])
        assert restored["ids"]==initial["ids"] and not j.state()["profile"]["likes"]
        for manual in (None, 12, 15):
            if manual is not None:
                j.filters(f"{manual} 元")
            j.edit("18 元")
            assert j.state()["profile"]["budget"] == 18
            j.check("PREF-05-budget-"+str(manual), manual or 18, "meal" if manual else "profile")
            j.undo()
            j.check("PREF-05-undo-"+str(manual), manual or 15, "meal" if manual else "default")
            assert j.state()["profile"]["budget"] is None
        j.filters("12 元", "清淡", "花生", "选择地点", "一食堂")
        strict = dict(light=True, exclude=["花生"], place="一食堂", texts=("一食堂 · 清淡 · 本餐避花生",))
        j.check("PREF-02-start", 12, "meal", [1], **strict)
        j.tap("收藏")
        j.apply("确认收藏", "已收藏")
        assert j.state()["favorites"] == [uid(1)]
        j.undo()
        assert not j.state()["favorites"]
        j.check("PREF-02-undo", 12, "meal", [1], **strict)
        j.filters("15 元")
        j.check("PREF-02-raise", 15, "meal", [1, 2], **strict)
        j.filters("12 元")
        for skipped in ([], [uid(1)]):
            if skipped:
                j.apply("卖完了，换一道", "已跳过 1 道")
            j.edit("家常")
            assert j.state()["profile"]["likes"] == ["家常"]
            for stage in ("03", "04"):
                if stage == "04":
                    j.undo()
                    assert j.state()["profile"]["likes"] == []
                result = j.check("PREF-"+stage+"-skip"+str(len(skipped)), 12, "meal", [] if skipped else [1],
                                 skipped=skipped, **strict)
                assert (result["campus"], result["period"]) == ("粤海", "午餐")
        j.apply("撤销跳过", FIXTURE[0][0])
        j.edit("鸡蛋")
        j.check("PREF-fixed-immediate", 12, "meal", [], avoids=["花生", "鸡蛋"],
                **(strict | dict(texts=("一食堂 · 清淡 · 长期避鸡蛋 · 本餐避花生",))))
        j.undo()
        j.check("PREF-fixed-undo", 12, "meal", [1], **strict)

        j.tap("口味档案", "粤海", "选择地点", "一食堂", "自定预算")
        find(j.ui, "常用金额", exact=False)
        j.ui.field(0, "19")
        j.tap("牛肉")
        j.apply("保存档案", "档案已保存")
        p = j.state()["profile"]
        assert (p["campus"], p["place"], p["budget"], p["avoids"]) == ("粤海", "一食堂", 19, ["牛肉"])
        j.filters("不限地点")
        j.check("PREF-01-explicit", 12, "meal", [1], place="", light=True, exclude=["花生"])
        clock.return_value += 86400
        j.apply("刷新", "19 元 · 常用预算")
        result = j.check("PREF-01-next-day", 19, "profile", [], place="一食堂", light=False,
                         exclude=["花生"], avoids=["牛肉", "花生"], texts=("一食堂 · 长期避牛肉 · 本餐避花生",))
        assert result["day"] == "2026-12-22" and result["state"] == "pending"
        j.reset(False)
        j.check("PREF-01-release", 19, "profile", [], place="一食堂", exclude=[], avoids=["牛肉"])
        return j.report()


def swap(clients, db, proxy, clock, *, capture=None):
    with journey(clients, db, proxy, capture) as j:
        skip = "卖完了，换一道"
        j.check("SWAP-10-start", 15, "default", [1, 3, 4])
        initial = j.state()
        j.apply("换一道", FIXTURE[2][0])
        j.check("US07-single",15,"default",[3,4,2],seen=[uid(1)],skipped=[])
        j.apply("换一批", FIXTURE[4][0])
        seen = [uid(n) for n in (1,3,4,2)]
        j.check("US07-batch",15,"default",[5],seen=seen,skipped=[])
        j.apply("换一道","重新开始")
        exhausted = j.check("US07-exhausted",15,"default",[],seen=seen+[uid(5)],skipped=[],
                            texts=("本轮已看完，可以重新开始。",))
        assert exhausted["state"]=="exhausted" and not exhausted["suggestion"]
        j.apply("重新开始", FIXTURE[0][0])
        j.check("US07-restart",15,"default",[1,3,4],seen=[],skipped=[])
        assert j.state()==initial
        j.apply("换一批", FIXTURE[1][0])
        j.check("SWAP-10-seen", 15, "default", [2, 5], seen=[uid(i) for i in (1,3,4)], skipped=[])
        j.apply(skip, FIXTURE[0][0])
        winner = j.check("SWAP-10-back", 15, "default", [1, 3, 4], skipped=[uid(2)], texts=("同窗口替换",))
        assert uid(1) in winner["effective"]["seen"]
        j.reset()
        j.apply(skip, "已跳过 1 道")
        j.check("SWAP-01-same", 15, "default", [2, 3, 4], skipped=[uid(1)], texts=("同窗口替换",))
        j.apply(skip, "已跳过 2 道")
        j.check("SWAP-04-other", 15, "default", [3, 4, 5], skipped=[uid(1), uid(2)], texts=("换到其他窗口",))
        assert not j.state()["history"] and not j.state()["meals"]
        j.reset()
        j.apply("就吃这个", "本餐已选")
        j.see("吃过了，记一餐","记餐并反馈")
        assert not j.state()["meals"]
        j.tap("避雷")
        j.apply("确认避雷", "已避雷")
        j.check("SWAP-09-blocked", 15, "default", [3, 4, 2], texts=("就吃这个","换一道"))
        person = j.state()
        assert person["blocked"] == [uid(1)] and not person["meals"]
        assert all(row["chosen"] != uid(3) for row in person["history"])
        j.undo()
        j.apply(skip, "已跳过 1 道")
        j.apply("就吃这个", "本餐已选")
        j.see(FIXTURE[1][0], "吃过了，记一餐","记餐并反馈")
        assert not j.state()["meals"]
        j.tap("取消选定")
        j.see("同窗口替换", "就吃这个")
        j.reset()
        j.filters("15 元", "清淡", "花生")
        strict = dict(light=True, exclude=["花生"], texts=("清淡 · 本餐避花生",))
        j.apply(skip, "已跳过 1 道")
        j.check("SWAP-02-single", 15, "meal", [2], skipped=[uid(1)], **strict)
        j.apply(skip, "已跳过 2 道")
        result = j.check("SWAP-03-empty", 15, "meal", [], skipped=[uid(1), uid(2)], **strict)
        # The full approved fixture includes a third eligible light dish at 18 yuan.
        assert result["state"] == "filtered" and result["suggestion"]["id"] == uid(6)
        assert result["suggestion"]["budget"] == 18
        j.see("调到 18 元")
        # Add the seafood exclusion to exercise the original impossible-to-relax case as well.
        j.filters("海鲜")
        result = j.check("SWAP-03-no-price-fix", 15, "meal", [], skipped=[uid(1), uid(2)],
                         light=True, exclude=["花生","海鲜"])
        assert result["state"] == "filtered" and not result["suggestion"]
        assert not any("调到" in n["text"] for n in j.ui.nodes())
        trial, = result["trials"]
        assert trial["key"]=="light" and trial["value"] is False and trial["addedCount"]==1
        assert [x["id"] for x in trial["added"]]==[uid(5)]
        j.see("取消清淡筛选 · 新增 1 道","黑椒牛柳饭 · ¥15","试算不会修改本餐，调整后仍会避开忌口。")
        j.shot("US07-only-relax-light")
        j.apply("取消清淡筛选",FIXTURE[4][0])
        j.check("US07-keep-allergens",15,"meal",[5],light=False,exclude=["花生","海鲜"],
                avoids=["海鲜","花生"],skipped=[uid(1),uid(2)])
        j.apply("撤销本次调整","取消清淡筛选")
        restored = j.check("US07-restore-light",15,"meal",[],light=True,exclude=["花生","海鲜"],
                           avoids=["海鲜","花生"],skipped=[uid(1),uid(2)])
        assert restored["effective"]==result["effective"]
        j.filters("海鲜")
        j.apply("撤销跳过", FIXTURE[1][0])
        j.filters("12 元")
        result = j.check("SWAP-06-budget", 12, "meal", [], skipped=[uid(1)], **strict)
        assert result["suggestion"]["id"] == uid(2) and result["suggestion"]["budget"] == 14
        user = j.state()
        count = len(j.events)
        trial, = [r for r in result["trials"] if r["key"]=="budget"]
        assert (trial["value"],trial["deltaCents"],trial["addedCount"])==(14,200,1)
        assert [(x["id"],x["priceCents"]) for x in trial["added"]]==[(uid(2),1400)]
        j.see("预算加 2 元 · 新增 1 道","香菇滑鸡饭 · ¥14","调到 14 元")
        j.shot("US07-preview")
        j.tap("调整条件","取消")
        j.see("12 元 · 仅本餐","调到 14 元")
        assert j.state()==user and len(j.events)==count
        j.apply("调到 14 元", FIXTURE[1][0])
        j.check("US07-approved",14,"meal",[2],skipped=[uid(1)],avoids=["花生"],**strict)
        assert j.state()==user
        j.apply("撤销本次调整","调到 14 元")
        restored = j.check("US07-back-to-12",12,"meal",[],skipped=[uid(1)],avoids=["花生"],**strict)
        assert restored["effective"]==result["effective"] and j.state()==user
        j.apply("撤销跳过", FIXTURE[0][0])
        j.check("SWAP-06-undo", 12, "meal", [1], skipped=[], **strict)
        j.filters("15 元")
        j.apply(skip, "已跳过 1 道")
        j.apply("就吃这个", "本餐已选")
        j.filters("晚餐")
        result = j.check("SWAP-08-dinner", 15, "meal", [], skipped=[], seen=[], **strict)
        assert result["state"] == "pending" and result["period"] == "晚餐"
        j.filters("午餐")
        j.check("SWAP-08-lunch", 15, "meal", [1, 2], skipped=[], seen=[], **strict)
        j.see("就吃这个","换一道")  # Main name, price, order and both hit areas checked above.
        j.reset()
        j.check("SWAP-07-keep", 15, "default", [1, 2, 5], exclude=["花生"], light=False)
        j.reset(False)
        j.check("SWAP-07-release", 15, "default", [1, 3, 4], exclude=[], light=False)
        j.filters("只看已确认不辣")
        j.check("SWAP-08-strict", 15, "default", [1], strict=True)
        j.reset()
        j.filters("15 元", "清淡", "花生")
        j.apply(skip, "已跳过 1 道")
        j.apply("就吃这个", "本餐已选")
        j.tap("取消选定")
        j.see("同窗口替换", "就吃这个")
        assert not j.state()["meals"]
        j.apply("就吃这个", "本餐已选")
        before = j.state()
        j.tap("记餐并反馈", "喜欢", "太油", "以后少油", "试算推荐变化")
        j.see("核对这餐", "云端试算 · 尚未保存")
        assert j.state()==before
        j.shot("SWAP-05-meal-trial")
        j.tap("确认保存")
        j.ui.wait("已记入就餐记录", timeout=20)
        meals = j.state()["meals"]
        assert len(meals) == 1 and meals[0]["offer"] == uid(2) and meals[0]["action"] == "以后少油"
        j.restart()
        j.tap("记录", FIXTURE[1][0])
        j.see("记录详情", "喜欢 · 太油 · 以后少油")
        j.shot("SWAP-05-record-reopen")
        return dict(j.report(), recordedAfterRestart=len(j.state()["meals"]))
