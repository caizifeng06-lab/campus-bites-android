"""Compensating price changes require a second, independent approval."""
import hashlib
import secrets
import unittest
import uuid

import catalog_store as store
from test_support import fixture, maintainers, NOON
import server
import revert_offer


class Reversion(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.c = server.connect(self.db)
        self.addCleanup(self.c.close)
        self.tokens = {}
        with self.c:
            maintainers(self.c)
            self.c.execute("INSERT INTO users VALUES ('s','s',X'00',X'00','student',0,NULL)")
            for actor in ("editor", "approver", "s"):
                token = self.tokens[actor] = secrets.token_hex(16)
                self.c.execute("INSERT INTO sessions VALUES (?,?,?)",
                               (hashlib.sha256(token.encode()).digest(),actor,9_999_999_999))
        self.editor = dict(role="maintainer", name="editor")
        self.approver = dict(role="maintainer", name="approver")
        self.check = dict(ok=True, reason="隔离环境复核")
        offer = next(store.select_items(self.c, "粤海", "2026-12-21", "午餐"))
        self.first = self.approve(offer, "核实供应", 11)
        self.second = self.approve(self.first["item"], "价格变更", 13)

    def approve(self, offer, op, price):
        req = dict(id=str(uuid.uuid4()), proof="合成证据", operation=op,
                   item=dict(offer, checked="2026-12-21", period="午餐", price=price))
        with self.c:
            store.create(self.c, self.editor, req)
            return store.review(self.c, self.approver, req["id"], self.check)

    def draft(self):
        return revert_offer.read(self.db, self.tokens["editor"], self.second["id"], "合成价目牌复核")

    def test_read_only_draft_and_independent_approval(self):
        before = hashlib.sha256(self.db.read_bytes()).digest()
        draft = self.draft()
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).digest(), before)
        self.assertEqual(draft["item"]["price"], 11)
        self.assertEqual(draft["item"]["revision"], self.second["item"]["revision"])
        self.assertIn(self.second["id"], draft["proof"])
        version = store.current(self.c)
        with self.c:
            self.assertEqual(store.create(self.c, self.editor, draft)["result"], "待审核")
            with self.assertRaises(store.Problem):
                store.review(self.c, self.editor, draft["id"], self.check)
            self.assertEqual(store.current(self.c), version)
            result = store.review(self.c, self.approver, draft["id"], self.check)
        self.assertEqual((result["result"], result["item"]["priceCents"]), ("已采纳", 1100))
        self.assertEqual(store.current(self.c), version+1)
        with self.assertRaises(store.Problem):
            self.draft()

    def test_wrong_role_expired_session_and_scope_revocation(self):
        for token in ("", self.tokens["s"]):
            with self.assertRaises(store.Problem):
                revert_offer.read(self.db, token, self.second["id"], "合成证据")
        with self.c:
            self.c.execute("UPDATE sessions SET expires=0 WHERE owner='approver'")
            self.c.execute("UPDATE menu_scopes SET campus='丽湖' WHERE owner='editor'")
        for actor in ("approver","editor"):
            with self.assertRaises(store.Problem):
                revert_offer.read(self.db, self.tokens[actor], self.second["id"], "合成证据")

    def test_unsupported_operation_retired_and_expired(self):
        with self.assertRaises(store.Problem):
            revert_offer.read(self.db, self.tokens["editor"], self.first["id"], "合成证据")
        self.time.return_value = NOON + 86400
        with self.assertRaises(store.Problem):
            self.draft()
        self.time.return_value = NOON
        with self.c:
            self.c.execute("INSERT INTO menu_retired VALUES (?,99)", (self.second["item"]["id"],))
        with self.assertRaises(store.Problem):
            self.draft()

    def test_superseded_price_after_draft_cannot_overwrite(self):
        proposal = self.draft()
        self.approve(self.second["item"], "价格变更", 16)
        with self.assertRaises(store.Problem):
            self.draft()
        with self.assertRaises(store.Problem), self.c:
            store.create(self.c, self.editor, proposal)
