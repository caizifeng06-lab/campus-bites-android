"""Only the disposable approved menu is used here. No model, network or paid calls."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_support import NOON, server, policy
from test_ranking import SCOPE, seed, uid
import meal_tools as tools
from catalog_store import Problem


class MealTools(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        clock = patch.object(policy, "now", return_value=NOON)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        path = Path(folder.name) / "isolated.sqlite"
        server.initialize(path)
        self.conn = server.connect(path)
        self.addCleanup(self.conn.close)
        policy.install(self.conn)
        seed(self.conn)
        self.conn.execute("UPDATE menu_checks SET cents=950 WHERE offer_id=?", (uid(1),))
        self.conn.commit()
        self.ctx = dict(scope=dict(SCOPE, budgetCents=1800), offers={})
        self.user = {"uid": "rankauthor"}

    def call(self, name="search_meals", **args):
        before = self.conn.total_changes
        model, phone = tools.execute(self.conn, self.user, name, args, self.ctx)
        self.assertEqual(before, self.conn.total_changes)
        self.assertEqual(len(phone["items"]), model["count"])
        for m, p in zip(model["items"], phone["items"], strict=True):
            self.assertEqual(set(m), {"handle","tags","priceCents"})
            self.assertEqual(m["handle"], p["handle"])
            self.assertEqual(m["priceCents"], p["priceCents"])
            self.assertIs(type(m["priceCents"]), int)
            self.assertTrue(p["id"] and p["name"] and p["place"])
            self.assertEqual("供应", p["status"])
            self.assertTrue({"revision", "spec", "media", "stall", "source", "checked"} <= p.keys())
            self.assertNotIn(p["id"], json.dumps(model, ensure_ascii=False))
            self.assertNotIn(p["name"], json.dumps(model, ensure_ascii=False))
        self.assertNotIn("rankauthor", json.dumps(model))
        self.assertNotIn("effective", phone)
        return model, phone

    def test_round_trip_search_compare_prepare_without_writes(self):
        self.conn.execute("PRAGMA query_only=ON")
        model, phone = self.call(limit=5)
        self.assertEqual(5, model["count"])
        self.assertTrue({"catalog_version","config_version","media_version"} <= phone["scope"].keys())
        pair = [r["handle"] for r in model["items"][:2]]
        compared, cards = self.call("compare_meals", handles=pair)
        a,b = cards["items"]
        self.assertEqual(a["priceCents"]-b["priceCents"], compared["differenceCents"])
        self.assertEqual([a["id"],b["id"]], [r["id"] for r in phone["items"][:2]])
        for tool,action in (("check_offer",None),("prepare_favorite","favorite"),("prepare_meal","meal")):
            self.ctx["text"] = "帮我收藏第一道" if action=="favorite" else "记下第一道"
            model, result = self.call(tool,handle=pair[0])
            self.assertEqual(a["id"],result["items"][0]["id"])
            self.assertEqual(action,result.get("action"))
        _,places = self.call("list_places",limit=5)
        self.assertEqual(["一食堂"], [r["place"] for r in places["items"]])

    def test_limits_and_ambiguity(self):
        for args in ({"limit":0},{"limit":True},{"limit":6},{"budgetCents":951.0},
                     {"budget":19},{"budgetCents":1801},{"strict":False},{"yesterday":1},
                     {"avoid":["花生","花生"]},{"softLikes":["无来源标签"]},{"keyword":" "},
                     {"keyword":"a"*31},{"exclude":[]},{"campus":"其他"},{"user":"x"}):
            with self.subTest(args=args), self.assertRaises(Problem):
                self.call(**args)
        self.assertEqual({},self.ctx["offers"])
        model,_ = self.call()
        ref = model["items"][0]["handle"]
        for name,args in (("prepare_meal",{}),("prepare_favorite",{"handle":uid(1)}),
                          ("compare_meals",{"handles":[ref,ref]}),("check_offer",{"handle":"m99"}),
                          ("check_offer",{"handle":"第一份"}),("submit",{"handle":ref})):
            with self.subTest(name=name), self.assertRaises(Problem):
                self.call(name,**args)
        self.user = {"uid":"rankreviewer"}
        with self.assertRaises(Problem):
            self.call("prepare_meal",handle=ref)

    def test_prepare_is_bound_to_explicit_action_and_exact_position(self):
        self.conn.execute("PRAGMA query_only=ON")
        _,phone = self.call()
        for text,action,index in (("不要花生，帮我收藏第一道","favorite",0),
                                  ("请把第１份加入收藏","favorite",0),
                                  ("推荐三份午饭并记下第二道","meal",1),
                                  ("记下第二道","meal",1),("第二个帮我记餐","meal",1)):
            with self.subTest(text=text):
                self.ctx["text"] = text
                tool = "prepare_"+action
                _,draft = self.call(tool,handle=phone["items"][index]["handle"])
                self.assertEqual(phone["items"][index]["id"],draft["items"][0]["id"])
                with self.assertRaises(Problem) as bad:
                    self.call(tool,handle=phone["items"][1-index]["handle"])
                self.assertEqual("need_clarification",bad.exception.body["error"])
                with self.assertRaises(Problem):
                    other = "prepare_favorite" if action=="meal" else "prepare_meal"
                    self.call(other,handle=phone["items"][index]["handle"])

    def test_ambiguous_or_negated_action_never_prepares(self):
        _,phone = self.call()
        for text in (None,"", "帮我收藏", "收藏一个", "收藏第一道和第二道", "别帮我收藏第一道",
                     "我没吃过，记下第一道", "收藏第一道吗", "记下第一道？", "不要记餐，记下第一道",
                     "第一道还是第二道，收藏第一道","取消收藏第一道","如果有货，收藏第一道",
                     "记下第一道，帮我收藏第一道", "收藏第一道，但是别保存", "收藏第一道，等等",
                     "不要，收藏第一道", "不是说要，记下第一道", "不要换菜并收藏第一道"):
            self.ctx["text"] = text
            for name in ("prepare_favorite","prepare_meal"):
                with self.subTest(name=name,text=text), self.assertRaises(Problem):
                    self.call(name,handle=phone["items"][0]["handle"])
        self.ctx["text"] = "收藏番茄滑蛋饭"
        _,phone = self.call(keyword="番茄滑蛋饭")
        self.call("prepare_favorite",handle=phone["items"][0]["handle"])
        self.ctx["text"] = "收藏番茄"
        with self.assertRaises(Problem):
            self.call("prepare_favorite",handle=phone["items"][0]["handle"])

    def test_scope_schema_and_stale_context(self):
        with self.assertRaises(Problem):
            self.call(strict=True,softLikes=["香辣"])
        with self.assertRaises(Problem):
            self.call(softLikes=["香辣","不辣"])
        self.ctx["scope"] = dict(SCOPE,budget=15,skipped=[uid(1)],light=True,exclude=["花生"])
        model,result = self.call()
        self.assertEqual([uid(2)],[r["id"] for r in result["items"]])
        self.assertEqual(1500,result["scope"]["budgetCents"])
        for flag in ("strict","yesterday"):
            self.assertIs(result["scope"][flag],False)
        result["scope"]["exclude"].clear()
        self.assertEqual(["花生"],self.ctx["scope"]["exclude"])
        ref = model["items"][0]["handle"]
        self.ctx["scope"]["catalog_version"] += 1
        with self.assertRaises(Problem) as e:
            self.call("check_offer",handle=ref)
        self.assertEqual(409,e.exception.status)
        self.ctx["scope"]["catalog_version"] -= 1
        self.now.return_value += 86400
        with self.assertRaises(Problem) as e:
            self.call("search_meals")
        self.assertEqual(409,e.exception.status)

    def test_exact_money_tightening_and_no_fallback(self):
        for cents,n in ((951,1),(950,1),(949,0)):
            model,phone = self.call(budgetCents=cents,light=True)
            self.assertEqual(n,model["count"])
            self.assertEqual(cents,phone["scope"]["budgetCents"])
            self.assertNotIn("budget",phone["scope"])
        with self.assertRaises(Problem):
            self.call(budgetCents=950)
        self.assertFalse(self.call()[0]["items"])

    def test_profile_budget_avoidance_unknowns_and_keyword_past_first_page(self):
        self.conn.execute("INSERT INTO ledger_heads(uid,revision) VALUES('rankauthor',1)")
        self.conn.execute("INSERT INTO profiles(uid,field,value) VALUES('rankauthor','avoids',?)",
                          (json.dumps(["花生"]),))
        self.conn.execute("INSERT INTO profiles(uid,field,value) VALUES('rankauthor','budgetCents','1600')")
        self.ctx["scope"] = dict(SCOPE)
        with self.assertRaises(Problem):
            self.call(budgetCents=1601)
        _,phone = self.call(limit=5,softLikes=["家常"],avoid=["鸡蛋"],yesterday=True)
        self.assertEqual({uid(2),uid(5),uid(7)}, {r["id"] for r in phone["items"]})
        self.assertTrue(phone["scope"]["yesterday"])
        self.assertEqual(["家常"],phone["scope"]["softLikes"])
        self.assertEqual([],self.call(keyword="番茄")[0]["items"])
        self.ctx = dict(scope=dict(SCOPE,budgetCents=1800),offers={})
        self.assertEqual(uid(6),self.call(keyword="鲈鱼")[1]["items"][0]["id"])

    def test_same_window_alternative_and_stale_reference(self):
        model,_ = self.call(keyword="番茄")
        ref = model["items"][0]["handle"]
        _,phone = self.call("find_alternatives",handle=ref,limit=5)
        self.assertEqual(uid(2),phone["items"][0]["id"])
        self.assertNotIn(uid(1),[r["id"] for r in phone["items"]])
        self.conn.execute("UPDATE menu_checks SET status='售罄' WHERE offer_id=?",(uid(1),))
        for name in ("prepare_meal","check_offer","prepare_favorite"):
            with self.assertRaises(Problem) as err:
                self.call(name,handle=ref)
            self.assertEqual(409,err.exception.status)
