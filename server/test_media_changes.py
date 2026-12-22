"""US30 scoped image review using disposable SQLite and synthetic JPEG samples."""
import base64
import hashlib
import json
from io import BytesIO
import unittest
from uuid import uuid4

import catalog_store as store
import media
import policy
import server
from test_support import NOON, fixture, maintainers

PATH = "/v2/media-changes"


def sample(side):
    """Baseline greyscale JPEG with EXIF-like metadata and neutral 8x8 blocks."""
    def segment(marker, data):
        return bytes([255, marker]) + (2 + len(data)).to_bytes(2, 'big') + data
    table = b"\x01" + bytes(16)
    raw = (b"\xff\xd8" + segment(225, b"Exif\0\0GPS-test") + segment(254, b"private-test") +
           segment(219, bytes(1) + b"\x01"*64) +
           segment(192, bytes([8, 0, side, 0, side, 1, 1, 17, 0])) +
           segment(196, b"\0" + table + b"\x10" + table) +
           segment(218, bytes([1, 1, 0, 0, 63, 0])) +
           bytes(side*side//256) + b"\xff\xd9")
    return base64.b64encode(raw).decode()


class MediaChanges(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.api = server.application(self.db)
        c = self.c = server.connect(self.db)
        self.addCleanup(c.close)
        self.auth = {}
        with c:
            maintainers(c)
            for name in ("author", "other", "outside"):
                role = "maintainer" if name == "outside" else "student"
                c.execute("INSERT INTO users VALUES(?,?,X'01',X'02',?,0,NULL)", (name, name, role))
            c.execute("INSERT INTO menu_scopes VALUES('outside','丽湖')")
            for name in ("author", "other", "outside", "editor", "approver"):
                token = uuid4().hex
                c.execute("INSERT INTO sessions VALUES(?,?,?)",
                          (hashlib.sha256(token.encode()).digest(), name, 9_999_999_999))
                self.auth[name] = "Bearer " + token
        items = list(store.select_items(c, "粤海", "2026-12-21", "午餐"))
        self.item = next(i for i in items if not i["media"])
        self.covered = next(i for i in items if i["media"])
        self.photo = dict(jpeg=sample(64), variants=[sample(32)], kind="本店实拍",
                          author="授权署名", license="作者授权", consent=True,
                          capturedAt=NOON-600, validUntil=NOON+600)
        self.vote = dict(ok=True, reason="核对实拍和授权")
        self.pull = dict(reason="撤回许可")

    def send(self, who, path=PATH, body=None, status=200, query=""):
        raw = b"" if body is None else json.dumps(body).encode()
        env = dict(REQUEST_METHOD="GET" if body is None else "POST", PATH_INFO=path, QUERY_STRING=query,
                   HTTP_AUTHORIZATION=self.auth.get(who, ""), CONTENT_TYPE="application/json",
                   CONTENT_LENGTH=str(len(raw)))
        env["wsgi.input"] = BytesIO(raw)
        result = {}
        def start(code, headers):
            result.update(status=int(code[:3]), headers=dict(headers))
        obj = json.loads(b"".join(self.api(env, start)))
        self.assertEqual(result["status"], status, obj.get("error"))
        self.assertEqual(result["headers"]["Cache-Control"], "no-store")
        return obj

    def proposal(self, item=None, report=False):
        target = item or self.item
        body = dict(id=str(uuid4()), offer=target["id"], revision=target["revision"],
                    operation="report" if report else "submit", reason="图片核对", base=media.version(self.c))
        if not report:
            body["photo"] = self.photo
        return body

    def publish(self, who="author"):
        post = self.proposal()
        self.send(who, body=post)
        path = PATH + "/" + post["id"]
        self.send("editor", path+"/review", self.vote)
        return path, media.lookup(self.c, self.item["id"])

    def test_moderation_privacy_scope_and_replay(self):
        req = self.proposal()
        for who in ("", "author"):
            self.send(who, "/v2/media-missing", query="campus=粤海", status=401 if not who else 403)
        missing = self.send("editor", "/v2/media-missing", query="campus=粤海")
        self.assertIn(self.item["id"], {i["id"] for i in missing["items"]})
        self.send("", body=req, status=401)
        first = self.send("author", body=req)
        self.assertEqual(first["state"], "pending")
        self.assertEqual(self.send("author", body=req), first)
        self.send("author", body=dict(req, reason="其他"), status=409)
        self.assertIsNone(media.lookup(self.c, self.item["id"]))
        path = PATH + "/" + req["id"]
        for who in ("other", "outside"):
            self.assertEqual(self.send(who)["items"], [])
            self.send(who, path, status=404)
        self.send("author", path+"/review", self.vote, 403)
        self.send("outside", path+"/review", self.vote, 403)
        self.assertNotIn("jpeg", str(self.send("editor")))
        detail = self.send("editor", path)
        self.assertTrue(detail["canReview"])
        for encoded in [detail["photo"]["jpeg"], *detail["photo"]["variants"]]:
            self.assertNotIn(b"test", base64.b64decode(encoded))
        result = self.send("editor", path+"/review", self.vote)
        self.assertEqual((result["state"],result["media_version"]), ("approved", req["base"]+1))
        self.assertEqual(self.send("editor", path+"/review", self.vote), result)
        self.send("approver", path+"/review", self.vote, 409)
        photo = media.lookup(self.c, self.item["id"])
        self.assertEqual(photo["kind"], "本店实拍")
        self.assertEqual(photo["offerId"], self.item["id"])
        self.assertEqual(photo["validUntil"], NOON+600)
        self.assertEqual({v["width"] for v in photo["variants"]}, {32, 64})
        for variant in photo["variants"]:
            mime, data = media.fetch(self.c, variant["url"])
            self.assertEqual(mime, "image/jpeg")
            self.assertEqual(hashlib.sha256(data).hexdigest(),variant["sha256"])
            self.assertNotIn(b"test", data)
        self.time.return_value = NOON + 600
        self.assertIsNone(media.lookup(self.c, self.item["id"]))
        for variant in photo["variants"]:
            self.send("", variant["url"], status=404)

    def test_malformed_rights_rejection_retirement_and_version_conflict(self):
        req = self.proposal()
        for invalid in [dict(license="未授权"), dict(consent=False), dict(author=" "),
                        dict(capturedAt=NOON+1), dict(validUntil=NOON), dict(jpeg="abcd"),
                        dict(variants=[sample(128)]), dict(variants=[sample(32)]*2),
                        dict(jpeg=base64.b64encode(base64.b64decode(sample(64)) + b"gps").decode())]:
            self.send("author", body=dict(req, photo=dict(self.photo, **invalid)), status=400)
        self.send("author", body=dict(req, base=42), status=409)
        self.send("author", body=dict(req, revision=42), status=409)
        self.send("editor", body=req)
        path = PATH + "/" + req["id"]
        self.send("editor", path+"/review", self.vote, 403)
        self.send("approver", path+"/review", dict(self.vote, ok=False))
        self.assertIsNone(media.lookup(self.c, req["offer"]))
        self.assertNotIn("jpeg", str(self.send("editor", path)))
        late = self.send("author", body=self.proposal())
        with self.c:
            self.c.execute("UPDATE menu_offers SET revision=revision+1 WHERE id=?", (req["offer"],))
        self.send("editor", PATH+"/"+late["id"]+"/review", self.vote, 409)
        self.send("author", PATH+"/"+late["id"]+"/withdraw", self.pull)

    def test_owner_withdrawal_and_misbinding(self):
        path, photo = self.publish()
        with self.assertRaises(store.Problem):
            media.change(self.c, "editor", self.covered["id"], photo["asset"], media.version(self.c), "错店")
        self.send("other", path+"/withdraw", self.pull, 403)
        done = self.send("author", path+"/withdraw", self.pull)
        self.assertEqual((done["withdrawal"], done["state"]), (self.pull["reason"], "withdrawn"))
        self.assertEqual(self.send("author", path)["withdrawal"], self.pull["reason"])
        self.assertEqual(self.send("author", path+"/withdraw", self.pull), done)
        self.assertIsNone(media.lookup(self.c, self.item["id"]))
        self.send("", photo["url"], status=404)
        with self.assertRaises(store.Problem):
            media.change(self.c, "editor", self.item["id"], photo["asset"], media.version(self.c), "恢复")

    def test_meal_image_is_only_a_current_projection(self):
        c, item = self.c, self.covered
        with c:
            c.execute("INSERT INTO ledger_heads VALUES ('author',1)")
            c.execute("""INSERT INTO meals VALUES ('author','meal',?,'测试菜',1200,'份','','',
                         '2026-12-21','午餐',1,'推荐')""", (item["id"],))
        for resource in ("/v2/me", "/v2/me/meals"):
            response = self.send("author", resource)
            self.assertEqual(response["meals"][0].get("media"), item["media"])
            self.assertEqual(response["meals"][0]["media_version"], response["media_version"])
        self.assertNotIn("media", server.ledger.state(c, "author")["meals"][0])
        with c:
            c.execute("BEGIN IMMEDIATE")
            media.change(c, "editor", item["id"], None, media.version(c), "维护撤回")
        self.assertIsNone(self.send("author", "/v2/me")["meals"][0]["media"])

    def test_wrong_image_report_review_and_undo_protection(self):
        path, photo = self.publish("approver")
        report = self.send("other", body=self.proposal(report=True))
        issue = PATH + "/" + report["id"]
        self.assertEqual(self.send("editor", issue)["currentMedia"], photo)
        self.send("approver", issue+"/review", self.vote, 403)
        self.assertEqual(media.lookup(self.c, self.item["id"]), photo)
        self.send("editor", issue+"/review", self.vote)
        self.send("", photo["url"], status=404)
        with self.assertRaises(store.Problem):
            media.change(self.c, "editor", self.item["id"], None, media.version(self.c), "回退", rollback=True)
        reference = self.covered["media"]
        self.assertEqual(len(reference["variants"]), 1)
        self.assertIsNone(reference["validUntil"])
        self.assertIsNotNone(media.fetch(self.c, reference["url"])[1])

    def test_reporting_maintainer_cannot_decide_another_report_on_the_same_binding(self):
        _, photo = self.publish()
        first = self.send("approver", body=self.proposal(report=True))
        second = self.send("other", body=self.proposal(report=True))
        unrelated = self.send("author", body=self.proposal(self.covered, report=True))
        path = PATH+"/"+second["id"]
        version = media.version(self.c)
        self.send("approver", path+"/review", self.vote, 403)
        self.send("approver", path+"/review", dict(self.vote,ok=False), 403)
        self.send("approver", path, status=404)
        visible = {r["id"]:r for r in self.send("approver")["items"]}
        self.assertNotIn(second["id"],visible)
        self.assertFalse(visible[first["id"]]["canReview"])
        self.assertTrue(visible[unrelated["id"]]["canReview"])
        # Cancelling one's own report must not grant the ability to adjudicate the other.
        self.send("approver", PATH+"/"+first["id"]+"/withdraw", self.pull)
        self.send("approver", path+"/review", self.vote, 403)
        self.assertEqual(version,media.version(self.c))
        self.assertEqual("pending",self.send("other",path)["state"])
        self.assertEqual(photo,media.lookup(self.c,self.item["id"]))
        self.send("editor", path+"/review", self.vote)
        for image in photo["variants"]:
            self.send("",image["url"],status=404)

    def test_hidden_media_and_expired_paginated_snapshot(self):
        _, photo = self.publish()
        query = "campus=粤海&day=2026-12-21&period=午餐&limit=1"
        page = self.send("", "/v1/menus", query=query)
        self.time.return_value = NOON+600
        self.send("", "/v1/menus", query=query+"&offset=1&version="+page["version"], status=409)
        self.time.return_value = NOON+1
        with self.c:
            flags = dict(policy.get(self.c)["flags"], showImages=False)
            draft = policy.draft(self.c, "editor", "粤海", 1, dict(flags=flags))
            policy.publish(self.c, "approver", draft)
        for image in (photo, self.covered["media"]):
            self.assertIsNone(media.display(self.c, image["offerId"]))
            self.send("", image["url"], status=404)

    def test_revoked_scope_and_expired_grant_are_rechecked(self):
        req = self.proposal()
        self.send("author", body=req)
        path = PATH+"/"+req["id"]
        with self.c:
            self.c.execute("DELETE FROM menu_scopes WHERE owner='editor'")
        self.send("editor", path, status=404)
        self.send("editor", path+"/review", self.vote, 403)
        self.time.return_value = NOON+600
        self.assertNotIn("jpeg",str(self.send("approver",path)))
        self.send("approver",path+"/review",self.vote,409)
        self.send("author",path+"/withdraw",self.pull)
        self.assertFalse(self.c.execute("SELECT 1 FROM media_assets WHERE asset LIKE 'grant_%'").fetchone())
        self.assertEqual(self.c.execute("PRAGMA foreign_key_check").fetchall(),[])
