"""US05. Authenticated volunteer groups on the existing supply-review WSGI fixture."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
import threading
import unittest
from uuid import uuid4

import catalog_store as store
import maintenance_groups
import server
import test_supply

GROUPS = "/v2/groups"
CHANGES = "/v1/changes/"


def key():
    return str(uuid4())


class MaintenanceGroups(unittest.TestCase):
    setUp = test_supply.Supply.setUp
    call = test_supply.Supply.call
    request = test_supply.Supply.request
    submit = test_supply.Supply.submit
    review = test_supply.Supply.review
    get = test_supply.Supply.get
    approve = test_supply.Supply.approve
    record = test_supply.Supply.record
    ctx = test_supply.Supply.ctx
    select = test_supply.Supply.select

    def browse(self, actor="student", campus="粤海", expect=200):
        return self.call(GROUPS,actor,campus=campus,expect=expect)

    def create(self, actor="student", **options):
        data = dict(requestId=key(),campus="粤海",name="午餐核价组") | options
        return self.call(GROUPS,actor,data)["group"]

    def move(self, group, actor="other", action="join", expect=200, **overrides):
        data = dict(requestId=key(),baseRevision=group["revision"]) | overrides
        return self.call(f"{GROUPS}/{group['id']}/{action}",actor,data,expect)

    def act(self, change, action, actor="student", expect=200):
        return self.call(CHANGES+change["id"]+"/"+action,actor,{},expect)

    def test_create_join_exit_and_retry_do_not_grant_review_rights(self):
        empty = self.browse()
        self.assertEqual((empty["items"],empty["changes"],empty["unread"]),([],[],0))
        create = dict(requestId=key(),campus="粤海",name="午餐核价组")
        made = self.call(GROUPS,"student",create)
        group = made["group"]
        self.assertEqual(set(group),{"id","campus","name","revision","members","founder","joined"})
        self.assertEqual((group["members"],group["revision"],group["founder"],group["joined"]),(1,1,True,True))
        self.assertFalse(made["replay"])
        self.assertEqual(self.call(GROUPS,"student",create),dict(made,replay=True))
        self.call(GROUPS,"student",dict(create,name="另一组"),409)
        self.call(GROUPS,"other",dict(create,requestId=key()),409)
        self.assertEqual(self.browse("other","丽湖")["items"],[])
        self.assertFalse(self.browse("other")["items"][0]["joined"])
        join = key()
        joined = self.move(group,requestId=join)["group"]
        self.assertEqual((joined["members"],joined["revision"],joined["founder"]),(2,2,False))
        self.assertTrue(self.move(group,requestId=join)["replay"])
        self.move(group,"student","leave",409)
        self.move(joined,expect=409)
        self.move(joined,action="leave",expect=409,requestId=join)
        left = self.move(joined,"student","leave")["group"]
        self.assertEqual((left["members"],left["joined"],left["founder"]),(1,False,False))
        self.assertFalse(self.browse("other")["items"][0]["founder"])
        final = self.move(left,action="leave")["group"]
        self.assertEqual(final["members"],0)
        self.assertEqual(self.move(group,requestId=join)["group"],final)
        self.assertFalse(self.call(GROUPS,"student",create)["group"]["joined"])
        self.assertTrue(self.move(final,"student")["group"]["founder"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM menu_scopes").fetchone()[0],3)
        self.assertEqual(store.current(self.c),1)

    def test_invalid_campus_contact_or_identity_fields_cannot_create_or_delegate(self):
        self.browse("",expect=401)
        self.browse(campus="无效",expect=400)
        self.call(GROUPS,"student",expect=400)
        self.call(GROUPS,"student",campus="粤海",owner="other",expect=400)
        data = dict(requestId=key(),campus="粤海",name="午餐组")
        self.call(GROUPS,"",data,401)
        self.call(GROUPS,"editor",data,403)
        for patch in (dict(name="短"),dict(name="饭"*13),dict(name="午餐@示例"),
                      dict(name="电话壹贰叁"),dict(name="加微信"),dict(name="一三八一二三四"),
                      dict(name="组 组"),dict(name="联系群"),dict(name="QQ组"),
                      dict(campus="未知"),dict(role="maintainer"),dict(uid="other"),
                      dict(requestId="错误格式")):
            with self.subTest(fields=list(patch)):
                self.call(GROUPS,"student",data|patch,400)
        group = self.create()
        self.move(group,actor="outside",expect=403)
        self.move(group,actor="other",role="maintainer",expect=400)
        self.move(group,actor="other",baseRevision=True,expect=400)
        self.move(group,actor="other",action="promote",expect=404)
        self.assertEqual(self.browse()["items"],[group])

    def test_only_current_members_may_submit_or_see_redacted_progress(self):
        group = self.create()
        proposal = dict(self.request("新增"),groupId=group["id"],proof="隔离证据原文")
        self.submit(proposal,"other",403)
        self.submit(proposal,"editor",403)
        self.submit(dict(proposal,item=dict(proposal["item"],campus="丽湖")),expect=403)
        self.submit(dict(proposal,groupId=key()),expect=403)
        pending = self.submit(proposal)
        self.assertEqual(pending["groupName"],group["name"])
        self.assertEqual(self.submit(proposal),pending)
        self.submit(dict(proposal,id=key()),expect=409)
        self.submit({k:v for k,v in proposal.items() if k!="groupId"},expect=409)
        self.assertEqual(self.browse("other")["changes"],[])
        peer = self.move(group)["group"]
        status = self.browse("other")["changes"][0]
        self.assertEqual(status["id"],pending["id"])
        self.assertFalse(status["mine"] or status["canWithdraw"] or status["unread"])
        self.assertNotIn("合成套餐",json.dumps(status,ensure_ascii=False))
        self.assertNotIn("隔离证据原文",json.dumps(status,ensure_ascii=False))
        self.assertFalse(status.keys() & {"owner","uid","author","proof","reviewer","explanation",
                                         "item","old","ingredients","requestId"})
        self.call(CHANGES+pending["id"],"other",expect=404)
        self.assertEqual(self.call("/v1/changes","other")["items"],[])
        self.review(pending,"student",403)
        self.review(pending,"other",403)
        self.review(pending,"outside",403)
        self.act(pending,"withdraw","other",404)
        self.act(pending,"read","other",404)
        self.act(pending,"read",expect=409)
        self.move(peer,action="leave")
        self.assertEqual(self.browse("other")["changes"],[])
        self.assertEqual(store.current(self.c),1)

    def test_withdrawal_is_final_even_after_rejoin_application_and_server_restart(self):
        group = self.create()
        proposal = dict(self.request("新增"),groupId=group["id"])
        pending = self.submit(proposal)
        self.assertTrue(self.browse()["changes"][0]["canWithdraw"])
        self.move(group,"student","leave")
        self.submit(dict(proposal,id=key()),expect=403)
        self.assertTrue(self.browse()["changes"][0]["mine"])
        cancelled = self.act(pending,"withdraw")
        self.assertEqual(cancelled["result"],"已撤回")
        self.assertFalse(cancelled["canWithdraw"] or cancelled["unread"])
        self.api = server.application(self.db)
        self.assertEqual(self.act(pending,"withdraw"),cancelled)
        self.act(pending,"read",expect=409)
        self.review(pending,expect=409)
        self.assertEqual(self.browse()["unread"],0)
        self.assertFalse(self.call("/v1/changes","approver")["items"][0]["canReview"])
        self.assertEqual(store.current(self.c),1)

    def test_review_notifications_and_read_receipts_stay_with_the_submitter(self):
        group = self.create()
        joined = self.move(group)["group"]
        pending = self.submit(dict(self.request("新增"),groupId=group["id"]),"other")
        self.move(joined,action="leave")
        self.review(pending,ok=False)
        for actor,unread in (("student",0),("other",1)):
            page = self.browse(actor)
            self.assertEqual(page["unread"],unread)
            self.assertEqual(page["changes"][0]["result"],"已驳回")
            self.assertEqual(page["changes"][0]["unread"],bool(unread))
        self.assertTrue(self.call("/v1/changes","other")["items"][0]["unread"])
        self.act(pending,"read","student",404)
        self.act(pending,"withdraw","other",409)
        seen = self.act(pending,"read","other")
        self.assertFalse(seen["unread"])
        self.assertEqual(self.act(pending,"read","other"),seen)
        self.assertEqual(self.browse("other")["unread"],0)
        self.assertEqual(self.browse("other","丽湖")["changes"],[])
        self.assertEqual(store.current(self.c),1)

    def test_group_checks_share_catalog_versions_without_changing_old_meal(self):
        group = self.create()
        def propose(op,row=None,**updates):
            return self.submit(dict(self.request(op,row,**updates),groupId=group["id"]))
        row = self.review(propose("新增",price=12))["item"]
        other = self.approve("新增",name="另一菜品",price=13)
        self.record(row)
        prior = store.current(self.c)
        one = propose("价格变更",row,price=13)
        late = propose("价格变更",row,price=14)
        self.assertEqual(self.get(row)["priceCents"],1200)
        self.assertEqual(self.review(one)["result"],"已采纳")
        self.assertEqual(self.review(one)["result"],"已采纳")
        self.assertEqual(self.review(late)["result"],"版本冲突")
        self.assertEqual(store.current(self.c),prior+1)
        self.assertEqual(self.browse()["unread"],3)
        self.act(late,"read")
        self.submit(dict(self.request("价格变更",row,price=11),groupId=group["id"]),expect=409)
        price = self.get(row)
        self.assertEqual((price["priceCents"],price["revision"]),(1300,prior+1))
        compare = self.call("/v2/compare",**self.scope,left=row["id"],right=other["id"])
        chosen = self.call("/v2/selection",body=self.scope)
        self.assertEqual((compare["catalog_version"],chosen["catalog_version"]),(prior+1,prior+1))
        self.assertEqual(compare["differenceCents"],0)
        self.assertEqual(next(i for i in chosen["items"] if i["id"]==row["id"])["priceCents"],1300)
        self.assertEqual(self.call("/v2/me","student")["meals"][0]["priceCents"],1200)
        for op,status in (("窗口暂停","窗口暂停"),("窗口关闭","窗口关闭"),("窗口复业","待核实")):
            price = self.review(propose(op,price))["item"]
            self.assertEqual(self.get(row)["status"],status)
        self.assertEqual(self.review(propose("核实供应",price,price=13))["item"]["status"],"供应")
        self.assertEqual(self.call("/v2/me","student")["meals"][0]["priceCents"],1200)

    def test_concurrent_membership_writes_and_repeated_approval_increment_once(self):
        group = self.create()
        join = key()
        def run_pair(operation):
            barrier = threading.Barrier(2)
            def invoke(_):
                barrier.wait()
                return operation()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(invoke, range(2)))
        self.assertCountEqual([r["replay"] for r in run_pair(lambda:self.move(group,requestId=join))],[False,True])
        pending = self.submit(dict(self.request("新增"),groupId=group["id"]))
        self.assertEqual([v["result"] for v in run_pair(lambda:self.review(pending))],["已采纳","已采纳"])
        self.assertEqual(store.current(self.c),2)
        self.assertEqual(self.browse()["unread"],1)
        self.assertEqual(self.browse()["items"][0]["members"],2)

    def test_lookup_after_lost_response_and_read_does_not_change_review_audit(self):
        group = self.create()
        draft = dict(self.request("新增"),groupId=group["id"])
        draft["requestId"] = draft.pop("id")
        api = self.api
        def disconnect(env,start):
            def drop(status,headers):
                self.assertTrue(status.startswith("200"))
                raise TimeoutError()
            return api(env,drop)
        self.api = disconnect
        try:
            with self.assertRaises(TimeoutError):
                self.submit(draft)
        finally:
            self.api = api
        path = CHANGES+draft["requestId"]
        pending = self.call(path,"student")
        self.assertEqual((pending["traceId"],pending["groupId"],pending["proof"]),
                         (draft["requestId"],group["id"],draft["proof"]))
        self.assertTrue(pending["canWithdraw"])
        self.call(path,"outside",expect=404)
        self.call(path+"/withdraw","student",dict(owner="student"),400)
        self.call(path+"/read","student",{},400,uid="other")
        self.assertEqual(self.submit(draft)["id"],pending["id"])
        accepted = self.review(pending)
        self.assertTrue(self.call(path,"student")["unread"])
        audit = self.call(path,"approver")
        self.assertFalse(audit["unread"] or audit["canWithdraw"])
        self.act(pending,"read")
        self.api = server.application(self.db)
        self.assertFalse(self.call(path,"student")["unread"])
        self.assertEqual(self.call(path,"approver"),audit)
        self.assertEqual(self.review(pending),accepted)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM menu_changes").fetchone()[0],1)

    def test_upgrade_old_catalog_is_transactional_and_backward_compatible(self):
        pending = self.submit(self.request("新增"))
        with closing(server.connect(":memory:")) as old:
            old.executescript(server.SCHEMA+store.SCHEMA)
            with self.assertRaises(sqlite3.OperationalError):
                old.executescript("BEGIN IMMEDIATE;"+maintenance_groups.SCHEMA+"SELECT * FROM absent_table;")
            old.rollback()
            self.assertFalse(old.execute("SELECT 1 FROM sqlite_master WHERE name='menu_groups'").fetchone())
        # Remove only the empty new tables in this disposable old-version fixture.
        with self.c:
            self.c.executescript("""
                DROP TABLE IF EXISTS menu_change_reads;
                DROP TABLE menu_group_requests;
                DROP TABLE menu_members;
                DROP TABLE menu_groups;
            """)
        server.initialize(self.db)
        self.api = server.application(self.db)
        self.assertEqual(self.browse()["changes"],[])
        self.assertEqual(self.call(CHANGES+pending["id"],"student"),pending)
        approved = self.review(pending)
        self.assertTrue(self.call("/v1/changes","student")["items"][0]["unread"])
        self.act(pending,"read")
        self.assertFalse(self.call("/v1/changes","student")["items"][0]["unread"])
        self.assertEqual(self.call(CHANGES+pending["id"],"student"),approved)
        self.assertEqual(self.browse()["changes"],[])
        self.assertEqual(self.create(name="核价")["members"],1)
        self.assertEqual(self.create(name="餐"*12)["members"],1)
        self.assertEqual(self.c.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_rollback_group_write_and_competing_joins(self):
        group = self.create()
        with self.c:
            self.c.execute("""CREATE TRIGGER fail_membership_receipt BEFORE INSERT ON menu_group_requests
                BEGIN SELECT RAISE(ABORT,'synthetic interruption'); END""")
        self.move(group,expect=503)
        self.assertEqual(self.browse()["items"],[group])
        with self.c:
            self.c.execute("DROP TRIGGER fail_membership_receipt")
        def mutate(request_id):
            try:
                with closing(server.connect(self.db)) as c,c:
                    c.execute("BEGIN IMMEDIATE")
                    actor = c.execute("SELECT * FROM users WHERE name='other'").fetchone()
                    maintenance_groups.handle(c,actor,"POST",GROUPS+"/"+group["id"]+"/join",
                                              dict(requestId=request_id,baseRevision=1),"")
                return 200
            except store.Problem as err:
                return err.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(mutate,[key(),key()])),[200,409])
        current = self.browse("other")["items"][0]
        self.assertEqual((current["members"],current["revision"]),(2,2))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM menu_group_requests").fetchone()[0],2)

    def test_conflict_snapshot_is_frozen_at_review_for_group_and_individual(self):
        group = self.create()
        self.move(group)
        for linked in (False, True):
            with self.subTest(linked=linked):
                original = self.approve(price=12,name="小组饭" if linked else "个人饭")
                draft = self.request("价格变更",original,price=13)
                if linked:
                    draft["groupId"] = group["id"]
                late = self.submit(draft)
                winner = self.approve("价格变更",original,price=14)
                conflict = self.review(late)
                self.assertEqual(conflict["result"],"版本冲突")
                self.assertEqual(conflict["conflictReason"],"changed")
                expected = dict(id=original["id"],revision=winner["revision"],status="供应",
                                priceCents=1400,checked=self.scope["day"],period="午餐")
                self.assertEqual(conflict["current"],expected)
                self.assertEqual((conflict["old"]["priceCents"],conflict["item"]["priceCents"]),(1200,1300))
                self.approve("价格变更",winner,price=15)
                self.assertEqual(self.review(late),conflict)
                for actor in ("student","editor"):
                    self.assertEqual(self.call(CHANGES+late["id"],actor)["current"],expected)
                self.call(CHANGES+late["id"],"other",expect=404)
                if linked:
                    activity = next(row for row in self.browse("other")["changes"] if row["id"]==late["id"])
                    self.assertFalse(activity.keys() & {"current","old","item","conflictReason"})
                rejected = self.submit(dict(draft,id=key()),expect=409)
                self.assertEqual(rejected["conflictReason"],"changed")
                self.assertEqual(rejected["current"]["priceCents"],1500)

    def test_conflict_missing_offer_and_expired_price_have_no_verified_amount(self):
        pending = self.submit(self.request("新增"))
        self.time.return_value += 6*3600
        stale = self.review(pending)
        self.assertEqual(stale["conflictReason"],"stale_day")
        self.assertIsNone(stale["current"])
        self.time.return_value -= 6*3600
        original = self.approve(price=12)
        sold = self.submit(self.request("售罄",original))
        self.time.return_value += 6*3600
        failed = self.review(sold,expect=409)
        self.assertEqual(failed["conflictReason"],"stale_day")
        self.assertEqual(failed["current"]["status"],"待核实")
        self.assertIsNone(failed["current"]["priceCents"])
        self.assertEqual(self.call(CHANGES+sold["id"],"student")["result"],"待审核")
