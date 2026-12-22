"""Offline CONSIST tests. No migrated Git fixtures, ADB, network or probe compilation."""
from contextlib import closing
from copy import deepcopy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import verify_catalog as vc


class ConsistProjection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/"synthetic.sqlite"
        clock = patch.object(vc.policy, "now", return_value=vc.NOON)
        clock.start()
        self.addCleanup(clock.stop)
        self.app = vc.server.application(self.db)
        with closing(vc.server.connect(self.db)) as conn, conn:
            vc.policy.install(conn)
            vc.store.bump(conn)
            vc.maintainers(conn)
        self.frozen = vc.publish(self.db, "新增")
        self.scope = dict(campus="粤海",day="2026-12-21",period="午餐")
        self.detail = "/v2/offers/" + self.frozen["id"]
        self.initial = self.read(self.app, self.detail, self.scope)

    def read(self, app, path, query, status=200, compressed=False):
        env = dict(REQUEST_METHOD="GET", PATH_INFO=path, QUERY_STRING=urlencode(query),
                   HTTP_ACCEPT_ENCODING="gzip" if compressed else "")
        result = {}
        def start(code, headers):
            self.assertEqual(int(code[:3]), status)
            result.update(headers)
        raw = b"".join(app(env, start))
        self.assertEqual(len(raw), int(result["Content-Length"]))
        self.assertEqual(result["Cache-Control"], "no-store")
        if result.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw)

    def test_initial_and_following_changes(self):
        self.assertNotEqual(self.initial["item"], self.frozen)
        row = self.frozen
        for op, updates in [("initial", {}), ("价格变更", {"price": 13}),
                            ("核实供应", {"tags":["清淡"], "knownFree":["花生"]}),
                            ("窗口关闭", {"price": 13}), ("窗口复业", {"price": 13}),
                            ("重新供应", {"price": 13})]:
            if op != "initial":
                row = vc.publish(self.db, op, row, **updates)
            detail = self.read(self.app, self.detail, self.scope)
            vc.check_projection(self.db, op, detail["item"], row)
            self.assertEqual(detail["rating_version"], 1)

    def test_original_fields_and_both_summaries_fully_checked(self):
        visible = self.initial["item"]
        baseline = deepcopy(visible)
        for key in visible:
            with self.subTest(missing=key), self.assertRaises(AssertionError):
                vc.check_projection(self.db, "missing", {k:v for k,v in visible.items() if k != key}, self.frozen)
        for key in ("ratingSummary", "placeRatingSummary"):
            for field, bad in dict(count=1, average=0, distribution=[0]*5, sample="样本少",
                                   tags=[{}], trend={}, extra=0).items():
                broken = deepcopy(visible)
                broken[key][field] = bad
                with self.subTest(key=key, field=field), self.assertRaises(AssertionError):
                    vc.check_projection(self.db, "invalid", broken, self.frozen)
        for key, bad in dict(priceCents=1199, tags=["清淡"], extra=1).items():
            with self.subTest(key=key), self.assertRaises(AssertionError):
                vc.check_projection(self.db, "invalid", visible | {key:bad}, self.frozen)
        self.assertEqual(visible, baseline)
        for name in ("ratingSummary","placeRatingSummary"):
            broken = deepcopy(visible)
            broken[name]["count"] = False
            with self.subTest(bad_count=name), self.assertRaises(AssertionError):
                vc.check_projection(self.db, "boolean", broken, self.frozen)

    def test_media_is_not_stripped_and_its_metadata_still_matters(self):
        sample = {"url":"/v2/media/synthetic", "sha256":"a"*64, "width":123, "height":234}
        expected = self.frozen | {"media":sample}
        visible = self.initial["item"] | {"media":sample}
        vc.check_projection(self.db, "matching", visible, expected)
        with self.assertRaises(AssertionError):
            vc.check_projection(self.db, "wrong image", visible | {"media":sample | {"sha256":"b"*64}}, expected)
        with self.assertRaises(AssertionError):
            vc.check_projection(self.db, "unexpected image", visible, self.frozen)

    def test_configuration_and_rollback_do_not_change_rating_version(self):
        with closing(vc.server.connect(self.db)) as conn:
            for key, value in (("budgets",[9,15,22]),("announcement","隔离联调公告")):
                version = vc.policy.get(conn,"粤海")["config_version"]
                with conn:
                    draft = vc.policy.draft(conn,"editor","粤海",version,{key:value})
                    rev = vc.policy.publish(conn,"approver",draft)
                detail = self.read(self.app, self.detail, self.scope)
                self.assertEqual((detail["rating_version"], detail["config_version"]), (1, rev))
                vc.check_projection(self.db, key, detail["item"], self.frozen)
            with conn:
                vc.policy.rollback(conn,"approver","粤海",rev)
            detail = self.read(self.app, self.detail, self.scope)
            self.assertEqual(detail["rating_version"],1)
            vc.check_projection(self.db, "rollback", detail["item"], self.frozen)
            with conn:
                conn.execute("UPDATE review_head SET version=2")
            with self.assertRaises(AssertionError):
                vc.check_projection(self.db, "stale rating head", detail["item"], self.frozen)

    def test_no_frozen_scores_or_hidden_versions(self):
        for key in ("ratingSummary", "placeRatingSummary", "rating_version"):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                vc.check_projection(self.db, "leak", self.initial["item"], self.frozen | {key:1})
        for field in ("request", "record"):
            with closing(vc.server.connect(self.db)) as c, c:
                original = c.execute(f"SELECT {field} FROM menu_changes").fetchone()[0]
                c.execute(f"UPDATE menu_changes SET {field}=?", (json.dumps([{"nested":{"ratingSummary":{}}}],indent=2,
                                                                           separators=(",", " : ")),))
            with self.subTest(field=field), self.assertRaises(AssertionError):
                vc.check_projection(self.db, "leak", self.initial["item"], self.frozen)
            with closing(vc.server.connect(self.db)) as c, c:
                c.execute(f"UPDATE menu_changes SET {field}=?", (original,))

    def test_public_versions_across_two_sets_of_probe_responses(self):
        other = vc.publish(self.db, "新增", name="仅比较样品", stall="09号窗口")
        seen = []
        app = vc.observe_versions(self.app, seen)
        for compressed in (False, True):
            self.read(app, "/v2/bootstrap", {"campus":"粤海"})
            for path in ("/v1/catalog", "/v1/menus", self.detail, "/v2/compare"):
                query = dict(self.scope)
                if path == "/v2/compare":
                    query.update(left=self.frozen["id"], right=other["id"])
                self.read(app, path, query, compressed=compressed)
            self.read(app, "/v1/menus", self.scope | {"version":"stale"}, 409)
        detail = self.read(self.app, self.detail, self.scope)
        probe = {k:detail[k] for k in vc.server.public_api.PINS}
        vc.check_versions("valid", seen, probe, self.frozen["id"])
        self.assertEqual(len(seen), 10)
        for records in (seen[:9], seen + seen[:1], [seen[0]]*10):
            with self.assertRaises(AssertionError):
                vc.check_versions("counts", records, probe, self.frozen["id"])
        for key in ("rating_version", *vc.server.public_api.PINS):
            for invalid in (None, True, 999):
                broken = deepcopy(seen)
                broken[-1][key] = invalid
                with self.subTest(key=key, invalid=invalid), self.assertRaises(AssertionError):
                    vc.check_versions("mismatch", broken, probe, self.frozen["id"])


if __name__ == "__main__":
    unittest.main()
