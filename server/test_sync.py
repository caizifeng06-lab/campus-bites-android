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
            c.request(method, "/v1/" + path, json.dumps(body) if body is not None else None, headers)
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
        token = self.account("carol","login")["token"]
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute("UPDATE sessions SET expires=0 WHERE owner='carol'")
        self.send("GET","data/carol",token=token,expect=401)

    def test_retries_and_version_conflict(self):
        a = self.account("delta")["token"]
        b = self.account("delta","login")["token"]
        req = dict(base=0, requestId="a"*32, data='{"feedback":"清淡"}')
        self.assertEqual(self.send("PUT","data/delta",req,a)["revision"],1)
        self.assertTrue(self.send("PUT","data/delta",req,a)["replay"])
        self.send("PUT","data/delta",dict(req,data="{}"),a,409)
        self.send("PUT","data/delta",dict(req,requestId="b"*32),b,409)
        self.assertEqual(self.send("GET","data/delta",token=b)["data"],req["data"])

    def test_restore_after_delete_never_resurrects(self):
        a = self.account("echo")["token"]
        req = dict(base=0,requestId="c"*32,data='{"history":["noodles"]}')
        self.send("PUT","data/echo",req,a)
        self.send("POST","logout",token=a)
        b = self.account("echo","login")["token"]
        self.assertEqual(self.send("GET","data/echo",token=b)["data"],req["data"])
        erase = dict(base=1,requestId="d"*32)
        self.send("DELETE","data/echo",erase,b)
        self.assertTrue(self.send("DELETE","data/echo",erase,b)["replay"])
        self.send("PUT","data/echo",req,b,409)
        self.send("PUT","data/echo",dict(req,base=1,requestId="e"*32),b,409)
        c = self.account("echo","login")["token"]
        self.assertEqual(self.send("GET","data/echo",token=c),dict(revision=2,data=None))

    def test_no_invalid_snapshot(self):
        token = self.account("foxtrot")["token"]
        for data in (None, [], "[]", "invalid"):
            self.send("PUT","data/foxtrot",dict(base=0,requestId="a"*32,data=data),token,400)
        self.assertEqual(self.send("GET","data/foxtrot",token=token)["revision"],0)


if __name__ == "__main__":
    unittest.main()
