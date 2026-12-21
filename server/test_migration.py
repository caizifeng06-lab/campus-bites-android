"""S1 migration acceptance. Uses synthetic isolated databases exclusively."""
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog_store as store
import import_schema
import migrate
import server


def digest(c):
    return hashlib.sha256("\n".join(c.iterdump()).encode()).hexdigest()


class Migration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = migrate.rows()

    def setUp(self):
        c = self.c = server.connect(":memory:")
        self.addCleanup(c.close)
        c.executescript(server.SCHEMA + store.SCHEMA + import_schema.SCHEMA)
        with c:
            self.initial = migrate.load(c, self.rows)

    def test_preserves_all_original_ids_prices_and_references(self):
        c = self.c
        self.assertEqual((self.initial["added"], self.initial["version"]), (545, 1))
        self.assertEqual(self.rows[0]["id"], "f4bf2438-8e3f-377f-8407-0fb95d6195a6")
        self.assertEqual([r["id"] for r in self.rows],
                         [r[0] for r in c.execute("SELECT id FROM menu_offers ORDER BY rowid")])
        self.assertEqual(len({r["id"] for r in self.rows}), 545)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM menu_checks").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT COUNT(cents) FROM menu_sources").fetchone()[0], 231)
        for r in self.rows:
            data = c.execute("""SELECT s.cents,s.raw,o.seed,o.id
                FROM menu_sources s JOIN menu_ids i USING(legacy)
                JOIN menu_offers o ON i.offer_id=o.id WHERE s.legacy=?""", (r["id"],)).fetchone()
            self.assertEqual(r["id"], data["id"])
            self.assertEqual(r, json.loads(data["raw"]))
            self.assertEqual(r, json.loads(data["seed"]))
            self.assertEqual(None if r["price"] is None else round(r["price"] * 100), data["cents"])
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_v04_adoption_and_replay_preserve_manual_price_approval_deletion_permissions(self):
        c = self.c
        first, second = [r["id"] for r in self.rows[:2]]
        with c:
            c.execute("DELETE FROM menu_sources")  # emulate an existing 0.4 store
            c.execute("INSERT INTO users VALUES ('u','uid',X'00',X'00','maintainer',9,NULL)")
            c.execute("INSERT INTO menu_scopes VALUES ('u','粤海')")
            c.execute("INSERT INTO menu_retired VALUES (?,9)", (second,))
            c.execute("INSERT INTO menu_changes VALUES ('id','u','粤海','[]',0,'{}','u',7)")
            c.execute("""INSERT INTO menu_checks VALUES
                         (?, '2026-01-01', '午餐', 0, '供应', 910, '[]', '[]', 1, 'id')""", (first,))
            c.execute("UPDATE menu_offers SET revision=7, seed=? WHERE id=?",
                      (store.dump(dict(self.rows[0], price=9.1)), first))
            c.execute("UPDATE menu_head SET version=9")
        with c:
            result = migrate.load(c, self.rows)
        self.assertEqual((result["added"], result["retired"], result["version"]), (0, 1, 9))
        self.assertGreaterEqual(result["protected"], 1)
        self.assertEqual(c.execute("SELECT cents FROM menu_checks").fetchone()[0], 910)
        self.assertEqual(c.execute("SELECT version FROM menu_retired").fetchone()[0], 9)
        self.assertEqual(c.execute("SELECT campus FROM menu_scopes").fetchone()[0], "粤海")
        self.assertIsNone(c.execute("SELECT snapshot FROM users").fetchone()[0])
        self.assertEqual(json.loads(c.execute("SELECT seed FROM menu_offers WHERE id=?",
                                              (first,)).fetchone()[0])["price"], 9.1)
        before = digest(c)
        with c:
            self.assertEqual(migrate.load(c, self.rows)["added"], 0)
        self.assertEqual(digest(c), before)

    def test_manual_edit_survives_adoption_then_new_source_alias(self):
        c = self.c
        r = self.rows[0]
        with c:
            c.execute("DELETE FROM menu_sources")
            c.execute("UPDATE menu_head SET version=9")
            c.execute("UPDATE menu_offers SET seed=?,revision=7 WHERE id=?",
                      (store.dump(dict(r, price=2.0)), r["id"]))
            migrate.load(c, self.rows)
            source = dict(r, id=str(uuid.uuid4()), price=11)
            result = migrate.load(c, [source])
            self.assertEqual((result["version"], result["protected"]), (9, 1))
            price = c.execute("SELECT seed FROM menu_offers WHERE id=?", (r["id"],)).fetchone()[0]
            self.assertEqual(json.loads(price)["price"], 2.0)

    def test_source_alias_interruption_and_stale_replay(self):
        c = self.c
        original = self.rows[0]
        changed = dict(original, id=str(uuid.uuid4()), url="https://example.org/updated", price=11)
        before = digest(c)
        with self.assertRaisesRegex(RuntimeError, "interruption"), c:
            result = migrate.load(c, [changed, *self.rows[1:]])
            self.assertEqual((result["aliases"], result["version"]), (1, 2))
            raise RuntimeError("interruption")
        self.assertEqual(before, digest(c))
        with c:
            migrate.load(c, [changed, *self.rows[1:]])
        before = digest(c)
        with c:
            migrate.load(c, self.rows)
        self.assertEqual(before, digest(c))
        self.assertEqual(c.execute("SELECT COUNT(*) FROM menu_offers").fetchone()[0], 545)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM menu_sources").fetchone()[0], 546)
        row = c.execute("SELECT seed FROM menu_offers WHERE id=?", (original["id"],)).fetchone()
        self.assertEqual(json.loads(row[0]), dict(changed, id=original["id"]))

    def test_ambiguous_mapping_poisoned_price_and_duplicate_source_rollback(self):
        c = self.c
        r = self.rows[0]
        with c:
            store.insert_offer(c, dict(r, id=str(uuid.uuid4())), 1)
        before = digest(c)
        for bad in [[dict(r, id=str(uuid.uuid4()))], [dict(r, price=1.219)], [r, r]]:
            with self.assertRaises(ValueError), c:
                migrate.load(c, bad)
            self.assertEqual(before, digest(c))

    def test_failed_partial_insert_rolls_back(self):
        c = self.c
        with c:
            c.execute("""CREATE TRIGGER injected BEFORE INSERT ON menu_sources
                WHEN NEW.cents=1324 BEGIN SELECT RAISE(ABORT,'injected'); END""")
        before = digest(c)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "injected"), c:
            migrate.load(c, [dict(self.rows[0], id=str(uuid.uuid4()), price=13.24)])
        self.assertEqual(before, digest(c))


