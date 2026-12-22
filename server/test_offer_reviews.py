"""US26. Stable offer ratings and the US25 schema transition in isolated databases."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import sqlite3
import threading

import catalog_store as store
import reviews
import server
import test_ranking as ranking_fixture
from test_reviews import ReviewFixture, uid

# Exact layout released for place reviews before the offer target was added.
OLD_TABLE = """
CREATE TABLE reviews (
    id TEXT PRIMARY KEY, author TEXT NOT NULL REFERENCES users(uid),
    place_id TEXT NOT NULL REFERENCES menu_places,
    stars INTEGER CHECK(stars BETWEEN 1 AND 5), tags TEXT NOT NULL, comment TEXT NOT NULL,
    self_reported INTEGER NOT NULL, status TEXT NOT NULL
        CHECK(status IN ('visible','pending','withdrawn','hidden','appealed')),
    revision INTEGER NOT NULL, at INTEGER NOT NULL, created INTEGER NOT NULL,
    updated INTEGER NOT NULL, reason TEXT NOT NULL, appeal TEXT NOT NULL DEFAULT '',
    moderator TEXT REFERENCES users(uid), withdrawn INTEGER,
    UNIQUE(author,place_id)
);
CREATE INDEX reviews_place ON reviews(place_id,status,updated);
"""


class OfferReviews(ReviewFixture):
    def setUp(self):
        super().setUp()
        self.offer_root = self.root+"offer/"
        with self.c:
            self.first,self.second,*_ = ranking_fixture.seed(self.c)
            self.orig = next(store.select_items(self.c,"粤海","2026-12-21","午餐",self.first))
            self.place = self.orig["placeId"]
            self.place_path = self.root+"place/"+self.place
            self.path = self.offer_root+self.first
            self.window = self.historical(stall="另一个窗口")
            self.size = self.historical(spec="大份")
            self.other = self.historical(place="另一家")
            self.away = self.historical(campus="丽湖")
            self.unknown = self.historical(stall="二楼",spec="")

    def historical(self, **values):
        item = {k:self.orig[k] for k in ("name","place","spec","category","stall","campus","kind")}
        item.update(id=uid(),source="隔离历史样例",url="",date="2025-01-01",price=12)
        item.update(values)
        store.insert_offer(self.c,item,0)
        return item["id"]

    def test_target_identity_history_stable_and_ambiguous_location(self):
        data = self.call()
        target = data["target"]
        self.assertEqual(target["kind"],"offer")
        for k in ("id","name","campus","placeId","place","stall","windowId","spec"):
            self.assertEqual(target[k],self.orig[k])
        self.assertIn("branchHint",target)
        self.assertFalse(set(data["tags"]) & {"出品稳定","服务好","环境好"})
        self.put(tags=[data["tags"][0]])
        self.put(1,tags=["服务好"],expect=400)
        self.call(path=self.root+"place/"+self.first,expect=404)
        self.call(path=self.offer_root+self.place,expect=404)
        for oid in (self.window,self.size,self.other,self.away,self.unknown,self.second):
            p = self.offer_root+oid
            before = self.call(path=p)
            self.assertEqual(before["summary"]["count"],0)
            self.assertEqual(before["target"]["id"],oid)
            if oid==self.unknown:
                self.assertIsNone(before["target"]["windowId"])
            self.put(0,stars=1,path=p)
            self.assertEqual(self.call(path=p)["summary"]["count"],1)
        self.assertEqual(self.call(path=self.place_path)["summary"]["count"],0)
        self.assertEqual(self.call()["items"][0]["stars"],4)
        old = next(store.select_items(self.c,"粤海","2026-12-21","午餐",self.window))
        self.assertEqual(old["status"],"待核实")

    def test_offer_and_branch_prior_statistics_are_independent(self):
        keys = [self.first,self.second,self.away,self.other,self.size]
        for index,stars in enumerate([5,5,4,4,2]):
            self.put(index,stars)
            self.put(index,3,path=self.offer_root+self.second)
            self.put(index,1,path=self.offer_root+self.away)
            self.put(index,5,path=self.place_path)
        before = self.call(path=self.place_path)["summary"]
        self.assertEqual(before["average"],5.0)
        self.assertEqual(reviews.deviations(self.c,"place",[self.place])[self.place],0.0)
        delta = reviews.deviations(self.c,"offer",keys)
        self.assertAlmostEqual(delta[self.first],(20+10*3.5)/15-3.5)
        self.assertEqual((delta[self.away],delta[self.other],delta[self.size]),(0,0,0))
        summaries = reviews.summaries(self.c,"offer",keys)
        self.assertEqual(summaries[self.first],self.call()["summary"])
        self.assertEqual(summaries[self.first]["distribution"],[0,1,0,2,2])
        self.put(4,5,1)
        self.assertEqual(self.call()["summary"]["average"],4.6)
        self.remove(4,2)
        self.assertEqual(self.call()["summary"]["count"],4)
        self.assertIsNone(self.call()["summary"]["average"])
        self.assertEqual(reviews.deviations(self.c,"offer",keys)[self.first],0.0)
        self.assertEqual(self.call(path=self.place_path)["summary"],before)
        for oid in keys[1:]:
            self.assertEqual(reviews.summary(self.c,"offer",oid),summaries[oid])

    def test_price_correction_preserves_review_and_private_meal_link_is_exact(self):
        context = self.call(path="/v2/bootstrap",campus="粤海")
        pins = {k:context[k] for k in ("catalog_version","media_version","config_version")}
        scope = dict(ranking_fixture.SCOPE,revision=self.orig["revision"],**pins)
        meal = self.call("POST","/v2/me/meals","student0",dict(requestId=uid(),base=0,
                         data=dict(offer=self.first,context=scope)))["result"]
        self.call("POST","/v2/me/feedback","student0",dict(requestId=uid(),base=1,
                  data=dict(mealId=meal["id"],note="太油",comment="我的私密反馈")))
        self.put(1,mealId=meal["id"],expect=404)
        self.put(0,mealId=meal["id"],path=self.offer_root+self.size,expect=404)
        self.put(0,mealId=meal["id"],path=self.offer_root+self.window,expect=404)
        self.put(0,mealId=meal["id"],path=self.offer_root+self.second,expect=404)
        first = self.put(0,mealId=meal["id"])
        with self.c:
            change = store.create(self.c,dict(name="rankauthor",role="maintainer"),
                dict(operation="价格变更",proof="核实当餐价目",id=uid(),
                     item=dict(self.orig,price=13,ingredientMode="omit",tags=[],knownFree=[])))
            accepted = store.review(self.c,dict(name="rankreviewer",role="maintainer"),change["id"],
                                    dict(ok=True,reason="二次确认"))
            self.assertEqual(accepted["result"],"已采纳")
        page = self.call()
        self.assertEqual(page["items"][0]["id"],first["id"])
        self.assertTrue(page["items"][0]["selfReported"])
        for value in ("我的私密反馈","mealId",meal["id"],"student0"):
            self.assertNotIn(value,json.dumps(page,ensure_ascii=False))
        self.assertEqual(self.call(path="/v2/me",actor="student0")["meals"][0]["priceCents"],1000)
        self.assertEqual(self.call(path=self.place_path)["summary"]["count"],0)

    def test_queue_and_actions_preserve_exact_target_and_role_scope(self):
        pending = self.put(0,2,comment="笨蛋")
        self.assertEqual(self.call()["items"],[])
        queue = self.queue()
        self.assertEqual(queue["items"][0]["target"],self.call()["target"])
        self.post(pending,"decide","outside","核查辱骂",403,action="hide")
        self.post(pending,"decide","editor","核查辱骂",action="hide")
        own = self.call(actor="student0")["mine"]
        self.post(own,"appeal","student1","待复查",403)
        self.remove(0,own["revision"])
        low = self.put(1,1,comment="分量偏少")
        self.post(low,"report","student2","辱骂")
        self.assertEqual(self.call()["summary"]["count"],1)
        hidden = self.post(low,"decide","editor","待核对辱骂",action="hide")
        appeal = self.post(hidden,"appeal","student1","仅陈述分量")
        self.post(appeal,"decide","editor","复核",403,action="restore")
        self.post(appeal,"decide","approver","正常评价",action="restore")
        self.assertEqual(self.call()["summary"]["count"],1)
        self.assertEqual(self.call(path=self.place_path)["summary"]["count"],0)
        self.assertEqual(self.queue()["items"],[])

    def test_guest_cross_device_retries_do_not_merge_target_versions(self):
        body = dict(requestId=uid(),baseRevision=0,stars=2)
        self.call("PUT",body=body,expect=401)
        original = self.call("PUT",actor="student0",body=body)
        second_session = server.application(self.db)
        self.app = second_session
        self.assertTrue(self.call("PUT",actor="student0",body=body)["replay"])
        self.call("PUT",self.place_path,"student0",body,409)
        self.call("PUT",self.offer_root+self.size,"student0",body,409)
        self.assertEqual(self.call(actor="student0")["mine"]["id"],original["id"])
        self.assertIsNone(self.call(actor="student1")["mine"])
        self.put(1,3,base=1,expect=409)
        self.remove(1,1,409)
        self.put(0,4,base=1)
        self.call("PUT",actor="student0",body=body,expect=409)
        self.remove(0,2)
        self.assertEqual(self.call()["items"],[])

    def test_two_live_sessions_accept_only_one_competing_edit_and_reject_stale_cursor(self):
        session = uid()
        with self.c:
            self.c.execute("INSERT INTO sessions VALUES(?,?,?)",
                           (hashlib.sha256(session.encode()).digest(),"student0",9999999999))
        self.auth["second"] = "Bearer "+session
        self.put(0,5)
        self.put(1,2)
        page = self.call(actor="second",limit=1,sort="low")
        self.assertEqual(page["items"][0]["stars"],2)
        self.call(path=self.offer_root+self.size,limit=1,sort="low",cursor=page["next"],expect=409)
        barrier = threading.Barrier(2)
        def edit(actor):
            body = dict(requestId=uid(),baseRevision=1,stars=3 if actor=="second" else 4)
            barrier.wait()
            try:
                with closing(server.connect(self.db)) as c,c:
                    c.execute("BEGIN IMMEDIATE")
                    server.route(c,"PUT",self.path,self.auth[actor],body)
                return 200
            except store.Problem as error:
                return error.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(edit,("student0","second"))),[200,409])
        self.call(actor="second",limit=1,sort="low",cursor=page["next"],expect=409)
        fresh = self.call(actor="second")
        self.assertEqual(fresh["mine"],self.call(actor="student0")["mine"])
        self.assertEqual((fresh["mine"]["revision"],fresh["summary"]["count"]),(2,2))
        self.call("POST","/v1/logout","second",{})
        self.call(actor="second",expect=401)
        self.assertEqual(fresh["mine"],self.call(actor="student0")["mine"])

    def test_offer_and_place_can_even_share_a_uuid_without_merging(self):
        with self.c:
            self.c.execute("INSERT INTO menu_places VALUES(?,'粤海','编号交叉的店')",(self.first,))
        crossed = self.root+"place/"+self.first
        self.put(stars=1,path=crossed)
        self.put(stars=5)
        self.assertEqual(self.call(path=crossed)["items"][0]["stars"],1)
        self.assertEqual(self.call()["items"][0]["stars"],5)
        self.remove(0,1)
        self.assertEqual(self.call(path=crossed)["summary"]["count"],1)

    def test_personal_feed_is_bound_to_identity_campus_kind_and_revision(self):
        path = self.root+"mine"
        def feed(actor="student0",expect=200,campus="粤海",**query):
            return self.call(path=path,actor=actor,expect=expect,campus=campus,**query)
        feed("",401)
        feed("editor",403)
        feed(expect=400,kind="unknown")
        feed(expect=400,owner="student1")
        self.call(path=path,actor="student0",expect=400)
        self.assertEqual(feed()["items"],[])
        one = self.put(0,4)
        shop = self.put(0,5,path=self.place_path)
        pending = self.put(0,3,path=self.offer_root+self.size,comment="电话核对")
        away = self.put(0,3,path=self.offer_root+self.away)
        self.put(1,1,comment="另一账户")
        page = feed(limit=2)
        self.assertEqual([r["id"] for r in page["items"]],[pending["id"],shop["id"]])
        self.assertEqual(page["items"][0]["status"],"pending")
        self.assertTrue(all(r["mine"] and not r["canReport"] for r in page["items"]))
        self.assertNotIn("另一账户",json.dumps(page,ensure_ascii=False))
        self.assertNotIn("student0",json.dumps(page))
        tail = feed(limit=2,cursor=page["next"])
        self.assertEqual(tail["items"][0]["id"],one["id"])
        self.assertEqual(tail["items"][0]["target"],self.call()["target"])
        self.assertEqual(tail["next"],"")
        feed("student1",409,limit=2,cursor=page["next"])
        feed(expect=409,kind="offer",limit=2,cursor=page["next"])
        self.assertEqual([r["id"] for r in feed(campus="丽湖")["items"]],[away["id"]])
        self.assertEqual([r["id"] for r in feed(kind="place")["items"]],[shop["id"]])
        self.assertEqual([r["id"] for r in feed(kind="offer")["items"]],[pending["id"],one["id"]])
        hidden = self.post(pending,"decide","editor","隐私待核实",action="hide")
        self.assertTrue(feed()["items"][0]["canAppeal"])
        self.post(hidden,"appeal","student0","仅讨论取餐")
        self.assertEqual(feed()["items"][0]["status"],"appealed")
        self.remove(0,1)
        feed(expect=409,limit=2,cursor=page["next"])
        self.assertEqual([r["id"] for r in feed(kind="offer")["items"]],[pending["id"]])
        self.assertEqual(self.call(actor="student0")["mine"]["status"],"withdrawn")

    def test_same_name_shop_targets_show_their_own_branch_short_code(self):
        sibling = self.call(path=self.offer_root+self.other)["target"]
        with self.c:
            self.c.execute("UPDATE menu_places SET name=? WHERE id=?",(self.orig["place"],sibling["placeId"]))
            store.bump(self.c)
        targets = [self.call(path=self.offer_root+k)["target"] for k in (self.first,self.other)]
        self.assertEqual(targets[0]["place"],targets[1]["place"])
        self.assertNotEqual(targets[0]["placeId"],targets[1]["placeId"])
        self.assertNotEqual(targets[0]["branchHint"],targets[1]["branchHint"])
        for target in targets:
            code = reviews.summary(self.c,"place",target["placeId"])["branchCode"]
            self.assertIn(code,target["branchHint"])
        self.assertEqual(self.call()["summary"]["count"],0)

    def test_offer_rate_burst_and_queue_permissions_follow_actual_branch(self):
        for i in range(20):
            self.put(i,4)
        pending = self.put(20,5)
        self.assertEqual(pending["status"],"pending")
        self.assertEqual(self.put(20,4,path=self.place_path)["status"],"visible")
        self.assertEqual(self.put(20,4,path=self.offer_root+self.size)["status"],"visible")
        remote = self.put(0,2,path=self.offer_root+self.away,comment="电话待审")
        self.assertEqual([r["id"] for r in self.queue()["items"]],[pending["id"]])
        self.post(remote,"decide","editor","核验",403,action="approve")
        self.post(pending,"decide","outside","核验",403,action="approve")
        other = self.call(path=self.root+"queue",actor="outside",campus="丽湖")
        self.assertEqual([r["id"] for r in other["items"]],[remote["id"]])
        self.post(remote,"decide","outside","核验",action="approve")
        self.assertEqual(self.call(path=self.offer_root+self.away)["summary"]["count"],1)
        self.assertEqual(self.call()["summary"]["count"],20)

    def test_upgrade_place_records_replay_fk_and_failure_rollback(self):
        self.path = self.place_path
        with self.c:
            self.c.executescript("DROP TABLE reviews;"+OLD_TABLE)
        body = dict(requestId=uid(),baseRevision=0,stars=5)
        self.call("PUT",actor="student0",body=body)
        candidate = self.put(1,comment="仅供试验")
        self.post(candidate,"report","student2","隐私")
        self.post(candidate,"decide","editor","正常意见",action="dismiss")
        self.remove(1,2)
        tables = ("review_requests","review_reports","review_decisions","review_revisions","review_head")
        def history():
            return [list(map(tuple,self.c.execute("SELECT * FROM "+table+" ORDER BY rowid"))) for table in tables]
        saved = history()
        original = self.call(actor="student0")
        with self.assertRaisesRegex(RuntimeError,"interrupted"),self.c:
            self.c.execute("BEGIN IMMEDIATE")
            reviews.migrate_targets(self.c)
            raise RuntimeError("interrupted")
        self.assertNotIn("offer_id",[r[1] for r in self.c.execute("PRAGMA table_info(reviews)")])
        self.assertEqual(history(),saved)
        server.initialize(self.db)
        self.app = server.application(self.db)
        self.assertEqual(history(),saved)
        self.assertEqual(self.call(actor="student0"),original)
        self.assertTrue(self.call("PUT",actor="student0",body=body)["replay"])
        self.assertEqual(self.call(actor="student1")["mine"]["status"],"withdrawn")
        self.call("PUT",self.offer_root+self.first,"student0",body,409)
        self.put(path=self.offer_root+self.first)
        self.assertEqual(self.call(actor="student0")["mine"],original["mine"])
        self.assertEqual(self.c.execute("PRAGMA foreign_key_check").fetchall(),[])
        for fields in ((None,None),(self.place,self.first),(None,uid())):
            with self.assertRaises(sqlite3.IntegrityError),self.c:
                self.c.execute("UPDATE reviews SET place_id=?,offer_id=? WHERE id=?",
                               (*fields,original["mine"]["id"]))
