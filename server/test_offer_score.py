"""US26. Public dual summaries and weak dish-only ranking, real disposable WSGI."""
import json
import unittest
from uuid import uuid4

import catalog_store as store
import policy
import public_api
import ranking
import test_reviews
from test_ranking import SCOPE, seed, uid


SCORES = {"ratingSummary","placeRatingSummary"}


class OfferScore(test_reviews.ReviewFixture):
    def setUp(self):
        super().setUp()
        with self.c:
            seed(self.c)
        self.target = uid(3)  # ¥12 chicken, normally second behind ¥10 tomato.
        self.pid = next(store.select_items(self.c,**SCOPE,uid=self.target))["placeId"]

    def rate(self, key, stars, kind="offer"):
        for i,n in enumerate(stars):
            self.put(i,n,path=self.root+kind+"/"+key)

    def select(self, actor="", expect=200, **opts):
        return self.call("POST","/v2/selection",actor,SCOPE|opts,expect)

    def page(self, **opts):
        return self.call("POST","/v2/directory",body=SCOPE|opts)

    def get(self, path, **opts):
        return self.call(path=path,**(SCOPE|opts))

    def config(self, **patch):
        with self.c:
            v = policy.get(self.c,"粤海")["config_version"]
            draft = policy.draft(self.c,"editor","粤海",v,patch)
            return policy.publish(self.c,"approver",draft)

    def test_no_votes_and_single_target_are_neutral_for_guests(self):
        cold = self.select()
        self.assertEqual(cold["rating_version"],1)
        self.assertEqual(cold["items"][0]["id"],uid(1))
        for item in cold["items"]:
            self.assertEqual(item["score"],0)
            self.assertFalse(item["factors"])
            self.assertEqual(item["ratingSummary"]["sample"],"暂无评分")
            self.assertEqual(item["placeRatingSummary"]["sample"],"暂无评分")
        self.rate(self.target,[5]*5)
        self.rate(self.pid,[1]*5,"place")
        now = self.select()
        self.assertGreater(now["rating_version"],cold["rating_version"])
        self.assertNotEqual(now["requestVersion"],cold["requestVersion"])
        self.assertEqual([r["id"] for r in now["items"]],[r["id"] for r in cold["items"]])
        self.assertTrue(all(not r["factors"] and r["score"]==0 for r in now["items"]))

    def test_separate_card_shop_menu_selection_detail_and_compare(self):
        self.rate(self.target,[5,5,4,4,2])
        self.rate(self.pid,[2]*5,"place")
        dish = self.call(path=self.root+"offer/"+self.target)["summary"]
        branch = self.call(path=self.root+"place/"+self.pid)["summary"]
        self.assertEqual((dish["average"],branch["average"]),(4.0,2.0))
        directory = self.page(q="宫保鸡丁",onlyActive=True)
        store_page = self.page(placeId=self.pid,onlyActive=True)
        selection = self.select()
        detail = self.get("/v2/offers/"+self.target)
        compare = self.get("/v2/compare",left=self.target,right=uid(1))
        menu = self.get("/v1/menus",q="宫保鸡丁",place="一食堂")
        catalog = self.get("/v1/catalog")
        self.assertEqual(directory["items"][0]["ratingSummary"],branch)
        self.assertEqual(store_page["store"]["ratingSummary"],branch)
        epoch = self.call(path="/v2/bootstrap",campus="粤海")["rating_version"]
        for reply in (directory,store_page,selection,detail,compare,menu,catalog):
            self.assertEqual(reply["rating_version"],epoch)
        def target(response):
            return next(r for r in response["items"] if r["id"]==self.target)
        for row in [detail["item"],directory["items"][0]["hits"][0],
                    *(target(reply) for reply in (selection,store_page,compare,menu,catalog))]:
            self.assertEqual(row["ratingSummary"],dish)
            self.assertEqual(row["placeRatingSummary"],branch)
        self.assertEqual(compare["items"][1]["ratingSummary"]["count"],0)
        self.assertEqual(compare["items"][1]["placeRatingSummary"],branch)
        self.assertTrue(all(not SCORES.intersection(w) for w in store_page["store"]["windows"]))

    def test_sample_threshold_counterfactual_and_independent_shop_edits(self):
        self.rate(uid(6),[3]*5)  # This branch's ¥18 dish cannot pass a ¥15 budget.
        self.rate(self.target,[5,5,4,4])
        initial = self.select()
        self.assertEqual(initial["items"][0]["id"],uid(1))
        self.assertEqual(initial["items"][1]["ratingSummary"]["sample"],"样本少")
        self.assertFalse(initial["items"][1]["factors"])
        self.path = self.root+"offer/"+self.target
        self.put(4,2)
        top = self.select()["items"][0]
        self.assertEqual(top["id"],self.target)
        # B - mu = (20+10*3.5)/15 - 3.5 = 1/6. 70% contribution, rounded once.
        self.assertEqual(top["score"],0.12)
        factor, = top["factors"]
        self.assertEqual((factor["key"],factor["source"],factor["points"]),("offerRating","reviews",0.12))
        self.assertTrue(factor["promoted"])
        self.assertEqual(factor["withoutRank"],2)
        self.assertIn("菜品",top["shortReason"])
        self.assertNotIn("偏好",top["shortReason"])
        self.rate(self.pid,[1]*5,"place")
        self.assertEqual(self.select()["items"][0]["factors"],top["factors"])
        self.put(4,5,1)
        improved = self.select()["items"][0]
        self.assertEqual(improved["ratingSummary"]["average"],4.6)
        self.assertEqual(improved["ratingSummary"]["count"],5)
        self.assertEqual(improved["placeRatingSummary"]["average"],1.0)
        self.assertEqual(improved["score"],0.19)
        self.remove(4,2)
        restored = self.select()["items"]
        self.assertEqual([v["id"] for v in restored],[r["id"] for r in initial["items"]])
        self.assertEqual(restored[1]["ratingSummary"]["count"],4)
        self.assertFalse(restored[1]["factors"])
        self.assertEqual(restored[1]["placeRatingSummary"],improved["placeRatingSummary"])

    def test_kind_specific_prior_weight_clamp_and_private_preference(self):
        self.rate(uid(1),[1]*5)
        self.rate(self.target,[5]*5)
        self.config(reviewPriorWeight=1,reviewWeightPercent=100)
        baseline = self.select()
        self.assertEqual(baseline["items"][0]["score"],1.0)
        self.assertEqual(baseline["items"][0]["factors"][0]["points"],1.0)
        state = dict(favorites=[uid(1)],profile={},blocked=[],meals=[],history=[],revision=0)
        personal = ranking.select(self.c,state,SCOPE)
        winner = personal["items"][0]
        self.assertEqual(winner["id"],uid(1))
        self.assertEqual(winner["score"],1.0)
        factors = {v["key"]:v for v in winner["factors"]}
        self.assertTrue(factors["favorite"]["promoted"])
        self.assertEqual(factors["offerRating"]["points"],-1.0)
        self.assertFalse(factors["offerRating"]["promoted"])
        self.assertIn("收藏",winner["shortReason"])
        self.config(reviewWeightPercent=0)
        no_weight = self.select()
        self.assertEqual(no_weight["items"][0]["id"],uid(1))
        self.assertTrue(all(not row["factors"] for row in no_weight["items"]))
        self.assertEqual(no_weight["items"][0]["ratingSummary"]["average"],1.0)
        for bad in (True,False,-1,101,0.5,"70",None):
            with self.assertRaises(ValueError):
                self.config(reviewWeightPercent=bad)

    def test_strong_reviews_do_not_override_hard_requirements_or_window_replacement(self):
        self.rate(uid(1),[1]*5)
        self.rate(self.target,[5]*5)
        self.assertEqual(self.select()["items"][0]["id"],self.target)
        for params in (dict(exclude=["花生"]),dict(strict=True),dict(light=True),
                       dict(skipped=[self.target]),dict(budget=11),dict(action="batch",seen=[self.target])):
            self.assertNotIn(self.target,[row["id"] for row in self.select(**params)["items"]])
        replacement = self.select(previous=uid(1),action="replace")["items"][0]
        self.assertEqual(replacement["id"],uid(2))
        self.assertIn("同窗口",replacement["shortReason"])
        with self.c:
            self.c.execute("UPDATE menu_checks SET status='售罄' WHERE offer_id=?",(self.target,))
        self.assertNotIn(self.target,[row["id"] for row in self.select()["items"]])

    def test_read_versions_stale_page_and_rechecked_confirm_do_not_change_eligibility(self):
        old = self.select()
        page = self.get("/v1/menus",limit=1)
        shop = self.page(placeId=self.pid,limit=1)
        row = next(r for r in old["items"] if r["id"]==self.target)
        context = dict(SCOPE,revision=row["revision"],rating_version=old["rating_version"],
                       **{k:old[k] for k in public_api.PINS})
        self.rate(self.target,[4])
        current = self.select()
        self.assertTrue(all(old[k]==current[k] for k in public_api.PINS))
        epoch = current["rating_version"]
        self.select(expect=409,rating_version=old["rating_version"])
        self.select(expect=400,rating_version=True)
        self.get("/v1/menus",limit=1,offset=1,version=page["version"],expect=409)
        self.get("/v2/offers/"+self.target,rating_version=old["rating_version"],expect=409)
        self.get("/v2/compare",left=self.target,right=uid(1),rating_version=epoch)
        self.call("POST","/v2/directory",body=dict(SCOPE,placeId=self.pid,limit=1,cursor=shop["nextCursor"]),expect=409)
        checked = self.select(**context,action="confirm",offer=self.target)
        self.assertEqual(checked["rating_version"],epoch)
        self.assertEqual(checked["items"][0]["ratingSummary"]["count"],1)
        inspect = self.call("POST","/v2/selection/inspect",
                            body=dict(context=dict(context,rating_version=epoch),
                                      offers=[dict(id=self.target,revision=row["revision"])]))
        self.assertEqual(inspect["rating_version"],epoch)
        trial = self.call("POST","/v2/preview",self.students[0],
                          dict(context=dict(context,rating_version=epoch),offer=self.target))
        self.assertTrue(all(block["rating_version"]==epoch for block in
                            [trial,trial["before"],trial["after"],trial["next"]]))
        receipt = self.call("POST","/v2/me/meals",self.students[0],
                            dict(requestId=str(uuid4()),base=0,data=dict(context=context,offer=self.target)))
        self.assertEqual(receipt["result"]["priceCents"],1200)
        self.assertNotIn("ratingSummary",json.dumps(receipt))

    def test_approval_and_private_snapshots_never_store_public_rating_aggregates(self):
        self.rate(self.target,[5]*5)
        self.rate(self.pid,[1]*5,"place")
        initial = self.get("/v2/offers/"+self.target)["item"]
        self.assertEqual(initial["ratingSummary"]["count"],5)
        change = dict(id=str(uuid4()),operation="价格变更",proof="隔离核价",
                      item=dict(initial,price=13,tags=[],knownFree=[],ingredientMode="omit"))
        application = self.call("POST","/v1/changes",self.students[1],change)
        accepted = self.call("POST","/v1/changes/"+application["id"]+"/review","editor",
                             dict(ok=True,reason="隔离复核"))
        fresh = self.get("/v2/offers/"+self.target)["item"]
        self.assertEqual(fresh["priceCents"],1300)
        for key in SCORES:
            self.assertEqual(fresh[key],initial[key])
            self.assertNotIn(key,json.dumps(accepted))
            self.assertNotIn(key,json.dumps(application))
            for field in self.c.execute("SELECT request,record FROM menu_changes WHERE id=?",(change["id"],)).fetchone():
                self.assertNotIn(key,field)
        self.assertEqual(accepted["old"],{k:v for k,v in initial.items() if k not in SCORES})
        self.assertEqual(accepted["item"],{k:v for k,v in fresh.items() if k not in SCORES})
        self.assertEqual(next(store.select_items(self.c,**SCOPE,uid=self.target)),accepted["item"])


if __name__=="__main__":
    unittest.main()
