"""US08. Isolated WSGI tests for one-click meal writes and account-scoped recovery."""
from concurrent.futures import ThreadPoolExecutor
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_supply as http


class QuickReceipt(unittest.TestCase):
    setUp = http.Supply.setUp
    call = http.Supply.call
    request = http.Supply.request
    submit = http.Supply.submit
    review = http.Supply.review
    approve = http.Supply.approve
    select = http.Supply.select
    ctx = http.Supply.ctx

    def read(self, resource="", actor="student", expect=200, **query):
        path = "/v2/me"+("/"+resource if resource else "")
        return self.call(path, actor, expect=expect, **query)

    def post(self, resource, data, actor="student", expect=200):
        before = self.read(actor=actor)["revision"]
        body = dict(requestId=uuid4().hex, base=before, data=data)
        result = self.call("/v2/me/"+resource, actor, body, expect)
        self.assertEqual(self.read(actor=actor)["revision"], before + int(expect == 200))
        return result

    def manual(self, **extra):
        return dict(source="手填", day=self.scope["day"], period="午餐", name="演练餐") | extra

    def selected(self, row):
        return dict(offer=row["id"], context=self.ctx(row))

    def test_active_paste_preserves_origin_across_edits_deletion_and_undo(self):
        original = self.manual(source="粘贴", name="  合成清粥  ", day="2026-12-20")
        created = self.post("meals", original)["result"]
        key = created["id"]
        self.assertEqual((created["source"], created["name"], created["offer"]), ("粘贴","合成清粥",""))
        self.assertIsNone(created["priceCents"])
        edit = self.post("meals", dict(id=key, name="合成蔬菜粥", period="晚餐", priceCents=0))
        after = edit["result"]
        self.assertEqual((after["source"],after["day"],after["period"],after["priceCents"]),
                         ("粘贴","2026-12-20","晚餐",0))
        self.assertEqual(self.read("report", source="粘贴")["report"]["unpriced"], 0)
        self.post("meals", dict(id=key, source="手填"), expect=400)
        self.post("undo", dict(target=edit["requestId"]))
        restored = self.read("meals")["meals"][0]
        self.assertEqual({k:restored[k] for k in created}, created)
        removal = self.post("meals", dict(id=key,delete=True))
        self.assertEqual(self.read("report", source="粘贴")["report"]["count"], 0)
        self.post("undo", dict(target=removal["requestId"]))
        report = self.read("report",source="粘贴")["report"]
        self.assertEqual((report["count"],report["unpriced"],report["meals"][0]["id"]), (1,1,key))
        self.assertEqual(report["groups"]["source"], {"粘贴":1})

    def test_lost_reply_and_another_device_write_locate_exact_live_meal(self):
        row = self.approve()
        payload = dict(requestId=uuid4().hex, base=0, data=self.selected(row))
        path = "/v2/me/meals"
        lookup = "requests/"+payload["requestId"]
        self.read(lookup, expect=404)
        api = self.api
        def lost_reply(env, start):
            def drop(status, headers):
                self.assertTrue(status.startswith("200"))
                raise TimeoutError()
            return api(env, drop)
        with patch.object(self, "api", lost_reply), self.assertRaises(TimeoutError):
            self.call(path, "student", payload)
        receipt = self.read(lookup)
        key = receipt["result"]["id"]
        self.assertEqual((receipt["currentRevision"], receipt["revision"]), (1,1))
        self.assertEqual(self.call(path, "student", payload)["result"]["id"], key)
        self.assertEqual(len(self.read("meals")["meals"]), 1)
        second = self.post("meals", payload["data"])["result"]["id"]
        self.assertNotEqual(key, second)
        late = self.read(lookup)
        self.assertEqual((late["revision"],late["currentRevision"]), (1,2))
        self.assertNotIn("result", late)
        self.assertNotIn(row["name"], str(late))
        self.assertEqual(late.get("liveMealId"), key)
        self.call(path, "student", payload, 409)
        for actor in ("other","editor"):
            self.read(lookup, actor, 404)
        self.read(lookup, "", 401)
        removed = self.post("meals", dict(id=key, delete=True))
        self.assertNotIn("liveMealId", self.read(lookup))
        self.assertNotIn(key, str(self.read(lookup)))
        self.assertEqual([m["id"] for m in self.read()["meals"]], [second])
        self.post("undo", dict(target=removed["requestId"]))
        self.assertEqual(self.read(lookup).get("liveMealId"), key)
        self.post("undo", dict(target=payload["requestId"]), expect=409)

    def test_same_request_key_different_actors_never_cross_reference(self):
        request = dict(requestId=uuid4().hex, base=0, data=self.manual())
        keys = {}
        for actor in ("student","other"):
            keys[actor] = self.call("/v2/me/meals",actor,request)["result"]["id"]
            self.post("profile",dict(budget=17),actor)
        self.assertNotEqual(keys["student"], keys["other"])
        lookup = "requests/"+request["requestId"]
        for actor, key in keys.items():
            self.assertEqual(self.read(lookup, actor).get("liveMealId"), key)
        self.post("undo",dict(target=request["requestId"]))
        self.assertNotIn("liveMealId", self.read(lookup))
        self.assertEqual(self.read(lookup, "other").get("liveMealId"), keys["other"])
        self.post("meals", self.manual())
        self.assertNotIn("liveMealId", self.read(lookup))

    def test_selected_history_and_marks_are_not_consumption_one_write_is_enough(self):
        row = self.approve()
        data = self.selected(row)
        self.assertEqual(self.select("student")[0]["id"], row["id"])
        confirm = dict(data["context"], action="confirm", offer=row["id"])
        self.call("/v2/selection", "student", confirm)
        self.assertEqual(self.read()["revision"], 0)
        history = dict(day=self.scope["day"], period="午餐", ids=[row["id"]], chosen="")
        self.post("history", history)
        chosen = self.post("history", dict(history, chosen=row["id"], context=data["context"]))
        self.assertCountEqual([h["chosen"] for h in self.read("history")["history"]], ["",row["id"]])
        for kind in ("favorite", "blocked"):
            self.post("marks", dict(data, kind=kind, enabled=True))
        self.assertEqual(self.read("report")["report"]["count"], 0)
        self.assertEqual(self.read("feedback")["feedback"], [])
        self.post("meals", data, expect=409)
        for kind in ("favorite", "blocked"):
            self.post("marks", dict(kind=kind, offer=row["id"], enabled=False))
        self.assertNotIn("liveMealId", self.read("requests/"+chosen["requestId"]))
        before = self.read()["revision"]
        receipt = self.post("meals", data)
        self.assertFalse(receipt["replay"])
        self.assertEqual(receipt["revision"], before+1)
        self.assertNotIn("next", receipt)
        self.assertNotIn("after", receipt)
        meal = receipt["result"]
        self.assertTrue(meal["id"])
        self.assertEqual((meal["offer"],meal["priceCents"],meal["source"]), (row["id"],1000,"推荐"))
        for k in ("rating","note","comment","action"):
            self.assertEqual(meal[k], "")
        state = self.read()
        self.assertEqual([m["id"] for m in state["meals"]], [meal["id"]])
        self.assertEqual((state["favorites"], state["blocked"]), ([],[]))
        self.assertEqual(self.read("feedback")["feedback"], [])
        self.assertEqual(self.read("report")["report"]["count"], 1)
        self.post("undo", dict(target=receipt["requestId"]))
        self.assertEqual(self.read("report")["report"]["count"], 0)
        self.assertEqual(len(self.read("history")["history"]), 2)

    def test_stale_price_confirmation_immutable_receipt_and_old_offer_expiry(self):
        row = self.approve(price=10.01, spec="小份")
        data = self.selected(row)
        meal = self.post("meals", data)["result"]
        key = meal["id"]
        updated = self.approve("价格变更", row, price=11.09)
        late = self.post("meals", data, expect=409)
        self.assertEqual(late["error"], "changed")
        for edit in (dict(name="另一份"), dict(priceCents=1109), dict(source="粘贴"),
                     dict(day="2026-12-19"), dict(period="早餐"), dict(location="别窗"), dict(spec="大份")):
            self.post("meals", dict(id=key, **edit), expect=400)
        second = self.post("meals", self.selected(updated))["result"]
        self.assertEqual((second["priceCents"], second["spec"]), (1109,"小份"))
        edit = self.post("meals", dict(id=key, rating="喜欢", note="太油"))
        self.assertEqual(edit["result"]["priceCents"], 1001)
        self.post("undo", dict(target=edit["requestId"]))
        self.time.return_value = updated["expiresAt"]
        self.post("meals", self.selected(updated), expect=409)
        self.assertEqual(self.read("report")["report"]["priceCents"], 2110)
        stored = next(m for m in self.read("meals")["meals"] if m["id"] == key)
        self.assertEqual({k:stored[k] for k in meal}, meal)

    def test_concurrent_identical_write_once_and_reuse_rejected(self):
        row = self.approve()
        path = "/v2/me/meals"
        body = dict(requestId=uuid4().hex, base=0, data=self.selected(row))
        barrier = threading.Barrier(2)
        def double_click(_):
            barrier.wait(timeout=5)
            return self.call(path, "student", body)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b = pool.map(double_click, range(2))
        self.assertCountEqual([a["replay"], b["replay"]], [False,True])
        self.assertEqual(a["result"]["id"], b["result"]["id"])
        self.assertEqual((a["revision"], b["revision"]), (1,1))
        self.assertEqual(len(self.read()["meals"]), 1)
        self.assertEqual(self.call(path, "student", dict(body,data=self.manual()),409)["error"], "request_id_reused")
        self.assertEqual(self.call(path, "student", dict(body,requestId=uuid4().hex),409)["error"], "changed")
        self.call(path, "", body, 401)
        self.call(path, "other", dict(body,uid="student"), 403)
        self.assertEqual(self.read(actor="other")["revision"], 0)
        self.assertEqual(len(self.read()["meals"]), 1)

    def test_real_session_relogin_delete_feedback_cascade_and_recompute(self):
        auth = dict(user="sample_"+uuid4().hex[:8],password=uuid4().hex)
        actor = "sample"
        def login(endpoint):
            self.auth[actor] = "Bearer " + self.call(endpoint,body=auth)["token"]
        login("/v1/register")
        first = self.approve(name="合成甲", price=10)
        second = self.approve(name="合成乙", price=11, tags=["少油"])
        self.assertEqual(self.select(actor)[0]["id"],first["id"])
        saved = self.post("meals",self.selected(first),actor)
        key = saved["result"]["id"]
        self.assertEqual(self.select(actor)[0]["id"],second["id"])
        feedback = self.post("feedback",dict(mealId=key,action="以后少油",comment="演练反馈"),actor)
        self.assertEqual(self.select(actor)[0]["score"],6)
        self.post("undo",dict(target=saved["requestId"]),actor,409)
        self.call("/v1/logout",actor,{})
        self.read(actor=actor,expect=401)
        login("/v1/login")
        self.assertEqual(self.read(actor=actor)["meals"][0]["id"], key)
        self.assertEqual(self.read("report",actor)["report"]["feedback"],1)
        self.post("feedback",dict(mealId=key,delete=True),actor)
        self.assertEqual(self.read("feedback",actor)["feedback"],[])
        self.assertEqual(self.select(actor)[0]["score"],0)
        self.post("undo",dict(target=feedback["requestId"]),actor,409)
        self.post("feedback",dict(mealId=key,action="以后少油"),actor)
        self.post("meals",dict(id=key,delete=True),actor)
        self.call("/v1/logout",actor,{})
        login("/v1/login")
        self.assertEqual(self.read("report",actor)["report"]["count"],0)
        self.assertEqual(self.read("feedback",actor)["feedback"],[])
        self.assertNotIn("liveMealId", self.read("requests/"+saved["requestId"],actor))
        self.assertEqual(self.select(actor)[0]["id"], first["id"])
        self.assertTrue(all(not m["factors"] for m in self.select(actor)))

    def test_manual_source_compatibility_and_paste_input_rejection(self):
        for source in ("手填", "手动录入"):
            result = self.post("meals", self.manual(source=source))["result"]
            self.assertEqual(result["source"], "手填")
        for invalid in [dict(name=" "), dict(name="合成\n多行"), dict(name="菜"*101),
                        dict(source="推荐"), dict(source="订单"), dict(source="截图"),
                        dict(offer=uuid4().hex), dict(context={}), dict(clipboard="非菜名数据"),
                        dict(day="2026-12-22"), dict(period="其他"), dict(priceCents=-1)]:
            self.post("meals", self.manual(source="粘贴") | invalid, expect=400)
        self.assertEqual(self.read("report", source="手填")["report"]["count"], 2)
        self.assertEqual(self.read("report", source="粘贴")["report"]["count"], 0)
