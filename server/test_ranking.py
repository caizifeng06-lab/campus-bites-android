"""RANK-01 .. RANK-31 and integration regressions on a disposable serving database."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from test_support import NOON, server, policy
import catalog_store as store
import ranking

SCOPE = dict(campus="粤海", day="2026-12-21", period="午餐")
FIXTURE = [
    ("番茄滑蛋饭", "03", 10, ["清淡", "家常", "不辣"], "鸡蛋"),
    ("香菇滑鸡饭", "03", 14, ["清淡", "少油"], ""),
    ("宫保鸡丁饭", "06", 12, ["香辣", "浓味"], "花生"),
    ("菌菇汤面", "08", 13, ["清淡", "少油"], None),
    ("黑椒牛柳饭", "06", 15, ["浓味"], "牛肉"),
    ("清蒸鲈鱼饭", "05", 18, ["清淡", "少油"], "海鲜"),
    ("豉汁排骨饭", "03", 16, ["浓味", "家常"], "猪肉"),
]


def uid(n):
    return str(UUID(int=n, version=4))


def seed(conn):
    """Exercise the real submission and approval paths. Test-only clock at noon."""
    for actor in ("rankauthor", "rankreviewer"):
        conn.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,X'00',X'00','maintainer')",
                     (actor, actor))
        conn.execute("INSERT INTO menu_scopes VALUES(?,?)", (actor, SCOPE["campus"]))
    for n, (name, stall, price, tags, contains) in reversed(list(enumerate(FIXTURE, 1))):
        item = dict(id=uid(n), kind="校内", name=name, place="一食堂", stall=stall+" 号窗口",
                    campus=SCOPE["campus"], spec="份", category="面食" if n == 4 else "饭类",
                    source="隔离测试", date=SCOPE["day"], url="", price=None, status="待核实")
        store.insert_offer(conn, item, 0)
        free = [] if contains is None else [x for x in policy.get(conn)["allergens"] if x != contains]
        # The seven test recipes explicitly specify their staples. No inference from a name.
        staple = {1:"饭类",2:"饭类",3:"饭类",4:"面食",5:"饭类",6:"饭类",7:"饭类"}[n]
        item.update(ingredientMode="verify",ingredientProof="固定配方复核",stapleDeclaration=staple,
                    revision=0, price=price, tags=tags, knownFree=free,
                    checked=SCOPE["day"], period=SCOPE["period"])
        change = store.create(conn, dict(name="rankauthor", role="maintainer"),
                              dict(operation="核实供应", item=item, proof="合成证据", id=str(uuid4())))
        done = store.review(conn, dict(name="rankreviewer", role="maintainer"), change["id"],
                            dict(ok=True, reason="测试审核"))
        if done["result"] != "已采纳":
            raise AssertionError(done)
    return [uid(n) for n in range(1, 8)]


def meal(**changes):
    return dict(id="one", day="2026-12-20", offer=uid(1), name=FIXTURE[0][0],
                category="饭类", spec="份", action="", rating="", note="") | changes


class RankingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        clock = patch.object(policy, "now", return_value=NOON)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        path = Path(folder.name) / "isolation.sqlite"
        server.initialize(path)
        self.conn = server.connect(path)
        self.addCleanup(self.conn.close)
        policy.install(self.conn)
        seed(self.conn)
        self.conn.commit()
        self.state = dict(revision=0, profile={}, favorites=[], blocked=[], history=[], meals=[])

    def ask(self, **changes):
        return ranking.select(self.conn, self.state, SCOPE | changes)

    def ids(self, **changes):
        return [UUID(row["id"]).int & 255 for row in self.ask(**changes)["items"]]

    def context(self, **changes):
        res = self.ask(**changes)
        return dict(SCOPE, **{k: res[k] for k in ("catalog_version", "media_version", "config_version")},
                    revision=res["items"][0]["revision"]) | changes

    def only(self, *ids):
        self.conn.execute("DELETE FROM menu_checks WHERE offer_id NOT IN (" +
                          ",".join("?" for _ in ids) + ")", [uid(i) for i in ids])

    def test_RANK_01_unverified(self):
        self.only(1)
        self.conn.execute("DELETE FROM menu_checks")
        self.assertEqual(self.ask()["state"], "pending")
        self.assertEqual(self.ids(), [])

    def test_RANK_02_unavailable(self):
        self.conn.execute("UPDATE menu_checks SET status='暂停供应' WHERE offer_id=?", (uid(1),))
        self.assertNotIn(1, self.ids())

    def test_RANK_03_skipped(self):
        self.assertNotIn(1, self.ids(skipped=[uid(1)]))

    def test_RANK_04_no_quote(self):
        self.conn.execute("UPDATE menu_checks SET cents=NULL WHERE offer_id=?", (uid(1),))
        self.assertNotIn(1, self.ids())
        self.conn.execute("UPDATE menu_checks SET cents=0 WHERE offer_id=?", (uid(1),))
        self.assertIn(1, self.ids())

    def test_RANK_05_over_budget(self):
        self.only(7)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.ask()["suggestion"]["budget"], 16)

    def test_RANK_06_budget_limit(self):
        self.only(5)
        self.assertEqual(self.ids(), [5])

    def test_RANK_07_light_insufficient(self):
        self.state["favorites"] = [uid(3)]
        self.assertNotIn(3, self.ids(light=True))

    def test_RANK_08_light_positive(self):
        self.assertIn(1, self.ids(light=True))

    def test_RANK_09_ingredient_unknown(self):
        self.only(4)
        self.assertEqual(self.ids(exclude=["花生"]), [])
        self.assertIsNone(self.ask(exclude=["花生"])["suggestion"])

    def test_RANK_10_ingredient_confirmed(self):
        self.assertIn(1, self.ids(exclude=["花生"]))

    def test_RANK_11_windowed_prices(self):
        self.only(2,5,7)
        self.assertEqual(self.ids(), [2,5])

    def test_RANK_12_peanut(self):
        self.assertEqual(self.ids(exclude=["花生"]), [1,2,5])

    def test_RANK_13_inclusive_boundary(self):
        self.only(5,7)
        self.assertEqual(self.ids(), [5])

    def test_RANK_14_reasons_for_rejection(self):
        self.only(1,2,3)
        self.conn.execute("UPDATE menu_checks SET cents=NULL WHERE offer_id=?", (uid(1),))
        self.conn.execute("UPDATE menu_checks SET status='暂停供应' WHERE offer_id=?", (uid(2),))
        self.conn.execute("UPDATE menu_checks SET verified_at=1 WHERE offer_id=?", (uid(3),))
        result = self.ask()
        self.assertEqual(result["items"], [])
        self.assertEqual(result["failures"], {"待核实":5, "缺价":1, "暂停供应":1})

    def test_RANK_15_allergen_three_states(self):
        self.only(1,3,4)
        self.assertEqual(self.ids(exclude=["花生"]), [1])
        self.assertEqual("若有忌口，请到窗口再次确认配料。", self.ask(exclude=["花生"])["ingredientHint"])

    def test_RANK_16_stable_order(self):
        self.only(1,2,3,4,5,6)
        self.conn.execute("UPDATE menu_checks SET cents=1000")
        self.assertEqual(self.ids(), [1,2,3])

    def test_RANK_17_boundaries(self):
        self.only(1)
        self.assertEqual(self.ids(), [1])
        for change in [dict(day="2026-12-20"), dict(day="2026-12-22"), dict(period="晚餐")]:
            self.assertEqual(self.ids(**change), [])

    def test_RANK_18_unknown_closed_or_nearby(self):
        self.only(1,4,5)
        self.conn.execute("UPDATE menu_windows SET state='窗口关闭' WHERE stall='03 号窗口'")
        self.conn.execute("UPDATE menu_checks SET cents=NULL WHERE offer_id=?", (uid(4),))
        self.conn.execute("UPDATE menu_offers SET seed=json_set(seed,'$.kind','周边') WHERE id=?", (uid(5),))
        self.assertEqual(self.ids(), [])

    def test_RANK_19_exact_minimum_in_cents(self):
        self.only(1,2)
        self.conn.execute("UPDATE menu_checks SET cents=1201 WHERE offer_id=?", (uid(1),))
        result = self.ask(budget=12)
        self.assertEqual(result["items"], [])
        self.assertEqual(result["suggestion"]["priceCents"], 1201)
        self.assertEqual(result["suggestion"]["budget"], 13)

    def test_RANK_20_yesterday(self):
        for offer in [uid(1), ""]:
            self.state["meals"] = [meal(offer=offer)]
            self.assertNotIn(1, self.ids(yesterday=True))
        self.state.update(meals=[], history=[dict(chosen=uid(1), day="2026-12-20")])
        self.assertIn(1, self.ids(yesterday=True))

    def test_RANK_21_yesterday_variants(self):
        self.only(1,2,3,4)
        self.conn.execute("UPDATE menu_dishes SET name=?, category='饭类'", (FIXTURE[0][0],))
        self.conn.execute("UPDATE menu_offers SET spec='大份'")
        self.conn.execute("UPDATE menu_offers SET spec='小份' WHERE id=?", (uid(3),))
        self.conn.execute("UPDATE menu_dishes SET category='甜品' WHERE id IN "
                          "(SELECT dish_id FROM menu_offers WHERE id=?)", (uid(4),))
        self.state["meals"] = [meal(spec="大份")]
        self.assertEqual(set(self.ids(yesterday=True)), {3,4})
        self.state["meals"] = [meal(offer="", name=FIXTURE[0][0]+"（大份）")]
        self.assertEqual(self.ids(yesterday=True), [3])
        self.state["meals"] = [meal(offer="")]
        self.assertEqual(self.ids(yesterday=True), [])
        for meals in [[meal(day="2026-12-19")], []]:
            self.state["meals"] = meals
            self.assertEqual(self.ask(yesterday=True)["total"], 4)

    def test_RANK_22_profile_prohibitions_first(self):
        self.state.update(favorites=[uid(3),uid(4)],profile=dict(avoids=["花生"], likes=["香辣"]))
        self.assertEqual(self.ids(), [1,2,5])

    def test_RANK_23_swap_priority(self):
        self.state["favorites"] = [uid(4)]
        query = dict(action="replace", previous=uid(1), skipped=[uid(1)])
        self.assertEqual(self.ids(**query), [2,3,4])
        self.conn.execute("UPDATE menu_windows SET stall='' WHERE stall='03 号窗口'")
        self.assertEqual(self.ids(**query), [3,4,2])
        self.assertIn("窗口待核实", self.ask(**query)["items"][0]["reasons"])

    def test_RANK_24_record_only(self):
        self.state["meals"] = [meal()]
        before = self.ask()
        self.state["meals"][0].update(note="太油", rating="不喜欢", comment="临时")
        self.assertEqual(self.ask(), before)

    def test_RANK_25_feedback_origin(self):
        self.state["meals"] = [meal(note="太油"),meal(id="two",note="太油")]
        self.assertNotIn("按反馈优先少油", self.ask()["items"][0]["reasons"])
        self.state["meals"][0]["action"] = "以后少油"
        self.assertIn("按反馈优先少油", self.ask()["items"][0]["reasons"])
        self.state["profile"]["likes"] = ["家常"]
        self.state["meals"][0]["action"] = ""
        self.assertEqual(self.ids()[0], 1)
        self.assertEqual(self.state["profile"]["likes"], ["家常"])

    def test_RANK_26_seen_only_for_batch(self):
        one = self.ids()
        self.assertEqual(len(one), 3)
        seen = [uid(n) for n in one]
        self.assertEqual(self.ids(action="batch", seen=seen), [2,5])
        self.assertEqual(self.ids(action="rank", seen=seen), one)
        exhausted = self.ask(action="batch", seen=seen+[uid(2),uid(5)])
        self.assertEqual(exhausted["state"], "exhausted")
        self.assertIsNone(exhausted["suggestion"])

    def test_RANK_27_preview_and_forecast(self):
        context = self.context(budget=12,light=True,exclude=["花生"],skipped=[uid(2)],seen=[uid(4)])
        snapshot = deepcopy(self.state)
        for keep, number in [(True,2),(False,4)]:
            preview = ranking.preview(self.conn,self.state,dict(offer=uid(1),context=context,action="以后少油",keep=keep))
            self.assertEqual(preview["before"]["items"][0]["id"], uid(1))
            self.assertEqual(preview["after"]["items"][0]["id"], uid(1))
            self.assertEqual(preview["next"]["items"][0]["id"], uid(number))
            self.assertEqual(self.state, snapshot)
            saved = dict(self.state,meals=[meal(day=SCOPE["day"],action="以后少油")])
            self.assertEqual(ranking.select(self.conn,saved,dict(SCOPE,exclude=["花生"] if keep else []))["items"],
                             preview["next"]["items"])

    def test_RANK_28_revoke_does_not_reset_avoidance(self):
        self.state["meals"] = [meal(action="以后少油")]
        for profile in [{}, {"avoids":["鸡蛋"]}]:
            self.state["profile"] = profile
            context = self.context(budget=12,light=False)
            preview = ranking.preview(self.conn,self.state,dict(offer=uid(1),context=context,mealId="one",action="仅记录"))
            self.assertIsNone(preview["next"])
            if profile:
                self.assertNotIn(uid(1),[r["id"] for r in preview["after"]["items"]])
            self.assertEqual(profile, self.state["profile"])
            self.assertEqual(self.state["meals"][0]["action"],"以后少油")

    def test_RANK_29_price_and_ingredients(self):
        q = dict(light=True,exclude=["花生"])
        self.assertEqual(self.ids(**q,skipped=[uid(1)]), [2])
        self.assertEqual(self.ids(**q,skipped=[uid(1)],budget=12), [])
        self.assertEqual(self.ids(**q,budget=12), [1])
        for statement in ["UPDATE menu_checks SET cents=1600", "UPDATE menu_checks SET known_free='[]'",
                          "UPDATE menu_windows SET state='窗口关闭'"]:
            self.conn.execute("SAVEPOINT changes")
            self.conn.execute(statement)
            self.assertEqual(self.ids(**q), [])
            self.conn.execute("ROLLBACK TO changes")
            self.conn.execute("RELEASE changes")
            self.assertEqual(self.ids(**q,budget=12), [1])

    def test_RANK_30_prefer_mild(self):
        self.state["profile"]["spice"]="不辣"
        self.assertNotIn(3, self.ids())

    def test_RANK_31_strict_mild(self):
        self.state["profile"]["spice"]="不辣"
        self.assertIn(3, self.ids(budget=12))
        self.assertEqual(self.ids(strict=True), [1])
        self.conn.execute("UPDATE menu_checks SET tags='[\"不辣\",\"香辣\"]' WHERE offer_id=?", (uid(1),))
        self.assertEqual(self.ids(strict=True), [])

    def test_profile_hard_restriction_overrides_temporary_false_and_soft_signals(self):
        self.state["profile"] = dict(spice="爱辣", likes=["香辣"], avoids=[])
        self.state["favorites"] = [uid(3)]
        spicy = self.context(strict=False)
        self.assertEqual(self.ids()[0], 3)
        regular = self.ask()["effective"]
        strict = self.ask(strict=True)["effective"]
        self.state["profile"]["strictNoSpice"] = True
        for query in ({}, {"strict": False}, {"strict": True}):
            self.assertEqual(self.ids(**query), [1])
            effective = self.ask(**query)["effective"]
            self.assertIs(effective["strict"], True)
            self.assertEqual(effective["strictSource"], "profile")
            self.assertEqual((effective["profileSpice"], effective["profileLikes"]), ("爱辣", ["香辣"]))
        self.assertEqual(regular["strictSource"], "default")
        self.assertEqual(strict["strictSource"], "meal")
        self.assertEqual(self.ids(action="replace", previous=uid(1)), [])
        for check in (lambda: self.ask(**spicy, action="confirm", offer=uid(3)),
                      lambda: ranking.validate(self.conn, self.state, uid(3), spicy, "meals"),
                      lambda: ranking.preview(self.conn, self.state, dict(context=spicy, offer=uid(3)))):
            with self.assertRaises(store.Problem) as e:
                check()
            self.assertEqual((e.exception.status, e.exception.body["reason"]), (409, "未确认不辣"))
        self.assertEqual(self.ids(exclude=["鸡蛋"]), [])

    def test_profile_and_confirmed_meal_sources_never_become_suggestions(self):
        self.state["profile"] = dict(avoids=["花生"], likes=["清淡"])
        self.state["meals"] = [meal(id="first", note="太油"), meal(id="second", note="太油")]
        before = self.ask(exclude=["鸡蛋"])
        self.assertEqual(before["effective"].get("profileAvoids"), ["花生"])
        self.assertEqual(before["effective"]["lessOilSources"], [])
        self.assertEqual(before["feedbackSuggestion"]["sources"], ["first", "second"])
        self.state["meals"][1]["action"] = "以后少油"
        approved = self.ask()
        self.assertEqual(approved["effective"]["lessOilSources"], ["second"])
        self.assertIsNone(approved["feedbackSuggestion"])
        self.state["meals"].pop()
        self.assertEqual(self.ask()["effective"]["lessOilSources"], [])
        self.assertIsNone(self.ask()["feedbackSuggestion"])
        guest = ranking.select(self.conn, None, SCOPE)["effective"]
        for field in ("profileLikes", "profileAvoids", "lessOilSources"):
            self.assertEqual(guest[field], [])

    def test_onboarding_first_meal_revalidated_after_cross_session_edit(self):
        # Two authenticated sessions on the real service routes, no in-memory
        # state injected into ranking. Reuse a choice opened before the change.
        c = self.conn
        identity = dict(user="new_student", password=uuid4().hex)
        a = "Bearer " + server.route(c, "POST", "/v1/register", "", identity)["token"]
        b = "Bearer " + server.route(c, "POST", "/v1/login", "", identity)["token"]
        def save(auth, base, changes):
            return server.route(c, "POST", "/v2/me/profile", auth,
                                dict(requestId=uuid4().hex, base=base, data=changes))
        def choose(auth):
            return server.route(c, "POST", "/v2/selection", auth, dict(SCOPE, strict=False))
        save(a, 0, dict(onboardingState="completed", spice="爱辣", campus="粤海", budget=12))
        first = choose(b)
        self.assertEqual(first["items"][0]["id"], uid(3))
        self.assertEqual(first["effective"]["budgetSource"], "profile")
        ctx = dict(SCOPE, strict=False, revision=first["items"][0]["revision"],
                   **{k:first[k] for k in ("catalog_version","config_version","media_version")})
        edit = save(a, 1, dict(strictNoSpice=True))
        self.assertEqual([row["id"] for row in choose(b)["items"]], [uid(1)])
        with self.assertRaises(store.Problem) as err:
            server.route(c, "POST", "/v2/me/meals", b, dict(requestId=uuid4().hex, base=2,
                         data=dict(offer=uid(3), context=ctx)))
        self.assertEqual(err.exception.status, 409)
        self.assertEqual(server.route(c, "GET", "/v2/me", b, {})["meals"], [])
        server.route(c, "POST", "/v2/me/undo", b, dict(requestId=uuid4().hex, base=2,
                     data=dict(target=edit["requestId"])))
        self.assertEqual(choose(a)["items"][0]["id"], uid(3))

    def test_B_already_seen_not_skipped(self):
        seen=[uid(1),uid(3),uid(4)]
        replacement=dict(action="replace", previous=uid(2), seen=seen)
        self.assertEqual(self.ids(**replacement)[0], 1)
        self.assertNotIn(1, self.ids(**replacement, skipped=[uid(1)]))

    def test_guest_and_invalid_values(self):
        for bad, status in [({"yesterday":True},401), ({"budget":True},400), ({"uid":"a"},400),
                            ({"exclude":["未登记"]},400), ({"action":"replace"},400),
                            ({"strict":1},400), ({"skipped":[[]]},400), ({"place":5},400)]:
            with self.subTest(bad=bad), self.assertRaises(store.Problem) as e:
                ranking.select(self.conn,None,SCOPE|bad)
            self.assertEqual(e.exception.status,status)
        self.assertEqual(ranking.select(self.conn,None,SCOPE)["state"],"ok")

    def test_verify_and_expire(self):
        ctx=self.context()
        confirm=dict(ctx,action="confirm",offer=uid(1))
        self.assertEqual(self.ids(**confirm), [1])
        self.assertEqual(ranking.validate(self.conn,self.state,uid(1),ctx,"meals")["priceCents"],1000)
        for change in [dict(catalog_version=0),dict(revision=100),dict(budget=9),dict(exclude=["鸡蛋"])]:
            with self.assertRaises(store.Problem) as e:
                self.ask(**(confirm|change))
            self.assertEqual(e.exception.status,409)
        self.now.return_value+=3*3600
        with self.assertRaises(store.Problem) as e:
            self.ask(**confirm)
        self.assertEqual(e.exception.status,409)

    def test_mark_reference_but_not_removed(self):
        self.conn.execute("DELETE FROM menu_checks")
        ctx=dict(SCOPE,catalog_version=store.current(self.conn),media_version=0,config_version=1,revision=7)
        self.assertEqual(ranking.validate(self.conn,self.state,uid(1),ctx,"marks")["status"],"待核实")
        with self.assertRaises(store.Problem):
            ranking.validate(self.conn,self.state,uid(1),ctx,"meals")
        self.conn.execute("INSERT INTO menu_retired VALUES (?,8)",(uid(1),))
        with self.assertRaises(store.Problem) as e:
            ranking.validate(self.conn,self.state,uid(1),ctx,"marks")
        self.assertEqual(e.exception.status,404)

    def test_repeated_feedback_suggests_without_training(self):
        self.state["meals"] = [meal(id="one", note="太油"), meal(id="two", note="太油")]
        result = self.ask()
        self.assertEqual(result["feedbackSuggestion"]["action"],"以后少油")
        self.assertEqual(result["feedbackSuggestion"]["sources"],["one","two"])
        self.assertNotIn("按反馈优先少油",result["reasons"])
        self.state["meals"][0]["action"] = "以后少油"
        self.assertIsNone(self.ask()["feedbackSuggestion"])

    def test_explicit_default_budget_and_restrictions(self):
        self.state["profile"] = dict(campus="粤海",place="一食堂",budget=18,avoids=["花生"])
        f = self.ask(light=True, exclude=["鸡蛋"])["effective"]
        self.assertEqual((f["place"], f["budget"], f["budgetSource"]), ("一食堂",18,"profile"))
        self.assertEqual(set(f["avoids"]), {"花生","鸡蛋"})
        for n in (12,15,18):
            f = self.ask(budget=n)["effective"]
            self.assertEqual((f["budgetSource"],f["budget"]),("meal",n))
        self.state["profile"]["avoids"] = ["未知硬条件"]
        with self.assertRaises(store.Problem) as e:
            self.ask()
        self.assertEqual(e.exception.status,409)

    def test_revalidation_after_profile_change(self):
        ctx = self.context()
        self.state["profile"]["avoids"] = ["鸡蛋"]
        with self.assertRaises(store.Problem) as e:
            ranking.validate(self.conn,self.state,uid(1),ctx,"meals")
        self.assertEqual(e.exception.status,409)

    def test_same_dish_block_feedback_and_removal(self):
        self.state["meals"] = [meal(action="只避开这道菜")]
        self.assertNotIn(1,self.ids())
        self.state["meals"].clear()
        self.assertEqual(1,self.ids()[0])
        self.state["blocked"] = [uid(1)]
        self.assertNotIn(1,self.ids())

    def test_cloud_threshold_changes_suggestion_immediately(self):
        self.state["meals"] = [meal(id="one",note="太油"), meal(id="two",note="太油")]
        self.assertIsNotNone(self.ask()["feedbackSuggestion"])
        draft = policy.draft(self.conn, "rankauthor", "粤海", 1, {"feedbackThreshold":3})
        version = policy.publish(self.conn, "rankreviewer", draft)
        result = self.ask()
        self.assertEqual(result["config_version"], version)
        self.assertIsNone(result["feedbackSuggestion"])
        self.state["meals"].append(meal(id="three",note="太油"))
        self.assertEqual(len(self.ask()["feedbackSuggestion"]["sources"]), 3)
        self.state["meals"].pop()
        policy.rollback(self.conn, "rankreviewer", "粤海", version)
        self.assertIsNotNone(self.ask()["feedbackSuggestion"])
