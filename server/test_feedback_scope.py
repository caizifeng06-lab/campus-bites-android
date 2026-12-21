"""US04. Feedback, optional read-only trials and explicit suggestion consent over WSGI."""
from copy import deepcopy
from uuid import uuid4
import unittest

import policy
import test_quick_receipt as journal


class FeedbackScope(unittest.TestCase):
    setUp = journal.QuickReceipt.setUp
    call = journal.QuickReceipt.call
    request = journal.QuickReceipt.request
    submit = journal.QuickReceipt.submit
    review = journal.QuickReceipt.review
    approve = journal.QuickReceipt.approve
    ctx = journal.QuickReceipt.ctx
    read = journal.QuickReceipt.read
    post = journal.QuickReceipt.post
    selected = journal.QuickReceipt.selected
    manual = journal.QuickReceipt.manual

    def rank(self, actor="student", **terms):
        return self.call("/v2/selection", actor, self.scope | terms)

    def menu(self):
        self.approve(name="演练清蒸餐", price=14, tags=["少油"], knownFree=["花生"])
        self.approve(name="演练常规餐", price=10, tags=["家常"], knownFree=["花生"])
        return self.approve(name="演练原餐",price=12, tags=["清淡"], knownFree=["花生"])

    def context(self):
        return {k:v for k,v in self.ctx(dict(revision=0)).items() if k!="revision"}

    def manual_meal(self, name):
        return self.post("meals", self.manual(name=name))["result"]["id"]

    def repeated(self):
        ids = [self.manual_meal(name) for name in ("演练第一餐", "演练第二餐")]
        for key in ids:
            self.post("feedback", dict(mealId=key,note="太油",rating="一般",comment="合成说明",action="仅记录"))
        return ids

    def consent(self, suggestion):
        return dict(mealId=suggestion["mealId"], action="以后少油", confirmSuggestion={
            k:suggestion[k] for k in ("sources","config_version","campus")})

    def assert_shared_snapshot(self, reply, fresh=False):
        for block in ("before","after","next") if fresh else ("before","after"):
            for key in ("schema_version","campus","day","period","catalog_version","media_version","config_version"):
                self.assertEqual(reply[block][key],reply[key],key)
        if not fresh:
            self.assertIsNone(reply["next"])

    def test_preview_existing_meal_mirrors_sparse_save_and_never_writes(self):
        self.menu()
        first,second = self.repeated()
        personal = self.read()
        original = self.rank()
        # A verified existing meal does not need a current offer or fake revision.
        body = dict(context=self.context(), mealId=second, note="刚刚好", rating="喜欢",
                    base=personal["revision"])
        preview = self.call("/v2/preview","student",body)
        self.assert_shared_snapshot(preview)
        self.assertEqual(preview["before"]["feedbackSuggestion"], original["feedbackSuggestion"])
        self.assertIsNone(preview["after"]["feedbackSuggestion"])
        self.assertEqual(self.read(),personal)
        self.post("feedback",dict(mealId=second,note="刚刚好",rating="喜欢"))
        self.assertEqual(self.rank()["feedbackSuggestion"], preview["after"]["feedbackSuggestion"])
        self.call("/v2/preview","student",body,409)
        self.call("/v2/preview","student",dict(body,base=True),400)
        self.call("/v2/preview","student",dict(body,base=self.read()["revision"],context=self.scope),400)
        self.call("/v2/preview","",body,401)
        self.call("/v2/preview","other",dict(body,base=0),404)
        self.assertEqual({m["id"] for m in self.read()["meals"]},{first,second})

    def test_legacy_preview_does_not_forget_active_scope_when_only_note_changes(self):
        row = self.menu()
        key = self.post("meals",self.selected(row))["result"]["id"]
        self.post("feedback",dict(mealId=key,action="以后少油",note="太油"))
        before = self.read()
        body = dict(mealId=key,offer=row["id"],context=self.ctx(row),note="太辣")
        response = self.call("/v2/preview","student",body)
        self.assertEqual(response["after"]["effective"]["lessOilSources"],[key])
        self.assertEqual(self.read(),before)

    def test_repetition_only_suggests_then_consent_and_undo_preserve_later_profile(self):
        self.menu()
        self.post("profile",dict(avoids=["花生"],likes=["家常"]))
        baseline = self.rank()
        first,second = self.repeated()
        result = self.rank()
        self.assertEqual(result["items"],baseline["items"])
        self.assertEqual(result["effective"]["lessOilSources"],[])
        suggestion = result["feedbackSuggestion"]
        self.assertEqual(suggestion["action"], "以后少油")
        self.assertCountEqual(suggestion["sources"],[first,second])
        self.assertIn(suggestion.get("mealId"),[first,second])
        self.assertEqual((suggestion["threshold"],suggestion["config_version"],suggestion["campus"]),
                         (2,result["config_version"],"粤海"))
        profile = self.read()["profile"]
        payload = dict(requestId=uuid4().hex,base=self.read()["revision"],data=self.consent(suggestion))
        saved = self.call("/v2/me/feedback","student",payload)
        self.assertTrue(self.call("/v2/me/feedback","student",payload)["replay"])
        self.assertEqual(saved["result"]["comment"],"合成说明")
        self.assertEqual(saved["result"]["rating"],"一般")
        active = self.rank()
        self.assertEqual(active["effective"]["lessOilSources"],[suggestion["mealId"]])
        self.assertEqual(active["items"][0]["name"],"演练清蒸餐")
        self.assertIsNone(active["feedbackSuggestion"])
        self.assertEqual(self.read()["profile"],profile)
        for who in ("","editor","other"):
            private = self.rank(who)
            self.assertIsNone(private["feedbackSuggestion"])
            self.assertEqual(private["effective"]["lessOilSources"],[])
        self.post("profile",dict(budget=18,strictNoSpice=True))
        self.post("undo",dict(target=saved["requestId"]))
        self.assertEqual(self.read()["profile"],dict(profile,budget=18,strictNoSpice=True))
        after = self.rank(strict=False)
        self.assertEqual(after["effective"]["lessOilSources"],[])
        self.assertEqual(after["effective"]["avoids"],["花生"])
        self.assertTrue(after["effective"]["strict"])
        self.assertEqual(after["items"],[])
        self.assertEqual(after["feedbackSuggestion"]["sources"],suggestion["sources"])
        self.post("undo",dict(target=saved["requestId"]),expect=409)

    def test_suggestion_is_bound_to_current_source_set_personal_revision_and_policy(self):
        first,second = self.repeated()
        suggestion = self.rank()["feedbackSuggestion"]
        self.assertIn("mealId",suggestion)
        data = self.consent(suggestion)
        current = self.read()["revision"]
        for changes,code in [
                (dict(sources=[first]),409),(dict(sources=[first,first]),400),
                (dict(config_version=True),400),(dict(config_version=0),409),
                (dict(sources="太油"),400),(dict(campus="无此校区"),400)]:
            forged = deepcopy(data)
            forged["confirmSuggestion"].update(changes)
            self.post("feedback",forged,expect=code)
        self.post("feedback",dict(data,note="太辣"),expect=400)
        self.post("feedback",dict(data,action="仅记录"),expect=400)
        self.post("feedback",data,actor="other",expect=404)
        self.post("feedback",data,actor="editor",expect=404)
        self.post("feedback",dict(data,confirmSuggestion={k:v for k,v in data["confirmSuggestion"].items()
                                                        if k!="campus"}))
        self.post("feedback",data,expect=409)
        self.post("feedback",dict(mealId=data["mealId"],action="仅记录"))
        stale = dict(requestId=uuid4().hex,base=current,data=data)
        self.call("/v2/me/feedback","student",stale,409)
        with self.c:
            draft = policy.draft(self.c,"editor","粤海",suggestion["config_version"],{"feedbackThreshold":3})
            policy.publish(self.c,"approver",draft)
        self.assertIsNone(self.rank()["feedbackSuggestion"])
        self.post("feedback",data,expect=409)
        third = self.manual_meal("演练第三餐")
        self.post("feedback",dict(mealId=third,note="太油"))
        newest = self.rank()["feedbackSuggestion"]
        self.assertEqual(newest["threshold"],3)
        self.post("feedback",dict(mealId=first,note="刚刚好"))
        self.post("feedback",self.consent(newest),expect=409)

    def test_duplicate_feedback_cannot_count_twice_or_override_meal_avoidance(self):
        row = self.menu()
        key = self.post("meals",self.selected(row))["result"]["id"]
        for _ in range(3):
            self.post("feedback",dict(mealId=key,note="太油",action="只避开这道菜"))
        original = self.rank()
        self.assertIsNone(original["feedbackSuggestion"])
        self.assertEqual(original["effective"].get("avoidedMealSources"),[dict(offer=row["id"],mealId=key)])
        self.assertNotIn(row["id"],[r["id"] for r in original["items"]])
        self.assertEqual(self.read()["blocked"],[])
        manual = self.manual_meal("合成手填")
        self.post("feedback",dict(mealId=manual,note="太油"))
        suggestion = self.rank()["feedbackSuggestion"]
        self.assertEqual(suggestion["mealId"],manual)
        data = self.consent(suggestion)
        self.post("feedback",dict(data,mealId=key),expect=409)
        self.post("feedback",data)
        result = self.rank()
        self.assertEqual(result["effective"]["avoidedMealSources"],original["effective"]["avoidedMealSources"])
        self.assertNotIn(row["id"],[r["id"] for r in result["items"]])
        for who in ("other","editor",""):
            self.assertEqual(self.rank(who)["effective"]["avoidedMealSources"],[])
        self.post("feedback",dict(mealId=key,delete=True))
        self.assertIn(row["id"],[r["id"] for r in self.rank()["items"]])

    def test_fresh_preview_pins_and_forecast_never_mutate_the_ledger(self):
        row = self.menu()
        self.post("profile",dict(avoids=["花生"]))
        baseline = self.read()
        ctx = self.ctx(row)
        body = dict(context=ctx,offer=row["id"],action="以后少油",note="太油",
                    base=baseline["revision"],keep=False)
        response = self.call("/v2/preview","student",body)
        self.assert_shared_snapshot(response,fresh=True)
        self.assertEqual(response["base"],baseline["revision"])
        for key in ("before","after","next"):
            self.assertEqual(response[key]["effective"]["avoids"],["花生"])
        self.assertEqual(response["before"]["items"][0]["name"],"演练常规餐")
        for key in ("after","next"):
            self.assertEqual(response[key]["items"][0]["name"],"演练清蒸餐")
        self.assertEqual(self.read(),baseline)
        self.call("/v2/preview","student",dict(body,context=self.context()),400)
        self.call("/v2/preview","student",dict(body,context=ctx|{"revision":True}),400)
        for key in ("catalog_version","media_version","config_version"):
            self.call("/v2/preview","student",dict(body,context=ctx|{key:ctx[key]+1}),409)
        self.assertEqual(self.read(),baseline)
        self.approve("价格变更",row,price=13)
        self.call("/v2/preview","student",body,409)
        # The explicit price approval bumps only the public catalogue, never the ledger.
        self.assertEqual(self.read(),dict(baseline,catalog_version=baseline["catalog_version"]+1))

    def test_three_scopes_preview_save_and_independent_mark(self):
        row = self.menu()
        key = self.post("meals",self.selected(row))["result"]["id"]
        for action in ("仅记录","只避开这道菜","以后少油"):
            with self.subTest(action=action):
                before = self.read()
                body = dict(mealId=key, action=action, note="太油",rating="不喜欢")
                trial = self.call("/v2/preview","student",dict(body,context=self.context(),base=before["revision"]))
                self.assert_shared_snapshot(trial)
                self.assertEqual(self.read(),before)
                self.post("feedback",body)
                after = self.rank()
                self.assertEqual(trial["after"]["items"],after["items"])
                self.assertEqual(trial["after"]["effective"],after["effective"])
                self.assertEqual(row["id"] in {v["id"] for v in after["items"]},action!="只避开这道菜")
                self.assertEqual(after["effective"]["lessOilSources"],[key] if action=="以后少油" else [])
                self.assertEqual(self.read()["profile"],before["profile"])
                self.post("feedback",dict(mealId=key,delete=True))
                self.assertEqual(self.rank()["items"],trial["before"]["items"])
        self.post("marks",dict(self.selected(row),kind="blocked",enabled=True))
        self.post("feedback",dict(mealId=key,action="只避开这道菜"))
        self.post("feedback",dict(mealId=key,action="仅记录"))
        self.assertEqual(self.read()["blocked"],[row["id"]])
        self.assertNotIn(row["id"],[r["id"] for r in self.rank()["items"]])
        manual = self.manual_meal("未关联菜品")
        forbidden = dict(mealId=manual,action="只避开这道菜")
        self.post("feedback",forbidden,expect=400)
        self.call("/v2/preview","student",dict(forbidden,context=self.context()),400)

    def test_multiple_sources_apply_once_relogin_revoke_one_and_remove_last(self):
        self.menu()
        actor = "feedback-owner"
        auth = dict(user="demo_"+uuid4().hex[:8],password=uuid4().hex)
        def login(path):
            self.auth[actor] = "Bearer "+self.call(path,body=auth)["token"]
        login("/v1/register")
        keys = []
        for name in ("演练甲","演练乙"):
            key = self.post("meals",self.manual(name=name),actor)["result"]["id"]
            keys.append(key)
            self.post("feedback",dict(mealId=key,action="以后少油",note="太油",rating="一般"),actor)
        self.call("/v1/logout",actor,{})
        self.read("feedback",actor,401)
        login("/v1/login")
        result = self.rank(actor)
        self.assertCountEqual(result["effective"]["lessOilSources"],keys)
        self.assertEqual(result["items"][0]["score"],6)
        self.assertIsNone(result["feedbackSuggestion"])
        revoked = self.post("feedback",dict(mealId=keys[0],action="仅记录"),actor)["result"]
        self.assertEqual((revoked["rating"],revoked["note"]),("一般","太油"))
        self.assertEqual(self.rank(actor)["effective"]["lessOilSources"],keys[1:])
        self.assertEqual(self.rank(actor)["items"][0]["score"],6)
        self.post("meals",dict(id=keys[1],delete=True),actor)
        result = self.rank(actor)
        self.assertEqual(result["effective"]["lessOilSources"],[])
        self.assertIsNone(result["feedbackSuggestion"])
        self.assertEqual(result["items"][0]["name"],"演练常规餐")
