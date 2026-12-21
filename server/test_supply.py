"""US01. Exercise authenticated HTTP changes and every reading path on a disposable DB."""
from io import BytesIO
import hashlib
import json
import sqlite3
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import catalog_store as store
import policy
import public_api
import server
from test_support import fixture, NOON, maintainers, assert_unrated_view


class Supply(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.api = server.application(self.db)
        self.c = server.connect(self.db)
        self.addCleanup(self.c.close)
        self.auth = {}
        with self.c:
            maintainers(self.c)
            for actor in ("student", "other", "outside", "editor", "approver"):
                if actor in ("student", "other", "outside"):
                    role = "maintainer" if actor == "outside" else "student"
                    self.c.execute("INSERT INTO users VALUES(?,?,X'00',X'00',?,0,NULL)", (actor, actor, role))
                    if actor == "outside":
                        self.c.execute("INSERT INTO menu_scopes VALUES(?,?)", (actor, "丽湖"))
                token = uuid4().hex
                self.c.execute("INSERT INTO sessions VALUES (?,?,?)",
                               (hashlib.sha256(token.encode()).digest(), actor, 9_999_999_999))
                self.auth[actor] = "Bearer "+token
        self.scope = dict(campus="粤海", day="2026-12-21", period="午餐")

    def call(self, path, actor="", body=None, expect=200, **params):
        raw = json.dumps(body).encode() if body is not None else b""
        env = dict(REQUEST_METHOD="POST" if raw else "GET", PATH_INFO=path,
                   CONTENT_LENGTH=str(len(raw)), CONTENT_TYPE="application/json",
                   QUERY_STRING=urlencode(params), HTTP_AUTHORIZATION=self.auth.get(actor, ""))
        env["wsgi.input"] = BytesIO(raw)
        codes = []
        def start(status, headers):
            self.headers = dict(headers)
            codes.append(int(status[:3]))
        result = json.loads(b"".join(self.api(env, start)))
        self.assertEqual(codes, [expect], result.get("error"))
        return result

    def request(self, op, row=None, **fields):
        if row is None:
            item = dict(id=str(uuid4()), name="合成套餐", place="试验食堂", stall="02 号窗口",
                        campus="粤海", spec="份", revision=0, price=10)
        else:
            item = {k: row[k] for k in ("id", "name", "place", "stall", "campus", "spec", "revision")}
        item.update(checked=self.scope["day"], period=self.scope["period"])
        return dict(id=str(uuid4()), operation=op, proof="隔离合成价牌和当餐记录", item=item | fields)

    def submit(self, data, actor="student", expect=200):
        return self.call("/v1/changes", actor, data, expect)

    def review(self, data, actor="approver", expect=200, ok=True):
        return self.call("/v1/changes/"+data["id"]+"/review", actor, dict(ok=ok, reason="合成复核"), expect)

    def approve(self, op="新增", row=None, **fields):
        done = self.review(self.submit(self.request(op, row, **fields)))
        self.assertEqual(done["result"], "已采纳")
        return done["item"]

    def get(self, row, **scope):
        return self.call("/v2/offers/"+row["id"], **(self.scope | scope))["item"]

    def select(self, actor="", expect=200, **fields):
        return self.call("/v2/selection", actor, self.scope | fields, expect)["items"]

    def ctx(self, row):
        meta = self.call("/v2/bootstrap", campus="粤海")
        return dict(self.scope, revision=row["revision"], **{k: meta[k] for k in public_api.PINS})

    def record(self, row, expect=200):
        before = self.call("/v2/me", "student")["revision"]
        data = dict(offer=row["id"], context=self.ctx(row))
        body = dict(requestId=uuid4().hex, base=before, data=data)
        self.call("/v2/me/meals", "student", body, expect)
        self.assertEqual(self.call("/v2/me", "student")["revision"], before + (expect == 200))

    def ttl(self):
        with self.c:
            base = policy.get(self.c, "粤海")["config_version"]
            policy.publish(self.c, "approver", policy.draft(self.c, "editor", "粤海", base, {"ttlSeconds": 60}))

    def test_omission_and_legacy_empty_arrays_do_not_erase_or_extend_evidence(self):
        self.ttl()
        row = self.approve(tags=["清淡"], knownFree=["花生"])
        for second, patch in enumerate(({}, dict(tags=[], knownFree=[]), dict(ingredientMode="omit"),
                                        dict(tags=["清淡"], knownFree=["花生"])), 1):
            self.time.return_value = NOON + second*10
            row = self.approve("价格变更", row, price=10+second, **patch)
            self.assertEqual((row["tags"], row["knownFree"]), (["清淡"], ["花生"]))
            self.assertEqual((row["ingredientState"], row["ingredientVerifiedAt"], row["ingredientExpiresAt"]),
                             ("verified", NOON, NOON+60))
        self.assertEqual(self.select(exclude=["花生"])[0]["id"], row["id"])
        page = self.call("/v1/menus", **self.scope)
        cards = self.call("/v2/directory", body=dict(self.scope, limit=1))
        self.time.return_value = NOON+60
        now = self.get(row)
        self.assertEqual((now["status"], now["ingredientState"], now["tags"], now["knownFree"]),
                         ("供应", "expired", [], []))
        self.assertEqual(self.select(exclude=["花生"]), [])
        self.call("/v1/menus", expect=409, version=page["version"], **self.scope)
        self.call("/v2/directory", body=dict(self.scope, limit=1, cursor=cards["nextCursor"]), expect=409)
        self.time.return_value = NOON+100
        expired = self.get(row)
        self.assertEqual((expired["supplyState"], expired["priceCents"]), ("expired", None))
        self.submit(self.request("价格变更", row, price=10), expect=409)

    def test_ingredient_clear_recheck_forgery_and_expiry_while_waiting(self):
        self.ttl()
        row = self.approve(tags=["清淡"], knownFree=["花生"])
        for bad in (dict(ingredientMode="typo"), dict(ingredientMode="clear", tags=["清淡"], knownFree=[]),
                    dict(ingredientMode="verify", tags=[], knownFree=["花生"]),
                    dict(ingredientMode="verify", tags=[], knownFree=[], ingredientProof="空"),
                    dict(ingredientMode="omit", knownFree=["牛肉"]), dict(knownFree=["牛肉"], tags=[])):
            self.submit(self.request("价格变更", row, price=12, **bad), expect=400)
        clear = self.approve("价格变更", row, price=12, ingredientMode="clear", tags=[], knownFree=[])
        self.assertEqual((clear["ingredientState"], clear["ingredientVerifiedAt"], clear["knownFree"]),
                         ("cleared", 0, []))
        self.assertEqual(self.select(exclude=["花生"]), [])
        self.time.return_value += 5
        data = self.request("价格变更", clear, price=10.5, ingredientMode="verify",
                            tags=["家常"], knownFree=["花生"], ingredientProof="演练专用配料证明")
        accepted = self.review(self.submit(data))
        fresh = self.get(row)
        assert_unrated_view(self,fresh,accepted["item"])
        self.assertNotIn("演练专用", json.dumps(fresh, ensure_ascii=False))
        self.assertEqual((fresh["ingredientState"], fresh["ingredientVerifiedAt"], fresh["ingredientExpiresAt"]),
                         ("verified", NOON+5, NOON+65))
        self.assertEqual(accepted["ingredients"]["proof"], "演练专用配料证明")
        pending = self.submit(self.request("价格变更", fresh, price=9))
        self.time.return_value += 60
        self.assertEqual(self.review(pending)["result"], "版本冲突")
        self.assertEqual(self.select(exclude=["花生"]), [])

    def test_partial_legacy_price_patch_preserves_the_omitted_side_without_new_claims(self):
        self.ttl()
        claims = dict(tags=["清淡", "家常"], knownFree=["花生", "牛肉"])
        row = self.approve(**claims)
        for field, labels in claims.items():
            self.time.return_value += 10
            for subset in ([], labels, labels[:1]):
                data = self.request("价格变更", row, price=12, **{field: subset})
                pending = self.submit(data)
                self.assertEqual(self.submit(data), pending)
                for key in claims:
                    self.assertEqual(pending["item"][key], claims[key])
                approved = self.review(pending)
                self.assertEqual(self.submit(data), approved)
                row = approved["item"]
                for key in claims:
                    self.assertEqual(row[key], claims[key])
                self.assertEqual(row["ingredientExpiresAt"], NOON+60)
        for forged in (dict(tags=["不辣"]), dict(knownFree=["鸡蛋"]),
                       dict(tags=["清淡"], ingredientMode="omit"),
                       dict(knownFree=["花生"], ingredientMode="clear"),
                       dict(knownFree=["花生"], ingredientMode="verify", ingredientProof="缺少另一字段")):
            self.submit(self.request("价格变更", row, price=13, **forged), expect=400)
        self.time.return_value = NOON+60
        self.assertEqual(self.get(row)["knownFree"], [])
        self.submit(self.request("价格变更", row, price=13, knownFree=["花生"]), expect=400)

    def test_price_units_identity_photo_idempotence_and_consumption_snapshot(self):
        original = next(v for v in self.call("/v1/catalog", **self.scope)["items"] if v["media"])
        row = self.approve("核实供应", original, price=10.01)
        self.record(row)
        for invalid in (None, "10", True, -0.01, 0.005, 1000):
            self.submit(self.request("价格变更", row, price=invalid), expect=400)
        self.submit(self.request("价格变更", row, priceCents=1100), expect=400)
        data = self.request("价格变更", row, price=11.09, priceCents=1001)
        pending = self.submit(data)
        self.assertEqual((pending["item"]["priceCents"], pending["item"]["verifiedAt"]), (1109, 0))
        self.assertEqual(pending["requestId"], data["id"])
        self.assertEqual(pending["baseRevision"], row["revision"])
        self.assertTrue(pending["traceId"])
        self.assertEqual(self.submit(data), pending)
        accepted = self.review(pending)
        self.assertEqual(self.review(pending), accepted)
        self.assertEqual(self.submit(data), accepted)
        changed = self.get(row)
        for key in ("id", "placeId", "windowId", "spec", "media", "referencePriceCents"):
            self.assertEqual(changed[key], row[key], key)
        self.assertEqual((changed["price"], changed["priceCents"]), (11.09, 1109))
        free = self.approve("价格变更", changed, price=0)
        self.assertEqual((free["price"], free["priceCents"]), (0, 0))
        self.assertEqual(self.call("/v2/me", "student")["meals"][0]["priceCents"], 1001)
        self.assertEqual(self.get(row, period="晚餐")["priceCents"], original["priceCents"])

    def test_personal_skip_vs_public_sold_out_read_paths_and_restoration(self):
        row = self.approve(tags=["清淡"], knownFree=["花生"])
        sibling = self.approve(name="合成套餐乙")
        before = store.current(self.c)
        self.assertEqual([v["id"] for v in self.select("student", skipped=[row["id"]])], [sibling["id"]])
        self.assertCountEqual([v["id"] for v in self.select("other")], [row["id"], sibling["id"]])
        self.assertEqual(store.current(self.c), before)
        old = self.ctx(row)
        pending = self.submit(self.request("售罄", row))
        assert_unrated_view(self,self.get(row),row)
        self.review(pending, actor="outside", expect=403)
        self.review(pending, actor="other", expect=403)
        done = self.review(pending)
        self.assertEqual(self.review(pending), done)
        self.assertEqual(store.current(self.c), before+1)
        sold = self.get(row)
        self.assertEqual((sold["status"], sold["supplyState"], sold["price"], sold["priceCents"], sold["knownFree"]),
                         ("售罄", "unavailable", None, None, []))
        assert_unrated_view(self,self.get(sibling),sibling)
        self.assertEqual(self.get(row, period="晚餐")["status"], "待核实")
        self.assertEqual([v["id"] for v in self.select()], [sibling["id"]])
        self.assertEqual([v["id"] for v in self.select(action="replace", previous=row["id"])], [sibling["id"]])
        for ctx in (old, self.ctx(sold)):
            self.call("/v2/selection", "student", dict(ctx, action="confirm", offer=row["id"]), 409)
        compare = self.call("/v2/compare", **self.scope, left=row["id"], right=sibling["id"])
        self.assertIsNone(compare["differenceCents"])
        search = self.call("/v1/menus", **self.scope, q=row["name"])
        self.assertEqual(next(v for v in search["items"] if v["id"]==row["id"]), sold)
        shop = self.call("/v2/directory", body=dict(self.scope, placeId=row["placeId"]))["store"]
        self.assertEqual((shop["available"], shop["unavailable"]), (1, 1))
        self.record(sold, 409)
        for op in ("价格变更", "核实供应", "售罄", "暂停供应"):
            self.submit(self.request(op, sold, price=10), expect=409)
        self.submit(self.request("重新供应", sold), expect=400)
        restored = self.approve("重新供应", sold, price=12)
        self.assertEqual((restored["status"], restored["ingredientState"], restored["knownFree"]),
                         ("供应", "unknown", []))
        self.record(restored)
        self.assertEqual(self.call("/v2/me", "student")["meals"][0]["priceCents"], 1200)

    def test_sold_out_authority_campus_expiry_and_slot_boundary(self):
        self.ttl()
        row = self.approve()
        data = self.request("售罄", row)
        self.submit(data, actor="", expect=401)
        self.submit(data, actor="outside", expect=403)
        self.submit(self.request("售罄", row, period="晚餐"), expect=409)
        pending = self.submit(data, actor="editor")
        self.review(pending, actor="editor", expect=403)
        with self.c:
            self.c.execute("DELETE FROM menu_scopes WHERE owner='editor'")
        self.review(pending, expect=403)
        assert_unrated_view(self,self.get(row),row)
        self.review(pending, ok=False)
        sibling = self.approve(name="另一份")
        delayed = self.submit(self.request("售罄", sibling))
        sold = self.approve("售罄", row)
        self.assertGreater(sold["expiresAt"], NOON+60)
        self.time.return_value = sold["expiresAt"]-1
        self.assertEqual(self.get(row)["status"], "售罄")
        self.time.return_value += 1
        self.assertEqual((self.get(row)["status"], self.get(row)["supplyState"]), ("待核实", "expired"))
        self.review(delayed, expect=409)
        self.assertEqual(self.get(row, period="晚餐")["status"], "待核实")

    def test_paused_offer_and_closed_window_reopening_do_not_resurrect_evidence(self):
        row = self.approve(tags=["家常"], knownFree=["花生"])
        other = self.approve(name="同窗菜")
        third = self.approve(name="别窗菜", stall="05 号窗口")
        paused = self.approve("暂停供应", row)
        self.assertEqual((paused["status"], paused["priceCents"]), ("暂停供应", None))
        self.assertEqual(self.get(other)["status"], "供应")
        self.record(paused, 409)
        pending = self.submit(self.request("重新供应", paused, price=11))
        closed = self.approve("窗口关闭", other)
        self.assertEqual(self.get(row)["status"], "窗口关闭")
        self.assertEqual(self.get(third)["status"], "供应")
        self.approve("窗口复业", closed)
        self.assertEqual(self.review(pending)["result"], "版本冲突")
        for old in (row, other):
            current = self.get(old)
            self.assertEqual((current["status"], current["tags"], current["knownFree"]), ("待核实", [], []))
            self.submit(self.request("价格变更", current, price=11), expect=409)
            self.record(current, 409)
        confirmed = self.approve("重新供应", self.get(row), price=11)
        self.assertEqual((confirmed["status"], confirmed["knownFree"]), ("供应", []))

    def test_review_after_expiry_does_not_publish_or_refresh_ingredients(self):
        self.ttl()
        row = self.approve(tags=["清淡"], knownFree=["花生"])
        other = self.approve(name="过期当餐")
        sold = self.submit(self.request("售罄", other))
        self.time.return_value += 30
        changed = self.approve("价格变更", row, price=11)
        pending = self.submit(self.request("价格变更", changed, price=12, ingredientMode="omit"))
        self.time.return_value += 30
        self.review(sold, expect=409)
        self.assertEqual(self.get(other)["status"], "待核实")
        done = self.review(pending)
        self.assertEqual(done["result"], "已采纳")
        projected = self.get(row)
        self.assertEqual((projected["ingredientState"], projected["knownFree"], projected["priceCents"]),
                         ("expired", [], 1200))
        self.assertEqual(self.select(exclude=["花生"]), [])
        self.assertEqual(done["ingredients"]["origin"], pending["ingredients"]["origin"])

    def test_upgrade_keeps_supply_proof_but_not_ambiguous_legacy_price_claims(self):
        row = self.approve(tags=["清淡"], knownFree=["花生"])
        def remove_metadata():
            with self.c:
                self.c.execute("UPDATE menu_changes SET record=json_remove(record,'$.ingredients')")
        remove_metadata()
        self.assertEqual(self.get(row)["knownFree"], ["花生"])
        self.approve("价格变更", row, price=13)
        remove_metadata()
        legacy = self.get(row)
        self.assertEqual((legacy["ingredientState"], legacy["knownFree"]), ("unknown", []))
        self.assertEqual(self.select(exclude=["花生"]), [])

    def test_price_proposer_cannot_read_another_authors_ingredient_proof(self):
        row = self.approve(ingredientMode="verify", tags=[], knownFree=["花生"], ingredientProof="私有合成凭证")
        pending = self.submit(self.request("价格变更", row, price=13), actor="other")
        self.assertNotIn("私有合成凭证", json.dumps(pending, ensure_ascii=False))
        self.assertTrue(pending["ingredients"]["origin"])
        done = self.review(pending)
        self.assertEqual(done["item"]["knownFree"], ["花生"])
        self.assertNotIn("私有合成凭证", json.dumps(self.call("/v1/changes", "other"), ensure_ascii=False))

    def test_new_offer_with_explicit_window_and_replay(self):
        row = self.approve()
        data = self.request("新增", name="同一已核窗口", windowId=row["windowId"], placeId=row["placeId"])
        pending = self.submit(data)
        self.assertEqual(self.submit(data), pending)
        done = self.review(pending)
        self.assertEqual(self.submit(data), done)
        self.assertEqual(done["item"]["windowId"], row["windowId"])
        self.submit(self.request("新增", name="不同窗口", windowId=str(uuid4())), expect=409)

    def test_management_aliases_identity_mismatch_and_duplicate_body(self):
        row = self.approve()
        draft = self.request("售罄", row)
        draft.update(requestId=draft.pop("id"), reason=draft.pop("proof"), baseRevision=row["revision"])
        self.submit(dict(draft, baseRevision=0), expect=409)
        self.submit(dict(draft, id=str(uuid4())), expect=400)
        for bad in (dict(spec="其他"), dict(windowId=str(uuid4())), dict(placeId=str(uuid4()))):
            self.submit(dict(draft, item=draft["item"] | bad), expect=409)
        first = self.submit(draft)
        self.assertEqual((first["traceId"], first["id"]), (draft["requestId"], draft["requestId"]))
        self.assertEqual(self.submit(draft), first)
        self.submit(dict(draft, reason="不同理由"), expect=409)
        self.assertEqual(self.review(first)["result"], "已采纳")

    def test_atomic_failure_rate_limit_and_response_loss(self):
        self.assertEqual(self.call("/v1/changes", "other")["items"], [])
        row = self.approve()
        data = self.request("售罄", row)
        pending = self.submit(data)
        before = store.current(self.c)
        initial = store.publish
        def interrupted(*args):
            initial(*args)
            raise sqlite3.OperationalError("synthetic interruption")
        with patch.object(store, "publish", side_effect=interrupted):
            self.assertEqual(self.review(pending, expect=503)["error"], "storage_unavailable")
        # The gateway may throttle writes. Inject its error at the transaction boundary.
        with patch.object(store, "publish", side_effect=store.Problem(429, "rate_limited", retryAfter=3)):
            self.assertEqual(self.review(pending, expect=429)["retryAfter"], 3)
            self.assertEqual(self.headers["Retry-After"], "3")
        self.assertEqual(store.current(self.c),before)
        assert_unrated_view(self,self.get(row),row)
        self.assertEqual(self.submit(data), pending)
        api = self.api
        def lost_response(env, start):
            def drop(status, headers):
                self.assertTrue(status.startswith("200"))
                raise TimeoutError()
            return api(env, drop)
        with patch.object(self, "api", lost_response), self.assertRaises(TimeoutError):
            self.review(pending)
        self.assertEqual(self.review(pending)["item"]["status"], "售罄")
        self.assertEqual(store.current(self.c), before+1)
