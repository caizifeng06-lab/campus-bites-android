"""US12: the student can inspect a dish even when it is outside the first three."""
from unittest import TestCase
import test_supply as fixture


class Inspect(TestCase):
    setUp=fixture.Supply.setUp
    call=fixture.Supply.call
    submit=fixture.Supply.submit
    request=fixture.Supply.request
    review=fixture.Supply.review
    approve=fixture.Supply.approve
    ctx=fixture.Supply.ctx
    get=fixture.Supply.get
    record=fixture.Supply.record

    def inspect(self,rows,actor="",expect=200,**terms):
        context=self.ctx(rows[0])
        context.pop("revision")
        return self.call("/v2/selection/inspect",actor,dict(context=context|terms,
            offers=[dict(id=r["id"],revision=r["revision"]) for r in rows]),expect)

    def test_arbitrary_offer_must_obey_personal_scope_without_writing(self):
        left=self.approve(price=11,knownFree=["花生"])
        right=self.approve(name="另一道菜",price=10)
        pair=self.inspect([left,right],exclude=["花生"])["items"]
        self.assertEqual([x["id"] for x in pair],[left["id"],right["id"]])
        self.assertTrue(pair[0]["matches"])
        self.assertEqual(pair[0]["budgetGapCents"],400)
        self.assertFalse(pair[1]["matches"])
        self.assertIn("未知",pair[1]["matchReason"])
        self.assertNotIn("uid",pair[0])
        self.assertIn("超预算",self.inspect([left],budget=10)["items"][0]["matchReason"])
        self.assertIn("跳过",self.inspect([left],skipped=[left["id"]])["items"][0]["matchReason"])
        self.assertEqual(self.call("/v2/me","student")["meals"],[])

    def test_only_self_sees_private_feedback(self):
        row=self.approve()
        self.record(row)
        mine=self.inspect([row],"student")["items"][0]
        self.assertIn("近期吃过",mine["matchReason"])
        for actor in ("","other","editor"):
            self.assertNotIn("近期吃过",self.inspect([row],actor)["items"][0]["matchReason"])
        self.inspect([row],expect=401,yesterday=True)

    def test_stale_duplicate_and_sold_out(self):
        row=self.approve()
        self.inspect([row,row],expect=400)
        self.inspect([row],expect=400,unknown=True)
        self.approve("售罄",row)
        self.inspect([row],expect=409)
        fresh=self.get(row)
        result=self.inspect([fresh])["items"][0]
        self.assertFalse(result["matches"])
        self.assertEqual(result["matchReason"],"售罄")
        self.assertIsNone(result["budgetGapCents"])
