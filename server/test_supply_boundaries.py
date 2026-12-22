"""P0 US32/US01/US08. Clock-second ties between a check and a campus policy release."""
import unittest
from uuid import uuid4

import policy
import test_supply
from test_support import NOON


class SupplyBoundaries(unittest.TestCase):
    def setUp(self):
        f = self.f = test_supply.Supply()
        self.addCleanup(f.doCleanups)
        f.setUp()

    def rollback(self, version=2):
        f = self.f
        with f.c:
            return policy.rollback(f.c, "approver", "粤海", version)

    def record(self, item, context, expected=409):
        f = self.f
        before = f.call("/v2/me", "student")
        body = dict(requestId=uuid4().hex, base=before["revision"],
                    data=dict(offer=item["id"], context=context))
        response = f.call("/v2/me/meals", "student", body, expected)
        after = f.call("/v2/me", "student")
        if expected == 409:
            self.assertEqual((after["revision"], after["meals"]), (before["revision"], before["meals"]))
            f.call("/v2/me/requests/"+body["requestId"], "student", expect=404)
        else:
            self.assertEqual(after["revision"], before["revision"]+1)
            self.assertEqual(response["result"]["priceCents"], item["priceCents"])
        return response

    def test_same_second_rollback_rejects_expired_quote_on_both_old_and_fresh_versions(self):
        f = self.f
        f.ttl()
        first = f.approve(price=0, tags=["不辣"], knownFree=["花生"])
        sibling = f.approve(name="对照菜", price=12)
        old = f.ctx(first)
        self.assertEqual((first["expiresAt"], first["ingredientExpiresAt"]), (NOON+60, NOON+60))
        self.rollback()
        f.time.return_value = NOON+59
        self.assertEqual(self.record(first, old)["error"], "changed")
        current = f.ctx(first)
        self.record(first, current, 200)
        first_page = f.call("/v2/directory", body=dict(f.scope, limit=1))
        f.time.return_value += 1
        self.assertEqual(self.record(first, current)["error"], "no_longer_eligible")
        f.call("/v2/selection", "student", dict(current, action="confirm", offer=first["id"]), 409)
        f.call("/v2/directory", body=dict(f.scope, limit=1, cursor=first_page["nextCursor"]), expect=409)
        self.assertEqual(f.select(strict=True, exclude=["花生"]), [])
        self.assertEqual(f.select(), [])
        retired = f.get(first)
        self.assertEqual((retired["supplyState"], retired["lastExpiresAt"], retired["priceCents"]),
                         ("expired", NOON+60, None))
        self.assertEqual((retired["ingredientState"], retired["ingredientExpiresAt"], retired["knownFree"]),
                         ("expired", NOON+60, []))
        pair = f.call("/v2/compare", left=first["id"], right=sibling["id"], **f.scope)
        self.assertIsNone(pair["differenceCents"])
        card = f.call("/v2/directory", body=dict(f.scope, placeId=first["placeId"]))["store"]
        self.assertEqual((card["available"], card["expired"], card["minPriceCents"]), (0, 2, None))
        self.assertEqual(f.call("/v2/me", "student")["meals"][0]["priceCents"], 0)

    def test_repricing_cannot_renew_earlier_ingredient_grant_even_when_timestamps_match(self):
        f = self.f
        f.ttl()
        row = f.approve(tags=["不辣"], knownFree=["花生"])
        self.rollback()
        for price in (10.01, 11.09):
            row = f.approve("价格变更", row, price=price, tags=[], knownFree=[])
            self.assertEqual(row["expiresAt"], NOON+10800)
            self.assertEqual(row["ingredientExpiresAt"], NOON+60)
        f.time.return_value = NOON+60
        current = f.get(row)
        self.assertEqual((current["priceCents"], current["supplyState"]), (1109, "verified"))
        self.assertEqual((current["ingredientState"], current["tags"], current["knownFree"]), ("expired", [], []))
        self.assertEqual(f.select(strict=True, exclude=["花生"]), [])
        self.record(current, dict(f.ctx(current), strict=True, exclude=["花生"]))
        self.record(current, f.ctx(current), 200)

    def test_same_second_reverification_uses_new_rules_for_new_evidence_only(self):
        f = self.f
        f.ttl()
        row = f.approve(tags=["不辣"], knownFree=["花生"])
        self.rollback()
        fresh = f.approve("价格变更", row, price=11, ingredientMode="verify",
                          tags=["不辣"], knownFree=["花生"], ingredientProof="重新核对原料")
        self.assertEqual((fresh["expiresAt"], fresh["ingredientExpiresAt"]), (NOON+10800, NOON+10800))
        second = f.approve("核实供应", fresh, price=12, tags=["不辣"], knownFree=["花生"])
        f.time.return_value += 61
        self.assertEqual([x["id"] for x in f.select(strict=True, exclude=["花生"])], [second["id"]])
        self.record(second, dict(f.ctx(second), strict=True, exclude=["花生"]), 200)
        self.record(second, f.ctx(fresh))

    def test_shorter_policy_activated_then_rolled_back_must_not_revive_expired_supply(self):
        f = self.f
        original = f.approve(tags=["不辣"], knownFree=["花生"])
        f.time.return_value = NOON+90
        f.ttl()
        self.assertEqual(f.get(original)["supplyState"], "expired")
        self.rollback()
        expired = f.get(original)
        self.assertEqual((expired["supplyState"], expired["lastExpiresAt"]), ("expired", NOON+90))
        self.record(expired, f.ctx(expired))
        fresh = f.approve("核实供应", expired, price=10.05)
        self.assertEqual((fresh["supplyState"], fresh["priceCents"], fresh["ingredientState"]),
                         ("verified", 1005, "unknown"))
        self.assertEqual(f.select(strict=True, exclude=["花生"]), [])
        self.record(fresh, f.ctx(fresh), 200)

    def test_cancelled_future_ttl_never_applies_even_with_a_scheduled_restoration(self):
        f = self.f
        original = f.approve(tags=["不辣"], knownFree=["花生"])
        with f.c:
            draft = policy.draft(f.c, "editor", "粤海", 1, {"ttlSeconds": 60}, starts=NOON+120, ends=NOON+300)
            policy.publish(f.c, "approver", draft)
        self.rollback(1)
        f.time.return_value = NOON+301
        self.assertEqual(f.get(original)["expiresAt"], original["expiresAt"])
        self.record(original, dict(f.ctx(original), strict=True, exclude=["花生"]), 200)

    def test_pause_follows_original_deadline_but_sellout_keeps_its_own_meal_boundary(self):
        f = self.f
        f.ttl()
        first = f.approve()
        second = f.approve(name="二号")
        paused = f.approve("暂停供应", first)
        sold = f.approve("售罄", second)
        self.rollback()
        f.time.return_value = NOON+60
        self.assertEqual((f.get(paused)["supplyState"], f.get(sold)["status"]), ("expired", "售罄"))
        self.record(sold, f.ctx(sold))
        self.record(paused, f.ctx(paused))
        f.time.return_value = sold["expiresAt"]
        self.assertEqual(f.get(sold)["supplyState"], "expired")
        self.assertEqual(f.get(sold, period="晚餐")["supplyState"], "pending")
        self.record(sold, f.ctx(sold))

    def test_legacy_unknown_config_order_is_conservative_and_reopen_does_not_reuse_old_checks(self):
        f = self.f
        f.ttl()
        row = f.approve(tags=["不辣"], knownFree=["花生"])
        with f.c:
            f.c.execute("""UPDATE menu_changes SET record=json_remove(record,
                         '$.verifiedConfigVersion','$.ingredients','$.item.expiresAt','$.item.ingredientExpiresAt')""")
        self.rollback()
        f.time.return_value = NOON+59
        self.assertEqual(f.get(row)["knownFree"], ["花生"])
        f.time.return_value += 1
        self.assertEqual(f.get(row)["supplyState"], "expired")
        closed = f.approve("窗口关闭", f.get(row))
        pending = f.approve("窗口复业", closed)
        self.assertEqual((pending["supplyState"], pending["knownFree"]), ("pending", []))
        self.record(pending, f.ctx(pending))
        fresh = f.approve("重新供应", pending, price=11)
        self.assertEqual((fresh["expiresAt"], fresh["ingredientState"]), (NOON+10800, "unknown"))
        self.record(fresh, dict(f.ctx(fresh), exclude=["花生"]))
        self.record(fresh, f.ctx(fresh), 200)
