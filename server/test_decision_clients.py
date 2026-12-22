"""US14/19. Separate authenticated HTTP clients, disposable service and no production traffic."""
import hashlib
import json
from http.client import HTTPConnection
from threading import Thread
from unittest import TestCase
from uuid import uuid4

import test_companions
from test_ranking import uid,SCOPE
from test_collections_api import req
from test_support import server
import public_api


class Session:
    def __init__(self, case, port, token):
        self.case = case
        self.conn = HTTPConnection("127.0.0.1",port,timeout=10)
        case.addCleanup(self.conn.close)
        self.headers = {"Content-Type":"application/json","Authorization":token}
        self.calls = 0

    def __call__(self,path,expected=200,**data):
        self.conn.request("POST",path,json.dumps(data).encode(),self.headers)
        with self.conn.getresponse() as reply:
            result = json.loads(reply.read())
            self.case.assertEqual(reply.status,expected,(path,result.get("error")))
            self.case.assertEqual(reply.getheader("Cache-Control"),"no-store")
            self.calls += 1
            return result

    def room(self,op,expected=200,**body):
        return self("/v2/rooms/"+op,expected,**body)

    def choose(self,places,budget,**scope):
        context=dict(SCOPE,moneyVersion=2,budgetCents=budget,**scope)
        live=self("/v2/selection",**context)
        context.update({k:live[k] for k in public_api.PINS})
        selection=self.room("preview",context=context)
        self.case.assertTrue(set(places)<={item["placeId"] for item in selection["places"]})
        return dict(placeIds=places,ticket=selection["ticket"])

    def act(self,op,state,expected=200,**params):
        return self.room(op,expected,code=state["code"],version=state["version"],**params)

    def lists(self,op,expected=200,**body):
        return self("/v2/lists/"+op,expected,**body)


