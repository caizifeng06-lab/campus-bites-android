"""The same disposable lunch catalog, with a light-food regular changing their mind."""
from contextlib import ExitStack, closing
import unittest

import demo_catalog as demo
import ledger
import meal_tools
import ranking
import server


class AiPriority(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        db, _ = stack.enter_context(demo.database("demo"))
        cls.conn = stack.enter_context(closing(server.connect(db)))
        cls.conn.execute("PRAGMA query_only=ON")
        cls.user = cls.conn.execute("SELECT uid FROM users WHERE name='diner1'").fetchone()
        cls.state = ledger.state(cls.conn, cls.user["uid"])
        cls.scope = dict(demo.NOON_SCOPE, action="rank", moneyVersion=2, budgetCents=1500)

    def search(self, tool="search_meals", scope=None, **args):
        self.context = dict(scope=self.scope if scope is None else scope, offers={})
        _, phone = meal_tools.execute(self.conn, self.user, tool, args, self.context)
        return phone["items"]

    def test_today_beats_profile_before_truncation_and_removal_reorders(self):
        self.assertEqual(["清淡"], self.state["profile"]["likes"])
        self.assertEqual("清汤抄手", self.search()[0]["name"])
        for tag in ("香辣", "家常", "浓味", "甜口"):
            with self.subTest(tag=tag):
                rows = self.search(softLikes=[tag], limit=1)
                self.assertEqual(1, len(rows))
                first = rows[0]
                self.assertIn(tag, first["tags"], first["name"])
                factor = next(f for f in first["factors"] if f["key"] == "meal:"+tag)
                self.assertTrue(factor["promoted"])
                self.assertGreater(factor["withoutRank"], 1)
                self.assertIn(tag, first["shortReason"])
        regular = ranking.select(self.conn, self.state, self.scope | dict(softLikes=["香辣"]))
        self.assertEqual("清汤抄手", regular["items"][0]["name"])

    def test_first_page_is_not_the_candidate_pool(self):
        for explore in (False, True):
            rows = self.search(softLikes=["香辣"], scope=self.scope | dict(explore=explore), limit=5)
            self.assertEqual(5, len(rows))
            self.assertTrue(all("香辣" in r["tags"] for r in rows))
            self.assertEqual(5, len({r["id"] for r in rows}))
        by_place = self.search("list_places", softLikes=["浓味"])
        self.assertIn("浓味", by_place[0]["tags"])
        self.assertEqual(len(by_place), len({r["placeId"] for r in by_place}))

    def test_category_and_window_apply_before_ranking_and_replacement(self):
        for category in ("饭类", "面食"):
            rows = self.search(category=category, limit=5)
            self.assertTrue(rows)
            self.assertTrue(all(r["category"] == category for r in rows))
            _, result = meal_tools.execute(self.conn, self.user, "find_alternatives",
                                           dict(handle=rows[0]["handle"]), self.context)
            self.assertTrue(result["items"])
            self.assertTrue(all(r["category"] == category for r in result["items"]))
        self.assertTrue(self.search(keyword="小炒"))
        self.assertTrue(self.search(keyword="套餐"))
        self.assertEqual([], self.search(category="面食", keyword="鸡饭"))
        with self.assertRaises(meal_tools.Problem):
            self.search(category="随便吃点")

    def test_explicit_taste_cannot_bypass_exclusions_or_budget(self):
        for cents, count in ((949, 0), (950, 1), (951, 1)):
            rows = self.search(light=True, softLikes=["少油"], budgetCents=cents)
            self.assertEqual(count, len(rows))
        rows = self.search(softLikes=["香辣"], avoid=["花生"], budgetCents=1300)
        self.assertIn("香辣", rows[0]["tags"])
        for row in rows:
            self.assertLessEqual(row["priceCents"], 1300)
            self.assertIn("花生", row["knownFree"])
        self.assertEqual([], self.search(category="饭类", scope=self.scope | dict(avoidCategories=["饭类"])))
        with self.assertRaises(meal_tools.Problem):
            self.search(softLikes=["香辣"], strict=True)
