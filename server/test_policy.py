"""Isolated policy tests. All times are service-side UTC seconds."""
import datetime as dt
import hashlib
import sqlite3
import unittest
from unittest.mock import patch

import policy


NOON = int(dt.datetime.fromisoformat("2026-12-21T12:00:00+08:00").timestamp())


class PolicyTest(unittest.TestCase):
    def setUp(self):
        clock = patch.object(policy, "now", return_value=NOON)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA foreign_keys=ON;
          CREATE TABLE users(name TEXT PRIMARY KEY, role TEXT);
          CREATE TABLE menu_scopes(owner TEXT, campus TEXT);
          CREATE TABLE sessions(digest BLOB,owner TEXT,expires INT);
          INSERT INTO users VALUES('a','maintainer'),('b','maintainer'),('c','student'),('x','maintainer');
          INSERT INTO menu_scopes VALUES('a','粤海'),('b','粤海'),('c','粤海'),('x','丽湖');
          CREATE TABLE menu_offers(id TEXT PRIMARY KEY,window_id TEXT);
          CREATE TABLE menu_windows(id TEXT PRIMARY KEY,place_id TEXT);
          CREATE TABLE menu_places(id TEXT PRIMARY KEY,campus TEXT);
          INSERT INTO menu_places VALUES('p','粤海'),('q','丽湖');
          INSERT INTO menu_windows VALUES('w','p'),('v','q');
          INSERT INTO menu_offers VALUES('ok','w'),('other','v');
        """ + policy.SCHEMA)
        with self.assertRaises(ValueError):
            policy.get(self.db)
        policy.install(self.db)
        self.db.commit()

    def propose(self, change, actor="a", **times):
        return policy.draft(self.db, actor, "粤海", policy.get(self.db)["config_version"], change, **times)

    def release(self, change, **times):
        return policy.publish(self.db, "b", self.propose(change, **times))

    def test_preview_authority_concurrency_and_rollback(self):
        change = {"budgets": [9, 15, 22], "announcement": "窗口调整"}
        for actor in ["x", "c", "missing"]:
            with self.assertRaises(PermissionError):
                self.propose(change, actor)
        first = self.propose(change)
        second = self.propose({"defaultBudget": 12})
        self.assertEqual(policy.preview(self.db, "b", first)["diff"]["budgets"]["after"], change["budgets"])
        self.assertEqual(policy.get(self.db)["config_version"], 1)
        for actor in ["a", "x", "c"]:
            with self.assertRaises(PermissionError):
                policy.publish(self.db, actor, first)
        version = policy.publish(self.db, "b", first)
        self.assertGreater(version, 1)
        with self.assertRaises(ValueError):
            policy.publish(self.db, "b", second)
        self.assertEqual(policy.get(self.db, "粤海")["budgets"], change["budgets"])
        self.assertNotEqual(policy.get(self.db, "丽湖")["budgets"], change["budgets"])
        policy.install(self.db)
        self.assertEqual(policy.get(self.db)["config_version"], version)
        self.assertGreater(policy.rollback(self.db, "b", "粤海", version), version)
        self.assertNotEqual(policy.get(self.db)["budgets"], change["budgets"])
        self.assertIn("rollback", [item["action"] for item in policy.history(self.db, "b", "粤海")])

    def test_abort_and_revoke(self):
        with self.assertRaises(RuntimeError), self.db:
            self.release({"announcement": "未提交"})
            raise RuntimeError()
        self.assertEqual(policy.get(self.db)["config_version"], 1)
        draft = self.propose({"announcement": "撤回"})
        policy.withdraw(self.db, "a", draft)
        with self.assertRaises(ValueError):
            policy.publish(self.db, "b", draft)
        new = self.propose({"announcement": "无权"})
        self.db.execute("DELETE FROM menu_scopes WHERE owner='b'")
        with self.assertRaises(PermissionError):
            policy.publish(self.db, "b", new)

    def test_temporal_boundaries_and_evidence(self):
        def eligible(t, day="2026-12-21", period="午餐"):
            return policy.active(self.db, "粤海", day, period, t)
        self.assertEqual(policy.current_period(self.db), "午餐")
        self.assertTrue(eligible(NOON - 30))
        self.assertFalse(eligible(NOON + 1))
        self.assertFalse(eligible(NOON - 3600*2))
        self.assertFalse(eligible(NOON, "2026-12-22"))
        self.assertFalse(eligible(NOON, period="早餐"))
        self.release({"ttlSeconds": 60})
        self.now.return_value += 60
        self.assertFalse(eligible(NOON))
        self.assertTrue(eligible(NOON + 1))
        self.now.return_value = NOON + 3*3600
        self.assertEqual(policy.current_period(self.db), "晚餐")
        self.assertFalse(eligible(self.now.return_value))
        self.now.return_value = NOON + 12*3600
        self.assertEqual(policy.today(self.db), "2026-12-22")
        self.release({"dayStart": 60})
        self.assertEqual(policy.today(self.db), "2026-12-21")
        self.release({"holidays": ["2026-12-21"]})
        self.assertFalse(eligible(self.now.return_value, period="夜宵"))

    def test_no_overlap_and_automatic_expiry(self):
        original = policy.get(self.db)
        v = self.release({"announcement": "限时"}, starts=NOON+60, ends=NOON+120)
        self.assertEqual(policy.get(self.db), original)
        with self.assertRaises(ValueError):
            self.release({"announcement": "重叠"}, starts=NOON+90, ends=NOON+150)
        self.now.return_value += 60
        self.assertEqual(policy.get(self.db)["announcement"], "限时")
        self.assertEqual(policy.get(self.db)["config_version"], v)
        self.now.return_value += 60
        self.assertEqual(policy.get(self.db)["announcement"], original["announcement"])
        self.assertGreater(policy.get(self.db)["config_version"], v)

    def test_reject_unsafe_configuration(self):
        for data in [
            {"schema_version": 99}, {"allowUnknown": True}, {"budgets": [True, 15]},
            {"tags": ["清淡", "清淡"]}, {"budgets": [15, 1]}, {"defaultBudget": 501},
            {"announcement": "<script>alert('x')</script>"}, {"help": "javascript:alert(1)"},
            {"topN": 4}, {"weights": {"admin": 1}}, {"ttlSeconds": 0},
            {"holidays": ["2026-02-29"]}, {"synonyms": {"花生": "不存在"}},
            {"periods": ["午餐"]}, {"flags": {"disableHardRules": True}},
            {"slots": dict(policy.get(self.db)["slots"], 午餐=[10, 1300])},
            {"pins": [{"id": "other", "from": NOON, "to": NOON+60}]},
            {"pins": [{"id": "missing", "from": NOON, "to": NOON+60}]},
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.propose(data)
        self.release({"pins": [{"id": "ok", "from": NOON, "to": NOON+60}]})
        self.assertEqual(policy.get(self.db)["pins"][0]["id"], "ok")

    def test_cli_session(self):
        self.db.execute("INSERT INTO sessions VALUES(?,?,?)",
                        (hashlib.sha256(b"fixture").digest(), "a", NOON+1))
        self.assertEqual(policy.operator(self.db, "fixture"), "a")
        self.now.return_value += 1
        with self.assertRaises(PermissionError):
            policy.operator(self.db, "fixture")

    def test_scheduled_cancellation_and_early_rollback(self):
        v = self.release({"announcement": "明日"}, starts=NOON+60)
        cancelled = policy.rollback(self.db, "a", "粤海", 1)
        self.assertGreater(cancelled, v)
        self.now.return_value = NOON+61
        self.assertEqual(policy.get(self.db)["announcement"], "")
        v = self.release({"announcement": "临时"}, ends=NOON+90)
        self.assertEqual(policy.get(self.db)["announcement"], "临时")
        rollback = policy.rollback(self.db, "a", "粤海", v)
        self.now.return_value = NOON+100
        self.assertEqual(policy.get(self.db)["config_version"], rollback)
        self.assertEqual(policy.get(self.db)["announcement"], "")

    def test_old_evidence_cannot_be_extended(self):
        self.assertEqual(policy.expires(self.db, "粤海", NOON), NOON+3*3600)
        self.release({"ttlSeconds": 60})
        self.now.return_value += 70
        self.release({"ttlSeconds": 600})
        self.assertEqual(policy.expires(self.db, "粤海", NOON), NOON+60)
        self.assertFalse(policy.active(self.db, "粤海", "2026-12-21", "午餐", NOON))

    def test_command_round_trip(self):
        from pathlib import Path
        import io
        import json
        import tempfile
        from contextlib import closing, redirect_stdout
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "隔离环境.sqlite"
            with closing(sqlite3.connect(path)) as db:
                self.db.backup(db)
                with db:
                    for name in ("a", "b"):
                        db.execute("INSERT INTO sessions VALUES(?,?,?)",
                                   (hashlib.sha256(name.encode()).digest(), name, NOON+100))

            def run(actor, *argv):
                stream = io.StringIO()
                with patch("getpass.getpass", return_value=actor), redirect_stdout(stream), \
                        patch("sys.argv", ["policy.py", "--db", str(path), *argv]):
                    policy.cli()
                return json.loads(stream.getvalue())

            payload = Path(root) / "修改.json"
            payload.write_text('{"announcement":"新公告"}', encoding="utf-8")
            self.assertEqual(run("a", "show", "粤海")["config_version"], 1)
            draft_id = str(run("a", "draft", "粤海", "1", str(payload)))
            self.assertEqual(run("b", "preview", draft_id)["author"], "a")
            self.assertEqual(run("b", "publish", draft_id), 2)
            self.assertEqual(run("b", "show", "粤海")["announcement"], "新公告")
            self.assertEqual(run("b", "rollback", "粤海", "2"), 3)
            self.assertEqual(run("a", "history", "粤海")[-1]["action"], "rollback")

    def test_new_site_requires_scope_not_self_grants(self):
        self.db.execute("INSERT INTO menu_scopes VALUES ('a','丽湖')")
        with self.assertRaises(PermissionError):
            policy.provision(self.db, "a", "b", "测试校区", 1)
        self.db.execute("INSERT INTO menu_scopes VALUES ('b','丽湖')")
        with self.assertRaises(PermissionError):
            policy.provision(self.db, "a", "a", "测试校区", 1)
        self.assertEqual(policy.provision(self.db, "a", "b", "测试校区", 1), 1)
        self.assertIn("测试校区", policy.get(self.db)["campuses"])
        self.assertGreater(policy.get(self.db)["config_version"], 1)
        self.assertEqual(policy.get(self.db, "测试校区")["pins"], [])
        with self.assertRaises(PermissionError):
            policy.history(self.db, "a", "测试校区")

    def test_feedback_threshold_bounds(self):
        self.assertEqual(policy.get(self.db)["feedbackThreshold"], 2)
        for value in [1, 21, 3.0, True, "2", None]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.propose({"feedbackThreshold": value})
        self.release({"feedbackThreshold": 20})
        self.assertEqual(policy.get(self.db)["feedbackThreshold"], 20)
