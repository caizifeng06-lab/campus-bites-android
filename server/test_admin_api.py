"""US31. One database, private students and independently scoped reviewers."""
import hashlib
import unittest
from uuid import uuid4
from urllib.parse import urlencode
from unittest.mock import patch
import test_ranking as f
import catalog_store as store
import server


class Admin(unittest.TestCase):
    setUp=f.RankingTest.setUp

    def login(self,name):
        if not hasattr(self,"tokens"):
            self.tokens={}
        if name not in self.tokens:
            token=uuid4().hex
            self.tokens[name]="Bearer "+token
            self.conn.execute("INSERT INTO sessions VALUES(?,?,?)",(hashlib.sha256(token.encode()).digest(),name,9999999999))
        return self.tokens[name]

    def api(self,path,body=None,name="rankreviewer",**q):
        return server.route(self.conn,"POST" if body is not None else "GET",path if path.startswith("/") else
                            "/v2/admin/"+path,self.login(name),body or {},urlencode(q))

    def deny(self,status,*args,**kwargs):
        with self.assertRaises(store.Problem) as exc:
            self.api(*args,**kwargs)
        self.assertEqual(exc.exception.status,status)

    def test_scope_paging_and_anonymous_summary(self):
        self.assertEqual(self.api("session")["scopes"],["粤海"])
        self.deny(403,"changes",campus="丽湖")
        page=self.api("changes",campus="粤海",limit=2)
        self.assertEqual((len(page["items"]),page["total"]),(2,7))
        other=self.api("changes",campus="粤海",limit=2,cursor=page["nextCursor"])
        self.assertFalse({i["id"] for i in page["items"]}&{i["id"] for i in other["items"]})
        self.assertNotIn("rankauthor",str(page))
        self.assertNotIn("password",str(page))
        stats=self.api("summary",**f.SCOPE)
        self.assertEqual(stats["verified"],7)
        self.assertIsNone(stats["heat"]["items"][0]["views24h"])
        self.deny(403,"users")
        self.deny(400,"changes",campus="粤海",limit=-1)

    def test_only_operator_sees_process_usage_and_cannot_spend(self):
        ai=server.meal_assistant
        engine=ai.Assistant("fake-private-key",2)
        body=dict(version=1,consent=True,requestId=str(uuid4()),text="想吃很特别的一顿午饭")
        draft=dict(softLikes=[],avoid=[],excludeYesterday=False)
        with patch.object(ai,"engine",engine),patch.object(ai,"complete",return_value=(draft,{"total_tokens":123})) as provider:
            self.assertNotIn("assistantUsage",self.api("config",campus="粤海"))
            self.conn.execute("INSERT INTO admin_operators VALUES('rankreviewer')")
            self.deny(403,"/v2/ai/meal",body)
            provider.assert_not_called()
            for _ in range(2):
                engine.parse("private-person",body)
            usage=self.api("config",campus="粤海")["assistantUsage"]
            self.assertEqual(usage,dict(enabled=True,attempts=1,remaining=1,limit=2,
                                        active=0,successes=1,reportedTokens=123,cooldown=0))
            self.assertEqual(provider.call_count,1)
            self.deny(403,"config",campus="丽湖")
            provider.side_effect=TimeoutError
            with self.assertRaises(ai.Problem):
                engine.parse("private-person",dict(body,requestId=str(uuid4())))
            final=self.api("config",campus="粤海")["assistantUsage"]
            self.assertEqual((final["attempts"],final["remaining"],final["successes"]),(2,0,1))

    def test_adjust_reverse_and_forbid_self(self):
        row=next(r for r in store.select_items(self.conn,**f.SCOPE) if r["id"]==f.uid(1))
        body=dict(id=str(uuid4()),operation="价格变更",proof="演练价签",item=dict(row,price=11))
        key=self.api("/v1/changes",body,"rankauthor")["id"]
        self.assertEqual(self.api("changes/"+key)["current"]["price"],10)
        decide=dict(ok=True,reason="已核实")
        self.deny(403,"/v1/changes/"+key+"/review",decide,"rankauthor")
        self.api("/v1/changes/"+key+"/review",decide)
        audit=self.api("audit",campus="粤海",traceId=key)
        self.assertEqual(audit["total"],1)
        item=self.api("changes/"+key)["current"]
        self.assertEqual(item["price"],11)
        data=dict(requestId=str(uuid4()),base=item["revision"],reason="复核原价")
        path="audit/"+key+"/revert"
        self.deny(409,path,dict(data,base=0))
        rev=self.api(path,data)
        self.assertEqual(self.api(path,data)["traceId"],rev["traceId"])
        self.deny(409,path,dict(data,reason="改写"))
        self.deny(403,"/v1/changes/"+rev["traceId"]+"/review",decide)
        self.api("/v1/changes/"+rev["traceId"]+"/review",decide,"rankauthor")
        self.assertEqual(self.api("changes/"+key)["current"]["price"],10)

    def test_reverse_uses_applied_revision_across_other_offer_updates(self):
        def update(n,price):
            row=next(r for r in store.select_items(self.conn,**f.SCOPE) if r["id"]==f.uid(n))
            body=dict(id=str(uuid4()),operation="价格变更",proof="价签",item=dict(row,price=price))
            key=self.api("/v1/changes",body,"rankauthor")["id"]
            approved=self.api("/v1/changes/"+key+"/review",dict(ok=True,reason="已核实"))
            self.assertEqual(approved["result"],"已采纳")
            return approved

        update(2,15)
        approved=update(1,11)
        base=approved["item"]["revision"]
        target=approved["baseRevision"]
        self.assertGreater(base,target+1)
        update(2,16)
        path="audit/"+approved["id"]+"/revert"
        data=dict(requestId=str(uuid4()),base=base,targetVersion=target,reason="复核原价")
        self.deny(409,path,dict(data,base=target+1))
        self.deny(409,path,dict(data,targetVersion=target+1))
        proposal=self.api(path,data)
        self.assertEqual(proposal["state"],"pending")
        self.assertEqual(self.api("changes/"+proposal["traceId"])["item"]["price"],10)
        latest=update(1,12)["item"]["revision"]
        self.deny(409,path,dict(data,requestId=str(uuid4()),base=latest))
        self.deny(409,path,dict(data,requestId=str(uuid4())))
        conflict=self.api("/v1/changes/"+proposal["traceId"]+"/review",dict(ok=True,reason="核准"),"rankauthor")
        self.assertEqual(conflict["result"],"版本冲突")
        self.assertEqual(self.api("changes/"+approved["id"])["current"]["price"],12)

    def test_disable_enforces_session_and_separate_authority(self):
        self.conn.execute("INSERT INTO admin_operators VALUES('rankreviewer')")
        self.assertEqual(self.api("users")["total"],2)
        self.login("rankauthor")
        data=dict(role="student",scopes=[],enabled=False,base=1,requestId=str(uuid4()),reason="演练撤权")
        self.deny(403,"users/rankreviewer/access",data)
        self.assertEqual(self.api("users/rankauthor/access",data)["revokedSessions"],1)
        self.deny(401,"session",name="rankauthor")
        self.deny(409,"users/rankauthor/access",dict(data,requestId=str(uuid4())))
