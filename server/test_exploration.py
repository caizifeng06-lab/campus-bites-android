"""US11 and the independent hard limits entered through US20."""
import unittest

import ranking
import test_ranking as fixture
from test_ranking import SCOPE, meal, uid


class ExploreTest(unittest.TestCase):
    setUp = fixture.RankingTest.setUp
    ask = fixture.RankingTest.ask
    ids = fixture.RankingTest.ids

    def test_cold_lock_does_not_relax_allergens(self):
        result = self.ask(explore=True,lockTag="清淡",exclude=["鸡蛋"])
        self.assertEqual([r["id"] for r in result["items"]],[uid(2)])
        self.assertEqual(result["exploration"]["samples"],0)
        self.assertNotIn("未记录的菜",result["items"][0]["shortReason"])
        self.assertEqual(self.ask(explore=True,lockTag="清淡",budget=1)["total"],0)
        with self.assertRaises(ranking.Problem):
            self.ask(explore=True,lockTag="没证据")

    def test_history_inclusive_30_days_and_same_flavour(self):
        self.state["meals"]=[meal(day="2026-11-22"),meal(day="2026-11-21",offer=uid(4))]
        normal = self.ids()
        r = self.ask(explore=True,anchor=uid(1),lockTag="清淡")
        self.assertEqual(r["exploration"]["samples"],1)
        self.assertEqual(r["items"][0]["id"],uid(4))
        self.assertTrue({"newDish","newWindow","staple"} <= {x["key"] for x in r["items"][0]["factors"]})
        self.assertEqual(self.ids(),normal)
        self.assertNotIn(4,self.ids(explore=True,skipped=[uid(4)]))
        self.assertIn(4,self.ids(explore=True))
        self.assertEqual(self.ask(explore=True,skipped=[uid(4)],previous=uid(4),action="replace")["items"][0]["score"],0)

    def test_spoken_constraints_survive_confirmation(self):
        self.state["meals"]=[meal()]
        self.assertEqual(self.ask(yesterdayPlace=True)["total"],0)
        self.assertEqual(self.ask(yesterday=True)["total"],4)
        self.assertEqual(self.ask(avoidCategories=["面食"],softLikes=["浓味"])["total"],4)
        with self.assertRaises(ranking.Problem):
            ranking.select(self.conn,None,SCOPE|dict(yesterdayPlace=True))
        self.state["meals"]=[meal(offer="")]
        self.assertEqual(self.ask(yesterdayPlace=True)["effective"]["unknownYesterdayPlaces"],1)
        result=self.ask()
        ctx=SCOPE|{k:result[k] for k in ranking.api.PINS}
        row=result["items"][0]
        with self.assertRaises(ranking.Problem):
            ranking.validate(self.conn,self.state,row["id"],ctx|dict(revision=row["revision"],avoidCategories=["饭类"]),"meals")

    def test_choice_is_neither_meal_nor_global(self):
        import ledger
        from test_ranking import SCOPE
        selected=self.ask(explore=True)["items"][0]
        ctx=fixture.RankingTest.context(self, explore=True)
        data=dict(day=SCOPE["day"],period="午餐",ids=[selected["id"]],chosen=selected["id"],context=ctx)
        self.conn.execute("INSERT INTO ledger_heads VALUES('rankauthor',0)")
        patch, row=ledger.patch(self.conn,ledger.personal_state(self.conn,'rankauthor'),"history",data,fixture.NOON*1000)
        ledger.write(self.conn,"rankauthor",*patch[0])
        personal=ledger.state(self.conn,"rankauthor")
        self.assertEqual(personal["history"][0]["exploration"],"无近期记录")
        self.assertEqual(personal["meals"],[])
        self.assertEqual(ledger.state(self.conn,"rankreviewer")["history"],[])
        ledger.write(self.conn,"rankauthor","history",row["id"],None)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM exploration_choices").fetchone()[0],0)

    def test_malformed_and_no_fabricated_window(self):
        self.state["meals"]=[meal(offer="")]
        for params in [dict(explore=1),dict(softLikes=["未知"]),dict(avoidCategories=["无效"]),dict(lockTag="清淡")]:
            with self.assertRaises(ranking.Problem):
                self.ask(**params)
        self.assertFalse(any(x["key"]=="newWindow" for r in self.ask(explore=True)["items"] for x in r["factors"]))
