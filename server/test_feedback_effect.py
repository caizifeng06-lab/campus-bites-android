"""US04. Separate the effect of recording the meal from the student's explicit choice."""
from contextlib import closing
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_feedback_scope as scope
import test_ranking as fixed
from test_ranking import uid, meal
from test_support import server
import ledger
import ranking
from demo_catalog import database, NOON_SCOPE


class StudentContrasts(TestCase):
    def test_same_lunch_three_students_and_cent_boundary(self):
        with database("demo") as (db, _), closing(server.connect(db)) as conn:
            for actor, heads, kind in (
                ("diner1", ["清汤抄手", "三丝汤面", "三丝汤面"], "alternatives"),
                ("diner2", ["牛肉炒河粉", "牛肉炒河粉", "清汤抄手"], "first"),
                ("diner3", ["烧鸭套餐", "炸酱面", "清汤抄手"], "first"),
            ):
                with self.subTest(actor=actor):
                    owner = conn.execute("SELECT uid FROM users WHERE name=?", (actor,)).fetchone()[0]
                    state = ledger.state(conn, owner)
                    scope = dict(NOON_SCOPE, moneyVersion=2, budgetCents=1500)
                    rank = ranking.select(conn, state, scope)
                    first = rank["items"][0]
                    ctx = dict(scope, revision=first["revision"], **{k:rank[k] for k in ranking.api.PINS})
                    body = dict(context=ctx, base=state["revision"], offer=first["id"], note="太油")
                    saved = conn.total_changes
                    trial = ranking.preview(conn, state, dict(body, action="以后少油"))
                    control = ranking.preview(conn, state, dict(body, action="仅记录"))
                    self.assertEqual(trial["recordOnly"]["items"], control["after"]["items"])
                    self.assertEqual([trial[k]["items"][0]["name"] for k in ("before", "recordOnly", "after")], heads)
                    change = trial["effect"]["feedback"]
                    self.assertEqual(change["kind"], kind)
                    self.assertEqual(trial["message"], trial["effect"]["summary"])
                    if actor == "diner1":
                        self.assertEqual((change["index"], change["from"]["name"], change["to"]["name"]),
                                         (3, "香菇滑鸡饭", "清汤抄手"))
                        self.assertIn("备选", trial["message"])
                        self.assertIn("首选未变", trial["message"])
                    else:
                        self.assertEqual(change["index"], 1)
                        self.assertEqual(change["from"]["name"], heads[1])
                        self.assertEqual(change["to"]["name"], heads[2])
                        factors = trial["after"]["items"][0]["factors"]
                        self.assertTrue(any(f["key"]=="lessOil" and f["promoted"] for f in factors))
                    self.assertEqual(state, ledger.state(conn, owner))
                    self.assertEqual(conn.total_changes, saved)

            for cents in (950, 951):
                ctx = dict(NOON_SCOPE, moneyVersion=2, budgetCents=cents, light=True)
                rank = ranking.select(conn, state, ctx)
                first, = rank["items"]
                ctx.update(revision=first["revision"], **{k:rank[k] for k in ranking.api.PINS})
                trial = ranking.preview(conn, state, dict(context=ctx, offer=first["id"], action="以后少油"))
                self.assertEqual(trial["effect"]["feedback"]["kind"], "unchanged")
                self.assertIn("只有", trial["message"])
                self.assertFalse(any(f["promoted"] for f in trial["after"]["items"][0]["factors"]))
                self.assertEqual(trial["recordOnly"]["effective"]["budgetCents"], cents)


