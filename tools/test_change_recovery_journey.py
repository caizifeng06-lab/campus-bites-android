"""US05. In-process WSGI and disposable SQLite only. No ADB or socket."""
from contextlib import closing
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import change_recovery_journey as flow
import supply_journey as sj
from client_lab import database, server, Proxy, requests, PASSWORD
import ranking


class ChangeRecoveryTests(unittest.TestCase):
    def setUp(self):
        requests.clear()
        self.addCleanup(requests.clear)

    def test_unmanaged_evidence_path_is_rejected_before_any_device_command(self):
        with patch.object(flow,"devices") as devices, patch.object(flow,"adb") as adb:
            with self.assertRaises(flow.Blocked):
                flow.run(flow.ROOT/"build"/"not-private")
            devices.assert_not_called()
            adb.assert_not_called()

    def test_ambiguous_recovery_wrong_number_duplicate_and_unauthenticated_requests_fail(self):
        key=str(uuid4())
        submit=dict(path=flow.PATH,status=200,method="POST",auth=True)
        get=dict(submit,path=flow.PATH+"/"+key,method="GET")
        flow.wire([submit,get],key,False,200)
        flow.wire([submit,dict(get,status=404)],key,False,404)
        for wrong in ([submit],[get,submit],[submit,get,get],[submit,submit,get],
                      [submit,dict(get,path=flow.PATH+"/"+str(uuid4()))],
                      [submit,dict(get,auth=False)],[dict(submit,status=409),get],
                      [submit,dict(get,status=404)]):
            with self.assertRaises(AssertionError):
                flow.wire(wrong,key,False,200)

    def call(self,path,who,body=None,status=200,broken=False,query=None):
        raw=json.dumps(body,ensure_ascii=False).encode() if body is not None else b""
        env=dict(PATH_INFO=path,REQUEST_METHOD="POST" if raw else "GET",
                 CONTENT_TYPE="application/json",CONTENT_LENGTH=str(len(raw)),
                 QUERY_STRING=urlencode(query or {}),HTTP_AUTHORIZATION=self.sessions.get(who,""))
        env["wsgi.input"]=BytesIO(raw)
        codes=[]
        data=b"".join(self.proxy(env,lambda line,headers:codes.append(int(line[:3]))))
        self.assertEqual(codes,[status])
        if broken:
            with self.assertRaises(json.JSONDecodeError):
                json.loads(data)
            return
        return json.loads(data)

    def setup_case(self):
        self.db,self.clock=self.enterContext(database("fixed"))
        sj.configure(self.db)
        with closing(server.connect(self.db)) as c,c:
            server.create_user(c,sj.A,PASSWORD)
            server.create_user(c,sj.B,PASSWORD,"maintainer","粤海")
        self.proxy=Proxy(server.application(self.db))
        self.sessions={}
        for user in (sj.A,sj.B):
            reply=self.call("/v1/login","",dict(user=user,password=PASSWORD))
            self.sessions[user]="Bearer "+reply["token"]
        self.probe=flow.Probe()
        self.proxy.inject=self.probe
        self.before=sj.snapshot(self.db)
        self.clock.return_value+=120
        self.key=str(uuid4())
        self.detail=flow.PATH+"/"+self.key
        self.body=flow.proposal(self.before["offer"],11,self.key,sj.note(flow.OP))

    def test_malformed_response_after_commit_recovers_both_decisions_by_id(self):
        self.setup_case()
        for path,who,body,verdict in [
            (flow.PATH,sj.A,self.body,"待审核"),
            (self.detail+"/review",sj.B,dict(ok=True,reason=sj.reason(flow.OP)),"已采纳"),
        ]:
            at=len(requests)
            hook=self.probe.arm(path,"lost")
            hook.release.set()
            self.call(path,who,body,broken=True)
            self.assertTrue(hook.committed.is_set())
            reply=self.call(self.detail,who)
            self.assertEqual(reply["result"],verdict)
            flow.wire(requests[at:],self.key,who==sj.B,200)
            if who==sj.A:
                self.assertEqual(sj.pending(self.db,self.before,flow.OP),self.key)
        after=flow.audit(self.db,self.key,self.before,"accepted")
        self.assertEqual(after["offer"]["priceCents"],1100)
        for value in self.sessions.values():
            self.assertNotIn(value,repr(vars(self.probe)))

    def test_undelivered_request_missing_then_identical_retry_and_rejection(self):
        self.setup_case()
        at=len(requests)
        hook=self.probe.arm(flow.PATH,"missing")
        self.call(flow.PATH,sj.A,self.body,broken=True)
        self.assertFalse(hook.committed.is_set())
        self.call(self.detail,sj.A,status=404)
        flow.wire(requests[at:],self.key,False,404)
        flow.assert_absent(self.db,self.before)
        self.call(flow.PATH,sj.A,self.body)
        self.probe.check_submission(self.key,retried=True)
        self.assertEqual(sj.pending(self.db,self.before,flow.OP),self.key)
        self.call(self.detail+"/review",sj.B,dict(ok=False,reason=flow.REJECT))
        self.assertEqual(flow.audit(self.db,self.key,self.before,"rejected"),self.before)
        self.call(flow.PATH,sj.A,self.body|dict(proof="不同理由"),status=409)
        with self.assertRaises(AssertionError):
            self.probe.check_submission(self.key,retried=True)

    def test_concurrent_14_wins_and_stale_11_has_http_200_but_no_version(self):
        self.setup_case()
        self.call(flow.PATH,sj.A,self.body)
        winner=flow.compete(self.db,self.before)
        self.assertEqual(winner["offer"]["priceCents"],1400)
        reply=self.call(self.detail+"/review",sj.B,dict(ok=True,reason=sj.reason(flow.OP)))
        self.assertEqual(reply["result"],"版本冲突")
        actual=flow.audit(self.db,self.key,self.before,"conflict",winner)
        self.assertEqual(actual,winner)
        with self.assertRaises(AssertionError):
            flow.audit(self.db,self.key,self.before,"accepted")
        with closing(server.connect(self.db)) as c:
            self.assertIn(sj.TARGET,[r["id"] for r in ranking.select(c,None,sj.SCOPE)["items"]])
        self.assertEqual(self.probe.verdicts,["版本冲突"])
        self.call("/v2/selection",sj.B,sj.SCOPE)
        self.call("/v2/offers/"+sj.TARGET,"",query=sj.SCOPE)
        self.call("/v2/compare","",query=dict(sj.SCOPE,left=sj.TARGET,right=sj.uid(3)))
        flow.assert_reads(self.probe.reads,winner)
        self.assertEqual(self.probe.reads[-1]["differenceCents"],200)

    def test_double_tap_holds_reply_and_releases_on_aborted_gesture(self):
        from unittest.mock import Mock
        for interrupted in (False,True):
            ui=Mock(actions={})
            hook=flow.Fault(flow.PATH,"lost")
            def gesture(x,y):
                self.assertEqual((x,y),(100,120))
                self.assertFalse(hook.release.is_set())
                if not ui.actions:
                    hook.committed.set()
                elif interrupted:
                    raise RuntimeError("aborted")
                ui.actions["tap"]=ui.actions.get("tap",0)+1
            ui.tap_xy.side_effect=gesture
            with patch.object(flow,"find"),patch.object(flow,"reach",return_value=(100,120)),patch.object(flow,"settled"):
                if interrupted:
                    with self.assertRaises(RuntimeError):
                        flow.double_tap(ui,"提交审核",hook)
                else:
                    flow.double_tap(ui,"提交审核",hook)
            self.assertTrue(hook.release.is_set())
            self.assertEqual(ui.tap_xy.call_count,2)

    def test_readback_needs_all_three_versions_and_signed_gap(self):
        pins=dict(catalog_version=9,media_version=0,config_version=2)
        state=dict(pins,offer=dict(priceCents=1100,revision=9))
        row=dict(id=sj.TARGET,priceCents=1100,revision=9)
        observations=[
            dict(pins,read="selection",item=row),
            dict(pins,read="detail",item=row),
            dict(pins,read="compare",item=row,differenceCents=-100),
        ]
        flow.assert_reads(observations,state)
        for damaged in [observations[:-1],observations[1:],
                        [observations[0]|dict(config_version=3),*observations[1:]],
                        observations[:-1]+[observations[-1]|dict(differenceCents=100)],
                        observations[:-1]+[observations[-1]|dict(item=row|dict(priceCents=1000))]]:
            with self.assertRaises(AssertionError):
                flow.assert_reads(damaged,state)


if __name__=="__main__":
    unittest.main()
