"""0.4 Kotlin Personal snapshots against an isolated, fully migrated menu."""
import hashlib
import json
import sqlite3
import unittest
from unittest.mock import patch

import ledger
import legacy
import server
from test_support import fixture
import import_private


def snapshot(**changes):
    return dict(dict(version=1, profile=dict(campus="粤海", place="", budget=18, likes=["少油"],
                    avoids=["花生"], spice="不辣"), favorites=[], blocked=[], meals=[], history=[]), **changes)


def meal(**changes):
    return dict(dict(id="meal1", at=1797822000123, offer="", name="私有菜名", location="原窗口",
                price=12.35, day="2026-12-21", period="午餐", source="手动录入", rating="喜欢",
                note="太油", action="以后少油", comment="不可写入报告"), **changes)


def history(*items, chosen=""):
    return dict(ids=list(items), chosen=chosen, day="2026-12-21", period="午餐")


class PrivateMigration(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        c = self.c = server.connect(self.db)
        self.addCleanup(c.close)
        c.executescript(legacy.SCHEMA + ledger.SCHEMA)
        self.a, self.b = [r[0] for r in c.execute("SELECT id FROM menu_offers ORDER BY rowid LIMIT 2")]
        c.execute("BEGIN IMMEDIATE")

    def add(self, n, state=None, revision=4):
        uid = f"{n:032x}"
        raw = json.dumps(state, ensure_ascii=False) if isinstance(state, dict) else state
        self.c.execute("""INSERT INTO users(name,uid,salt,password_hash,role,revision,snapshot)
                         VALUES(?,?,X'00',X'00','student',?,?)""", (f"private{n}", uid, revision, raw))
        return uid

    def test_private_01_alias_feedback_history_and_identity(self):
        c = self.c
        c.execute("INSERT INTO menu_ids VALUES('archived',?)", (self.a,))
        first = self.add(1, snapshot(favorites=["archived"], blocked=[self.b],
            meals=[meal(offer="archived", source="公开目录")],
            history=[history("archived", self.b, chosen="archived")]))
        second = self.add(2, snapshot(meals=[meal(name="另一份", price=None)]))
        report = legacy.migrate(c)
        self.assertEqual(report["imported"], 2)
        self.assertEqual(report["quarantined"], 0)
        self.assertEqual(report["accepted"], dict(favorites=1, blocked=1, history=1, meals=2))
        item = ledger.state(c, first)
        self.assertEqual(item["revision"], 4)
        self.assertEqual(item["profile"], snapshot()["profile"])
        self.assertEqual(item["favorites"], [self.a])
        self.assertEqual(item["blocked"], [self.b])
        self.assertEqual(item["history"][0]["chosen"], self.a)
        self.assertEqual(item["history"][0]["ids"], [self.a, self.b])
        record = item["meals"][0]
        self.assertEqual(record["priceCents"], 1235)
        for key in ("id", "at", "day", "period", "name", "location", "action", "note", "rating", "comment"):
            self.assertEqual(record[key], meal()[key])
        isolated = ledger.state(c, second)
        self.assertEqual(isolated["favorites"], [])
        self.assertEqual(isolated["meals"][0]["name"], "另一份")
        self.assertIsNone(isolated["meals"][0]["priceCents"])
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(legacy.migrate(c)["replayed"], 2)
        self.assertEqual(ledger.state(c, first), item)

    def test_private_02_example_orphan_invalid_excluded(self):
        c = self.c
        bad = [meal(id="demo", offer="01", source="教学样例"), meal(id="gone", offer="unknown"),
               meal(id="copy"), meal(id="copy", name="同编号异值"),
               meal(id="long", comment="a"*121), meal(id="invalid", rating="错误"),
               meal(id="bad-action", action="未知操作"), meal(id="day", day="2026-02-29"),
               meal(id="fraction", price=1.005), meal(id="bool", at=True),
               meal(id="floating", action="只避开这道菜"), meal(id="missing", source="公开目录")]
        user = self.add(1, snapshot(favorites=["01", self.b, "unknown"], blocked=["02"], meals=bad+[meal()],
                        history=[history("01"),history(self.a, chosen=self.b),history(self.b)]))
        test_uid = self.add(2, snapshot(meals=[meal()]))
        stats = legacy.migrate(c, excluded_uids={test_uid})
        self.assertEqual(stats["imported"], 1)
        self.assertEqual(stats["quarantined"], 1)
        self.assertGreaterEqual(stats["reasons"]["example"], 4)
        self.assertGreaterEqual(stats["reasons"]["orphan"], 2)
        self.assertEqual(ledger.revision(c, test_uid), 0)
        self.assertFalse(legacy.migrated(c, test_uid))
        item = ledger.state(c, user)
        self.assertEqual(item["favorites"], [self.b])
        self.assertEqual(item["blocked"], [])
        self.assertEqual([m["id"] for m in item["meals"]], ["meal1"])
        self.assertEqual(len(item["history"]), 1)
        self.assertEqual(item["history"][0]["ids"], [self.b])
        self.assertEqual(legacy.migrate(c)["replayed"], 2)
        self.assertEqual(ledger.revision(c, test_uid), 0)

    def test_private_04_deletion_and_existing_ledger_win(self):
        c = self.c
        empty = self.add(1, None, 5)
        archived = self.add(2, snapshot(meals=[meal()]), 2)
        c.execute("INSERT INTO receipts VALUES(?,?,?,?)", ("private2", "delete-receipt",
                  hashlib.sha256(json.dumps(["DELETE", 2, None]).encode()).digest(), 3))
        live = self.add(3, snapshot(favorites=[self.a]))
        active = snapshot(favorites=[self.b])
        del active["version"]
        active["revision"] = 9
        ledger.import_legacy(c, live, active)
        self.add(4, None, 0)
        result = legacy.migrate(c)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["protected"], 1)
        self.assertEqual(ledger.revision(c, empty), 5)
        self.assertEqual(ledger.state(c, empty)["profile"]["campus"], "")
        self.assertEqual(ledger.revision(c, archived), 3)
        self.assertEqual(ledger.state(c, archived)["meals"], [])
        self.assertEqual(ledger.state(c, live)["favorites"], [self.b])
        c.execute("UPDATE users SET snapshot=? WHERE uid=?", (json.dumps(snapshot(meals=[meal()])), empty))
        self.assertEqual(legacy.migrate(c)["imported"], 0)
        self.assertEqual(ledger.state(c, empty)["meals"], [])

    def test_private_05_untrusted_envelope_and_profile(self):
        invalid = ["[]", "{}", "{", '{"version":1,"version":1}', '{"profile":{}}',
                   snapshot(version=True), snapshot(version=2), snapshot(profile={"budget":0}),
                   snapshot(profile={"avoids":["未知"]}),snapshot(uid="owner"),
                   snapshot(favorites="bad"), snapshot(profile={"campus":"未知"})]
        users = [self.add(i, raw) for i,raw in enumerate(invalid,1)]
        result = legacy.migrate(self.c)
        self.assertEqual(result["quarantined"], len(invalid))
        self.assertFalse(any(legacy.migrated(self.c, uid) for uid in users))
        self.assertFalse(any(ledger.revision(self.c, uid) for uid in users))

    def test_torn_restore_equal_revision_delete_wins_in_either_order(self):
        # Two conflicting v1 receipts after a partial restore. An index scan
        # or insertion order must not choose which snapshot is published.
        c = self.c
        for n in (1, 2):
            uid = self.add(n, snapshot(meals=[meal()]))
            raw = c.execute("SELECT snapshot FROM users WHERE uid=?", (uid,)).fetchone()[0]
            operations = [("PUT", raw), ("DELETE", None)]
            if n == 2:
                operations.reverse()
            for index, (op, value) in enumerate(operations):
                digest = hashlib.sha256(json.dumps([op, 3, value]).encode()).digest()
                c.execute("INSERT INTO receipts VALUES(?,?,?,4)", (f"private{n}", str(index), digest))
        result = legacy.migrate(c)
        self.assertEqual((result["deleted"], result["imported"]), (2, 0))
        for n in (1, 2):
            data = ledger.state(c, f"{n:032x}")
            self.assertEqual((data["revision"], data["meals"]), (4, []))

    def test_receipt_only_delete_survives_upgrade_and_snapshot_replay(self):
        c = self.c
        uid = self.add(1, revision=0)
        digest = hashlib.sha256(json.dumps(["DELETE", 4, None]).encode()).digest()
        c.execute("INSERT INTO receipts VALUES('private1','erase',?,5)", (digest,))
        user = c.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone()
        with self.assertRaises(server.Problem) as err:
            server.ready(c, user)
        self.assertEqual(err.exception.status, 503)
        self.assertEqual(legacy.migrate(c)["deleted"], 1)
        server.ready(c, user)
        c.execute("UPDATE users SET revision=4,snapshot=? WHERE uid=?",
                  (json.dumps(snapshot(meals=[meal()])), uid))
        self.assertEqual(legacy.migrate(c)["replayed"], 1)
        data = ledger.state(c, uid)
        self.assertEqual((data["revision"], data["meals"]), (5, []))
        with self.assertRaises(server.Problem) as err:
            ledger.mutate(c, uid, "profile", dict(base=0, requestId="stale_after_erase", data={"budget":15}))
        self.assertEqual(err.exception.status, 409)

    def test_incomplete_migration_marker_does_not_authorize_a_fresh_ledger(self):
        uid = self.add(1, revision=5)
        self.assertEqual(legacy.migrate(self.c)["deleted"], 1)
        user = self.c.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone()
        server.ready(self.c, user)
        self.c.execute("DELETE FROM profiles WHERE uid=?", (uid,))
        self.c.execute("DELETE FROM ledger_heads WHERE uid=?", (uid,))
        with self.assertRaises(server.Problem) as err:
            server.ready(self.c, user)
        self.assertEqual(err.exception.status, 503)
        with self.assertRaisesRegex(RuntimeError, "Incomplete private ledger"):
            legacy.migrate(self.c)

    def test_only_a_matching_newer_put_can_supersede_a_delete(self):
        c = self.c
        deleted = hashlib.sha256(json.dumps(["DELETE", 2, None]).encode()).digest()
        for n in (1, 2):
            uid = self.add(n, snapshot(meals=[meal()]))
            c.execute("INSERT INTO receipts VALUES(?,?,?,3)", (f"private{n}", "old", deleted))
            if n == 1:
                raw = c.execute("SELECT snapshot FROM users WHERE uid=?", (uid,)).fetchone()[0]
                saved = hashlib.sha256(json.dumps(["PUT", 3, raw]).encode()).digest()
                c.execute("INSERT INTO receipts VALUES('private1','new',?,4)", (saved,))
        report = legacy.migrate(c)
        self.assertEqual((report["imported"], report["quarantined"]), (1, 1))
        self.assertEqual(len(ledger.state(c, f"{1:032x}")["meals"]), 1)
        self.assertEqual(ledger.state(c, f"{2:032x}")["meals"], [])

    def test_atomic_failure_preview_and_redaction(self):
        c = self.c
        uid = self.add(1, snapshot(meals=[meal()]))
        self.add(2, snapshot(meals=[meal()]))
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        original = ledger.import_legacy
        def interrupt(conn, owner, state):
            original(conn, owner, state)
            if owner != uid:
                raise sqlite3.OperationalError("synthetic abort")
        with self.assertRaises(sqlite3.OperationalError), c, patch.object(ledger, "import_legacy", interrupt):
            legacy.migrate(c)
        self.assertFalse(legacy.migrated(c, uid))
        self.assertEqual(ledger.revision(c, uid), 0)
        preview = import_private.run(self.db)
        self.assertEqual(preview["imported"], 2)
        self.assertFalse(legacy.migrated(c, uid))
        result = import_private.run(self.db, publish=True)
        self.assertTrue(legacy.migrated(c, uid))
        self.assertEqual(ledger.revision(c, uid), 4)
        for value in (uid,"private1","私有菜名","不可写入报告"):
            self.assertNotIn(value, json.dumps(result, ensure_ascii=False))
        self.assertEqual(import_private.run(self.db, publish=True)["replayed"], 2)

    def test_private_04_wsgi_cutover_and_tombstone(self):
        from io import BytesIO
        from wsgiref.util import setup_testing_defaults
        c = self.c
        uid = self.add(1, snapshot(meals=[meal()]))
        raw = c.execute("SELECT snapshot FROM users WHERE uid=?", (uid,)).fetchone()[0]
        digest = hashlib.sha256(json.dumps(["PUT", 3, raw]).encode()).digest()
        c.execute("INSERT INTO receipts VALUES(?,?,?,?)", ("private1", "put-receipt", digest, 4))
        token = "isolated-migration"
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(token.encode()).digest(),
                                                         "private1", 9_999_999_999))
        c.commit()
        app = server.application(self.db)
        def send(path, payload=None, status=200):
            body = b"" if payload is None else json.dumps(payload).encode()
            env = dict(PATH_INFO=path, REQUEST_METHOD="GET" if payload is None else "POST",
                       CONTENT_TYPE="application/json", CONTENT_LENGTH=str(len(body)),
                       HTTP_AUTHORIZATION="Bearer "+token)
            setup_testing_defaults(env)
            env["wsgi.input"] = BytesIO(body)
            result = []
            response = b"".join(app(env, lambda code, headers: result.append(int(code[:3]))))
            self.assertEqual(result, [status])
            return json.loads(response)
        request = dict(base=4, requestId="delete_legacy_001", data=dict(id="meal1", delete=True))
        self.assertEqual(send("/v2/me/meals", request, 503)["error"], "migration_required")
        self.assertFalse(legacy.migrated(c, uid))
        self.assertEqual(import_private.run(self.db, True)["imported"], 1)
        self.assertEqual(send("/v2/me")["meals"][0]["priceCents"], 1235)
        self.assertEqual(send("/v2/me/meals", request)["revision"], 5)
        self.assertEqual(import_private.run(self.db, True)["replayed"], 1)
        self.assertEqual(send("/v2/me")["meals"], [])
        send("/v1/data/private1", status=410)
        self.assertEqual(send("/v2/me")["revision"], 5)