class FeedbackEffect(TestCase):
    setUp = fixed.RankingTest.setUp
    ask = fixed.RankingTest.ask
    context = fixed.RankingTest.context
    only = fixed.RankingTest.only

    def preview(self, action, *, offer=1, meal_id=None, **terms):
        body = dict(context=self.context(**terms), offer=uid(offer), note="太油", action=action)
        if meal_id:
            body["mealId"] = meal_id
        original = deepcopy(self.state)
        trial = ranking.preview(self.conn, self.state, body)
        self.assertEqual(self.state, original)
        self.assertEqual(trial["effect"]["action"], action)
        for result in ("before", "recordOnly", "after"):
            for key in (*ranking.api.PINS, "day", "period", "campus", "server_time", "rating_version"):
                self.assertEqual(trial[result][key], trial[key])
        return trial

    def test_block_outside_top_three_and_already_excluded(self):
        self.state["meals"] = [meal(offer=uid(5))]
        change = self.preview("只避开这道菜", offer=5, meal_id="one")["effect"]["feedback"]
        self.assertEqual(change["kind"], "excluded")
        self.assertNotIn("本来就", change["message"])
        self.state["blocked"] = [uid(5)]
        trial = self.preview("只避开这道菜", offer=5, meal_id="one")
        self.assertIn("本来就不在候选中", trial["message"])
        self.assertEqual(trial["recordOnly"]["items"], trial["after"]["items"])
        self.assertEqual(self.state["blocked"], [uid(5)])

    def test_last_eligible_offer_can_be_excluded_without_relaxing_restrictions(self):
        trial = self.preview("只避开这道菜", budgetCents=1200, exclude=["花生"], light=True)
        self.assertEqual(trial["recordOnly"]["total"], 1)
        self.assertEqual(trial["after"]["items"], [])
        self.assertEqual(trial["effect"]["feedback"]["kind"], "empty")
        self.assertEqual(trial["after"]["effective"]["avoids"], ["花生"])
        self.assertNotIn("降", trial["effect"]["summary"])

    def test_removing_one_source_keeps_the_other_without_reapplying_the_penalty(self):
        self.state["meals"] = [meal(action="以后少油"), meal(id="two", action="以后少油")]
        reply = self.preview("仅记录", meal_id="one")
        self.assertEqual(reply["effect"]["mode"], "edit")
        self.assertEqual(reply["effect"]["remainingLessOilSources"], ["two"])
        self.assertIn("仍", reply["message"])
        self.assertEqual(reply["effect"]["record"]["kind"], "unchanged")
        self.assertEqual(reply["recordOnly"]["items"], reply["before"]["items"])
        self.assertEqual(reply["after"]["items"], reply["before"]["items"])
        self.assertEqual(reply["after"]["effective"]["lessOilSources"], ["two"])
        self.assertIsNone(reply["next"])

    def test_no_matching_oil_evidence(self):
        self.only(1, 3)
        reply = self.preview("以后少油")
        self.assertEqual(reply["effect"]["feedback"]["kind"], "insufficient")
        self.assertEqual(reply["before"]["total"], 2)
        self.assertEqual(reply["recordOnly"]["items"], reply["after"]["items"])

    def test_same_name_different_windows_and_specs_expose_distinct_offers(self):
        self.conn.execute("UPDATE menu_dishes SET name='同名菜'")
        self.conn.execute("UPDATE menu_offers SET spec='大份' WHERE id=?", (uid(3),))
        reply = self.preview("仅记录")
        change = reply["effect"]["record"]
        self.assertEqual(change["kind"], "first")
        self.assertEqual(change["from"]["name"], change["to"]["name"])
        for key in ("id", "windowId", "stall", "spec"):
            self.assertNotEqual(change["from"][key], change["to"][key])
        self.assertIn("06 号窗口", change["message"])
        self.assertIn("大份", change["message"])
        self.assertEqual(reply["effect"]["feedback"]["kind"], "unchanged")

    def test_trial_uses_one_menu_and_clock_even_if_second_ticks_during_ranking(self):
        base = ranking.api.context
        calls = []
        def ticking(*args):
            cfg, meta = base(*args)
            calls.append(meta["server_time"])
            return cfg, dict(meta, server_time=meta["server_time"] + len(calls))

        with patch.object(ranking.api, "context", ticking), patch.object(
                ranking.store, "select_items", wraps=ranking.store.select_items) as read:
            self.preview("以后少油")
            # One context lookup in the test helper and one shared set in preview.
            menus = [call for call in read.call_args_list if len(call.args) == 4]
            self.assertEqual(len(menus), 2)

    def test_edit_does_not_claim_new_consumption_or_restore_an_independent_block(self):
        self.state["blocked"] = [uid(1)]
        self.state["meals"] = [meal(action="只避开这道菜")]
        trial = self.preview("仅记录", meal_id="one")
        self.assertEqual(trial["before"]["items"], trial["after"]["items"])
        self.assertEqual(trial["effect"]["record"]["kind"], "unchanged")
        self.assertNotIn("只记这餐", trial["message"])
        self.assertIn("仍", trial["message"])
        self.assertEqual(trial["after"]["effective"]["avoidedMealSources"], [])

    def test_unchanged_scope_does_not_hide_empty_result(self):
        self.state["meals"] = [meal(action="以后少油")]
        ctx = self.context()
        trial = ranking.preview(self.conn, self.state, dict(
            mealId="one", context=dict(ctx, budgetCents=500), note="太辣"))
        self.assertEqual(trial["effect"]["action"], "以后少油")
        self.assertEqual(trial["effect"]["feedback"]["kind"], "empty")
        self.assertIn("没有符合", trial["message"])