class Network(TestCase):
    item=test_companions.CompanionTests.item

    def setUp(self):
        test_companions.CompanionTests.setUp(self)
        reviewer=uuid4().hex
        with self.c:
            self.c.execute("INSERT INTO sessions VALUES(?,?,?)",
                           (hashlib.sha256(reviewer.encode()).digest(),"rankreviewer",9999999999))
        service=server.service(self.path,0)
        self.addCleanup(service.server_close)
        worker=Thread(target=service.serve_forever,kwargs=dict(poll_interval=.05),daemon=True)
        worker.start()
        self.addCleanup(worker.join,5)
        self.addCleanup(service.shutdown)
        self.A,self.B,self.C=(Session(self,service.server_port,self.auth[k]) for k in "abc")
        self.admin=Session(self,service.server_port,"Bearer "+reviewer)

    def test_three_clients_no_match_rejoin_rebudget_reverify_sold_out(self):
        a,b,c=self.A,self.B,self.C
        def left():
            return a.choose([self.a,self.b],2000,exclude=["花生"])
        def right():
            return b.choose([self.b,self.d],1800,skipped=[uid(5)])
        draft=left()
        b.room("create",403,capacity=3,**draft)
        wait=a.room("create",capacity=3,**draft)
        code=wait["code"]
        c.room("poll",404,code=code)
        waiting=b.room("join",code=code,**right())
        self.assertEqual((waiting["members"],waiting["state"],waiting["places"]),(2,"waiting",[]))
        empty=c.room("join",code=code,**c.choose([self.a],1000))
        self.assertEqual((empty["state"],empty["places"]),("empty",[]))
        c.act("cancel",empty,403)
        c.act("leave",empty)
        self.assertEqual(a.room("resume")["state"],"waiting")
        c.room("poll",404,code=code)
        ready=c.room("join",code=code,**c.choose([self.b],1200))
        self.assertEqual(ready["state"],"ready")
        def check_private(client,accepted,dishes):
            value=client.room("poll",code=code)
            self.assertEqual(set(value["accepted"]),set(accepted))
            self.assertEqual([p["placeId"] for p in value["places"]],[self.b])
            self.assertEqual({r["id"] for r in value["places"][0]["items"]},{uid(i) for i in dishes})
            for secret in ("room_a","room_b","room_c","budget","profile","ticket","exclude","favorites"):
                self.assertNotIn(secret,json.dumps(value))
        check_private(a,[self.a,self.b],[5])
        check_private(b,[self.b,self.d],[3,4])
        check_private(c,[self.b],[3])
        offer=a.act("propose",ready,placeId=self.b)
        one=b.act("confirm",offer)
        no=c.act("update",one,**c.choose([self.a],1199))
        self.assertEqual((no["state"],no["confirmed"],no["proposal"]),("empty",0,None))
        a.act("confirm",one,409)
        ready=c.act("update",no,**c.choose([self.b],1200))
        state=b.act("propose",ready,placeId=self.b)
        for client in (a,b,c):
            state=client.act("confirm",state)
        self.assertEqual((state["state"],state["confirmed"]),("agreed",3))

        # The visible 12-yuan dish was the only acceptable one for C in the second hall.
        proposal=a("/v1/changes",id=str(uuid4()),operation="售罄",proof="午间复核",item=self.item(3))
        review="/v1/changes/"+proposal["id"]+"/review"
        a(review,403,ok=True,reason="不能自己核实")
        approved=self.admin(review,ok=True,reason="隔离核验")
        self.assertEqual(approved["result"],"已采纳")
        for client in (c,a,b):
            state=client.room("resume")
            self.assertEqual((state["state"],state["places"],state["proposal"]),("changed",[],None))
            self.assertTrue(state["needsUpdate"])
        state=a.act("update",state,**left())
        state=b.act("update",state,**right())
        state=c.act("update",state,**c.choose([self.a],1200))
        self.assertEqual(state["state"],"empty")
        state=c.act("update",state,**c.choose([self.b],1300))
        self.assertEqual(state["state"],"ready")
        check_private(c,[self.b],[4])
        self.assertEqual(a.act("cancel",state)["state"],"closed")
        for client in (a,b,c):
            self.assertEqual(client.room("resume")["state"],"closed")
            self.assertGreater(client.calls,5)
        self.assertEqual(self.c.execute("SELECT count(*) FROM room_members").fetchone()[0],0)
        self.assertEqual((a.calls,b.calls,c.calls,self.admin.calls),(16,13,27,1))

    def test_home_condition_change_invalidates_existing_agreement_on_resume(self):
        a,b,c=self.A,self.B,self.C
        waiting=a.room("create",capacity=3,**a.choose([self.a,self.b],2000,exclude=["花生"]))
        code=waiting["code"]
        b.room("join",code=code,**b.choose([self.b,self.d],1800,skipped=[uid(5)]))
        ready=c.room("join",code=code,**c.choose([self.b],1200))
        pins={k:ready[k] for k in public_api.PINS}
        # The Android request encodes whole yuan differently from the server preview fixture.
        same=dict(SCOPE,**pins,moneyVersion=2,budget=12,action="rank",light=False,strict=False,
                  yesterday=False,skipped=[],exclude=[],seen=[])
        changed=dict(SCOPE,**pins,moneyVersion=2,budgetCents=1199)
        self.assertEqual(c.room("resume",context=same)["version"],ready["version"])
        c.act("propose",ready,409,placeId=self.b,context=changed)
        proposed=a.act("propose",ready,placeId=self.b)
        c.act("confirm",proposed,409,context=changed)
        for client in (a,b,c):
            proposed=client.act("confirm",proposed,**({"context":same} if client is c else {}))
        self.assertEqual(proposed["state"],"agreed")
        old=c.choose([self.b],1200)
        stale=c.room("resume",context=changed)
        self.assertEqual((stale["state"],stale["needsUpdate"],stale["places"],stale["confirmed"],stale["proposal"]),
                         ("changed",True,[],0,None))
        self.assertGreater(stale["version"],proposed["version"])
        self.assertEqual(c.room("poll",code=code,context=changed)["version"],stale["version"])
        c.act("update",stale,409,**old)
        c.act("confirm",proposed,409)
        for client in (a,b):
            other=client.room("resume")
            self.assertEqual((other["places"],other["proposal"],other["needsUpdate"]),([],None,False))
            for key in ("budget","exclude","context","1199"):
                self.assertNotIn(key,json.dumps(other))
        empty=c.act("update",stale,**c.choose([self.a],1199))
        self.assertEqual(empty["state"],"empty")
        ready=c.act("update",empty,**c.choose([self.b],1200))
        self.assertEqual(ready["state"],"ready")
        # A fresh restriction alone has to invalidate the prior choice as well.
        new=c.room("poll",code=code,context=dict(same,exclude=["花生"]))
        self.assertTrue(new["needsUpdate"])
        self.assertFalse(new["places"])
        a.act("cancel",new)

    def test_list_recipient_rechecks_own_limit_copies_edits_and_sender_revokes(self):
        a,b=self.A,self.B
        doc=dict(title="下课去吃",campus="粤海",entries=[
            dict(kind="offer",id=uid(1),note="只给本人"),
            dict(kind="offer",id=uid(3),note="可能含花生"),
            dict(kind="offer",id=uid(2),note="未公开条目")])
        original=a.lists("save",**req(baseRevision=0,document=doc))
        key=original["id"]
        b.lists("read",404,id=key)
        share=dict(id=key,baseRevision=1,days=1,selected=[0,1],notes=[1])
        preview=a.lists("preview",**share)
        code=a.lists("share",**req(**share,previewHash=preview["previewHash"]))["code"]
        b("/v2/me/profile",**req(base=0,data=dict(avoids=["花生"],budgetCents=999)))
        received=b.lists("open",code=code,scope=SCOPE)
        self.assertEqual(received["available"],0)
        self.assertEqual(received["entries"][0]["reason"],"超预算")
        self.assertIn("忌口",received["entries"][1]["reason"])
        for s in ("只给本人","未公开条目",uid(2),"room_a","profile","grants"):
            self.assertNotIn(s,json.dumps(received,ensure_ascii=False))
        scope=dict(SCOPE,budgetCents=1000,moneyVersion=2)
        self.assertEqual(b.lists("open",scope=scope,code=code)["available"],1)
        copy_request=req(scope=scope,code=code)
        copy=b.lists("copy",**copy_request)
        self.assertEqual(b.lists("copy",**copy_request)["id"],copy["id"])
        self.assertNotEqual(key,copy["id"])
        private=b.lists("read",id=copy["id"],scope=scope)
        self.assertEqual(private["available"],1)
        self.assertEqual(private["grants"],[])
        own=dict(title="明天再吃",campus="粤海",entries=[dict(kind="offer",id=uid(1),note="自用")])
        change=req(id=copy["id"],baseRevision=1,document=own)
        a.lists("save",404,**change)
        b.lists("save",**change)
        self.assertEqual(a.lists("read",id=key)["title"],"下课去吃")
        b.lists("revoke",404,**req(id=key,code=code))
        a.lists("revoke",**req(id=key,code=code))
        b.lists("open",410,code=code)
        b.lists("copy",410,**req(code=code))
        edited=b.lists("read",id=copy["id"])
        self.assertEqual((edited["title"],edited["entries"][0]["note"]),("明天再吃","自用"))
        self.assertEqual((a.calls,b.calls),(6,12))
