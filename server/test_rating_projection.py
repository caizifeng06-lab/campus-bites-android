"""US25. Public place summaries and campus settings in a disposable database."""
import json
import unittest

import catalog_store as store
import policy
import public_api
import test_directory
import test_reviews
from test_ranking import seed


DEFAULTS = dict(reviewMinCount=5, reviewTrendDays=30, reviewPriorWeight=10,
                reviewRateLimit=10, reviewBurstLimit=20)


class RatingProjection(test_reviews.ReviewFixture):
    send = test_directory.Directory.send

    def setUp(self):
        super().setUp()
        self.api = self.app

    def bootstrap(self, campus="粤海"):
        return self.call(path="/v2/bootstrap",campus=campus)

    def change_config(self, **values):
        with self.c:
            base = policy.get(self.c,"粤海")["config_version"]
            draft = policy.draft(self.c,"editor","粤海",base,values)
            return policy.publish(self.c,"approver",draft)

    def test_original_release_can_preview_publish_and_rollback_without_rewriting_history(self):
        c = self.c
        payload = json.loads(c.execute(
            "SELECT payload FROM config_releases WHERE campus='粤海' AND version=1").fetchone()[0])
        legacy = json.dumps({k:v for k,v in payload.items() if k not in DEFAULTS})
        with c:
            c.execute("UPDATE config_releases SET payload=? WHERE campus='粤海' AND version=1",(legacy,))
        before = self.bootstrap()
        self.assertEqual({k:before[k] for k in DEFAULTS},DEFAULTS)
        self.assertEqual((before["schema_version"],before["config_version"],before["rating_version"]),(2,1,1))
        changed = {k:v+1 for k,v in DEFAULTS.items()}
        with c:
            draft = policy.draft(c,"editor","粤海",1,changed)
            diff = policy.preview(c,"approver",draft)["diff"]
            self.assertEqual(diff,{k:dict(before=v,after=v+1) for k,v in DEFAULTS.items()})
            with self.assertRaises(PermissionError):
                policy.publish(c,"editor",draft)
            version = policy.publish(c,"approver",draft)
        new = self.bootstrap()
        self.assertEqual({k:new[k] for k in DEFAULTS},changed)
        self.assertEqual(new["config_version"],version)
        self.assertEqual(new["rating_version"],before["rating_version"])
        other = self.bootstrap("丽湖")
        self.assertEqual({k:other[k] for k in DEFAULTS},DEFAULTS)
        with c:
            policy.rollback(c,"approver","粤海",version)
        restored = self.bootstrap()
        self.assertEqual({k:restored[k] for k in DEFAULTS},DEFAULTS)
        self.assertEqual(c.execute(
            "SELECT payload FROM config_releases WHERE campus='粤海' AND version=1").fetchone()[0],legacy)

    def test_impossible_threshold_and_untyped_controls_cannot_be_approved(self):
        for key,value in DEFAULTS.items():
            for wrong in (False,True,0,-1,1.5,"10",None,2**63):
                with self.subTest(key=key,wrong=wrong),self.assertRaises(ValueError):
                    self.change_config(**{key:wrong})
        with self.assertRaises(ValueError):
            self.change_config(reviewMinCount=4)
        with self.assertRaises(ValueError):
            self.change_config(reviewTrendDays=3651)
        with self.assertRaises(ValueError):
            self.change_config(reviewExtra=5)
        self.assertEqual(self.bootstrap()["config_version"],1)
        self.assertEqual(self.c.execute("SELECT count(*) FROM config_drafts").fetchone()[0],0)

    def test_new_clients_can_echo_the_first_pages_version_on_the_next_request(self):
        old = self.send(limit=1)
        version = old["rating_version"]
        self.assertTrue(old["nextCursor"])
        self.assertEqual(self.send(limit=1,rating_version=version)["version"],old["version"])
        self.assertEqual(self.send(limit=1,cursor=old["nextCursor"],rating_version=version),
                         self.send(limit=1,cursor=old["nextCursor"]))
        self.send(limit=1,cursor=old["nextCursor"],rating_version=version+1,expect=409)
        self.send(who="Bearer expired",limit=1,cursor=old["nextCursor"],rating_version=version,expect=401)
        self.send(who=self.students[0],limit=1,cursor=old["nextCursor"],rating_version=version,expect=409)

    def test_zero_samples_branch_and_store_are_public_but_not_dish_scores(self):
        with self.c:
            seed(self.c)
        page = self.send(onlyActive=True)
        self.assertEqual(page["rating_version"],self.bootstrap()["rating_version"])
        card, = page["items"]
        self.assertEqual(card["ratingSummary"],dict(count=0,average=None,distribution=[],
                                                    sample="暂无评分",tags=[],trend=None))
        for who in ("",*self.students[:2]):
            detail = self.send(who,placeId=card["placeId"],onlyActive=True)
            self.assertEqual(detail["store"]["ratingSummary"],card["ratingSummary"])
            self.assertEqual(detail["rating_version"],page["rating_version"])
            self.assertEqual((detail["total"],card["available"]),(7,7))
            for item in detail["items"]+card["hits"]:
                self.assertEqual(item["ratingSummary"],dict(count=0,average=None,distribution=[],
                                                            sample="暂无评分",tags=[],trend=None))
                self.assertEqual(item["placeRatingSummary"],card["ratingSummary"])
            for window in card["windows"]:
                self.assertNotIn("ratingSummary",window)
                self.assertNotIn("placeRatingSummary",window)
        self.assertEqual(public_api.PINS,("catalog_version","media_version","config_version"))
        self.assertEqual(self.send(placeId=card["placeId"],q="没有这道菜")["store"]["ratingSummary"],
                         card["ratingSummary"])

    def review(self, place, index, stars, base=0):
        self.path = self.root+"place/"+place
        return self.put(index,stars,base) if stars is not None else self.remove(index,base)

    def test_same_name_branches_do_not_inherit_reviews_or_become_for_sale(self):
        a,b = self.send(kind="周边")["items"][:2]
        with self.c:
            self.c.execute("UPDATE menu_places SET name=? WHERE id=?",(a["place"],b["placeId"]))
            store.bump(self.c)
        place = a["placeId"]
        def read():
            page = self.send(kind="周边",placeName=a["place"])
            by_id = {card["placeId"]:card for card in page["items"]}
            sibling = dict(by_id[b["placeId"]]["ratingSummary"])
            other_code = sibling.pop("branchCode")
            self.assertEqual(sibling,b["ratingSummary"])
            self.assertEqual(by_id[place]["available"],0)
            self.assertIsNone(by_id[place]["minPriceCents"])
            summary = by_id[place]["ratingSummary"]
            detail = self.send(self.students[0],kind="周边",placeId=place)
            self.assertEqual(detail["store"]["ratingSummary"],summary)
            public = self.call()
            self.assertEqual(public["summary"],summary)
            summary = dict(summary)
            code = summary.pop("branchCode")
            self.assertNotEqual(code,other_code)
            self.assertIn("分店编号 "+code,public["target"]["branchHint"])
            for branch,short in ((place,code),(b["placeId"],other_code)):
                self.assertGreaterEqual(len(short),6)
                self.assertTrue(branch.replace("-","").upper().endswith(short))
            self.assertEqual(set(summary),{"average","count","distribution","sample","tags","trend"})
            return summary
        for index,stars in enumerate((5,5,4,4,2)):
            self.review(place,index,stars)
        full = read()
        self.assertEqual(full,dict(count=5,average=4.0,distribution=[0,1,0,2,2],sample="充足",tags=[],trend=None))
        self.assertIs(type(full["average"]),float)
        self.review(place,4,5,1)
        self.assertEqual(read(),dict(full,average=4.6,distribution=[0,0,0,2,3]))
        self.review(place,4,None,2)
        self.assertEqual(read(),dict(count=4,average=None,distribution=[],sample="样本少",tags=[],trend=None))

    def test_old_store_and_directory_cursors_rejected_without_affecting_menu_pins(self):
        with self.c:
            seed(self.c)
        old = self.send(limit=1)
        active = self.send(onlyActive=True)["items"][0]
        params = dict(placeId=active["placeId"],limit=1)
        shop = self.send(**params)
        self.assertTrue(old["nextCursor"] and shop["nextCursor"])
        self.send(limit=1,cursor=old["nextCursor"])
        self.send(**params,cursor=shop["nextCursor"])
        self.review(active["placeId"],0,5)
        new = self.bootstrap()
        self.assertGreater(new["rating_version"],old["rating_version"])
        self.assertTrue(all(old[k]==new[k] for k in public_api.PINS))
        for req,page in ((dict(limit=1),old),(params,shop)):
            error = self.send(**req,cursor=page["nextCursor"],expect=409)
            self.assertEqual((error["error"],error["rating_version"]),("changed",new["rating_version"]))
            self.assertNotEqual(self.send(**req)["version"],page["version"])
        self.assertEqual(self.send(**params)["store"]["ratingSummary"]["count"],1)
        self.send(rating_version=old["rating_version"],expect=409)
        self.send(rating_version=new["rating_version"])
        for bad in (False,True,1.0,0,-1,"1",None):
            self.send(rating_version=bad,expect=400)

    def test_threshold_change_reprojects_existing_place_without_new_votes(self):
        place = self.send()["items"][0]["placeId"]
        for i in range(5):
            self.review(place,i,4)
        old = self.send(placeId=place)
        self.assertEqual(old["store"]["ratingSummary"]["average"],4.0)
        version = self.change_config(reviewMinCount=6)
        now = self.send(placeId=place)
        self.assertEqual(now["config_version"],version)
        self.assertEqual(now["rating_version"],old["rating_version"])
        self.assertEqual(now["store"]["ratingSummary"],dict(count=5,average=None,distribution=[],
                                                           sample="样本少",tags=[],trend=None))
        self.send(config_version=old["config_version"],expect=409)

    def test_reporting_hiding_and_appeal_project_once_without_author_data(self):
        place = self.send()["items"][0]["placeId"]
        self.path = self.root+"place/"+place
        def check(count):
            card = self.send(placeId=place)["store"]
            summary = card["ratingSummary"]
            self.assertEqual(summary["count"],count)
            self.assertEqual(self.call()["summary"],summary)
            self.assertNotIn("student",json.dumps(card))
            self.assertNotIn("受理证据",json.dumps(card,ensure_ascii=False))
        self.put(stars=1,comment="笨蛋")
        check(0)
        visible = self.put(1,1,comment="受理证据")
        self.post(visible,"report",self.students[2],"隐私")
        check(1)
        hidden = self.post(visible,"decide","editor","核实含隐私",action="hide")
        check(0)
        appeal = self.post(hidden,"appeal",self.students[1],"仅描述环境")
        check(0)
        self.post(appeal,"decide","approver","复核恢复",action="restore")
        self.post(appeal,"decide","approver","复核恢复",409,action="restore")
        check(1)

    def test_campus_limits_do_not_publish_a_burst_or_count_a_throttled_edit(self):
        place = self.send()["items"][0]["placeId"]
        self.path = self.root+"place/"+place
        self.change_config(reviewRateLimit=1,reviewBurstLimit=1)
        first = self.put(0,4)
        self.assertEqual(first["status"],"visible")
        self.put(0,1,base=1,expect=429)
        self.assertEqual(self.call(actor=self.students[0])["mine"]["stars"],4)
        self.assertEqual(self.put(1,5)["status"],"pending")
        self.assertEqual(self.send(placeId=place)["store"]["ratingSummary"]["count"],1)
        self.time.return_value += 61
        self.assertEqual(self.put(2,5)["status"],"visible")
        self.assertEqual(self.send(placeId=place)["store"]["ratingSummary"]["count"],2)

    def test_rolling_trend_ages_out_even_if_no_one_votes(self):
        place = max(self.send()["items"],key=lambda r:r["total"])["placeId"]
        self.path = self.root+"place/"+place
        self.change_config(reviewTrendDays=3)
        day = 86400
        self.time.return_value -= 4*day
        for index in range(5):
            self.put(index,2)
        self.time.return_value += 4*day
        for index in range(5,10):
            self.put(index,5)
        old = self.send(placeId=place,limit=1)
        self.assertTrue(old["nextCursor"])
        summary = old["store"]["ratingSummary"]
        self.assertEqual(summary["trend"],dict(previous=2.0,recent=5.0,previousCount=5,recentCount=5,days=3))
        self.assertEqual(summary,self.call()["summary"])
        self.time.return_value += 3*day
        now = self.send(placeId=place,limit=1)
        self.assertEqual(now["rating_version"],old["rating_version"])
        self.assertIsNone(now["store"]["ratingSummary"]["trend"])
        self.send(placeId=place,limit=1,cursor=old["nextCursor"],expect=409)


if __name__=="__main__":
    unittest.main()
