"""Verify scoped edits and identifier stability through public projections."""
import hashlib
import sqlite3
import unittest
from urllib.parse import urlencode

import catalog_store as store
import public_api
import server
import venue
from test_support import fixture, maintainers, NOON


class VenueTest(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        c = self.c = server.connect(self.db)
        self.addCleanup(c.close)
        c.execute("BEGIN IMMEDIATE")
        maintainers(c)
        for owner in ("editor", "approver"):
            digest = hashlib.sha256(owner.encode()).digest()
            c.execute("INSERT INTO sessions VALUES(?,?,?)", (digest, owner, NOON+3600))
        self.items = list(store.select_items(c, None, "2026-12-21", "午餐", include_nearby=True))
        self.one = next(i for i in self.items if i["campus"] == "粤海" and i["stall"] == "卤味窗口")

    def read(self, uid):
        return next(store.select_items(self.c, None, "2026-12-21", "午餐", uid, include_nearby=True))

    def edit(self, row, patch, **kw):
        return venue.change(self.c, "editor", row["id"], store.current(self.c), patch,
                            "隔离核实", **kw)

    def test_publish_and_revert(self):
        c, old = self.c, self.one
        base = store.current(c)
        patch = dict(place="新名食堂", stall="单号窗口", floor="一层", audience="师生", aliases=["午间卤味"])
        preview = self.edit(old, patch, preview=True)
        expected = {i["id"] for i in self.items if i["placeId"] == old["placeId"]}
        self.assertEqual(set(preview["affected"]), expected)
        self.assertEqual(self.read(old["id"]), old)
        self.edit(old, patch)
        new = self.read(old["id"])
        self.assertEqual([new[k] for k in patch], list(patch.values()))
        for field in ("id", "windowId", "placeId", "price", "name"):
            self.assertEqual(new[field], old[field])
        self.assertEqual(venue.keys(c, new)[:2], (old["placeId"], old["windowId"]))
        self.assertEqual({r[0] for r in c.execute("SELECT id FROM menu_offers WHERE revision=?", (base+1,))},
                         expected)
        found = public_api.read(c, "/v1/menus", urlencode({"q": "午间卤味"}))
        self.assertEqual([i["id"] for i in found["items"]], [old["id"]])
        with self.assertRaises(store.Problem):
            venue.change(c, "editor", old["id"], base, patch, "过期")
        self.edit(old, {}, rollback=base+1)
        self.assertEqual(self.read(old["id"]), dict(old, revision=base+2))
        self.assertEqual(len(venue.history(c, "editor", old["id"])), 2)

    def test_unknown_collision_and_rights(self):
        c = self.c
        for stall in ("", "教师窗口", "一楼", "3-4窗口"):
            row = next(r for r in self.items if r["campus"] == "粤海" and r["stall"] == stall)
            with self.assertRaises(store.Problem):
                self.edit(row, {"stall": "新窗口"})
        other = next(i for i in self.items if i["campus"] == "粤海" and i["kind"] == "校内"
                     and i["place"] != self.one["place"])
        for patch in ({"place": " " + other["place"]}, {"stall": ""}, {"stall": "教师窗口"},
                      {"aliases": ["甲", " 甲"]}, {"rev": 2}, {"place": "<script>"}):
            with self.assertRaises(store.Problem):
                self.edit(self.one, patch)
        with self.assertRaises(PermissionError):
            self.edit(next(i for i in self.items if i["campus"] == "丽湖"), {"floor": "一层"})
        c.execute("DELETE FROM menu_scopes WHERE owner='editor'")
        with self.assertRaises(PermissionError):
            self.edit(self.one, {"aliases": ["口味"]})
        self.time.return_value = NOON + 4000
        with self.assertRaises(PermissionError):
            venue.history(c, "approver", self.one["id"])

    def test_merchant_and_legacy_schema(self):
        row = next(i for i in self.items if i["campus"] == "粤海" and i["kind"] == "周边")
        self.edit(row, {"place": "样例商户", "aliases": ["特供"]})
        self.assertEqual(self.read(row["id"])["place"], "样例商户")
        self.assertIsNone(self.read(row["id"])["windowId"])
        with self.assertRaises(store.Problem):
            self.edit(row, {"stall": "不可把地址作为窗口"})
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        minimal = dict(id="legacy")
        venue.decorate(c, minimal)
        self.assertEqual(minimal["aliases"], [])

    def test_no_overwrite_on_rollback(self):
        original = self.edit(self.one, {"aliases": ["咸香"]})
        self.edit(self.one, {"aliases": ["微甜"]})
        with self.assertRaises(store.Problem):
            self.edit(self.one, {}, rollback=original["version"])
        self.assertEqual(self.read(self.one["id"])["aliases"], ["微甜"])

    def test_live_add_follows_renamed_window(self):
        c, old = self.c, self.one
        other = next(x for x in self.items if x["placeId"] == old["placeId"]
                     and x["windowId"] and x["windowId"] != old["windowId"])
        with self.assertRaises(store.Problem):
            self.edit(old, {"stall": other["stall"]})
        self.edit(old, {"stall": "更名窗口"})
        self.assertTrue(all(self.read(x["id"])["stall"] == "更名窗口" for x in self.items
                            if x["windowId"] == old["windowId"]))
        self.assertEqual(self.read(other["id"]), other)
        with self.assertRaises(store.Problem):
            venue.keys(c, old)
        incoming = dict(self.read(old["id"]), id=str(store.uuid.uuid4()), name="隔离新增菜", revision=0,
                        checked="2026-12-21", period="午餐", price=13)
        request = store.create(c, dict(name="editor", role="maintainer"),
                               dict(operation="新增", item=incoming, id=str(store.uuid.uuid4()), proof="隔离测试"))
        store.review(c, dict(name="approver", role="maintainer"), request["id"], dict(ok=True, reason="核对"))
        self.assertEqual(self.read(incoming["id"])["windowId"], old["windowId"])
