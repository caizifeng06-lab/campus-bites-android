"""US02. Frozen public coursework examples, replayed in a fresh seven-offer sandbox."""
from copy import deepcopy
import hashlib
import json
import sys
import unittest
from uuid import uuid4

import catalog_store as store
import ledger
import policy
import ranking
import test_ranking as fixture
from test_ranking import NOON, SCOPE, uid

# Original 推荐对照.json, compacted with one case per line. Recreate the original
# indentation and CRLF in the hash test. No workstation path or live account needed.
ARCHIVE_SHA256 = "982d42554a5873d0274f6bce5edc481ff70353058de03e1f10d3ece2a774704b"
ARCHIVE = json.loads(r'''{
"游客": {"input":null,"request":{},"total":5,"items":[["番茄滑蛋饭",0,["预算内"]],["宫保鸡丁饭",0,["预算内"]],["菌菇汤面",0,["预算内"]]]},
"新号": {"input":{},"request":{},"total":5,"items":[["番茄滑蛋饭",0,["预算内"]],["宫保鸡丁饭",0,["预算内"]],["菌菇汤面",0,["预算内"]]]},
"喜欢清淡": {"input":{"profile":{"likes":["清淡"]}},"request":{},"total":5,"items":[["番茄滑蛋饭",3,["偏好清淡","预算内"]],["菌菇汤面",3,["偏好清淡","预算内"]],["香菇滑鸡饭",3,["偏好清淡","预算内"]]]},
"爱辣": {"input":{"profile":{"spice":"爱辣"}},"request":{},"total":5,"items":[["宫保鸡丁饭",3,["偏好辣味","预算内"]],["番茄滑蛋饭",0,["预算内"]],["菌菇汤面",0,["预算内"]]]},
"口味不辣": {"input":{"profile":{"spice":"不辣"}},"request":{"budget":12},"total":2,"items":[["番茄滑蛋饭",0,["预算内"]],["宫保鸡丁饭",-4,["含辣，已按偏好降低排序","预算内"]]]},
"严格不辣": {"input":{},"request":{"strict":true,"budget":12},"total":1,"items":[["番茄滑蛋饭",0,["已确认不辣","预算内"]]]},
"少油反馈": {"input":{"meals":[{"id":"one","day":"2026-12-20","offer":"00000000-0000-4000-8000-000000000001","name":"番茄滑蛋饭","category":"饭类","spec":"份","action":"以后少油","rating":"","note":""}]},"request":{},"total":5,"items":[["菌菇汤面",6,["按反馈优先少油","预算内"]],["香菇滑鸡饭",6,["按反馈优先少油","预算内"]],["宫保鸡丁饭",0,["预算内"]]]},
"实际吃过但没有反馈": {"input":{"meals":[{"id":"one","day":"2026-12-21","offer":"00000000-0000-4000-8000-000000000001","name":"番茄滑蛋饭","category":"饭类","spec":"份","action":"","rating":"","note":""}]},"request":{},"total":5,"items":[["宫保鸡丁饭",0,["预算内"]],["菌菇汤面",0,["预算内"]],["香菇滑鸡饭",0,["预算内"]]]},
"避花生": {"input":{},"request":{"exclude":["花生"]},"total":3,"items":[["番茄滑蛋饭",0,["已筛除忌口和配料未知项","预算内"]],["香菇滑鸡饭",0,["已筛除忌口和配料未知项","预算内"]],["黑椒牛柳饭",0,["已筛除忌口和配料未知项","预算内"]]]},
"清淡20元不重复昨天": {"input":{"meals":[{"id":"one","day":"2026-12-20","offer":"00000000-0000-4000-8000-000000000001","name":"番茄滑蛋饭","category":"饭类","spec":"份","action":"","rating":"","note":""}]},"request":{"budget":20,"yesterday":true,"light":true},"total":3,"items":[["菌菇汤面",0,["清淡","昨天未记录","预算内"]],["香菇滑鸡饭",0,["清淡","昨天未记录","预算内"]],["清蒸鲈鱼饭",0,["清淡","昨天未记录","预算内"]]]},
"卖完了": {"input":{"profile":{"spice":"爱辣"}},"request":{"action":"replace","previous":"00000000-0000-4000-8000-000000000001"},"total":4,"items":[["香菇滑鸡饭",0,["同窗口替换","预算内"]],["宫保鸡丁饭",3,["换到其他窗口","偏好辣味","预算内"]],["菌菇汤面",0,["换到其他窗口","预算内"]]]},
"换一批": {"input":{},"request":{"action":"batch","seen":["00000000-0000-4000-8000-000000000001","00000000-0000-4000-8000-000000000003","00000000-0000-4000-8000-000000000004"]},"total":2,"items":[["香菇滑鸡饭",0,["预算内"]],["黑椒牛柳饭",0,["预算内"]]]}
}''')

