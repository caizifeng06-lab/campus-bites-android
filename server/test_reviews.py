"""US25 public branch reviews using synthetic sessions and disposable WSGI databases."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
import threading
import unittest
from urllib.parse import urlencode
from uuid import uuid4

import server
import reviews
import test_supply
from test_support import fixture, maintainers, NOON


def uid():
    return str(uuid4())


class ReviewFixture(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.app = server.application(self.db)
        self.c = server.connect(self.db)
        self.addCleanup(self.c.close)
        self.auth = {}
        self.students = ["student"+str(i) for i in range(24)]
        with self.c:
            maintainers(self.c)
            self.c.execute("INSERT INTO users VALUES('outside','outside',X'00',X'00','maintainer',0,NULL)")
            self.c.execute("INSERT INTO menu_scopes VALUES('outside','丽湖')")
            for actor in self.students+["editor","approver","outside"]:
                if actor in self.students:
                    self.c.execute("INSERT INTO users VALUES(?,?,X'00',X'00','student',0,NULL)",(actor,actor))
                token = uuid4().hex
                self.auth[actor] = "Bearer "+token
                self.c.execute("INSERT INTO sessions VALUES(?,?,?)",
                               (hashlib.sha256(token.encode()).digest(),actor,9999999999))
            self.place,self.twin,self.away = uid(),uid(),uid()
            for pid,campus in ((self.place,"粤海"),(self.twin,"粤海"),(self.away,"丽湖")):
                self.c.execute("INSERT INTO menu_places VALUES(?,?,?)",(pid,campus,"同名试验店"))
        self.root = "/v2/reviews/"
        self.path = self.root+"place/"+self.place

    def call(self, method="GET", path=None, actor="", body=None, expect=200, **params):
        raw = json.dumps(body).encode() if body is not None else b""
        env = dict(REQUEST_METHOD=method,PATH_INFO=path or self.path,
                   CONTENT_LENGTH=str(len(raw)),CONTENT_TYPE="application/json",
                   QUERY_STRING=urlencode(params),HTTP_AUTHORIZATION=self.auth.get(actor,""))
        env["wsgi.input"] = BytesIO(raw)
        statuses = []
        def start(code, headers):
            statuses.append(int(code[:3]))
            self.assertEqual(dict(headers)["Cache-Control"],"no-store")
            if expect==429:
                self.assertGreater(int(dict(headers)["Retry-After"]),0)
        result = json.loads(b"".join(self.app(env,start)))
        self.assertEqual(statuses,[expect],result.get("error"))
        return result

    def put(self, i=0, stars=4, base=0, expect=200, path=None, **extra):
        return self.call("PUT",path,self.students[i],dict(requestId=uid(),baseRevision=base,stars=stars)|extra,expect)

    def remove(self, i, base, expect=200):
        return self.call("DELETE",self.path,self.students[i],dict(requestId=uid(),baseRevision=base),expect)

    def post(self, item, suffix, actor, reason, expect=200, **extra):
        body = dict(requestId=uid(),baseRevision=item["revision"],reason=reason)|extra
        return self.call("POST",self.root+item["id"]+"/"+suffix,actor,body,expect)

    def queue(self, actor="editor", expect=200, **params):
        return self.call(path=self.root+"queue",actor=actor,expect=expect,campus="粤海",**params)


class MealProjection(unittest.TestCase):
    setUp = test_supply.Supply.setUp
    call = test_supply.Supply.call
    request = test_supply.Supply.request
    submit = test_supply.Supply.submit
    review = test_supply.Supply.review
    approve = test_supply.Supply.approve
    record = test_supply.Supply.record
    ctx = test_supply.Supply.ctx

    def test_stable_place_is_projected_only_for_own_linked_meals(self):
        row = self.approve()
        self.record(row)
        manual = dict(day=self.scope["day"],period="午餐",source="手填",name=row["name"])
        self.call("/v2/me/meals","student",dict(requestId=uid(),base=1,data=manual))
        for route in ("/v2/me","/v2/me/meals"):
            meals = self.call(route,"student")["meals"]
            meal = next(m for m in meals if m["offer"])
            self.assertEqual(meal["placeId"],row["placeId"])
            self.assertNotIn("placeId",next(m for m in meals if not m["offer"]))
            self.assertEqual(self.call(route,"other")["meals"],[])
        self.assertFalse(self.c.execute("SELECT 1 FROM ledger_changes WHERE previous LIKE '%placeId%'").fetchone())
        self.assertFalse(self.c.execute("SELECT 1 FROM ledger_requests WHERE result LIKE '%placeId%'").fetchone())

    def test_optional_meal_link_never_exposes_an_order_or_private_feedback(self):
        offer = self.approve()
        other = self.approve(name="另一菜",place="另一食堂")
        self.record(offer)
        meal = self.call("/v2/me","student")["meals"][0]
        self.call("/v2/me/feedback","student",dict(requestId=uid(),base=1,
                  data=dict(mealId=meal["id"],comment="私人记录不可转发",note="太油")))
        def put(place,actor,expect):
            body = dict(requestId=uid(),baseRevision=0,stars=4,mealId=meal["id"])
            return ReviewFixture.call(self,"PUT","/v2/reviews/place/"+place,actor,body,expect)
        self.app = self.api
        put(other["placeId"],"student",404)
        put(offer["placeId"],"other",404)
        put(offer["placeId"],"student",200)
        page = self.call("/v2/reviews/place/"+offer["placeId"])
        self.assertTrue(page["items"][0]["selfReported"])
        self.assertEqual(page["items"][0]["comment"],"")
        for value in (meal["id"],"私人记录不可转发","太油","mealId","student"):
            self.assertNotIn(value,json.dumps(page,ensure_ascii=False))
        self.assertEqual(self.call("/v2/me","student")["revision"],2)

    def test_branch_hint_uses_only_same_branch_verified_windows_or_catalog_dishes(self):
        one = self.approve(name="甲菜",place="合成餐厅",stall="三号甲窗")
        self.approve(name="乙菜",place="合成餐厅",stall="四号乙窗")
        self.approve(name="丙菜",place="合成餐厅",stall="五号丙窗")
        path = "/v2/reviews/place/"+one["placeId"]
        self.assertEqual(self.call(path)["target"]["branchHint"],"")
        other = uid()
        with self.c:
            self.c.execute("INSERT INTO menu_places VALUES(?,'粤海','合成餐厅')",(other,))
        page = self.call(path)
        hint = page["target"]["branchHint"]
        self.assertIn(page["summary"]["branchCode"],hint)
        self.assertIn("窗口",hint)
        self.assertEqual(sum(name in hint for name in ("三号甲窗","四号乙窗","五号丙窗")),2)
        self.time.return_value += 6*3600
        stale = self.call(path)["target"]["branchHint"]
        self.assertIn("目录菜品",stale)
        self.assertNotIn("窗口",stale)
        self.assertEqual(sum(name in stale for name in ("甲菜","乙菜","丙菜")),2)
        empty = self.call("/v2/reviews/place/"+other)
        self.assertEqual(empty["target"]["branchHint"],"分店编号 "+empty["summary"]["branchCode"])


class PlaceReviews(ReviewFixture):
    def test_stable_branch_five_users_edit_withdraw_and_return(self):
        first = self.call()
        target = dict(first["target"])
        hint = target.pop("branchHint")
        self.assertEqual(target,dict(kind="place",id=self.place,name="同名试验店",campus="粤海"))
        self.assertEqual(hint,"分店编号 "+first["summary"]["branchCode"])
        self.assertEqual((first["summary"]["count"],first["summary"]["sample"]),(0,"暂无评分"))
        self.assertIsNone(first["mine"])
        for i,stars in enumerate([5,5,4,4,2]):
            self.put(i,stars,tags=[first["tags"][0]],comment="独立评分")
        page = self.call()
        summary = page["summary"]
        self.assertEqual((summary["count"],summary["average"],summary["distribution"]),(5,4.0,[0,1,0,2,2]))
        self.assertEqual((summary["tags"][0]["count"],summary["tags"][0]["total"]),(5,5))
        self.assertEqual(len(page["items"]),5)
        self.assertNotIn("student",json.dumps(page))
        self.assertIsNone(page["mine"])
        mine = self.call(actor=self.students[4])["mine"]
        self.assertEqual((mine["stars"],mine["revision"],mine["canEdit"]),(2,1,True))
        change = self.put(4,5,1)
        self.assertEqual((change["id"],change["revision"]),(mine["id"],2))
        self.assertEqual(self.call()["summary"]["average"],4.6)
        self.assertGreater(change["rating_version"],page["rating_version"])
        self.remove(4,2)
        small = self.call(actor=self.students[4])
        self.assertEqual((small["mine"]["status"],small["mine"]["revision"]),("withdrawn",3))
        self.assertEqual((small["summary"]["count"],small["summary"]["sample"]),(4,"样本少"))
        self.assertIsNone(small["summary"]["average"])
        self.assertEqual(small["summary"]["distribution"],[])
        self.assertEqual(len(small["items"]),4)
        self.assertEqual(self.put(4,2,3)["id"],mine["id"])
        for pid in (self.twin,self.away):
            self.assertEqual(self.call(path=self.root+"place/"+pid)["summary"]["count"],0)

    def test_short_codes_resolve_collisions_in_campus_even_on_partial_pages(self):
        other = str(uuid4())[:-6]+self.place[-6:]
        with self.c:
            self.c.execute("INSERT INTO menu_places VALUES(?,'粤海','同名试验店')",(other,))
        keys = [self.place,self.twin,other,self.away]
        statements = []
        self.c.set_trace_callback(statements.append)
        try:
            data = reviews.summaries(self.c,"place",keys)
        finally:
            self.c.set_trace_callback(None)
        self.assertEqual(len({data[k]["branchCode"] for k in keys[:3]}),3)
        self.assertNotIn("branchCode",data[self.away])
        self.assertGreater(len(data[self.place]["branchCode"]),6)
        self.assertEqual(self.call()["summary"],data[self.place])
        self.assertLessEqual(sum("FROM menu_places" in sql for sql in statements),3)

    def test_old_version_retries_owner_bound_and_validation(self):
        body = dict(requestId=uid(),baseRevision=0,stars=1)
        self.call("PUT",body=body,expect=401)
        self.call("PUT",actor="editor",body=body,expect=403)
        self.call(path=self.root+"place/"+uid(),expect=404)
        for stars in (True,0,6,1.5,"4",None):
            self.put(stars=stars,expect=400)
        for invalid in (dict(tags=["私密偏好"]),dict(tags=["环境好","环境好"]),dict(tags="服务"),
                        dict(comment="字"*121),dict(comment="<html>"),dict(uid="student1"),
                        dict(baseRevision=True),dict(baseRevision=-1),dict(privateFeedback=True)):
            self.put(expect=400,**invalid)
        first = self.call("PUT",actor=self.students[0],body=body)
        replay = self.call("PUT",actor=self.students[0],body=body)
        self.assertTrue(replay["replay"])
        self.assertEqual(first["rating_version"],replay["rating_version"])
        self.call("PUT",actor=self.students[0],body=body|dict(stars=2),expect=409)
        self.put(base=0,expect=409)
        self.remove(1,1,409)
        self.put(1,stars=2,base=1,expect=409)
        self.assertEqual(self.call()["summary"]["count"],1)
        self.remove(0,1)
        self.call("PUT",actor=self.students[0],body=body,expect=409)
        self.assertEqual(self.call()["items"],[])

    def test_report_review_and_appeal_are_scoped_anonymous_and_counted_once(self):
        item = self.put(stars=1,comment="环境有待改善")
        self.assertTrue(self.call(actor="student1")["items"][0]["canReport"])
        self.post(item,"report","student1","低分",400)
        self.post(item,"report","student0","隐私",403)
        self.post(item,"decide","editor","仅因低分",409,action="hide")
        report = self.post(item,"report","student1","隐私")
        self.assertEqual((report["revision"],report["status"]),(1,"visible"))
        self.assertEqual(self.call()["summary"]["count"],1)
        self.post(item,"report","student1","隐私",409)
        self.queue("outside",403)
        self.queue("student1",403)
        candidate = self.queue()["items"][0]
        self.assertEqual(candidate["reason"],"隐私")
        self.assertNotIn("student",json.dumps(candidate))
        self.post(item,"decide","student1","核实含隐私",403,action="hide")
        self.post(item,"decide","outside","核实含隐私",403,action="hide")
        self.post(item,"decide","editor","评分低",400,action="hide")
        hidden = self.post(item,"decide","editor","核实含隐私",action="hide")
        self.assertEqual(hidden["status"],"hidden")
        self.assertEqual(self.call()["summary"]["count"],0)
        self.assertTrue(self.call(actor="student0")["mine"]["canAppeal"])
        self.post(hidden,"appeal","student1","仅描述环境",403)
        appeal = self.post(hidden,"appeal","student0","仅描述环境")
        self.assertEqual(appeal["status"],"appealed")
        self.post(appeal,"decide","editor","复核恢复",403,action="restore")
        self.assertEqual(self.queue("editor")["items"],[])
        self.assertEqual(self.queue("approver")["items"][0]["appeal"],"仅描述环境")
        restored = self.post(appeal,"decide","approver","复核恢复",action="restore")
        self.assertEqual(restored["status"],"visible")
        self.post(appeal,"decide","approver","复核恢复",409,action="restore")
        self.assertEqual(self.call()["summary"]["count"],1)
        self.assertEqual(self.queue()["items"],[])

    def test_pending_and_dismissed_reports_keep_low_stars_visible(self):
        pending = self.put(stars=1,comment="笨蛋")
        self.assertEqual(pending["status"],"pending")
        self.assertEqual(self.call()["items"],[])
        self.assertFalse(self.call(actor="student0")["mine"]["canAppeal"])
        self.assertEqual(self.queue()["items"][0]["reason"],"辱骂")
        self.post(pending,"decide","editor","辱骂成立",action="hide")
        low = self.put(1,stars=1,comment="服务不好")
        self.post(low,"report","student2","辱骂")
        self.post(low,"decide","editor","正常意见",action="dismiss")
        self.assertEqual(self.call()["items"][0]["stars"],1)

    def test_anonymous_sort_cursor_tie_break_replay_and_stale_page(self):
        for i,stars in enumerate([5,1,4,1,3,4]):
            self.put(i,stars,comment="服务清晰" if i==2 else "")
        first = self.call(sort="low",limit=2)
        self.assertEqual([row["stars"] for row in first["items"]],[1,1])
        second = self.call(sort="low",limit=2,cursor=first["next"])
        last = self.call(sort="low",limit=2,cursor=second["next"])
        self.assertEqual(last["next"],"")
        self.assertEqual(len({r["id"] for page in (first,second,last) for r in page["items"]}),6)
        self.assertEqual(self.call(sort="related")["items"][0]["comment"],"服务清晰")
        self.call(sort="recent",limit=2,cursor=first["next"],expect=409)
        self.call(sort="popular",expect=400)
        self.call(limit=0,expect=400)
        self.put(1,2,1)
        self.call(sort="low",limit=2,cursor=first["next"],expect=409)

    def test_no_comment_low_vote_cannot_be_hidden_even_if_reported(self):
        one = self.put(stars=1)
        self.post(one,"report","student1","辱骂")
        self.assertEqual(self.queue()["items"][0]["actions"],["dismiss"])
        self.post(one,"decide","editor","辱骂成立",409,action="hide")
        self.post(one,"decide","editor","只有星级",action="dismiss")
        self.assertEqual(self.call()["items"][0]["stars"],1)

    def test_burst_waits_for_real_review_even_after_the_window_and_an_edit(self):
        for index in range(20):
            self.assertEqual(self.put(index)["status"],"visible")
        pending = self.put(20,5)
        self.assertEqual(pending["status"],"pending")
        self.assertEqual(self.queue()["items"][0]["reason"],"异常增量")
        self.time.return_value += 61
        edit = self.put(20,4,1)
        self.assertEqual(edit["status"],"pending")
        self.assertEqual(self.call()["summary"]["count"],20)
        self.post(edit,"decide","editor","核对独立样本",action="approve")
        self.assertEqual(self.call()["summary"]["count"],21)

    def test_rounding_trend_expiry_and_neutral_prior(self):
        self.time.return_value = NOON-31*86400
        for i,stars in enumerate([5,5,4,4,2]):
            self.put(i,stars)
            self.put(i,3,path=self.root+"place/"+self.twin)
            self.put(i,1,path=self.root+"place/"+self.away)
        delta = reviews.deviations(self.c,"place",[self.place,self.twin,self.away])
        self.assertAlmostEqual(delta[self.place],(20+10*3.5)/15-3.5)
        self.assertEqual(delta[self.away],0)
        self.time.return_value = NOON
        for i in range(5,10):
            self.put(i,2)
        page = self.call(limit=2)
        self.assertEqual(page["summary"]["trend"],dict(days=30,recent=2.0,previous=4.0,recentCount=5,previousCount=5))
        self.time.return_value += 30*86400
        self.assertIsNone(self.call()["summary"]["trend"])
        self.call(limit=2,cursor=page["next"],expect=409)
        self.path = self.root+"place/"+self.twin
        for i in range(5,8):
            self.put(i,1)
        self.assertEqual(self.call()["summary"]["average"],2.3)

    def test_rate_limited_request_replay_and_concurrent_compare_and_swap(self):
        body = dict(requestId=uid(),baseRevision=0,stars=4)
        barrier = threading.Barrier(2)
        def write(_):
            barrier.wait()
            return self.call("PUT",actor="student0",body=body)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(write,range(2)))
        self.assertCountEqual([row["replay"] for row in responses],[False,True])
        self.assertEqual(self.call()["summary"]["count"],1)
        for index in range(1,10):
            self.put(base=index)
        version = self.call()["rating_version"]
        self.put(0,5,10,expect=429)
        self.assertEqual(self.call()["rating_version"],version)
        self.time.return_value += 60
        self.put(0,5,10)
        self.assertEqual(self.call(actor="student0")["mine"]["stars"],5)

    def test_pending_withdrawal_and_cross_user_appeal_are_final(self):
        pending = self.put(stars=2,comment="笨蛋")
        self.remove(0,1)
        self.assertEqual(self.queue()["items"],[])
        self.post(pending,"decide","editor","已核对",409,action="approve")
        self.assertEqual(self.put(0,1,2)["status"],"visible")
        self.assertEqual(self.call()["summary"]["count"],1)

    def test_queue_conflicts_survive_role_changes_and_old_sessions(self):
        item = self.put(stars=2,comment="午餐排队时间长")
        self.post(item,"report","student1","隐私")
        hidden = self.post(item,"decide","editor","需核对隐私",action="hide")
        appealed = self.post(hidden,"appeal","student0","仅评价排队")
        with self.c:
            self.c.execute("UPDATE users SET role='maintainer' WHERE uid IN ('student0','student1')")
            self.c.executemany("INSERT INTO menu_scopes VALUES(?,'粤海')",[("student0",),("student1",)])
        for actor in ("student0","student1","editor"):
            with self.subTest(actor=actor):
                self.assertEqual(self.queue(actor)["items"],[])
                self.post(appealed,"decide",actor,"重新核对",403,action="restore")
        self.assertEqual(len(self.queue("approver")["items"]),1)
        with self.c:
            self.c.execute("DELETE FROM menu_scopes WHERE owner='approver'")
        self.queue("approver",403)
        self.post(appealed,"decide","approver","重新核对",403,action="restore")
        self.assertEqual(self.call()["items"],[])

    def test_queue_paging_and_concurrent_review_are_transactional(self):
        first = self.put(0,comment="电话提醒仅为示意")
        second = self.put(1,comment="电话需核对")
        page = self.queue(limit=1)
        next_page = self.queue(limit=1,cursor=page["next"])
        self.assertEqual([page["items"][0]["id"],next_page["items"][0]["id"]],[first["id"],second["id"]])
        with self.c:
            self.c.execute("""CREATE TRIGGER abort_approval BEFORE INSERT ON review_requests
                       BEGIN SELECT RAISE(ABORT,'synthetic interruption'); END""")
        self.post(first,"decide","editor","复核完成",503,action="approve")
        self.assertEqual(self.queue(limit=1),page)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM review_decisions").fetchone()[0],0)
        with self.c:
            self.c.execute("DROP TRIGGER abort_approval")
        body = dict(action="approve",reason="复核完成",baseRevision=1,requestId=uid())
        rendezvous = threading.Barrier(2)
        def decide(_):
            rendezvous.wait()
            return self.call("POST",self.root+first["id"]+"/decide","editor",body)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual([r["replay"] for r in pool.map(decide,range(2))],[True,False])
        self.queue(limit=1,cursor=page["next"],expect=409)
        self.post(first,"decide","approver","复核完成",409,action="approve")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM review_decisions").fetchone()[0],1)
        self.assertEqual(self.call()["summary"]["count"],1)

    def test_multiline_mobile_comment_and_expired_session(self):
        self.put(comment="午餐服务好\n出餐也快")
        self.assertEqual(self.call()["items"][0]["comment"],"午餐服务好\n出餐也快")
        with self.c:
            self.c.execute("UPDATE sessions SET expires=0 WHERE owner='student0'")
        self.call(actor="student0",expect=401)
        self.put(0,1,1,401)
        self.assertEqual(self.call()["items"][0]["stars"],4)
