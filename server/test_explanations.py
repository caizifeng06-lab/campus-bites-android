"""The comparison is the entire eligible set, never just today's three visible rows."""
from copy import deepcopy
from unittest import TestCase

import ranking
import test_ranking as old


class ExplanationTest(TestCase):
    setUp = old.RankingTest.setUp
    ask = old.RankingTest.ask

    def test_cold_price_and_replay_identity(self):
        first = self.ask()
        self.assertEqual(first["explanationVersion"], "explain-1")
        self.assertEqual(first["requestVersion"], self.ask()["requestVersion"])
        self.assertNotEqual(first["requestVersion"], self.ask(budget=12)["requestVersion"])
        self.assertEqual(first["total"], 5)
        row = first["items"][0]
        self.assertEqual(row["budgetGapCents"],500)
        self.assertIn("价格最低",row["shortReason"])
        self.assertIn("5 道",row["shortReason"])
        self.assertNotIn("喜欢",row["shortReason"])
        self.assertFalse(row["factors"])
        self.assertEqual(first["profileRevision"],0)
        guest = ranking.select(self.conn,None,old.SCOPE)
        self.assertIsNone(guest["profileRevision"])
        self.assertEqual(guest["items"],first["items"])

    def test_causal_rank_drop_is_distinct_from_matching(self):
        self.state["profile"]={"likes":["香辣"]}
        hot=self.ask()["items"][0]
        self.assertEqual(hot["id"],old.uid(3))
        self.assertEqual(hot["rank"],1)
        self.assertEqual(hot["factors"][0]["withoutRank"],2)
        self.assertEqual(hot["factors"][0]["source"],"profile")
        self.assertIn("香辣",hot["shortReason"])
        self.assertIn("3 元",hot["shortReason"])
        self.state["profile"]={"likes":["清淡"]}
        same=self.ask()["items"][0]
        self.assertEqual(same["factors"][0]["withoutRank"],1)
        self.assertFalse(same["factors"][0]["promoted"])
        self.assertNotIn("排到前面",same["shortReason"])

    def test_equal_taste_needs_a_real_distinguishing_factor(self):
        self.state["profile"]={"likes":["清淡"]}
        self.state["favorites"]=[old.uid(2)]
        row=self.ask()["items"][0]
        self.assertEqual(row["id"],old.uid(2))
        self.assertIn("收藏",row["shortReason"])
        self.assertEqual(next(v for v in row["factors"] if v["key"]=="favorite")["withoutRank"],3)
        self.assertEqual(row["score"],sum(v["points"] for v in row["factors"]))
        self.assertEqual(self.ask(exclude=["花生"],strict=True)["items"][0]["id"],old.uid(1))
        self.assertEqual(self.ask(budget=9)["items"],[])

    def test_feedback_changes_are_reversible_without_writes(self):
        original=deepcopy(self.state)
        first=self.ask()
        self.state["meals"]=[old.meal(action="以后少油")]
        changed=self.ask()
        self.assertEqual(changed["items"][0]["id"],old.uid(4))
        self.assertIn("少油",changed["items"][0]["shortReason"])
        self.assertNotEqual(changed["requestVersion"],first["requestVersion"])
        self.state=original
        self.assertEqual(self.ask(),first)
        self.assertEqual(self.ask(yesterday=True)["yesterdayRecords"],0)

    def test_only_two_taste_tags_and_no_causal_claim_for_replacement(self):
        self.state["profile"]={"likes":["清淡","家常","不辣","家常"]}
        row=self.ask()["items"][0]
        self.assertEqual(row["score"],6)
        self.assertEqual(len(row["factors"]),2)
        swap=self.ask(previous=old.uid(1),action="replace")["items"][0]
        self.assertIn("同窗口",swap["shortReason"])
        self.assertFalse(any(f["promoted"] for f in swap["factors"]))
