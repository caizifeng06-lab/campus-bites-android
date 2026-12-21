"""UID ownership, sparse undo, immutable snapshots and idempotent mutations."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
import hashlib
import unittest
import uuid
from urllib.parse import urlencode

import catalog_store as store
import ledger
import policy
import public_api
import server
from test_support import fixture, maintainers


class Ledger(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.c = server.connect(self.db)
        self.addCleanup(self.c.close)
        self.c.executescript(ledger.SCHEMA)
        with self.c:
            maintainers(self.c)
            for name in ["a","b"]:
                self.c.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES (?,?,X'41',X'42','student')",
                               (name, "uid-"+name))
        self.a, self.b = [self.c.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone() for name in ("a","b")]
        self.day = policy.today(self.c)
        self.manual = dict(name="清粥", day=self.day, period="午餐", source="手填", priceCents=1000, category="饭类")

    def get(self, resource="", user=None, **kw):
        return ledger.handle(self.c, user or self.a, "GET", "/v2/me"+("/"+resource if resource else ""), None,
                             urlencode(kw))

    def post(self, resource, data, key=None, base=None, user=None):
        actor = user or self.a
        if base is None:
            base = self.get(user=actor)["revision"]
        req = dict(requestId=key or uuid.uuid4().hex, base=base, data=data)
        with self.c:
            self.c.execute("BEGIN IMMEDIATE")
            return ledger.handle(self.c,actor,"POST","/v2/me/"+resource,req)

    def denied(self, status, callback, *args, **kw):
        head = self.get()["revision"]
        with self.assertRaises(store.Problem) as err:
            callback(*args, **kw)
        self.assertEqual(err.exception.status,status)
        self.assertEqual(self.get()["revision"],head)

    def test_profile_field_undo_preserves_independent_budget_and_detects_aba(self):
        saved = self.post("profile", dict(likes=["家常"], avoids=["花生"]))
        self.post("profile", dict(budget=18))
        self.post("undo", dict(target=saved["requestId"]))
        profile = self.get("profile")["profile"]
        self.assertEqual((profile["budget"],profile["likes"],profile["avoids"]), (18,[],[]))
        saved = self.post("profile", dict(budget=19))
        self.post("profile", dict(budget=20))
        self.post("profile", dict(budget=19))
        self.denied(409,self.post,"undo",dict(target=saved["requestId"]))
        self.post("profile", dict(budget=None))
        self.assertIsNone(self.get()["profile"]["budget"])

    def test_onboarding_defaults_sparse_undo_and_old_profile_writes(self):
        self.post("profile", dict(spice="不辣"))
        old = self.get()["profile"]
        self.assertIs(old.get("strictNoSpice"), False)
        self.assertEqual(old.get("onboardingState"), "")
        for invalid in [dict(strictNoSpice=value) for value in (0, 1, None, "true")] + [
                dict(onboardingState=value) for value in ("", "finished", True, None)]:
            self.denied(400, self.post, "profile", invalid)
        first = self.post("profile", dict(strictNoSpice=True, onboardingState="completed"))
        self.post("profile", dict(budget=11, spice=""))
        self.assertTrue(self.get()["profile"]["strictNoSpice"])
        self.post("undo", dict(target=first["requestId"]))
        self.assertEqual(self.get()["profile"], dict(old, budget=11, spice=""))
        repeat = self.post("profile", dict(strictNoSpice=True, onboardingState="completed"))
        self.post("profile", dict(strictNoSpice=False))
        self.denied(409, self.post, "undo", dict(target=repeat["requestId"]))
        self.assertEqual(self.get()["profile"]["onboardingState"], "completed")

    def test_dropped_reply_and_deletion_prevent_replay(self):
        key = uuid.uuid4().hex
        first = self.post("meals", self.manual,key,0)
        self.assertEqual(first["revision"],1)
        self.assertTrue(self.post("meals",self.manual,key,0)["replay"])
        self.assertEqual(self.get("requests/"+key)["result"],first["result"])
        self.denied(409,self.post,"meals",dict(self.manual,priceCents=99),key,0)
        self.denied(409,self.post,"profile",dict(budget=19),key,0)
        self.denied(409,self.post,"meals",self.manual,key,1)
        meal = self.get()["meals"][0]
        self.denied(404,self.post,"meals",dict(id=meal["id"],delete=True),user=self.b)
        self.denied(404,self.get,"requests/"+key,user=self.b)
        self.post("meals",dict(id=meal["id"],delete=True))
        self.denied(409,self.post,"meals",self.manual,key,0)
        self.denied(409,self.post,"meals",self.manual,base=1)
        self.assertNotIn("清粥",str(self.get("requests/"+key)))
        self.assertEqual(self.get()["meals"],[])
        self.assertFalse(ledger.import_legacy(self.c,self.a["uid"],dict(revision=3,meals=[meal])))
        self.assertEqual(self.get()["meals"],[])
        self.assertEqual(self.post("meals",self.manual,key,0,self.b)["revision"],1)

    def test_subresources_and_lost_reply_use_committed_profile_campus(self):
        c = self.c
        for actor in ("editor", "approver"):
            c.execute("INSERT INTO menu_scopes VALUES(?, '丽湖')", (actor,))
        draft = policy.draft(c, "editor", "丽湖", 1, {"announcement":"测试公告"})
        version = policy.publish(c, "approver", draft)
        token = uuid.uuid4().hex
        c.execute("INSERT INTO sessions VALUES(?, 'a', ?)",
                  (hashlib.sha256(token.encode()).digest(), 9_999_999_999))
        key = uuid.uuid4().hex
        def send(area, body=None):
            return server.route(c, "POST" if body else "GET", "/v2/me"+area, "Bearer "+token, body or {})

        request = dict(requestId=key, base=0, data={"campus":"丽湖"})
        writes = [send("/profile", request), send("/profile", request)]
        self.assertTrue(writes[1]["replay"])
        for response in writes + [send(area) for area in ("", "/profile", "/marks", "/meals",
                                         "/feedback", "/history", "/report", "/requests/"+key)]:
            with self.subTest(resource=list(response)):
                self.assertEqual((response["campus"], response["config_version"]), ("丽湖", version))
        send("/profile", dict(requestId=uuid.uuid4().hex, base=1, data={"campus":"粤海"}))
        old = send("/requests/"+key)
        self.assertNotIn("result", old)
        self.assertEqual((old["campus"], old["config_version"], old["currentRevision"]), ("粤海", 1, 2))

    def test_reports_drilldown_feedback_undo_and_deletion(self):
        for i in range(6):
            self.post("meals",dict(self.manual,name=f"粥{i}",rating="喜欢" if i<3 else "一般"))
        liked = self.get("report",range="week",rating="喜欢",category="饭类")["report"]
        self.assertEqual((liked["count"],liked["priceCents"]),(3,3000))
        meal = liked["meals"][0]["id"]
        self.post("feedback", dict(mealId=meal,note="太油",action="以后少油",rating="喜欢",comment="少放油"))
        self.assertIn("少放油",str(self.get("feedback")))
        withdrawn = self.post("feedback", dict(mealId=meal,delete=True))
        self.assertNotIn("少放油",str(self.get()))
        self.post("undo", dict(target=withdrawn["requestId"]))
        self.assertIn("少放油",str(self.get()))
        deleted = self.post("meals",dict(id=meal,delete=True))
        self.assertEqual(self.get("report",rating="喜欢")["report"]["count"],2)
        self.assertEqual(self.get("report")["report"]["count"],5)
        self.assertNotIn("少放油",str(self.get()))
        self.post("undo",dict(target=deleted["requestId"]))
        self.post("meals",dict(id=meal,name="燕麦粥",priceCents=900,rating="一般"))
        self.assertEqual(self.get("report",range="month")["report"]["count"],6)
        self.assertEqual(self.get("report",name="燕麦")["report"]["priceCents"],900)
        self.assertEqual(self.get("report",rating="喜欢")["report"]["count"],2)

    def test_invalid_payload_never_commits(self):
        for resource,data in [("profile",dict(likes=["任意"])),("profile",dict(avoids=["花生","花生"])),
            ("profile",dict(uid=self.b["uid"])),("profile",dict(budget=True)),("profile",dict(budget=0)),
            ("meals",dict(self.manual,source="示例")),("meals",dict(self.manual,day="2025-02-29")),
            ("meals",dict(self.manual,rating="坏")),("meals",dict(self.manual,comment="a"*10000)),
            ("meals",dict(self.manual,action="只避开这道菜")),("meals",dict(self.manual,priceCents=1.2)),
            ("marks",dict(enabled=1,kind="favorite",offer="01")),("history",dict(day=self.day,ids=[],chosen="01"))]:
            self.denied(400,self.post,resource,data)
        self.denied(400,self.get,"profile",uid=self.b["uid"])
        self.assertEqual(self.get()["revision"],0)

    def test_two_concurrent_sessions_commit_exactly_once(self):
        barrier = Barrier(2)
        def submit(budget):
            with closing(server.connect(self.db)) as c:
                barrier.wait(timeout=6)
                try:
                    with c:
                        c.execute("BEGIN IMMEDIATE")
                        ledger.handle(c,self.a,"POST","/v2/me/profile",
                                      dict(requestId=uuid.uuid4().hex,base=0,data=dict(budget=budget)))
                    return 200
                except store.Problem as err:
                    return err.status
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit,[12,19])),[200,409])
        self.assertEqual(self.get()["revision"],1)

    def supply(self, item, price):
        with self.c:
            key = str(uuid.uuid4())
            body = dict(id=key,operation="核实供应",proof="合成",
                        item=dict(item,price=price,checked=self.day,period="午餐"))
            store.create(self.c,dict(name="editor",role="maintainer"),body)
            result = store.review(self.c,dict(name="approver",role="maintainer"),key,dict(ok=True,reason="合成"))
        self.assertEqual(result["result"],"已采纳")
        return result["item"]

    def test_marks_snapshots_and_history_clear_are_independent(self):
        seed = next(store.select_items(self.c,"粤海",self.day,"午餐"))
        item = self.supply(seed,10)
        _,meta = public_api.context(self.c,"粤海")
        ctx = {k:meta[k] for k in public_api.PINS}
        ctx.update(day=self.day,campus="粤海",period="午餐",revision=item["revision"])
        mark = dict(offer=item["id"],kind="favorite",enabled=True,context=ctx)
        favorite = self.post("marks",mark)
        self.assertEqual(self.get("marks")["favorites"],[item["id"]])
        self.assertEqual(self.get("report")["report"]["count"],0)
        hist = dict(day=self.day,period="午餐",ids=[item["id"]],chosen=item["id"])
        self.post("history",hist)
        clear = self.post("history",dict(delete=True))
        self.post("history",dict(hist,chosen=""))
        self.post("undo",dict(target=clear["requestId"]))
        self.assertEqual(len(self.get()["history"]),2)
        self.post("undo",dict(target=favorite["requestId"]))
        self.assertEqual(self.get()["favorites"],[])
        self.assertEqual(len(self.get()["history"]),2)
        self.post("meals",dict(offer=item["id"],context=ctx,action="只避开这道菜"))
        self.supply(item,14)
        self.denied(409,self.post,"marks",mark)
        self.assertEqual(self.get()["meals"][0]["priceCents"],1000)
        with self.c:
            self.c.execute("INSERT INTO menu_retired VALUES(?,9)", (item["id"],))
        self.assertEqual(self.get()["meals"][0]["name"],seed["name"])
        self.assertEqual(self.get(user=self.b)["meals"],[])

    def test_unpriced_unknown_and_rolling_report_boundaries(self):
        missing = {k:v for k,v in self.manual.items() if k!="priceCents"}
        row = self.post("meals",missing)["result"]
        self.assertIsNone(row["priceCents"])
        self.assertIsNone(self.get()["meals"][0]["priceCents"])
        self.post("meals",dict(self.manual,day="2026-12-15"))
        self.post("meals",dict(self.manual,day="2026-12-14"))
        self.post("meals",dict(self.manual,day="2026-11-22"))
        self.post("meals",dict(self.manual,day="2026-11-21"))
        week = self.get("report",range="last7")["report"]
        self.assertEqual((week["count"],week["priceCents"],week["unpriced"]), (2,1000,1))
        self.assertEqual(self.get("report",range="last30")["report"]["count"],4)
        self.post("meals",dict(missing,day=""))
        self.assertEqual(self.get("report",range="unknown")["report"]["count"],1)
        self.assertEqual(self.get("report",day="2026-12-14")["report"]["count"],1)
        self.assertEqual(self.get("report",range="last30")["report"]["count"],4)
        self.assertEqual(self.get("report")["report"]["count"],6)
        self.assertEqual(self.get("report")["report"]["undated"],1)
        self.assertEqual(self.get("report",note="未填原因")["report"]["count"],6)
        self.assertEqual(self.get("report")["report"]["groups"]["note"]["未填原因"],6)
