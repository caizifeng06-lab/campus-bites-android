from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

import server
from test_support import migrate


class SyncTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "test.sqlite3"
        migrate.run(cls.db)
        cls.http = server.service(cls.db, 0)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.thread.join()
        cls.http.server_close()
        cls.tmp.cleanup()

    def send(self, method, path, body=None, token=None, expect=200):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        with closing(HTTPConnection(*self.http.server_address, timeout=10)) as c:
            c.request(method, path if path.startswith("/") else "/v1/" + path, json.dumps(body) if body is not None else None, headers)
            response = c.getresponse()
            obj = json.loads(response.read())
        self.assertEqual(response.status, expect, obj)
        return obj

    def account(self, name, action="register", **opts):
        return self.send("POST", action, dict(user=name, password="testing-local"), **opts)

    def test_role_and_ownership(self):
        a = self.account("alice")
        self.assertEqual(a["role"], "student")
        b = self.account("bob")
        self.send("POST","register",dict(user="eve",password="testing-local",role="maintainer"),expect=400)
        with closing(server.connect(self.db)) as c, c:
            server.create_user(c, "admin", "testing-local", "maintainer")
        m = self.account("admin","login")
        self.assertEqual(m["role"],"maintainer")
        self.assertEqual(m["scopes"],["粤海"])
        self.assertEqual(a["scopes"],[])
        self.send("GET","/v2/me",expect=401)
        for other in [b,m]:
            self.send("GET","/v2/me?uid="+a["uid"],token=other["token"],expect=403)
            self.send("POST","/v2/me/profile",dict(base=0,requestId="1"*32,
                      data={"budget":20},uid=a["uid"]),other["token"],403)
        self.send("POST","/v2/me/profile",dict(base=0,requestId="1"*32,
                  data={"budget":18}),a["token"])
        for other in [b,m]:
            self.assertNotEqual(self.send("GET","/v2/me",token=other["token"])["profile"].get("budget"),18)
        for session in (b,m):
            for method in ("GET","PUT","DELETE"):
                self.send(method,"data/alice",token=session["token"],expect=403)
        self.send("GET","data/alice",expect=401)

    def test_logout_and_expiry(self):
        token = self.account("carol")["token"]
        self.account("carol",expect=409)
        self.send("POST","login",dict(user="carol",password="wrong-local"),expect=401)
        self.send("POST","logout",token=token)
        self.send("GET","data/carol",token=token,expect=401)
        self.send("GET","/v2/me",token=token,expect=401)
        token = self.account("carol","login")["token"]
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute("UPDATE sessions SET expires=0 WHERE owner='carol'")
        self.send("GET","data/carol",token=token,expect=401)

    def test_retries_and_version_conflict(self):
        a = self.account("delta")["token"]
        b = self.account("delta","login")["token"]
        req = dict(base=0,requestId="a"*32,data={"budget":13})
        self.assertEqual(self.send("POST","/v2/me/profile",req,a)["revision"],1)
        self.assertTrue(self.send("POST","/v2/me/profile",req,a)["replay"])
        self.send("POST","/v2/me/profile",dict(req,data={"budget":20}),a,409)
        self.send("POST","/v2/me/profile",dict(req,requestId="b"*32),b,409)
        self.assertEqual(self.send("GET","/v2/me",token=b)["profile"]["budget"],13)
        self.assertEqual(self.send("GET","/v2/me/requests/"+req["requestId"],token=b)["revision"],1)

    def test_onboarding_cancel_skip_relogin_and_undo(self):
        a = self.account("intro")["token"]
        url = "/v2/me/profile"
        untouched = self.send("GET", url, token=a)
        empty = untouched["profile"]
        self.assertEqual(untouched["revision"], 0)
        self.assertEqual((empty.get("onboardingState"), empty.get("strictNoSpice")), ("", False))
        self.assertEqual((empty["likes"], empty["spice"], empty["avoids"]), ([], "", []))
        self.send("POST", "logout", token=a)
        b = self.account("intro", "login")["token"]
        self.assertEqual(self.send("GET", "/v2/me", token=b)["profile"], empty)
        skip = dict(requestId="skip_first_intro", base=0, data=dict(onboardingState="skipped"))
        self.send("POST", url, skip, a, 401)
        self.send("POST", url, skip, expect=401)
        skipped = self.send("POST", url, skip, b)
        self.assertEqual(skipped["result"], dict(empty, onboardingState="skipped"))
        self.assertTrue(self.send("POST", url, skip, b)["replay"])
        c = self.account("intro", "login")["token"]
        self.assertEqual(self.send("GET", url, token=c)["profile"], skipped["result"])
        ready = dict(requestId="save_first_intro", base=1, data=dict(onboardingState="completed",
                     budget=17, likes=["清淡"], avoids=["花生"], strictNoSpice=True))
        result = self.send("POST", url, ready, c)
        self.assertEqual(self.send("GET", url, token=b)["profile"], dict(empty, **ready["data"]))
        self.send("POST", url, skip, b, 409)
        clear = dict(requestId="clear_first_intro", base=2, data=skipped["result"])
        self.assertEqual(self.send("POST", url, clear, b)["result"], skipped["result"])
        self.send("POST", url, ready, c, 409)
        undo = dict(requestId="undo_clear_intro", base=3, data=dict(target=clear["requestId"]))
        self.assertEqual(self.send("POST", "/v2/me/undo", undo, c)["revision"], 4)
        d = self.account("intro", "login")["token"]
        self.assertEqual(self.send("GET", "/v2/me", token=d)["profile"], result["result"])
        other = self.account("other_intro")["token"]
        self.assertEqual(self.send("GET", url, token=other)["profile"], empty)
        self.send("GET", "/v2/me/requests/"+ready["requestId"], token=other, expect=404)

    def test_restore_after_delete_never_resurrects(self):
        a = self.account("echo")["token"]
        req = dict(base=0,requestId="c"*32,data=dict(name="面",day="2025-01-01",period="午餐",source="手填"))
        self.send("POST","/v2/me/meals",req,a)
        self.send("POST","logout",token=a)
        b = self.account("echo","login")["token"]
        meal = self.send("GET","/v2/me",token=b)["meals"][0]
        self.assertEqual(meal["name"],"面")
        erase = dict(base=1,requestId="d"*32,data=dict(delete=True,id=meal["id"]))
        self.send("POST","/v2/me/meals",erase,b)
        self.assertTrue(self.send("POST","/v2/me/meals",erase,b)["replay"])
        self.send("POST","/v2/me/meals",req,b,409)
        self.send("POST","/v2/me/meals",dict(req,base=1,requestId="e"*32),b,409)
        c = self.account("echo","login")["token"]
        self.assertEqual(self.send("GET","/v2/me",token=c)["meals"],[])
        self.assertEqual(self.send("GET","/v2/me",token=c)["revision"],2)
        self.send("PUT","data/echo",dict(base=0,requestId="f"*32,data="{}"),c,410)
        self.assertEqual(self.send("GET","/v2/me",token=c)["meals"],[])

    def test_no_invalid_snapshot(self):
        token = self.account("foxtrot")["token"]
        for data in (None, [], "[]", "invalid", {"budget":True}):
            body=dict(base=0,requestId="a"*32,data=data)
            self.send("PUT","data/foxtrot",body,token,410)
            self.send("POST","/v2/me/profile",body,token,400)
        self.assertEqual(self.send("GET","/v2/me",token=token)["revision"],0)

    def test_bad_auth_retries_are_bounded(self):
        for i in range(8):
            self.send("POST","login",dict(user="limited",password="wrong-local"),expect=401)
        self.send("POST","login",dict(user="limited",password="wrong-local"),expect=429)
        self.send("POST","register",dict(user="valid",password="test-entry"))
        for name in ("","A","a"*25,":uid"):
            self.send("POST","register",dict(user=name,password="test-entry"),expect=400)
        self.send("POST","register",dict(user="valid2",password=" "),expect=400)


if __name__ == "__main__":
    unittest.main()
