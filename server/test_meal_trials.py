"""US07/03. Trial results must be obtained without changing the original scope."""
from unittest import TestCase
from copy import deepcopy
import test_ranking as fixed


class TrialTest(TestCase):
    setUp = fixed.RankingTest.setUp
    ask = fixed.RankingTest.ask

    def test_budget_trial_is_not_a_mutation_and_preserves_allergens(self):
        before = deepcopy(self.state)
        query = dict(budget=12, light=True, exclude=["花生"], skipped=[fixed.uid(1)])
        result = self.ask(**query)
        self.assertEqual(result["state"], "filtered")
        self.assertEqual(result["items"], [])
        self.assertEqual(result["effective"]["budget"], 12)
        self.assertEqual(result["suggestion"]["deltaCents"], 200)
        self.assertEqual(result["suggestion"]["addedCount"], 1)
        self.assertEqual(result["suggestion"]["added"][0]["id"], fixed.uid(2))
        self.assertEqual(self.ask(**(query|{"budget":14}))["items"][0]["id"], fixed.uid(2))
        self.assertEqual(self.ask(**query),result)
        self.assertEqual(before,self.state)
        impossible = self.ask(**(query|{"exclude":["花生","海鲜"],"skipped":[fixed.uid(1),fixed.uid(2)]}))
        self.assertIsNone(impossible["suggestion"])
        self.assertNotIn("exclude", [x["key"] for x in impossible["trials"]])

    def test_grouped_prices_and_round_up_are_based_on_applicable_yuan_limit(self):
        self.conn.execute("UPDATE menu_checks SET cents=1201 WHERE offer_id=?", (fixed.uid(1),))
        self.conn.execute("UPDATE menu_checks SET cents=1299 WHERE offer_id=?", (fixed.uid(3),))
        trial=self.ask(budget=12)["suggestion"]
        self.assertEqual(trial["deltaCents"],100)
        self.assertEqual(trial["priceOverCents"],1)
        self.assertEqual(trial["addedCount"],3)
        self.assertEqual([x["priceCents"] for x in trial["added"]],[1201,1299,1300])

    def test_try_change_place_without_changing_exclusions(self):
        trial=self.ask(place="未供应地点", exclude=["花生"], light=True, budget=12)["trials"]
        self.assertEqual([r["key"] for r in trial],["place"])
        self.assertEqual([r["id"] for r in trial[0]["added"]],[fixed.uid(1)])
        self.assertEqual(self.ask(period="晚餐")["trials"],[])
        self.assertEqual(self.ask(budget=15,seen=[fixed.uid(n) for n in range(1,6)],action="batch")["trials"],[])

    def test_change_one_change_all_and_replace_are_different(self):
        old=[row["id"] for row in self.ask()["items"]]
        single=self.ask(action="batch",seen=old[:1])
        batch=self.ask(action="batch",seen=old)
        self.assertEqual(single["items"][0]["id"], old[1])
        self.assertTrue(set(old).isdisjoint(r["id"] for r in batch["items"]))
        swap=self.ask(action="replace",seen=old,previous=batch["items"][0]["id"])
        self.assertEqual(swap["items"][0]["id"],old[0])
        self.assertEqual(swap["effective"]["skipped"],[fixed.uid(2)])
        self.assertFalse(single["effective"]["skipped"])
        self.assertEqual(self.ask()["items"][0]["id"],old[0])
