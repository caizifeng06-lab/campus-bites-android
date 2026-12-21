"""S4 PREF/SWAP. Observe the actual isolated selection responses and Android UI independently."""
from contextlib import closing, contextmanager
import json
import time

from client_lab import launch, login, find, findtap, server
from test_ranking import FIXTURE, uid
import ledger


class Journey:
    def __init__(self, ui, db):
        self.ui, self.db = ui, db
        self.events = []
        self.views = []

    def observe(self, app, env, respond):
        response = app(env, respond)
        if env["PATH_INFO"] == "/v2/selection":
            data = json.loads(b"".join(response))
            if "effective" in data:
                self.events.append(dict(day=data["day"], campus=data["campus"], period=data["period"],
                                        state=data["state"], effective=data["effective"],
                                        ids=[x["id"] for x in data["items"]],
                                        suggestion=data["suggestion"], reasons=data["reasons"]))
        return response

    def state(self):
        with closing(server.connect(self.db)) as conn:
            key = conn.execute("SELECT uid FROM users WHERE name='studenta'").fetchone()[0]
            return ledger.state(conn, key)

    def tap(self, *targets):
        for target in targets:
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
        self.ui.wait(expect, timeout=20, exact=True)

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
        if ids is not None:
            assert event["ids"] == [uid(n) for n in ids], (label, ids, event)
            if ids:
                name = FIXTURE[ids[0]-1][0]
                observed += self.see(name)
                # The first rendered card, not an alternate with the same expected name.
                shown = [n["text"] for n in self.ui.nodes() if any(n["text"] == row[0] for row in FIXTURE)]
                assert shown and shown[0] == name, (label, shown, name)
        self.ui.shot(label)
        self.views.append(dict(step=label, selection=len(self.events)-1, observed=observed))
        return event

    def report(self):
        return dict(views=self.views, selections=self.events, revision=self.state()["revision"])


@contextmanager
def journey(clients, db, proxy):
    j = Journey(clients[0], db)
    assert proxy.inject is None
    proxy.inject = j.observe
    try:
        launch(j.ui)
        login(j.ui)
        yield j
    finally:
        proxy.inject = None


def pref(clients, db, proxy, clock):
    with journey(clients, db, proxy) as j:
        j.check("PREF-01-default", 15, "default", [1, 3, 4])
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
        strict = dict(light=True, exclude=["花生"], place="一食堂", texts=("清淡 · 避花生",))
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
        j.check("PREF-fixed-immediate", 12, "meal", [], avoids=["花生", "鸡蛋"], **strict)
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
                         exclude=["花生"], avoids=["牛肉", "花生"], texts=("长期避牛肉", "避花生"))
        assert result["day"] == "2026-12-22" and result["state"] == "pending"
        j.reset(False)
        j.check("PREF-01-release", 19, "profile", [], place="一食堂", exclude=[], avoids=["牛肉"])
        return j.report()


def swap(clients, db, proxy, clock):
    with journey(clients, db, proxy) as j:
        skip = "卖完了，换一道"
        j.check("SWAP-10-start", 15, "default", [1, 3, 4])
        j.apply("换一批", FIXTURE[1][0])
        j.check("SWAP-10-seen", 15, "default", [2, 5])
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
        j.see("确认吃过")
        assert not j.state()["meals"]
        j.tap("避雷")
        j.apply("确认避雷", "已避雷")
        j.check("SWAP-09-blocked", 15, "default", [3, 4, 2], texts=("本餐首选",))
        person = j.state()
        assert person["blocked"] == [uid(1)] and not person["meals"]
        assert all(row["chosen"] != uid(3) for row in person["history"])
        j.undo()
        j.apply(skip, "已跳过 1 道")
        j.apply("就吃这个", "本餐已选")
        j.see(FIXTURE[1][0], "确认吃过")
        assert not j.state()["meals"]
        j.tap("取消选定")
        j.see("同窗口替换", "就吃这个")
        j.reset()
        j.filters("15 元", "清淡", "花生")
        strict = dict(light=True, exclude=["花生"], texts=("清淡 · 避花生",))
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
        j.filters("海鲜")
        j.apply("撤销跳过", FIXTURE[1][0])
        j.filters("12 元")
        result = j.check("SWAP-06-budget", 12, "meal", [], skipped=[uid(1)], **strict)
        assert result["suggestion"]["id"] == uid(2) and result["suggestion"]["budget"] == 14
        j.see("调到 14 元")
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
        j.see("本餐首选")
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
        j.tap("确认吃过", "喜欢", "太油", "以后少油", "预览就餐记录", "确认保存")
        j.ui.wait("已记入就餐记录", timeout=20)
        meals = j.state()["meals"]
        assert len(meals) == 1 and meals[0]["offer"] == uid(2) and meals[0]["action"] == "以后少油"
        launch(j.ui)
        login(j.ui)
        j.tap("记录", FIXTURE[1][0])
        j.see("记录详情", "喜欢 · 太油 · 以后少油")
        j.ui.shot("SWAP-05-record-reopen")
        return dict(j.report(), recordedAfterRestart=len(j.state()["meals"]))
