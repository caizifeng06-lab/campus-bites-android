"""US28. Read in-branch details and cards through the same public WSGI route."""
import unittest

import test_supply


class StoreStateTest(unittest.TestCase):
    def setUp(self):
        f = self.fixture = test_supply.Supply()
        self.addCleanup(f.doCleanups)
        f.setUp()

    def page(self, **params):
        f = self.fixture
        return f.call("/v2/directory", body=dict(f.scope, **params))

    def card(self, branch, **filters):
        card, = self.page(placeName="试验食堂", **filters)["items"]
        self.assertEqual(card["placeId"], branch)
        inner = self.page(placeId=branch, **filters)["store"]
        for key in ("available", "pending", "expired", "closed", "unavailable", "locationHint",
                    "soldOut", "pausedOffers", "closedOffers", "pausedWindowOffers"):
            self.assertIn(key, card)
            self.assertEqual(card[key], inner[key])
        self.assertEqual(card["closedOffers"] + card["pausedWindowOffers"], card["closed"])
        self.assertEqual(card["soldOut"] + card["pausedOffers"], card["unavailable"])
        return card

    def test_card_counts_all_offers_even_when_the_only_hit_is_sold_out(self):
        f = self.fixture
        first = f.approve()
        second = f.approve(name="临时不卖")
        f.approve(name="正常供应", stall="05 号窗口", price=12)
        f.approve("售罄", first)
        f.approve("暂停供应", second)
        card = self.card(first["placeId"], q="合成套餐")
        self.assertEqual((card["soldOut"], card["pausedOffers"], card["available"]), (1, 1, 1))
        self.assertEqual(card["hitCount"], 1)
        self.assertEqual(card["hits"][0]["status"], "售罄")
        self.assertEqual((card["minPriceCents"], card["maxPriceCents"]), (1200, 1200))
        self.assertIn("05 号窗口", card["locationHint"])
        self.assertNotIn("02 号窗口", card["locationHint"])

    def test_window_pause_closure_reopening_and_reverification_do_not_reprice_other_windows(self):
        f = self.fixture
        f.ttl()
        first = f.approve()
        f.approve(name="同窗菜")
        f.approve(name="其他窗口", stall="07 号窗口", price=15)
        branch = first["placeId"]
        paused = f.approve("窗口暂停", first)
        card = self.card(branch)
        self.assertEqual((card["pausedWindowOffers"], card["closedOffers"], card["available"]), (2, 0, 1))
        self.assertEqual(card["minPriceCents"], 1500)
        closed = f.approve("窗口关闭", paused)
        card = self.card(branch)
        self.assertEqual((card["pausedWindowOffers"], card["closedOffers"], card["available"]), (0, 2, 1))
        f.approve("窗口复业", closed)
        card = self.card(branch)
        self.assertEqual((card["closed"], card["pending"], card["available"]), (0, 2, 1))
        self.assertEqual(card["minPriceCents"], 1500)
        f.approve("重新供应", f.get(first), price=11)
        card = self.card(branch)
        self.assertEqual((card["pending"], card["available"], card["minPriceCents"]), (1, 2, 1100))
        f.time.return_value += 61
        card = self.card(branch)
        self.assertEqual((card["pending"], card["expired"], card["available"]), (1, 2, 0))
        self.assertIsNone(card["minPriceCents"])

    def test_address_and_floor_are_branch_local_and_an_ambiguous_stall_is_not_a_location(self):
        f = self.fixture
        nearby = self.page(kind="周边", limit=100)["items"]
        for row in nearby:
            addresses = {w["stall"] for w in row["windows"]}
            expected = next(iter(addresses)) if len(addresses) == 1 else ""
            self.assertEqual(row.get("locationHint"), expected)
        card, = self.page(placeName="南区二楼餐厅")["items"]
        self.assertFalse(any(w["windowId"] for w in card["windows"]))
        self.assertEqual(card["locationHint"], "")
        row = f.approve()
        with f.c:
            f.c.execute("INSERT INTO venue_details VALUES(?,?,?,?)", (row["id"], "东楼七层", "", "[]"))
        self.assertEqual(self.card(row["placeId"])["locationHint"], "东楼七层")
