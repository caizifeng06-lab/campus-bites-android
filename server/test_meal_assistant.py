"""Tests are offline by construction. No env credentials and no network."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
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