class EndToEnd(unittest.TestCase):
    def test_preview_full_inventory_idempotent_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            db = out / "test.sqlite"
            preview = migrate.run(db, out, preview=True)
            self.assertFalse(db.exists())
            self.assertEqual(preview["added"], 545)
            initial = migrate.run(db, out)
            self.assertEqual(initial["added"], 545)
            with (out / "reconciliation.csv").open(encoding="utf-8-sig") as stream:
                report = list(csv.DictReader(stream))
            self.assertEqual(len(report), 545)
            self.assertEqual({r["legacy_id"] for r in report}, {x["id"] for x in migrate.rows()})
            self.assertEqual(sum(r["kind"] == "校内" for r in report), 325)
            self.assertTrue(all(r["old_fields"] == r["target_fields"] for r in report))
            self.assertEqual(sum(json.loads(r["media"])["kind"] == "同款参考" for r in report), 116)
            self.assertEqual(sum(json.loads(r["media"])["kind"] == "AI 示意" for r in report), 7)
            self.assertEqual(sum(json.loads(r["media"])["kind"] == "缺图" for r in report), 422)
            before = hashlib.sha256(db.read_bytes()).hexdigest()
            self.assertEqual(migrate.run(db, preview=True)["added"], 0)
            self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(), before)
            again = migrate.run(db)
            self.assertEqual((again["added"], again["aliases"], again["version"]), (0, 0, initial["version"]))
            with closing(server.connect(db)) as c:
                self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
