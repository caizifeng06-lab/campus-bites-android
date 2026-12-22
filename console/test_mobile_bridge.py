"""Two WSGI entry points, one disposable database, no external services."""
from contextlib import closing
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

if __package__:
    from .test_gateway import BASE, gateway, invoke, server
else:
    from test_gateway import BASE, gateway, invoke, server
from test_ranking import NOON, SCOPE, seed


def command(base, **fields):
    return dict(requestId=str(uuid4()), baseRevision=base, **fields)


class MobileReviewBridge(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / "isolated.sqlite"
        clock = patch.object(server.policy, "now", return_value=NOON)
        clock.start()
        self.addCleanup(clock.stop)
        self.phone = server.application(db)
        self.console = gateway.make_app(db)
        password = secrets.token_urlsafe(24)
        with closing(server.connect(db)) as conn, conn:
            server.policy.install(conn)
            self.offer = seed(conn)[0]
            self.place = next(server.catalog_store.select_items(conn, **SCOPE, uid=self.offer))["placeId"]
            self.twin = str(uuid4())
            conn.execute("INSERT INTO menu_places VALUES(?,?,?)", (self.twin, "粤海", "一食堂"))
            for name in ("writer", "reader"):
                server.create_user(conn, name, password)
            for name, campus in (("firstmod","粤海"), ("nextmod","粤海"), ("awaymod","丽湖")):
                server.create_user(conn, name, password, "maintainer", campus)
        self.tokens = {}
        for name in ("writer", "reader", "firstmod", "nextmod", "awaymod"):
            result = self.call("/v1/login", body=dict(user=name, password=password),
                               web=name.endswith("mod"))
            self.tokens[name] = result["token"]
        scope = urlencode(dict(campus="粤海", limit=10))
        self.queue = "/v2/reviews/queue?" + scope
        self.reports = "/v2/admin/review-reports?" + scope

    def call(self, path, who=None, body=None, *, web=False, method=None, expect=200):
        status, headers, result = invoke(self.console if web else self.phone,
                                        (BASE if web else "") + path, body,
                                        token=self.tokens.get(who), method=method)
        self.assertEqual(status, expect, (path, result.get("error")))
        self.assertEqual(headers["Cache-Control"], "no-store")
        return result

    def flag(self, path):
        posted = self.call(path, "writer", command(0, stars=3, comment="窗口出餐很快"), method="PUT")
        self.call("/v2/reviews/" + posted["id"] + "/report", "reader",
                  command(posted["revision"], reason="隐私"))
        return posted

    def test_store_queue_matches_public_branch_identity_across_pages(self):
        paths = ["/v2/reviews/place/" + key for key in (self.place, self.twin)]
        expected = {self.flag(path)["id"]: self.call(path)["target"] for path in paths}
        self.assertEqual(len({t["branchHint"] for t in expected.values()}), 2)
        limited = "/v2/reviews/queue?" + urlencode(dict(campus="粤海", limit=1))
        first = self.call(limited, "firstmod", web=True)
        self.assertTrue(first["next"])
        second = self.call(limited + "&cursor=" + first["next"], "firstmod", web=True)
        self.assertFalse(second["next"])
        rows = first["items"] + second["items"]
        self.assertEqual({item["id"]: item["target"] for item in rows}, expected)

    def test_report_hide_appeal_restore_withdraw_refresh(self):
        path = "/v2/reviews/offer/" + self.offer
        posted = self.flag(path)
        root = "/v2/reviews/" + posted["id"]
        decide = root + "/decide"
        for actor, status in ((None, 401), ("reader", 403), ("awaymod", 403)):
            self.call(self.queue, actor, web=True, expect=status)
            self.call(self.reports, actor, web=True, expect=status)
            self.call(decide, actor, command(1, action="hide", reason="待核实"), web=True, expect=status)
        item, = self.call(self.queue, "firstmod", web=True)["items"]
        self.assertEqual(item["target"], self.call(path)["target"])
        self.assertEqual(item["actions"], ["dismiss", "hide"])
        self.assertNotIn("author", item)
        self.assertNotIn("uid", item)
        self.assertNotIn("mealId", item)
        self.call(decide, "firstmod", command(1, action="hide", reason="查"*121), web=True, expect=400)
        before = self.call(path, "reader")
        self.assertEqual(before["summary"]["count"], 1)
        hide = command(item["revision"], action="hide", reason="查"*120)
        hidden = self.call(decide, "firstmod", hide, web=True)
        self.assertEqual(hidden["status"], "hidden")
        self.assertGreater(hidden["rating_version"], before["rating_version"])
        replay = self.call(decide, "firstmod", hide, web=True)
        self.assertEqual(replay, dict(hidden, replay=True))
        self.call(decide, "nextmod", command(1, action="dismiss", reason="冲突"), web=True, expect=409)
        for suffix in ("", "?preview=true", "?hasText=true&sort=related"):
            view = self.call(path + suffix, "reader")
            self.assertEqual(view["items"], [])
            self.assertEqual(view["summary"]["count"], 0)
            self.assertEqual(view["rating_version"], hidden["rating_version"])
        self.assertTrue(self.call(path, "writer")["mine"]["canAppeal"])
        appeal = self.call(root + "/appeal", "writer",
                           command(hidden["revision"], reason="仅描述取餐速度"))
        self.assertFalse(self.call(self.queue, "firstmod", web=True)["items"])
        restore = command(appeal["revision"], action="restore", reason="复核后恢复")
        self.call(decide, "firstmod", restore, web=True, expect=403)
        target, = self.call(self.queue, "nextmod", web=True)["items"]
        self.assertEqual(target["id"], posted["id"])
        self.assertIn("restore", target["actions"])
        restored = self.call(decide, "nextmod", restore, web=True)
        self.assertEqual(restored["status"], "visible")
        public = self.call(path + "?preview=true")
        self.assertEqual(public["summary"]["count"], 1)
        self.assertEqual(public["items"][0]["comment"], item["comment"])
        self.assertEqual(public["rating_version"], restored["rating_version"])
        report, = self.call(self.reports, "nextmod", web=True)["items"]
        self.assertEqual([d["action"] for d in report["decisions"]], ["hide", "restore"])
        for text in ("writer", "reader", item["comment"], target["appeal"], restore["reason"]):
            self.assertNotIn(text, json.dumps(report, ensure_ascii=False))
        self.call(path, "writer", command(restored["revision"]), method="DELETE")
        self.assertFalse(self.call(path, "reader")["items"])
        self.assertFalse(self.call(self.queue, "nextmod", web=True)["items"])
        self.assertEqual(self.call("/v2/reviews/place/" + self.place)["summary"]["count"], 0)
