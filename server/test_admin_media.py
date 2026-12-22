"""P1 US31 integration with the real P0 image and rating transactions, on a disposable DB."""
import json
import unittest
from urllib.parse import urlencode
from uuid import uuid4

import admin_media
import catalog_store as store
import media
import media_changes
import reviews
import test_media_changes as seed
from test_support import NOON


class AdminMedia(unittest.TestCase):
    setUpMedia = seed.MediaChanges.setUp
    proposal = seed.MediaChanges.proposal

    def setUp(self):
        self.setUpMedia()
        self.c.execute("BEGIN IMMEDIATE")
        self.addCleanup(self.c.rollback)
        admin_media.install(self.c)
        admin_media.install(self.c)
        self.offer = self.item["id"]
        self.place = self.item["placeId"]

    def member(self, name):
        return self.c.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()

    def admin(self, path="media", body=None, who="editor", **filters):
        return admin_media.route(self.c, self.member(who), "POST" if body is not None else "GET",
                                 "/v2/admin/"+path, body or {}, urlencode(filters))

    def problem(self, expected, call, *args, **kwargs):
        with self.assertRaises(store.Problem) as exc:
            call(*args, **kwargs)
        self.assertEqual(expected, exc.exception.status)

    def submit(self, who="author", report=False):
        data = self.proposal(report=report)
        return media_changes.handle(self.c, self.member(who), "POST", seed.PATH, data, "")["id"]

    def find(self, key, who="editor"):
        result = self.admin(campus="粤海", who=who, offerId=self.offer)
        return next(row for row in result["items"] if row["id"] == key)

    def action(self, key, action="approve", who="editor", **overrides):
        row = self.find(key)
        data = dict(requestId=str(uuid4()), reason="测试核验图片", base=row["base"], offerId=self.offer,
                    assetRevision=row["assetRevision"], action=action)
        data.update(overrides)
        return self.admin("media/"+key+"/actions", data, who)

    def test_scope_read_paging_and_privacy(self):
        for user in ("author", "outside"):
            self.problem(403, self.admin, who=user, campus="粤海")
        self.assertEqual([], self.admin(campus="丽湖", who="outside")["items"])
        self.problem(400, self.admin)
        for bad in (dict(limit=0),dict(limit=101),dict(status="all"),dict(offset=0),dict(offerId="-"*36)):
            self.problem(400, self.admin, campus="粤海", **bad)
        one, two = self.submit(), self.submit()
        first = self.admin(campus="粤海", status="pending", limit=1)
        self.assertEqual((2,two), (first["total"],first["items"][0]["id"]))
        page = self.admin(campus="粤海", status="pending", limit=1, cursor=first["nextCursor"])
        self.assertEqual(one,page["items"][0]["id"])
        self.assertIsNone(page["nextCursor"])
        content = json.dumps(first, ensure_ascii=False)
        for token in ("author", "授权署名", "sha256", "jpeg", "variants", "url", "图片核对", "owner", "reviewer"):
            self.assertNotIn(token,content)
        self.action(one,"reject")
        self.problem(409,self.admin,campus="粤海",status="pending",limit=1,cursor=first["nextCursor"])
        self.assertEqual([one],[row["id"] for row in self.admin(campus="粤海",status="rejected")["items"]])

    def test_admin_http_replay_audit_revocation_and_no_store(self):
        key = self.submit()
        self.c.commit()  # Only the temporary fixture, so independent WSGI connections can see it.
        path = "/v2/admin/media"
        query = urlencode(dict(campus="粤海",offerId=self.offer))
        request = seed.MediaChanges.send
        for actor,status in (("",401),("outside",403),("other",403)):
            request(self,actor,path,status=status,query=query)
        row = request(self,"editor",path,query=query)["items"][0]
        endpoint = path+"/"+key+"/actions"
        body = dict(action="approve",base=row["base"],requestId=str(uuid4()),offerId=self.offer,
                    assetRevision=row["assetRevision"],reason="同校区复核")
        request(self,"editor",endpoint,dict(body,requestId="-"*36),400)
        request(self,"outside",endpoint,body,403)
        first = request(self,"editor",endpoint,body)
        self.assertEqual(first,request(self,"editor",endpoint,body))
        self.assertEqual(first["media_version"],media.version(self.c))
        request(self,"editor",endpoint,dict(body,reason="改写"),409)
        logs = request(self,"editor","/v2/admin/audit",
                       query=urlencode(dict(campus="粤海",traceId=body["requestId"])))
        self.assertEqual(1,logs["total"])
        self.assertEqual(key,logs["items"][0]["entityId"])
        self.assertEqual([],request(self,"editor","/v2/admin/review-reports",
                                    query=urlencode(dict(campus="粤海")))["items"])
        with self.c:
            self.c.execute("DELETE FROM menu_scopes WHERE owner='editor'")
        request(self,"editor",endpoint,body,403)
        request(self,"editor",path,status=403,query=query)

    def test_conflicting_binding_self_review_and_strict_inputs(self):
        key = self.submit("editor")
        self.assertEqual([],self.find(key)["actions"])
        self.problem(403, self.action, key)
        self.problem(403, self.action, key, who="outside")
        self.problem(403, self.action, key, who="other")
        for bad in (dict(assetRevision=True),dict(base=1.0),dict(assetRevision=-1),dict(reason=" "),
                    dict(requestId="-"*36),dict(action="restore"),dict(raw=True)):
            self.problem(400, self.action, key, who="approver", **bad)
        for stale in (dict(base=999),dict(assetRevision=999),dict(offerId=self.covered["id"])):
            self.problem(409, self.action, key, who="approver", **stale)
        self.assertEqual("pending",self.find(key)["state"])
        self.assertIsNone(media.lookup(self.c,self.offer))
        self.action(key,who="approver")
        self.problem(409,self.action,key,who="approver")

    def test_approval_withdraw_and_revoke_are_not_author_mutations(self):
        key = self.submit()
        trace = str(uuid4())
        result = self.action(key, requestId=trace)
        self.assertEqual(("approved",trace,self.offer,"粤海"),
                         (result["state"],result["traceId"],result["offerId"],result["campus"]))
        image = media.lookup(self.c,self.offer)
        self.assertEqual(result["assetRevision"],image["revision"])
        self.assertEqual(2,len(image["variants"]))
        for entry in image["variants"]:
            self.assertTrue(media.fetch(self.c,entry["url"],public=True)[1])
        result = self.action(key,"withdraw")
        self.assertEqual("withdrawn",result["state"])
        self.assertEqual("withdrawn",self.find(key)["state"])
        self.assertEqual("approved",self.c.execute("SELECT state FROM media_changes WHERE id=?",(key,)).fetchone()[0])
        for entry in image["variants"]:
            self.problem(404,media.fetch,self.c,entry["url"],public=True)
        self.problem(409,self.action,key,"withdraw")
        self.assertEqual("revoked",self.action(key,"revoke")["state"])
        self.problem(403,media.change,self.c,"editor",self.offer,image["asset"],media.version(self.c),"恢复测试")
        self.assertEqual("revoked",self.find(key)["state"])

    def test_author_withdrawal_and_replacements_cannot_be_reversed(self):
        first = self.submit()
        self.action(first)
        second = self.submit()
        self.action(second)
        current = media.lookup(self.c,self.offer)
        self.problem(409,self.action,first,"withdraw")
        self.action(first,"revoke")
        self.assertEqual(current,media.lookup(self.c,self.offer))
        media_changes.handle(self.c,self.member("author"),"POST",seed.PATH+"/"+second+"/withdraw",
                             dict(reason="撤销授权"),"")
        self.assertEqual([],self.find(second)["actions"])
        self.assertEqual("withdrawn",self.find(second)["state"])
        self.problem(409,self.action,second)
        self.problem(404,media.fetch,self.c,current["url"],public=True)

    def test_wrong_picture_report_cannot_be_decided_by_photographer(self):
        key = self.submit("editor")
        self.action(key,who="approver")
        report = self.submit("other",report=True)
        self.problem(403,self.action,report,who="editor")
        image = media.lookup(self.c,self.offer)
        self.action(report,who="approver")
        self.assertIsNone(media.lookup(self.c,self.offer))
        self.problem(404,media.fetch,self.c,image["url"])
        self.problem(403,media.change,self.c,"editor",self.offer,image["asset"],media.version(self.c),"恢复测试")

    def test_reporter_cannot_bypass_review_by_acting_on_original_grant(self):
        grant=self.submit()
        self.action(grant,who="approver")
        first=self.submit("editor",report=True)
        second=self.submit("other",report=True)
        self.problem(403,self.action,first)
        self.problem(403,self.action,grant,"withdraw")
        self.problem(403,self.action,grant,"revoke")
        self.problem(403,self.action,second)
        self.assertEqual([],self.find(grant)["actions"])
        self.assertIsNotNone(media.lookup(self.c,self.offer))
        self.assertEqual("approved",self.action(second,who="approver")["state"])

    def test_natural_expiry_and_concurrent_version_change(self):
        key, other = self.submit(), self.submit()
        before = self.find(other)
        self.action(key)
        self.problem(409,self.action,other,base=before["base"],assetRevision=before["assetRevision"])
        self.problem(409,self.action,other)
        self.time.return_value = NOON+600
        self.assertIsNone(media.lookup(self.c,self.offer))
        self.assertEqual({key,other},{r["id"] for r in self.admin(campus="粤海",status="expired")["items"]})
        self.assertNotIn("approve",self.find(other)["actions"])
        self.action(other,"reject")

    def rating(self, name, path, revision, **content):
        return reviews.handle(self.c,self.member(name),"PUT" if "/" in path and path.split("/")[0] in
                              ("offer","place") else "POST","/v2/reviews/"+path,
                              dict(requestId=str(uuid4()),baseRevision=revision,**content),"")

    def test_report_projection_is_scoped_redacted_and_follows_appeals(self):
        path="review-reports"
        self.problem(403,self.admin,path,who="other",campus="粤海")
        self.problem(403,self.admin,path,who="outside",campus="粤海")
        self.problem(400,self.admin,path,campus="粤海",targetType="person")
        for kind,target in (("place",self.place),("offer",self.offer)):
            rid=self.rating("author",kind+"/"+target,0,stars=3,comment="这是公开的文字")["id"]
            self.rating("other",rid+"/report",1,reason="隐私")
        pages=self.admin(path,campus="粤海",limit=1)
        self.assertEqual(2,pages["total"])
        self.assertIsNotNone(pages["nextCursor"])
        def listing():
            return self.admin(path,campus="粤海",targetType="offer",targetId=self.offer)["items"]
        self.assertEqual(1,len(listing()))
        pending=listing()[0]
        self.assertEqual((rid,1,"隐私","pending"),(pending["reviewId"],pending["revision"],
                         pending["category"],pending["status"]))
        self.rating("editor",rid+"/decide",1,action="hide",reason="隐去私人文字")
        self.rating("author",rid+"/appeal",2,reason="请再次核对内容")
        self.assertEqual("appealed",listing()[0]["reviewState"])
        self.problem(403,self.rating,"editor",rid+"/decide",3,action="restore",reason="重新核验")
        self.rating("approver",rid+"/decide",3,action="restore",reason="重新核验")
        self.assertEqual(("hide","visible"),(listing()[0]["status"],listing()[0]["reviewState"]))
        self.assertEqual(["hide","restore"],[d["action"] for d in listing()[0]["decisions"]])
        self.assertEqual(pending["traceId"],listing()[0]["traceId"])
        for token in ("公开的文字","隐去私人文字","核对内容","重新核验","editor","other","author","approver",
                      "comment","stars","appeal","mealId","actor","uid"):
            self.assertNotIn(token,json.dumps(listing(),ensure_ascii=False))
        self.assertEqual([],self.admin(path,campus="丽湖",who="outside")["items"])

    def test_legacy_reporting_text_is_not_a_category_or_decision(self):
        key=self.rating("author","place/"+self.place,0,stars=2,comment="合成短评")["id"]
        self.rating("other",key+"/report",1,reason="隐私")
        self.rating("editor",key+"/decide",1,action="dismiss",reason="未见问题")
        # These legacy columns can contain arbitrary text despite the current API enums.
        self.c.execute("UPDATE review_reports SET reason='旧库私人内容',disposition='旧库文字'")
        self.c.execute("UPDATE review_decisions SET action='旧库处理原文'")
        result=self.admin("review-reports",campus="粤海")
        self.assertNotIn("旧库",json.dumps(result,ensure_ascii=False))
        row=result["items"][0]
        self.assertEqual(("unknown","unknown","unknown"),
                         (row["category"],row["status"],row["decisions"][0]["action"]))
