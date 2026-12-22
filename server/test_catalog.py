"""Exercise the WSGI endpoints with separate identities and temporary SQLite files."""
import io
import json
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

import server
from test_support import fixture, migrate, assert_unrated_view
from test_public import get
import catalog_store as store


def uid():
    return str(uuid.uuid4())


class ImportTest(unittest.TestCase):
    def test_upgrade_keys_transactionally(self):
        with closing(server.connect(":memory:")) as c:
            c.executescript(server.SCHEMA+store.SCHEMA.replace(
                "PRIMARY KEY(offer_id,day,period,epoch)","PRIMARY KEY(offer_id,day,period)"))
            with self.assertRaises(RuntimeError), c:
                c.execute("BEGIN IMMEDIATE")
                store.migrate_epochs(c)
                raise RuntimeError("simulate migration interruption")
            pk=lambda:[row[1] for row in c.execute("PRAGMA table_info(menu_checks)") if row[5]]
            self.assertEqual(pk(),["offer_id","day","period"])
            with c:
                c.execute("BEGIN IMMEDIATE")
                store.migrate_epochs(c)
                store.migrate_epochs(c)
            self.assertEqual(pk(),["offer_id","day","period","epoch"])

    def test_idempotent_import_new_source_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "original.sqlite3"
            with closing(server.connect(db)) as c, c:
                c.executescript(server.SCHEMA)
                c.execute("""INSERT INTO users(name,uid,salt,password_hash,role,snapshot)
                             VALUES('saved','uid',X'00',X'00','student','existing')""")
            fixture(self, db)
            migrate.run(db)
            rows = migrate.rows()
            first = rows[0]
            changed = dict(first, price=11, url="https://example.org/updated", id=uid())
            revised = [changed] + rows[1:]
            with closing(server.connect(db)) as c:
                count = lambda: c.execute("SELECT count(*) FROM menu_offers").fetchone()[0]
                self.assertEqual(c.execute("SELECT snapshot FROM users").fetchone()[0], "existing")
                self.assertEqual((count(), store.current(c)), (545, 1))
                with self.assertRaises(RuntimeError), c:
                    self.assertEqual(migrate.load(c, revised)["version"], 2)
                    raise RuntimeError("simulated rollback")
                self.assertEqual((count(), store.current(c)), (545, 1))
                with c:
                    self.assertEqual(migrate.load(c, revised)["version"], 2)
                    self.assertEqual(migrate.load(c, revised)["version"], 2)
                self.assertEqual(count(), 545)
                aliases = c.execute("SELECT legacy FROM menu_ids WHERE offer_id=?", (first["id"],))
                self.assertEqual({r[0] for r in aliases}, {changed["id"], first["id"]})
                updated = next(store.select_items(c, first["campus"], "2026-12-21", "午餐", first["id"]))
                self.assertEqual((updated["price"], updated["url"]), (11, changed["url"]))
                self.assertEqual(updated["id"], first["id"])
                public = get(self,server.application(db),"/v1/menus",limit=1)
                self.assertEqual(public["total"], 545)
                self.assertEqual(public["items"][0]["id"], updated["id"])
                self.assertEqual(public["items"][0]["priceCents"],1100)


class CatalogTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "campus.sqlite3"
        fixture(self,self.db)
        self.app = server.application(self.db)
        self.auth = {}
        # These tests exercise token lookup. Registration and scrypt are covered in test_sync.
        with closing(server.connect(self.db)) as c, c:
            for name, campus in (("student", ""), ("peer", ""), ("manager", "粤海"), ("outside", "丽湖")):
                token = uid()
                self.auth[name] = "Bearer " + token
                c.execute("""INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,X'00',X'00',?)""",
                          (name, uid(), "maintainer" if campus else "student"))
                if campus:
                    c.execute("INSERT INTO menu_scopes VALUES (?,?)", (name, campus))
                c.execute("INSERT INTO sessions VALUES (?,?,?)",
                          (server.hashlib.sha256(token.encode()).digest(), name, 9_999_999_999))

    def send(self, path, actor="", body=None, expected=200, query=""):
        raw = b"" if body is None else json.dumps(body).encode()
        env = {"REQUEST_METHOD": "GET" if body is None else "POST", "PATH_INFO": "/v1/" + path,
               "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json",
               "wsgi.input": io.BytesIO(raw), "QUERY_STRING": query,
               "HTTP_AUTHORIZATION": self.auth[actor] if actor else ""}
        setup_testing_defaults(env)
        statuses = []
        obj = json.loads(b"".join(self.app(env, lambda status, headers: statuses.append(int(status[:3])))))
        self.assertEqual(statuses, [expected], obj.get("error"))
        return obj

    def page(self, period="午餐", day=None, campus="粤海"):
        return self.send("catalog", query=urlencode(dict(period=period, day=day or "2026-12-21", campus=campus)))

    def item(self, row, **kwargs):
        return next(i for i in self.page(**kwargs)["items"] if i["id"] == row["id"])

    def proposal(self, op="新增", item=None, **updates):
        values = dict(item or dict(id=uid(), name="蔬菜饭", campus="粤海", place="测试食堂", stall="01号",
                                   price=12, kind="校内", revision=0))
        values.update(checked="2026-12-21", period="午餐")
        values.update(updates)
        return dict(operation=op, item=values, id=uid(), proof="当日午餐窗口价目牌与配料表")

    def submit(self, proposal, actor="student", expected=200):
        return self.send("changes", actor, proposal, expected)

    def decide(self, change, actor="manager", ok=True, expected=200):
        return self.send("changes/" + change["id"] + "/review", actor,
                         dict(ok=ok, reason="与现场记录核对"), expected)

    def accept(self, *args, **kwargs):
        result = self.decide(self.submit(self.proposal(*args, **kwargs)))
        self.assertEqual(result["result"], "已采纳")
        return result["item"]

    def test_seed_counts_and_strict_validation(self):
        self.assertEqual(len(self.page()["items"]), 270)
        self.assertEqual(len(self.page(campus="丽湖")["items"]), 55)
        self.send("catalog", query="day=today", expected=400)
        for extra in (dict(price=None), dict(price=2.333), dict(kind="周边"),
                      dict(knownFree=["随意"]), dict(tags=[{}]), dict(checked="1900-01-01")):
            self.submit(self.proposal(**extra), expected=409 if "checked" in extra else 400)
        self.submit(self.proposal("窗口关闭", stall="3-4窗口"), expected=400)
        self.assertEqual(self.page()["version"], 1)

    def test_authority_idempotency_and_rejection(self):
        proposal = self.proposal()
        proposal.update(author="manager", result="已采纳", reviewer="manager")
        self.submit(proposal, actor="", expected=401)
        pending = self.submit(proposal)
        self.assertEqual(pending["author"], "学生")
        self.assertTrue(self.send("changes","student")["items"][0]["mine"])
        self.assertTrue(self.send("changes","manager")["items"][0]["canReview"])
        self.assertFalse(self.send("changes","student")["items"][0]["canReview"])
        self.assertEqual(pending["result"], "待审核")
        self.assertEqual(self.submit(proposal), pending)
        self.submit(dict(proposal, proof="changed"), expected=409)
        for other in ("outside", "peer"):
            self.assertEqual(self.send("changes", other)["items"], [])
            self.send("changes/" + pending["id"], other, expected=404)
        for other in ("student", "outside"):
            self.decide(pending, actor=other, expected=403)
        own = self.submit(self.proposal(), actor="manager")
        self.decide(own, expected=403)
        denied = self.decide(pending, ok=False)
        self.assertEqual(denied["result"], "已驳回")
        self.assertEqual(self.decide(pending, ok=False), denied)
        self.decide(pending, expected=409)
        self.assertEqual(self.send("changes/" + pending["id"], "student"), denied)
        self.assertEqual(self.page()["version"], 1)

    def test_food_evidence_is_meal_specific_and_not_reused(self):
        seed = self.page()["items"][0]
        self.assertEqual(seed["status"], "待核实")
        request = self.proposal("核实供应", seed, price=13, tags=["清淡"], knownFree=["花生"])
        pending = self.submit(request)
        self.assertEqual(self.item(seed), seed)
        accepted = self.decide(pending)
        assert_unrated_view(self,seed,accepted["old"])
        self.assertEqual(self.decide(pending), accepted)
        lunch = self.item(seed)
        assert_unrated_view(self,lunch,accepted["item"])
        self.assertGreater(lunch["verifiedAt"], 0)
        self.assertEqual(lunch["knownFree"], ["花生"])
        for other in (self.item(seed, period="晚餐"), self.item(seed, day="2000-01-01")):
            self.assertEqual((other["status"], other["knownFree"]), ("待核实", []))
        updated = self.accept("价格变更", lunch, price=14, knownFree=[])
        self.assertEqual((updated["id"], updated["price"], updated["knownFree"]), (seed["id"], 14, []))
        paused = self.accept("暂停供应", updated)
        self.assertEqual((paused["status"], paused["knownFree"]), ("暂停供应", []))
        self.assertEqual(self.accept("重新供应", paused, price=12)["status"], "供应")

    def test_window_closure_and_stale_new_submission(self):
        offer = self.accept()
        second = self.accept(name="汤面")
        pending = self.submit(self.proposal(name="炒饭"))
        paused = self.accept("窗口暂停", offer)
        closed = self.accept("窗口关闭", paused)
        self.assertEqual(self.item(second)["status"], "窗口关闭")
        self.assertEqual(self.item(second, period="早餐")["status"], "窗口关闭")
        failure = self.submit(self.proposal(name="米粉", stall=" ０１号 "), expected=409)
        self.assertEqual(failure["error"], "window_closed")
        self.assertEqual(self.accept(place="另一食堂")["status"], "供应")
        self.assertEqual(self.accept("窗口复业", closed)["status"], "待核实")
        self.assertEqual(self.item(second)["status"], "待核实")
        self.assertEqual(self.decide(pending)["result"], "版本冲突")
        self.assertEqual(self.accept("核实供应", self.item(second), price=8)["status"], "供应")
        with closing(server.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM menu_checks WHERE offer_id=?",
                                       (second["id"],)).fetchone()[0],2)

    def test_supply_proof_and_expiry_do_not_replace_reference(self):
        original = next(i for i in self.page()["items"] if i["price"] is not None)
        lunch = self.accept("核实供应", original, price=11)
        self.assertEqual(lunch.get("supplyState"), "verified")
        self.assertEqual(lunch["referencePriceCents"], original["priceCents"])
        self.assertEqual(lunch["supplySource"], "维护者复核")
        self.assertNotIn("价目牌", lunch["supplySource"])
        self.assertEqual((lunch["lastVerifiedAt"], lunch["lastExpiresAt"]),
                         (lunch["verifiedAt"], lunch["expiresAt"]))
        self.time.return_value = lunch["expiresAt"]
        expired = self.item(original)
        self.assertEqual((expired["supplyState"], expired["status"]), ("expired", "待核实"))
        self.assertEqual((expired["lastVerifiedAt"], expired["lastExpiresAt"]),
                         (lunch["verifiedAt"], lunch["expiresAt"]))
        self.assertEqual((expired["priceCents"], expired["verifiedAt"]), (original["priceCents"], 0))
        self.assertEqual(self.item(original, period="晚餐")["supplyState"], "pending")

    def test_different_windows_and_crossed_evidence_fail_closed(self):
        one, two = self.accept(), self.accept(stall="02号")
        other = self.accept(place="另一食堂")
        self.assertEqual(one["placeId"], two["placeId"])
        self.assertNotEqual(one["placeId"], other["placeId"])
        self.assertNotEqual(one["windowId"], two["windowId"])
        self.assertNotEqual(one["windowId"], other["windowId"])
        with closing(server.connect(self.db)) as c, c:
            c.execute("""UPDATE menu_checks SET evidence_id=(
                SELECT evidence_id FROM menu_checks WHERE offer_id=?) WHERE offer_id=?""", (other["id"], one["id"]))
            c.execute("UPDATE menu_checks SET cents=NULL WHERE offer_id=?", (two["id"],))
        for row in (one, two):
            projected = self.item(row)
            self.assertEqual(projected["status"], "待核实")
            self.assertEqual(projected["supplyState"], "conflict")
            self.assertIsNone(projected["priceCents"])
        self.assertEqual(self.item(other)["supplyState"], "verified")

    def test_concurrent_reviews_commit_only_once(self):
        offer = self.accept()
        pending = [self.submit(self.proposal("价格变更", offer, price=p)) for p in (10, 15)]
        before = self.page()["version"]
        barrier = threading.Barrier(2)

        def decide(change):
            barrier.wait(timeout=5)
            return self.decide(change)

        with ThreadPoolExecutor(2) as workers:
            results = list(workers.map(decide, pending))
        self.assertCountEqual([r["result"] for r in results], ["版本冲突", "已采纳"])
        self.assertEqual(self.page()["version"], before + 1)
        assert_unrated_view(self,self.item(offer),next(r["item"] for r in results if r["result"] == "已采纳"))
        self.submit(self.proposal("价格变更", offer, price=9), expected=409)

    def test_reference_is_independent_of_supply(self):
        nearby=self.send("menus",query=urlencode(dict(kind="周边",campus="粤海",limit=1)))["items"][0]
        req=self.proposal("周边纠错",nearby,price=17)
        pending=self.submit(req)
        self.assertEqual(self.submit(req),pending)
        self.decide(pending,actor="outside",expected=403)
        unchanged=self.send("menus",query=urlencode(dict(kind="周边",campus="粤海",limit=1)))["items"][0]
        self.assertEqual(nearby,unchanged)
        result=self.decide(pending)
        changed=self.send("menus",query=urlencode(dict(kind="周边",campus="粤海",limit=1)))["items"][0]
        self.assertEqual((changed["priceCents"],changed["id"],changed["status"]),(1700,nearby["id"],"待核实"))
        assert_unrated_view(self,nearby,result["old"])
        self.assertEqual(self.decide(pending),result)
        self.assertFalse(any(i["id"]==nearby["id"] for i in self.page()["items"]))
        self.submit(self.proposal("周边纠错",nearby,price=18),expected=409)
        self.submit(self.proposal("周边纠错",self.page()["items"][0]),expected=400)

    def test_pending_review_after_meal_and_role_revocation(self):
        pending=self.submit(self.proposal())
        self.time.return_value+=6*3600
        self.assertEqual(self.decide(pending)["result"],"版本冲突")
        self.assertEqual(self.page()["version"],1)
        self.time.return_value-=6*3600
        pending=self.submit(self.proposal())
        with closing(server.connect(self.db)) as c,c:
            c.execute("DELETE FROM menu_scopes WHERE owner='manager'")
        self.decide(pending,expected=403)
        self.assertEqual(self.page()["version"],1)
