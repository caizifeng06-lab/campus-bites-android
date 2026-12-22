"""Tests are offline by construction. No env credentials and no network."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from uuid import uuid4
import meal_assistant as ai
import server

class Assistance(unittest.TestCase):
    def setUp(self):
        self.engine=ai.Assistant("test",limit=2)
        self.data=dict(version=1,requestId=str(uuid4()),consent=True,text="不要花生，想吃清爽的")
        self.result={"softLikes":["清淡"],"avoid":["花生"],"excludeYesterday":False}
    def deny(self,code,**delta):
        with self.assertRaises(ai.Problem) as ctx:self.engine.parse("one",self.data|delta)
        self.assertEqual(ctx.exception.status,code)
    def test_session_consent_and_invalid_data(self):
        with patch.object(ai,"complete") as provider:
            with self.assertRaises(ai.Problem) as e:self.engine.parse("",self.data)
            self.assertEqual(e.exception.status,401)
            self.deny(403,consent=False)
            for value in ["", "a"*201,"邮箱 student@example.com","电话13800000000","地址南山路一号"]:
                self.deny(400,text=value)
            self.deny(400,orders=[])
            self.deny(400,image="fake")
            self.deny(400,version=True)
            self.deny(400,requestId="bad")
            provider.assert_not_called()
    def test_disabled_timeout_unknown_cost_and_schema(self):
        self.engine=ai.Assistant("")
        self.deny(503)
        self.engine=ai.Assistant("test",limit=10)
        with patch.object(ai,"complete",side_effect=TimeoutError):
            self.deny(504)
        for result in [dict(priceCents=0),self.result|{"avoid":["虚构"]},self.result|{"softLikes":None},
                       self.result|{"excludeYesterday":"yes"}, self.result|{"menu":["菜"]}]:
            with patch.object(ai,"complete",return_value=(result,{})):
                self.deny(502,requestId=str(uuid4()))
    def test_replay_limit_and_no_cross_account(self):
        with patch.object(ai,"complete",return_value=(self.result,{"total_tokens":143})) as fn:
            x=self.engine.parse("one",self.data)
            self.assertEqual(x["draft"],self.result)
            self.assertEqual(143,x["tokens"])
            self.assertNotIn(self.data["text"],str(x))
            self.assertEqual(x,self.engine.parse("one",self.data))
            self.deny(409,text="想吃清爽点")
            self.assertEqual(fn.call_count,1)
            self.engine.parse("two",self.data)
            self.assertEqual(fn.call_count,2)
            self.deny(429,requestId=str(uuid4()))

    def test_wsgi_local_limit_and_provider_busy_return_retry_header(self):
        with TemporaryDirectory() as root:
            db=Path(root)/"isolated.db"
            app=server.application(db)
            with closing(server.connect(db)) as conn,conn:
                password=secrets.token_hex(20)
                server.create_user(conn,"local_ai",password)
                token=server.login(conn,"local_ai",password)["token"]
            for limit,code in ((0,"assistant_limit"),(1,"provider_busy")):
                with self.subTest(code=code), patch.object(ai,"engine",ai.Assistant("offline",limit)), \
                     patch.object(ai.http.client,"HTTPSConnection") as client:
                    client.return_value.getresponse.return_value.status=429
                    client.return_value.getresponse.return_value.getheader.return_value="9"
                    data=json.dumps(self.data).encode()
                    env={"REQUEST_METHOD":"POST","PATH_INFO":"/v2/ai/meal","CONTENT_LENGTH":str(len(data)),
                         "CONTENT_TYPE":"application/json","wsgi.input":BytesIO(data),"HTTP_AUTHORIZATION":"Bearer "+token}
                    response=[]
                    result=json.loads(b"".join(app(env,lambda s,h:response.append((s,dict(h))))))
                    self.assertTrue(response[0][0].startswith("429 "))
                    self.assertEqual(result["error"],code)
                    self.assertEqual(str(result["retryAfter"]),response[0][1]["Retry-After"])
                    self.assertGreater(result["retryAfter"],0)
                    self.assertEqual(client.call_count,limit)
                    if limit:
                        self.assertEqual(9,result["retryAfter"])
                        client.return_value.close.assert_called_once()

    def test_per_user_backoff_expiry_and_closed_request(self):
        self.engine=ai.Assistant("offline",limit=10)
        with patch.object(ai,"complete",return_value=(self.result,{})) as provider, \
             patch.object(ai.time,"monotonic",return_value=10) as clock:
            self.engine.parse("one",self.data)
            for _ in range(5):
                self.engine.parse("one",self.data|dict(requestId=str(uuid4())))
            clock.return_value=69.4
            with self.assertRaises(ai.Problem) as e:
                self.engine.parse("one",self.data|dict(requestId=str(uuid4())))
            self.assertEqual((429,1),(e.exception.status,e.exception.body.get("retryAfter")))
            clock.return_value=70
            self.engine.parse("one",self.data|dict(requestId=str(uuid4())))
            clock.return_value=311
            self.deny(409)
            self.assertEqual(1,len(self.engine.trials))
            self.assertEqual(7,provider.call_count)
            self.assertEqual(7,self.engine.count)

    def test_private_variants_do_not_consume_a_call(self):
        with patch.object(ai,"complete",return_value=(self.result,{})) as provider:
            for text in ("想吃清淡，收 货 人 小甲","student＠example.com","１３８·００００·００００",
                         "一三八零零零零零零零零","联系我 QQ 号","邮箱 test","ＳＫ－example",
                         "密 码 abcd","验证码：1234","地址\n深圳"):
                with self.subTest(text=text):
                    self.deny(400,text=text,requestId=str(uuid4()))
            provider.assert_not_called()
            self.assertEqual(0,self.engine.count)
            self.engine.parse("one",self.data|dict(text="午饭 9.50 元，少油，不要花生"))
            provider.assert_called_once()

    def test_in_flight_limits_and_release_without_charge(self):
        self.engine=ai.Assistant("offline",limit=10)
        release=Event()
        started=[Event() for _ in range(3)]
        def hold(_,text):
            if text.startswith("清淡"):
                started[int(text[-1])].set()
                if not release.wait(5):
                    raise TimeoutError
            return self.result,{}
        with patch.object(ai,"complete",side_effect=hold) as provider, ThreadPoolExecutor(3) as pool:
            futures=[]
            try:
                for n,uid in enumerate(("one","two","three")):
                    data=self.data|dict(text="清淡"+str(n))
                    futures.append(pool.submit(self.engine.parse,uid,data))
                    self.assertTrue(started[n].wait(2))
                    if n==0:
                        self.deny(409,text=data["text"])
                        self.deny(429,requestId=str(uuid4()))
                with self.assertRaises(ai.Problem) as blocked:
                    self.engine.parse("four",self.data)
                self.assertEqual((429,"assistant_busy"),(blocked.exception.status,str(blocked.exception)))
                self.assertEqual(3,self.engine.count)
            finally:
                release.set()
            for job in futures:
                self.assertEqual(self.result,job.result()["draft"])
            self.engine.parse("four",self.data)
            self.assertEqual(4,provider.call_count)

    def test_timeout_counts_once_and_cap_does_not_reset_with_minute(self):
        self.engine=ai.Assistant("offline",limit=1)
        with patch.object(ai,"complete",side_effect=TimeoutError) as provider, \
             patch.object(ai.time,"monotonic",return_value=10) as clock:
            self.deny(504)
            self.deny(409)
            clock.return_value=400
            with self.assertRaises(ai.Problem) as e:
                self.engine.parse("two",self.data)
            self.assertEqual(429,e.exception.status)
            self.assertIs(e.exception.body.get("exhausted"),True)
            provider.assert_called_once()

    def test_provider_backoff_applies_across_users_but_not_to_cached_results(self):
        self.engine=ai.Assistant("offline",limit=10)
        with patch.object(ai,"complete",side_effect=[(self.result,{}),ai.Problem(429,"provider_busy",retryAfter=9),
                                                     (self.result,{})]) as provider, \
             patch.object(ai.time,"monotonic",return_value=10) as clock:
            original=self.engine.parse("one",self.data)
            self.deny(429,requestId=str(uuid4()))
            clock.return_value=14
            self.assertEqual(original,self.engine.parse("one",self.data))
            with self.assertRaises(ai.Problem) as e:
                self.engine.parse("two",self.data)
            self.assertEqual((429,5),(e.exception.status,e.exception.body["retryAfter"]))
            self.assertEqual(2,provider.call_count)
            clock.return_value=19
            self.engine.parse("two",self.data)
            self.assertEqual(3,provider.call_count)

    def test_provider_malformed_choices_duplicate_keys_and_conflicts(self):
        draft=json.dumps(self.result)
        choice=dict(finish_reason="stop",message=dict(content=draft))
        def wrap(text):
            return json.dumps(dict(choices=[dict(finish_reason="stop",message=dict(content=text))])).encode()
        for raw in [wrap('{"avoid":[],'+draft[1:]),wrap(json.dumps(self.result|dict(softLikes=["香辣","不辣"]))),
                    json.dumps(dict(choices=[choice,choice])).encode(),
                    ('{"choices":[],"choices":['+json.dumps(choice)+']}').encode(),
                    wrap(draft+" trailing"),b"[]" ,b"x"*65537]:
            with self.subTest(size=len(raw)),patch.object(ai.http.client,"HTTPSConnection") as client:
                self.engine=ai.Assistant("offline")
                response=client.return_value.getresponse.return_value
                response.status=200
                response.read.return_value=raw
                self.deny(502)
                client.return_value.request.assert_called_once()
                client.return_value.close.assert_called_once()

    def test_auth_and_balance_failures_do_not_repeat_or_forward_error_bodies(self):
        for status in (401,402,403):
            with self.subTest(status=status),patch.object(ai.http.client,"HTTPSConnection") as client:
                self.engine=ai.Assistant("offline",limit=5)
                response=client.return_value.getresponse.return_value
                response.status=status
                for _ in range(2):
                    with self.assertRaises(ai.Problem) as e:
                        self.engine.parse("one",self.data|dict(requestId=str(uuid4())))
                    self.assertEqual((503,"assistant_unavailable"),(e.exception.status,str(e.exception)))
                response.read.assert_not_called()
                client.assert_called_once()