# Independently specified eligible order (including unshown candidates) and factors.
# No ranking internals are used to infer the expected contribution or counterfactual.
PRICES = {1:1000, 2:1400, 3:1200, 4:1300, 5:1500, 6:1800, 7:1600}
EXPECTED = {
    "游客": ([1,3,4,2,5], {}),
    "新号": ([1,3,4,2,5], {}),
    "喜欢清淡": ([1,4,2,3,5], {"like:清淡": (3, "profile", [1,4,2])}),
    "爱辣": ([3,1,4,2,5], {"spicy": (3, "profile", [3])}),
    "口味不辣": ([1,3], {"noSpice": (-4, "profile", [3])}),
    "严格不辣": ([1], {}),
    "少油反馈": ([4,2,3,5,1], {"lessOil": (6, "feedback", [4,2]), "recent": (-2, "meals", [1])}),
    "实际吃过但没有反馈": ([3,4,2,5,1], {"recent": (-2, "meals", [1])}),
    "避花生": ([1,2,5], {}),
    "清淡20元不重复昨天": ([4,2,6], {}),
    "卖完了": ([2,3,4,5], {"spicy": (3, "profile", [3])}),
    "换一批": ([2,5], {}),
}


def replay(conn, case):
    return ranking.select(conn, deepcopy(case["input"]), SCOPE | deepcopy(case["request"]))


