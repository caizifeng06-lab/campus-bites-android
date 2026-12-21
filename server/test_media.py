"""Read the pinned migration inputs, never the working Android tree or a live database."""
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from contextlib import closing, redirect_stdout
import io
import json
import tempfile

import catalog_store as store
import import_schema
import server
import media

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import import_media
import migrate


class MediaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = migrate.rows()

    def setUp(self):
        c = self.c = server.connect(":memory:")
        self.addCleanup(c.close)
        c.executescript(server.SCHEMA + store.SCHEMA + import_schema.SCHEMA + media.SCHEMA + server.ledger.SCHEMA)
        c.execute("BEGIN IMMEDIATE")
        store.import_seeds(c, self.rows)
        self.stats = import_media.load(c, self.rows)
        self.offer = next(r["id"] for r in self.rows if r["name"] == "麻婆豆腐"
                          and r["place"] == "南区二楼餐厅" and not r["stall"])
        for name, role, campus in [("student", "student", "粤海"), ("manager", "maintainer", "粤海"),
                                   ("peer", "maintainer", "丽湖")]:
            c.execute("""INSERT INTO users(name,uid,salt,password_hash,role)
                         VALUES(?,?,X'00',X'00',?)""", (name, name, role))
            c.execute("INSERT INTO menu_scopes VALUES(?,?)", (name, campus))

    def test_inventory(self):
        self.assertEqual([self.stats[k] for k in ("photos", "reference", "illustration", "missing")],
                         [90, 116, 7, 422])
        images, illustrations, missing = set(), [], []
        for row in self.rows:
            raw = media.inventory(self.c, row["id"])
            item = media.lookup(self.c, row["id"])
            if raw["kind"] == "缺图":
                self.assertIsNone(item)
                missing.append(row["id"])
            elif raw["kind"] == "AI 示意":
                self.assertIsNone(item)
                self.assertEqual(raw["status"], "quarantine")
                self.assertIn("tile=", raw["source"])
                illustrations.append(raw)
            else:
                self.assertEqual(item["kind"], "同款参考")
                self.assertTrue(all(item[k] for k in ("author", "source", "license", "terms", "width", "height")))
                mime, data = media.fetch(self.c, item["url"])
                self.assertEqual(mime, "image/jpeg")
                self.assertEqual(hashlib.sha256(data).hexdigest(), item["sha256"])
                images.add(item["sha256"])
        self.assertEqual((len(images), len(illustrations), len(missing)), (90, 7, 422))
        self.assertEqual(media.lookup(self.c, self.offer)["author"], "Sichuanfoodlover")

    def test_change_rollback_and_withdrawn_reimport(self):
        c = self.c
        first = media.lookup(c, self.offer)
        start = media.version(c)
        args = ("manager", self.offer, "ref_2_9", start, "隔离环境测试替换")
        preview = media.change(c, *args, preview=True)
        self.assertEqual((preview["before"], preview["after"]), ("ref_1_0", "ref_2_9"))
        self.assertEqual(media.version(c), start)
        media.change(c, *args)
        replacement = media.lookup(c, self.offer)
        self.assertNotEqual(first["sha256"], replacement["sha256"])
        self.problem(404, media.fetch, first["url"])
        self.problem(409, media.change, *args)
        media.change(c, "manager", self.offer, None, start+1, "撤销替换", rollback=True)
        restored = media.lookup(c, self.offer)
        self.assertEqual(restored["sha256"], first["sha256"])
        self.assertNotEqual(first["url"], restored["url"])
        self.problem(404, media.fetch, first["url"])
        self.problem(404, media.fetch, replacement["url"])
        media.change(c, "manager", self.offer, None, start+2, "撤图")
        self.assertEqual(import_media.load(c, self.rows)["added"], 0)
        self.assertEqual(media.version(c), start+3)
        self.assertIsNone(media.lookup(c, self.offer))
        self.problem(404, media.fetch, restored["url"])
        self.assertEqual([r["actor"] for r in media.history(c, "manager", self.offer)][:3],
                         ["manager"] * 3)

    def problem(self, code, operation, *args):
        with self.assertRaises(store.Problem) as hit:
            operation(self.c, *args)
        self.assertEqual(hit.exception.status, code)

    def test_rights_and_scope(self):
        start = media.version(self.c)
        for actor in ("student", "peer", "unknown"):
            self.problem(403, media.change, actor, self.offer, None, start, "撤回")
        self.problem(403, media.change, "manager", self.offer, "illustration_21", start, "无授权")
        self.problem(404, media.change, "manager", self.offer, "missing", start, "不存在")
        self.assertEqual(media.version(self.c), start)
        url = media.lookup(self.c, self.offer)["url"]
        self.c.execute("UPDATE media_assets SET license='unknown' WHERE asset='ref_1_0'")
        self.assertIsNone(media.lookup(self.c, self.offer))
        self.problem(404, media.fetch, url)

    def test_revocation_all_scopes_and_transaction_abort(self):
        c = self.c
        links = c.execute("SELECT offer_id FROM offer_media WHERE asset='ref_4_0'").fetchall()
        self.assertEqual(len(links), 2)
        urls = [media.lookup(c, r[0])["url"] for r in links]
        start = media.version(c)
        self.problem(403, media.revoke_asset, "manager", "ref_4_0", start, "撤回许可")
        c.execute("INSERT INTO menu_scopes VALUES('manager','丽湖')")
        c.execute("SAVEPOINT interrupted")
        media.revoke_asset(c, "manager", "ref_4_0", start, "撤回许可")
        for url in urls:
            self.problem(404, media.fetch, url)
        c.execute("ROLLBACK TO interrupted")
        self.assertEqual(media.version(c), start)
        for url in urls:
            self.assertTrue(media.fetch(c, url)[1])
        media.revoke_asset(c, "manager", "ref_4_0", start, "撤回许可")
        import_media.load(c, self.rows)
        self.assertTrue(all(media.lookup(c, r[0]) is None for r in links))
        self.problem(403, media.change, "manager", self.offer, "ref_4_0", start+1, "恢复")

    def test_retired_offer_and_digest_mismatch(self):
        c = self.c
        item = media.lookup(c, self.offer)
        c.execute("INSERT INTO menu_retired VALUES (?,?)", (self.offer, 2))
        self.assertIsNone(media.lookup(c, self.offer))
        self.problem(404, media.fetch, item["url"])
        self.assertEqual(media.inventory(c, self.offer)["asset"], "ref_1_0")
        c.execute("DELETE FROM menu_retired WHERE offer_id=?", (self.offer,))
        c.execute("UPDATE media_blobs SET payload=X'00' WHERE sha256=?", (item["sha256"],))
        self.problem(404, media.fetch, item["url"])

    def test_wsgi_and_authenticated_operator_command(self):
        c = self.c
        url = media.lookup(c, self.offer)["url"]
        salt = server.secrets.token_bytes(16)
        password = server.secrets.token_urlsafe(16)
        c.execute("UPDATE users SET salt=?, password_hash=? WHERE name='manager'",
                  (salt,server.derive(password,salt)))
        session = server.login(c, "manager", password)["token"]
        c.commit()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / "media-test.sqlite"
        with closing(server.connect(db)) as other:
            c.backup(other)
        endpoint = server.application(db)

        def read(status):
            headers = {}
            def capture(code, fields):
                self.assertEqual(int(code.split()[0]), status)
                headers.update(fields)
            data = b"".join(endpoint({"REQUEST_METHOD": "GET", "PATH_INFO": url}, capture))
            self.assertEqual(headers["Cache-Control"], "no-store")
            if status == 200:
                self.assertEqual(headers["Content-Type"], "image/jpeg")
                self.assertEqual(hashlib.sha256(data).hexdigest(), url.split("/")[-1])
            else:
                self.assertEqual(json.loads(data)["error"], "image_unavailable")

        def command(*extra):
            args = ["import_media.py", "--db", str(db), "withdraw", "--offer", self.offer,
                    "--base", str(media.version(c)), "--reason", "撤回测试", *extra]
            output = io.StringIO()
            with patch.object(sys, "argv", args), patch.object(import_media.getpass, "getpass",
                    return_value=session), redirect_stdout(output):
                import_media.main()
            return json.loads(output.getvalue())["result"]

        self.assertTrue(command()["preview"])
        read(200)
        self.assertFalse(command("--publish")["preview"])
        read(404)


    def test_revoke_after_unlink_prevents_rollback(self):
        c = self.c
        start = media.version(c)
        media.change(c, "manager", self.offer, None, start, "先撤下绑定")
        media.revoke_asset(c, "manager", "ref_1_0", start+1, "撤回许可")
        with self.assertRaises(store.Problem) as hit:
            media.change(c, "manager", self.offer, None, start+2, "尝试恢复", rollback=True)
        self.assertEqual(hit.exception.status, 403)
        self.assertEqual(media.history(c, "manager", self.offer)[0]["action"], "revoke")
        self.assertIsNone(media.lookup(c, self.offer))
