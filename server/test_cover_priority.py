"""TASK-PHOTO. Self-shot and reference photo transitions in a temporary WSGI fixture."""
import unittest

import catalog_store as store
import media
import test_media_changes as changes
from test_ranking import SCOPE


class CoverPriorityTest(unittest.TestCase):
    def setUp(self):
        f = self.fixture = changes.MediaChanges()
        self.addCleanup(f.doCleanups)
        f.setUp()
        # Require several simultaneous references at this exact branch. Pick a non-lead
        # reference so id ordering or first-row selection cannot accidentally pass.
        rows = list(store.select_items(f.c, SCOPE["campus"], SCOPE["day"], SCOPE["period"]))
        self.by_offer = {row["id"]: row for row in rows}
        self.place = max({row["placeId"] for row in rows}, key=lambda pid: (
            sum(row["placeId"] == pid and bool(row["media"]) for row in rows), pid))
        self.references = sorted((row for row in rows if row["placeId"] == self.place
                                  and row["media"]), key=lambda row: row["id"])
        self.assertGreaterEqual(len({r["media"]["sha256"] for r in self.references}), 3)
        self.target = self.references[-1]

    def card(self):
        page = self.fixture.send("", "/v2/directory", dict(SCOPE, limit=100))
        self.assertFalse(page["nextCursor"])
        card, = [row for row in page["items"] if row["placeId"] == self.place]
        self.assertEqual(card["media"], card["covers"][0])
        self.assertEqual(len(card["covers"]), 2)
        self.assertEqual(len({v["sha256"] for v in card["covers"]}), 2)
        for cover in card["covers"]:
            self.assertEqual(self.by_offer[cover["offerId"]]["placeId"], self.place)
            self.assertEqual(media.display(self.fixture.c, cover["offerId"]), cover)
        return card

    def test_approved_local_photo_leads_only_its_branch_and_withdrawal_never_borrows(self):
        f = self.fixture
        old = self.target["media"]
        before = self.card()
        self.assertEqual([v["kind"] for v in before["covers"]], ["同款参考"] * 2)
        self.assertNotEqual(before["media"]["offerId"], self.target["id"])
        req = f.proposal(item=self.target)
        path = changes.PATH + "/" + req["id"]
        f.send("author", body=req)
        self.assertEqual(media.display(f.c, self.target["id"]), old)
        self.assertEqual(self.card(), before)
        f.send("editor", path + "/review", f.vote)
        card = self.card()
        self.assertEqual([v["kind"] for v in card["covers"]], ["本店实拍", "同款参考"])
        photo = card["media"]
        self.assertEqual(photo["offerId"], self.target["id"])
        self.assertEqual(photo["license"], "作者授权")
        for variant in old["variants"]:
            f.send("", variant["url"], status=404)
        self.assertEqual({v["width"] for v in photo["variants"]}, {32, 64})
        f.send("author", path + "/withdraw", f.pull)
        self.assertIsNone(media.display(f.c, self.target["id"]))
        for variant in old["variants"] + photo["variants"]:
            f.send("", variant["url"], status=404)
        self.assertEqual(self.card()["covers"], before["covers"])
        self.assertNotIn(self.target["id"], [v["offerId"] for v in self.card()["covers"]])