class FeedbackSaveLifecycle(TestCase):
    setUp = scope.FeedbackScope.setUp
    call = scope.FeedbackScope.call
    request = scope.FeedbackScope.request
    submit = scope.FeedbackScope.submit
    review = scope.FeedbackScope.review
    approve = scope.FeedbackScope.approve
    ctx = scope.FeedbackScope.ctx
    read = scope.FeedbackScope.read
    post = scope.FeedbackScope.post
    selected = scope.FeedbackScope.selected
    menu = scope.FeedbackScope.menu
    rank = scope.FeedbackScope.rank

    def test_preview_create_retry_edit_and_undo_use_one_receipt_with_no_cross_account_access(self):
        row = self.menu()
        data = dict(self.selected(row), action="以后少油", note="太油")
        before = self.read()
        trial = self.call("/v2/preview", "student", dict(data, base=before["revision"]))
        self.assertEqual(trial["effect"]["mode"], "create")
        self.assertEqual(trial["recordOnly"]["effective"]["lessOilSources"], [])
        self.assertEqual(self.read(), before)
        payload = dict(base=before["revision"], requestId=uuid4().hex, data=data)
        saved = self.call("/v2/me/meals", "student", payload)["result"]
        self.assertTrue(self.call("/v2/me/meals", "student", payload)["replay"])
        self.assertEqual(self.rank()["items"], trial["after"]["items"])
        self.assertEqual([r["id"] for r in self.read()["meals"]], [saved["id"]])

        edit = dict(context=data["context"], mealId=saved["id"], action="仅记录")
        current = self.read()["revision"]
        self.call("/v2/preview", "other", edit, 404)
        self.call("/v2/preview", "student", dict(edit, base=before["revision"]), 409)
        revoke = self.call("/v2/preview", "student", dict(edit, base=current))
        self.assertEqual(revoke["effect"]["mealId"], saved["id"])
        self.assertEqual(revoke["effect"]["record"]["kind"], "first")
        self.assertEqual(revoke["effect"]["feedback"]["kind"], "unchanged")
        self.assertEqual(revoke["after"]["items"], trial["recordOnly"]["items"])
        self.assertEqual(self.read()["revision"], current)
        changed = self.post("feedback", dict(mealId=saved["id"], action="仅记录"))
        self.assertEqual(self.rank()["items"], revoke["after"]["items"])
        self.assertEqual([r["id"] for r in self.read()["meals"]], [saved["id"]])
        self.post("undo", dict(target=changed["requestId"]))
        self.assertEqual(self.rank()["items"], trial["after"]["items"])
        self.assertEqual(self.rank()["effective"]["lessOilSources"], [saved["id"]])
        self.assertEqual(self.read(actor="other")["meals"], [])
        self.post("meals", dict(id=saved["id"], delete=True))
        self.call("/v2/preview", "student", edit, 404)
        self.assertEqual(self.rank()["items"], trial["before"]["items"])
