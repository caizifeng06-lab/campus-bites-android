"""US09. Synthetic sign-in, account recovery and partial restore regressions, no external service."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import legacy
import server
from test_support import fixture
from test_legacy import snapshot, meal


class AccountRecovery(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.api = server.application(self.db)
        self.c = server.connect(self.db)
        self.addCleanup(self.c.close)
        self.credentials = {key:dict(user="demo_"+uuid4().hex[:10],password=uuid4().hex)
                            for key in ("a","b","staff")}
        self.sessions = {}
        self.login("a","first",register=True)
        self.scope = dict(campus="粤海", day="2026-12-21", period="午餐")
        self.dish = dict(name="合成演练餐", day=self.scope["day"], period="午餐", source="手填")

    def call(self, path, session="", body=None, expect=200, method=None, **query):
        raw = json.dumps(body).encode() if body is not None else b""
        auth = "Bearer "+self.sessions[session]["token"] if session else ""
        env = dict(REQUEST_METHOD=method or ("POST" if raw else "GET"), PATH_INFO=path,
                   CONTENT_LENGTH=str(len(raw)), CONTENT_TYPE="application/json",
                   QUERY_STRING=urlencode(query), HTTP_AUTHORIZATION=auth)
        env["wsgi.input"] = BytesIO(raw)
        codes = []
        def start(code, headers):
            codes.append(int(code[:3]))
            self.assertEqual(dict(headers)["Cache-Control"],"no-store")
        result = json.loads(b"".join(self.api(env,start)))
        self.assertEqual(codes,[expect],result.get("error"))
        if expect>=400:
            self.assertTrue("error" in result)
            self.assertFalse(result.keys() & {"token","uid","password","profile","meals","feedback","result"})
        return result

    def login(self, who, session, *, register=False):
        path = "/v1/register" if register else "/v1/login"
        data = self.call(path,body=self.credentials[who])
        self.assertTrue(data["uid"] and data["token"])
        self.assertTrue(data["role"] == ("maintainer" if who=="staff" else "student"))
        self.assertEqual(data["scopes"],["粤海"] if who=="staff" else [])
        self.sessions[session] = data

    def write(self, resource, data, base, session="first", expect=200):
        payload = dict(requestId=uuid4().hex,base=base,data=data)
        return self.call("/v2/me/"+resource,session,payload,expect)

    def test_expiry_is_exclusive_and_bad_restored_expiry_never_grants_access(self):
        self.login("b","other",register=True)
        now = self.sessions["first"]["expires"]-1
        with patch.object(server.time,"time",return_value=now):
            self.call("/v2/me","first")
            for invalid in (now, now-1, "invalid", now+86.5):
                with self.subTest(expiry_type=type(invalid).__name__), self.c:
                    self.c.execute("UPDATE sessions SET expires=? WHERE owner=?",
                                   (invalid,self.credentials["a"]["user"]))
                    self.c.commit()
                    self.call("/v2/me","first",expect=401)
                    self.write("profile",dict(budget=18),0,expect=401)
                    self.call("/v2/me","other")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM ledger_heads").fetchone()[0],0)

    def test_malformed_base_must_not_be_treated_as_a_valid_version(self):
        for invalid in (True, 0.0, None, -1, "0",2**63):
            with self.subTest(kind=type(invalid).__name__):
                self.write("profile",dict(budget=20),invalid,expect=400)
        self.assertEqual(self.call("/v2/me","first")["revision"],0)

    def test_nonintegral_or_unmatched_head_rejected_on_login_read_and_write(self):
        self.login("b","other",register=True)
        self.write("profile",dict(budget=17),0)
        for bad in (0, 2, 1.5, "invalid"):
            with self.subTest(kind=type(bad).__name__, value=bad):
                with self.c:
                    self.c.execute("UPDATE ledger_heads SET revision=? WHERE uid=?",(bad,self.sessions["first"]["uid"]))
                self.call("/v2/me","first",expect=503)
                self.call("/v2/me/profile","first",expect=503)
                self.write("profile",dict(budget=14),1,expect=503)
                self.call("/v1/login",body=self.credentials["a"],expect=503)
                self.assertEqual(self.call("/v2/me","other")["revision"],0)
        with self.c:
            self.c.execute("UPDATE ledger_heads SET revision=1 WHERE uid=?",(self.sessions["first"]["uid"],))
        self.assertEqual(self.call("/v2/me","first")["profile"]["budget"],17)

    def test_restored_meal_must_not_override_a_current_deletion_receipt(self):
        first = self.write("meals",self.dish,0)
        saved = self.c.execute("SELECT * FROM meals").fetchone()
        self.write("meals",dict(id=first["result"]["id"],delete=True),1)
        self.assertEqual(self.call("/v2/me","first")["meals"],[])
        # Simulate a torn offline copy with the meals table from the earlier snapshot.
        with self.c:
            self.c.execute("INSERT INTO meals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",tuple(saved))
        self.call("/v2/me","first",expect=503)
        self.call("/v2/me/meals","first",expect=503)
        self.call("/v2/me/requests/"+first["requestId"],"first",expect=503)
        self.call("/v2/selection","first",self.scope,503)
        self.write("profile",dict(budget=13),2,expect=503)

    def test_incomplete_latest_receipt_is_not_a_successful_snapshot(self):
        change = self.write("meals",self.dish,0)
        for invalid in (None,"[]","invalid"):
            with self.subTest(value=invalid):
                with self.c:
                    self.c.execute("UPDATE ledger_requests SET result=? WHERE request_id=?",
                                   (invalid,change["requestId"]))
                self.call("/v2/me","first",expect=503)
                self.call("/v2/me/requests/"+change["requestId"],"first",expect=503)
                self.write("profile",dict(budget=20),1,expect=503)

    def test_guest_registration_relogin_and_independent_session_logout(self):
        for route in ("/v2/selection", "/v2/directory"):
            public = self.call(route,body=self.scope)
            self.assertFalse(public.keys() & {"uid","user","token","meals","profile"})
        for suffix in ("","/profile","/history","/feedback","/marks","/meals","/report"):
            self.call("/v2/me"+suffix,expect=401)
        self.write("meals",self.dish,0,session="",expect=401)
        self.call("/v1/register",body=self.credentials["a"],expect=409)
        self.call("/v1/register",body=dict(self.credentials["b"],role="maintainer"),expect=400)
        self.call("/v1/login",body=dict(self.credentials["a"],password=uuid4().hex),expect=401)
        self.assertEqual(self.c.execute("SELECT count(*) FROM users").fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT count(*) FROM sessions").fetchone()[0],1)
        profile = dict(campus="粤海",budget=17,avoids=["花生"],strictNoSpice=True,onboardingState="completed")
        self.write("profile",profile,0)
        receipt = self.write("meals",self.dish,1)
        self.login("a","second")
        a,b = self.sessions["first"],self.sessions["second"]
        self.assertTrue(a["uid"] == b["uid"] and a["token"] != b["token"])
        self.assertEqual(b["revision"],2)
        second = self.call("/v2/me","second")
        self.assertTrue(second["uid"] == a["uid"])
        self.assertTrue(all(second["profile"][k]==v for k,v in profile.items()))
        self.assertEqual([m["id"] for m in second["meals"]],[receipt["result"]["id"]])
        self.assertFalse(second.keys() & {"token","password","snapshot","salt","password_hash"})
        self.write("profile",dict(budget=11),2,"second")
        self.assertEqual(self.call("/v2/me","first")["profile"]["budget"],11)
        self.write("profile",dict(budget=21),2,expect=409)
        self.call("/v1/logout","first",{})
        self.call("/v2/me","first",expect=401)
        self.write("profile",dict(budget=15),3,expect=401)
        self.assertEqual(self.call("/v2/me","second")["revision"],3)
        self.login("a","renewed")
        self.assertEqual(self.call("/v2/me","renewed")["profile"]["budget"],11)

    def test_student_and_maintainer_cannot_read_write_or_undo_another_ledger(self):
        self.login("b","other",register=True)
        with self.c:
            auth = self.credentials["staff"]
            server.create_user(self.c,auth["user"],auth["password"],"maintainer","粤海")
        self.login("staff","admin")
        self.write("profile",dict(budget=19,avoids=["鸡蛋"]),0)
        saved = self.write("meals",self.dish,1)
        key = saved["result"]["id"]
        self.write("feedback",dict(mealId=key,note="太油",action="以后少油"),2)
        before = self.call("/v2/me","first")
        for actor in ("other","admin"):
            own = self.call("/v2/me",actor)
            self.assertTrue(own["uid"]!=before["uid"])
            self.assertEqual((own["revision"],own["meals"],own["profile"]["avoids"]),(0,[],[]))
            self.assertEqual(self.call("/v2/me/feedback",actor)["feedback"],[])
            self.assertEqual(self.call("/v2/selection",actor,self.scope)["effective"]["lessOilSources"],[])
            for field in ("uid","owner","user"):
                identity = {field:before["uid"]}
                self.call("/v2/me",actor,expect=403,**identity)
                request = dict(requestId=uuid4().hex,base=0,data={"budget":10})
                self.call("/v2/me/profile",actor,request|identity,403)
                self.call("/v2/selection",actor,self.scope|identity,403)
            self.call("/v2/me/requests/"+saved["requestId"],actor,expect=404)
            self.write("meals",dict(id=key,delete=True),0,actor,404)
            self.write("feedback",dict(mealId=key,comment="尝试覆盖"),0,actor,404)
            self.write("undo",dict(target=saved["requestId"]),0,actor,404)
            for method in ("GET","PUT","DELETE"):
                self.call("/v1/data/"+self.credentials["a"]["user"],actor,expect=403,method=method)
            self.assertEqual(self.call("/v2/me",actor)["revision"],0)
        self.assertTrue(self.call("/v2/me","first")==before)

    def test_lost_write_recovers_once_delete_survives_restart_and_old_snapshot(self):
        self.login("a","second")
        data = dict(requestId=uuid4().hex,base=0,data=self.dish)
        api = self.api
        def disconnect(env,start):
            def drop(status,headers):
                self.assertTrue(status.startswith("200"))
                raise TimeoutError()
            return api(env,drop)
        with patch.object(self,"api",disconnect), self.assertRaises(TimeoutError):
            self.call("/v2/me/meals","first",data)
        path = "/v2/me/requests/"+data["requestId"]
        remote = self.call(path,"second")
        self.assertEqual((remote["revision"],remote["currentRevision"]),(1,1))
        same = self.call("/v2/me/meals","second",data)
        self.assertTrue(same["replay"])
        self.assertEqual(same["result"]["id"],remote["result"]["id"])
        self.call("/v2/me/meals","first",dict(data,data=dict(self.dish,priceCents=500)),409)
        self.assertEqual(len(self.call("/v2/me","first")["meals"]),1)
        self.write("meals",dict(id=remote["result"]["id"],delete=True),1,"second")
        self.call("/v2/me/meals","first",data,409)
        self.write("meals",self.dish,1,expect=409)
        old = self.call(path,"first")
        self.assertFalse(old.keys() & {"result","liveMealId"})
        self.assertEqual((old["revision"],old["currentRevision"]),(1,2))
        for method in ("GET","PUT","DELETE"):
            self.call("/v1/data/"+self.credentials["a"]["user"],"first",expect=410,method=method)
        # Simulate restoring an old v1 snapshot beside the newer committed v2 deletion.
        old_data = json.dumps(snapshot(meals=[meal(name=self.dish["name"])]))
        with self.c:
            self.c.execute("UPDATE users SET snapshot=?,revision=1 WHERE uid=?",
                           (old_data,self.sessions["first"]["uid"]))
        self.call("/v2/me","first",expect=503)
        with self.c:
            self.c.execute("BEGIN IMMEDIATE")
            self.assertEqual(legacy.migrate(self.c)["protected"],1)
        self.api = server.application(self.db)
        self.login("a","renewed")
        current = self.call("/v2/me","renewed")
        self.assertEqual((current["revision"],current["meals"],current["profile"]["avoids"]),(2,[],[]))
        with self.c:
            self.c.execute("BEGIN IMMEDIATE")
            self.assertEqual(legacy.migrate(self.c)["replayed"],1)
        self.call("/v2/me/meals","renewed",data,409)
        self.assertEqual(self.call("/v2/me/report","renewed")["report"]["count"],0)

    def test_orphaned_profile_and_missing_current_meal_fail_closed(self):
        meal_response = self.write("meals",self.dish,0)
        with self.c:
            self.c.execute("DELETE FROM meals WHERE id=?",(meal_response["result"]["id"],))
        self.call("/v2/me","first",expect=503)
        self.login("b","other",register=True)
        other = self.sessions["other"]["uid"]
        with self.c:
            self.c.execute("INSERT INTO ledger_heads VALUES(?,0)",(other,))
            self.c.execute("INSERT INTO profiles VALUES(?,'budget','14')",(other,))
        self.call("/v2/me","other",expect=503)
        self.write("profile",dict(budget=10),0,"other",503)

    def test_profile_restored_from_an_older_revision_is_not_a_valid_snapshot(self):
        self.write("profile",dict(budget=12,likes=["家常"]),0)
        self.write("profile",dict(budget=18),1)
        with self.c:
            self.c.execute("UPDATE profiles SET value='12' WHERE field='budget'")
        self.call("/v2/me","first",expect=503)
        self.call("/v1/login",body=self.credentials["a"],expect=503)
        with self.c:
            self.c.execute("UPDATE profiles SET value='18' WHERE field='budget'")
        self.assertEqual(self.call("/v2/me","first")["profile"]["budget"],18)

    def test_damaged_profile_values_do_not_become_anonymous_or_empty_defaults(self):
        self.write("profile",dict(budget=12,avoids=["花生"]),0)
        self.write("meals",self.dish,1)
        for damaged in ("invalid","true",'"12"',"0","[]"):
            with self.subTest(value=damaged):
                with self.c:
                    self.c.execute("UPDATE profiles SET value=? WHERE field='budget'",(damaged,))
                self.call("/v2/me","first",expect=503)
                self.call("/v2/selection","first",self.scope,503)
                self.write("profile",dict(budget=13),2,expect=503)
        with self.c:
            self.c.execute("UPDATE profiles SET value='12' WHERE field='budget'")
        self.assertEqual(self.call("/v2/me","first")["profile"]["avoids"],["花生"])

    def test_revision_storage_limit_cannot_wrap_or_reset_the_ledger(self):
        maximum=2**63-1
        with self.c:
            self.c.execute("INSERT INTO ledger_heads VALUES(?,?)",(self.sessions["first"]["uid"],maximum))
        self.assertEqual(self.call("/v2/me","first")["revision"],maximum)
        self.assertEqual(self.write("profile",dict(budget=10),maximum,expect=503)["error"],
                         "ledger_revision_exhausted")
        self.assertEqual(self.call("/v2/me","first")["revision"],maximum)

    def test_restore_after_unrelated_write_does_not_revive_deleted_private_rows(self):
        key = self.write("meals",self.dish,0)["result"]["id"]
        self.write("feedback",dict(mealId=key,note="太油"),1)
        offer = self.c.execute("SELECT id FROM menu_offers LIMIT 1").fetchone()[0]
        self.write("history",dict(day=self.scope["day"],period="午餐",ids=[offer],chosen=""),2)
        revision = 3
        for table,area,params in (("feedback","feedback",dict(mealId=key,delete=True)),
                                  ("selection_history","history",dict(delete=True)),
                                  ("meals","meals",dict(id=key,delete=True))):
            with self.subTest(table=table):
                saved = self.c.execute(f"SELECT * FROM {table}").fetchone()
                deleted = self.write(area,params,revision)
                self.write("profile",dict(budget=revision),revision+1)
                revision += 2
                self.assertNotIn("result",self.call("/v2/me/requests/"+deleted["requestId"],"first"))
                with self.c:
                    fields = ",".join("?" for _ in saved)
                    self.c.execute(f"INSERT INTO {table} VALUES({fields})",tuple(saved))
                try:
                    self.call("/v2/me","first",expect=503)
                    self.write("profile",dict(budget=8),revision,expect=503)
                finally:
                    with self.c:
                        self.c.execute(f"DELETE FROM {table}")
                # A deliberate undo after the inconsistent copy is removed must remain legal.
                self.write("undo",dict(target=deleted["requestId"]),revision)
                revision += 1
                self.assertEqual(self.call("/v2/me","first")["revision"],revision)

    def test_restore_malformed_source_version_never_bypasses_migration(self):
        with self.c:
            self.c.execute("UPDATE users SET revision=2")
        with self.c:
            self.c.execute("BEGIN IMMEDIATE")
            self.assertEqual(legacy.migrate(self.c)["deleted"],1)
        self.assertEqual(self.call("/v2/me","first")["revision"],2)
        for invalid in (-1,1.5,"invalid"):
            with self.subTest(kind=type(invalid).__name__):
                with self.c:
                    self.c.execute("UPDATE legacy_imports SET source_revision=?",(invalid,))
                self.assertEqual(self.call("/v2/me","first",expect=503)["error"],"migration_required")