class Replay(unittest.TestCase):
    setUp = fixture.RankingTest.setUp

    def test_frozen_archive_checksum(self):
        data = json.dumps(ARCHIVE, ensure_ascii=False, indent=2).replace("\n", "\r\n").encode()
        self.assertEqual(hashlib.sha256(data).hexdigest(), ARCHIVE_SHA256)
        self.assertEqual(len(ARCHIVE), 12)
        self.assertEqual(ARCHIVE.keys(), EXPECTED.keys())

    def test_replay_same_input_candidates_contributions_and_counterfactuals(self):
        before = self.conn.total_changes
        for name, case in ARCHIVE.items():
            with self.subTest(case=name):
                result = replay(self.conn, case)
                self.assertEqual(result, replay(self.conn, case))
                self.assertEqual(result["server_time"], NOON)
                self.assertEqual(result["explanationVersion"], "explain-1")
                self.assertEqual(result["total"], case["total"])
                self.assertEqual([[v["name"],v["score"]] for v in result["items"]],
                                 [[s,n] for s,n,_ in case["items"]])
                order, factors = EXPECTED[name]
                self.assertEqual(result["total"], len(order))
                self.assertEqual([r["id"] for r in result["items"]], [uid(n) for n in order[:3]])
                budget = case["request"].get("budget", 15)
                self.assertEqual(result["effective"]["budget"], budget)
                source = "meal" if "budget" in case["request"] else "default"
                self.assertEqual(result["effective"]["budgetSource"], source)
                if name == "避花生":
                    self.assertIn("确认配料", result["ingredientHint"])
                if name == "清淡20元不重复昨天":
                    self.assertEqual(result["yesterdayRecords"], 1)
                    self.assertEqual(result["failures"]["昨天已吃过"], 1)
                for pos, row in enumerate(result["items"], 1):
                    n = order[pos-1]
                    self.assertEqual(row["rank"], pos)
                    self.assertTrue(row["placeId"] and row["windowId"])
                    self.assertEqual(row["verifiedAt"], NOON)
                    self.assertGreater(row["expiresAt"], NOON)
                    self.assertEqual(row["priceCents"], PRICES[n])
                    gap = budget * 100 - PRICES[n]
                    self.assertEqual(row["budgetGapCents"], gap)
                    self.assertIn(f"比预算少 {gap//100} 元" if gap else "刚好到预算上限", row["shortReason"])
                    self.assertNotEqual(row["shortReason"], "预算内")
                    expected = {key:(points,source) for key,(points,source,ids) in factors.items() if n in ids}
                    self.assertEqual(len(row["factors"]), len(expected))
                    self.assertEqual({f["key"]:(f["points"],f["source"]) for f in row["factors"]}, expected)
                    self.assertEqual(row["score"], sum(v[0] for v in expected.values()))
                    causal = False
                    for factor in row["factors"]:
                        # Removing a signal affects every dish sharing that signal.
                        others = {i:sum(pts for k,(pts,_,ids) in factors.items()
                                        if k != factor["key"] and i in ids) for i in order}
                        alt = sorted(order, key=lambda i:(-others[i], PRICES[i], uid(i)))
                        without = pos if name == "卖完了" else alt.index(n)+1
                        promoted = without > pos and factor["points"] > 0
                        self.assertEqual(factor["withoutRank"], without)
                        self.assertEqual(factor["promoted"], promoted)
                        causal |= promoted
                    self.assertEqual("因此排到前面" in row["shortReason"], causal)
        self.assertEqual(self.conn.total_changes, before)

    def verify(self, n, tags, price):
        row = next(store.select_items(self.conn, **SCOPE, uid=uid(n)))
        item = dict(row, tags=tags, price=price, ingredientMode="verify", ingredientProof="合成配料记录")
        body = dict(operation="核实供应", item=item, proof="隔离演练", id=str(uuid4()))
        with self.conn:
            store.create(self.conn, dict(name="rankauthor", role="maintainer"), body)
            done = store.review(self.conn, dict(name="rankreviewer", role="maintainer"), body["id"],
                                dict(ok=True, reason="演练复核"))
        self.assertEqual(done["result"], "已采纳")

    def test_same_spice_expensive_favorite_needs_distinguishing_reason(self):
        # Two spicy dishes cost 14 and 12. The favorite is the only difference in points.
        # Two dearer mild choices make the shared taste look causal against the full set.
        self.verify(2, ["香辣"], 14)
        self.verify(5, ["清淡"], 15)
        state = dict(profile=dict(likes=["香辣", "清淡"]), favorites=[uid(2)])
        body = dict(SCOPE, skipped=[uid(1), uid(4), uid(7)], budget=20)
        result = ranking.select(self.conn, state, body)
        self.assertEqual(result["total"], 4)
        first, second = result["items"][:2]
        self.assertEqual([first["id"], second["id"]], [uid(2), uid(3)])
        self.assertEqual([first["score"], second["score"]], [5, 3])
        self.assertGreater(first["priceCents"], second["priceCents"])
        without = ranking.select(self.conn, dict(state, favorites=[]), body)
        self.assertEqual(without["items"][0]["id"], uid(3))
        self.assertIn("收藏", first["shortReason"])

    def test_negative_points_without_rank_change_must_not_claim_demotion(self):
        state = dict(profile=dict(spice="不辣"))
        second = ranking.select(self.conn, state, dict(SCOPE, budget=12))["items"][1]
        self.assertEqual(second["score"], -4)
        self.assertEqual(second["factors"][0]["withoutRank"], second["rank"])
        labels = second["reasons"] + [second["shortReason"], second["factors"][0]["label"]]
        self.assertNotIn("降低排序", " ".join(labels))

    def test_recent_comparison_explains_a_displaced_winner_without_awarding_points(self):
        baseline = ranking.select(self.conn, {}, SCOPE)["items"]
        self.assertEqual(baseline[0]["id"], uid(1))
        for eaten, promoted, without_rank in [([1],3,2), ([1,3],4,3)]:
            with self.subTest(eaten=eaten):
                meals = [fixture.meal(id=str(i), offer=uid(i), name=fixture.FIXTURE[i-1][0],
                                      day=SCOPE["day"]) for i in eaten]
                winner = ranking.select(self.conn, dict(meals=meals), SCOPE)["items"][0]
                self.assertEqual((winner["id"], winner["score"], winner["factors"]), (uid(promoted),0,[]))
                self.assertEqual(baseline[without_rank-1]["id"], winner["id"])
                self.assertIn("近期吃过", winner["shortReason"])
                self.assertRegex(winner["shortReason"], "少重复|避开重复|减少重复|不重复|换换口味|换个口味|换一道")
                expected = dict(key="recent", label="近期吃过", source="meals", withoutRank=without_rank)
                comparison = winner.get("comparison") or {}
                self.assertEqual({k:comparison.get(k) for k in expected}, expected)
                self.assertNotIn("points", comparison)

    def test_no_recent_claim_for_unchanged_first_or_ineligible_old_winner(self):
        for state, change in [
                ({}, {}),
                (dict(meals=[fixture.meal(offer=uid(5), name="黑椒牛柳饭")]), {}),
                (dict(meals=[fixture.meal()]), dict(skipped=[uid(1)])),
                (dict(meals=[fixture.meal()]), dict(exclude=["鸡蛋"])),
                (dict(meals=[fixture.meal(action="以后少油")]), {}),
                (dict(meals=[fixture.meal()]), dict(action="replace", previous=uid(1)))]:
            with self.subTest(state=state, change=change):
                first = ranking.select(self.conn, state, SCOPE | change)["items"][0]
                restored = ranking.select(self.conn, dict(meals=[dict(m, day="2026-11-01")
                                           for m in state.get("meals", [])]), SCOPE | change)["items"][0]
                self.assertEqual(first["id"], restored["id"])
                self.assertFalse(first.get("comparison"))
                self.assertNotIn("近期吃过", first["shortReason"])

    def test_repeat_tags_spice_overlap_and_two_taste_cap(self):
        profile = dict(likes=["香辣","香辣"], spice="爱辣")
        hot = ranking.select(self.conn, dict(profile=profile), SCOPE)["items"][0]
        self.assertEqual((hot["id"], hot["score"], len(hot["factors"])), (uid(3), 3, 1))
        state = dict(profile=dict(likes=["清淡","家常","不辣","清淡"]))
        row = ranking.select(self.conn, state, SCOPE)["items"][0]
        self.assertEqual((row["id"], row["score"], len(row["factors"])), (uid(1), 6, 2))
        self.assertEqual(len({f["key"] for f in row["factors"]}), 2)
        # Removing one preference admits a third match. Neither changes first place.
        self.assertTrue(all(f["withoutRank"] == 1 and not f["promoted"] for f in row["factors"]))
        self.assertNotIn("因此", row["shortReason"])

    def test_pinned_unknown_offer_cannot_override_hard_constraints(self):
        cfg = policy.get(self.conn, "粤海")
        patch = dict(pins=[{"id":uid(4), "from":NOON, "to":NOON+30}],
                     weights=dict(cfg["weights"], pinned=100))
        with self.conn:
            draft = policy.draft(self.conn, "rankauthor", "粤海", cfg["config_version"], patch)
            policy.publish(self.conn, "rankreviewer", draft)
        first = ranking.select(self.conn, None, SCOPE)["items"][0]
        self.assertEqual((first["id"], first["score"]), (uid(4), 1))
        pin = first["factors"][0]
        self.assertEqual((pin["key"], pin["source"], pin["withoutRank"]), ("pinned","campus",3))
        self.assertIn("校区", first["shortReason"])
        state = dict(profile=dict(likes=["少油"]), favorites=[uid(4)],
                     meals=[fixture.meal(action="以后少油")])
        weighted = ranking.select(self.conn, state, SCOPE)["items"][0]
        self.assertEqual((weighted["id"], weighted["score"]), (uid(4), 3+2+6+1))
        restricted = ranking.select(self.conn, state, dict(SCOPE, exclude=["花生"]))
        self.assertEqual({r["id"] for r in restricted["items"]}, {uid(1),uid(2),uid(5)})
        self.assertEqual(restricted["failures"]["忌口冲突或配料未知"], 2)
        for patch in (dict(budget=12), dict(strict=True), dict(skipped=[uid(4)])):
            result = ranking.select(self.conn, state, SCOPE | patch)
            self.assertNotIn(uid(4), [r["id"] for r in result["items"]])
        self.now.return_value += 30
        unpinned = ranking.select(self.conn, None, SCOPE)
        self.assertEqual(unpinned["items"][0]["id"], uid(1))
        self.assertTrue(all(not v["factors"] for v in unpinned["items"]))

    def test_exact_gap_and_policy_profile_meal_precedence(self):
        self.verify(1, ["不辣"], 11.09)
        state = dict(profile=dict(budget=12))
        for subject, fields, source, gap, text in [
                (None, {}, "default", 391, "3.91 元"),
                (state, {}, "profile", 91, "0.91 元"),
                (state, {"budget":13}, "meal", 191, "1.91 元")]:
            result = ranking.select(self.conn, subject, SCOPE | fields)
            first = result["items"][0]
            self.assertEqual(result["effective"]["budgetSource"], source)
            self.assertEqual((first["id"], first["budgetGapCents"]), (uid(1),gap))
            self.assertIn(text, first["shortReason"])
        empty = ranking.select(self.conn, state, dict(SCOPE, budget=11))
        self.assertEqual((empty["items"], empty["state"]), ([], "filtered"))
        suggestion = empty["suggestion"]
        self.assertEqual((suggestion["priceCents"], suggestion["budget"]), (1109,12))
        self.assertEqual(suggestion["deltaCents"], 100)  # increase of the integer budget, not the dish
        self.assertEqual(suggestion["priceOverCents"], 9)
        self.assertEqual(suggestion["priceCents"] - empty["effective"]["budget"]*100, 9)

    def test_equal_price_uses_stable_id_and_trials_keep_unknown_ingredients_excluded(self):
        self.verify(3, ["香辣"], 10)
        result = ranking.select(self.conn, None, dict(SCOPE, budget=10))
        self.assertEqual([r["id"] for r in result["items"]], [uid(1),uid(3)])
        self.assertTrue(all(r["budgetGapCents"] == 0 for r in result["items"]))
        # #1 skipped, #3 contains peanuts, #4 has no ingredient declaration.
        # The next acceptable offer is #2 at 14. A trial must not add #4 at 13.
        body = dict(SCOPE, budget=12, skipped=[uid(1)], exclude=["花生"])
        result = ranking.select(self.conn, None, body)
        self.assertEqual(result["items"], [])
        self.assertEqual(len(result["trials"]), 1)
        trial = result["trials"][0]
        self.assertEqual((trial["key"],trial["value"],trial["deltaCents"]), ("budget",14,200))
        self.assertEqual([r["id"] for r in trial["added"]], [uid(2)])
        self.assertEqual(result["effective"]["budget"], 12)
        accepted = ranking.select(self.conn, None, dict(body, budget=14))
        self.assertEqual([r["id"] for r in accepted["items"]], [uid(2)])

    def test_ledger_feedback_undo_keeps_consumption_then_restores_initial_order(self):
        actor = dict(uid="replay-student")
        with self.conn:
            self.conn.execute("INSERT INTO users VALUES(?,?,X'00',X'00','student',0,NULL)",
                              (actor["uid"], actor["uid"]))
        def state():
            return ledger.state(self.conn, actor["uid"])
        def choose():
            return ranking.select(self.conn, state(), SCOPE)
        def post(area, **data):
            body = dict(requestId=uuid4().hex, base=state()["revision"], data=data)
            with self.conn:
                self.conn.execute("BEGIN IMMEDIATE")
                ledger.handle(self.conn, actor, "POST", "/v2/me/"+area, body)
            return body["requestId"]
        cold = choose()
        ctx = dict(SCOPE, revision=cold["items"][0]["revision"],
                   **{k:cold[k] for k in ("catalog_version","media_version","config_version")})
        trial = ranking.preview(self.conn, state(), dict(context=ctx, offer=uid(1), action="以后少油"))
        self.assertEqual(trial["next"]["items"][0]["id"], uid(4))
        self.assertEqual(choose(), cold)
        self.assertEqual(state()["meals"], [])
        post("meals", offer=uid(1), context=ctx)
        eaten = choose()
        self.assertEqual(eaten["items"][0]["id"], uid(3))
        receipt = state()["meals"][0]["id"]
        # Take a second reading with only two eligible offers to expose the hidden penalty.
        negative = ranking.select(self.conn, state(), dict(SCOPE, budget=12))["items"][1]
        self.assertEqual((negative["id"], negative["score"]), (uid(1),-2))
        recent = negative["factors"][0]
        self.assertEqual((recent["key"], recent["source"], recent["withoutRank"]), ("recent","meals",1))
        self.assertFalse(recent["promoted"])
        event = post("feedback", mealId=receipt, action="以后少油")
        informed = choose()
        self.assertEqual(informed["items"][0]["id"], uid(4))
        self.assertEqual(informed["effective"]["lessOilSources"], [receipt])
        post("undo", target=event)
        removed = choose()
        self.assertEqual(removed["effective"]["lessOilSources"], [])
        self.assertEqual(removed["items"], eaten["items"])
        self.assertEqual(state()["meals"][0]["id"], receipt)
        post("meals", id=receipt, delete=True)
        self.assertEqual(choose()["items"], cold["items"])


def report():
    """Recreate the archive vs. current evidence without writing inside the repository."""
    test = Replay()
    try:
        test.setUp()
        for name, case in ARCHIVE.items():
            result = replay(test.conn, case)
            new = [{k:r.get(k) for k in ("name","id","rank","score","factors","comparison","shortReason","budgetGapCents")}
                   for r in result["items"]]
            entry = dict(case=name, old=case, current=new, total=result["total"],
                         budget=result["effective"]["budget"], source=result["effective"]["budgetSource"],
                         versions={k:result[k] for k in ("catalog_version","media_version","config_version",
                                                        "requestVersion","explanationVersion","server_time")})
            print(json.dumps(entry, ensure_ascii=False, separators=(",",":")))
    finally:
        test.doCleanups()


if __name__ == "__main__":
    if sys.argv[1:] == ["--report"]:
        report()
    else:
        unittest.main()
