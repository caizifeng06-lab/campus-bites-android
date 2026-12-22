"""US28. Guest and authenticated directory projections on a disposable catalogue."""
from io import BytesIO
import hashlib
import json
import unittest
from uuid import uuid4

import catalog_store as store
import ledger
import media
import policy
import server
from test_ranking import SCOPE, seed, uid
from test_support import fixture, maintainers


class Directory(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.api = server.application(self.db)
        c = self.c = server.connect(self.db)
        self.addCleanup(c.close)
        self.auth = {}
        with c:
            maintainers(c)
            for name in ("first", "second"):
                token = uuid4().hex
                c.execute("INSERT INTO users VALUES(?,?,X'00',X'00','student',0,NULL)", (name,name))
                c.execute("INSERT INTO sessions VALUES(?,?,?)",
                          (hashlib.sha256(token.encode()).digest(), name, 9_999_999_999))
                self.auth[name] = "Bearer "+token

    def send(self, who="", expect=200, path="/v2/directory", params="", **fields):
        raw = json.dumps(SCOPE | fields).encode()
        env = dict(REQUEST_METHOD="POST",PATH_INFO=path,CONTENT_TYPE="application/json",
                   CONTENT_LENGTH=str(len(raw)),QUERY_STRING=params,
                   HTTP_AUTHORIZATION=self.auth.get(who,who))
        env["wsgi.input"] = BytesIO(raw)
        codes = []
        def start(code, headers):
            codes.append(int(code[:3]))
            self.assertEqual(dict(headers)["Cache-Control"], "no-store")
        reply = json.loads(b"".join(self.api(env,start)))
        self.assertEqual(codes, [expect], reply.get("error"))
        return reply

    def pages(self, **fields):
        first = current = self.send(**fields)
        items = first["items"].copy()
        while current["nextCursor"]:
            self.assertLess(len(items),first["total"])
            current = self.send(**fields, cursor=current["nextCursor"])
            self.assertEqual(current["version"], first["version"])
            items.extend(current["items"])
        self.assertEqual(len(items), first["total"])
        return items

    def test_group_before_pagination_and_window_detail(self):
        cards = self.pages(limit=2)
        self.assertEqual(sum(card["total"] for card in cards), 270)
        self.assertEqual(len({card["placeId"] for card in cards}), len(cards))
        self.assertTrue(all(not v["available"] and v["minPriceCents"] is None for v in cards))
        largest = max(cards, key=lambda card:card["total"])
        self.assertGreater(largest["total"],100)
        items = self.pages(limit=40, placeId=largest["placeId"])
        self.assertEqual(len({v["id"] for v in items}),largest["total"])
        self.assertTrue(all(v["placeId"]==largest["placeId"] for v in items))
        self.assertEqual(sum(w["total"] for w in largest["windows"]),len(items))
        # The 182 historical rows have no proven counters. Do not invent one.
        self.assertTrue(all(v["windowId"] is None for v in items))
        multiple = next(card for card in cards if sum(bool(w["windowId"]) for w in card["windows"])>=2)
        grouped = self.pages(limit=3, placeId=multiple["placeId"])
        windows = [v["windowId"] for v in grouped if v["windowId"]]
        self.assertGreaterEqual(len(set(windows)),2)
        self.assertEqual(len(set(windows)),1+sum(a!=b for a,b in zip(windows,windows[1:])))
        self.assertTrue(all(not v["matches"] for v in items))
        self.assertEqual(self.send(onlyActive=True)["total"],0)
        self.send(campus="丽湖",placeId=largest["placeId"],expect=404)

    def test_same_name_branches_and_authorized_covers(self):
        branch = self.send(kind="周边",onlyImages=True)["items"]
        self.assertGreater(len(branch),1)
        a,b = branch[:2]
        with self.c:
            self.c.execute("UPDATE menu_places SET name=? WHERE id=?", (a["place"],b["placeId"]))
            store.bump(self.c)
        cards = self.pages(kind="周边",placeName=a["place"],limit=1)
        self.assertEqual({card["placeId"] for card in cards}, {a["placeId"],b["placeId"]})
        for card in cards:
            offers = self.pages(kind="周边",placeId=card["placeId"])
            self.assertTrue(all(not row["windowId"] for row in offers))
            self.assertTrue(1 <= len(card["covers"]) <= 2)
            self.assertEqual(card["media"], card["covers"][0])
            self.assertIsNone(card["maxPriceCents"])
            for photo in card["covers"]:
                self.assertIn(photo["offerId"], {v["id"] for v in offers})
                self.assertEqual(media.lookup(self.c,photo["offerId"]),photo)
        # The current delivery leads have no verified price. Inject one explicit
        # historical quote in the isolated copy to test both filter outcomes.
        leads = self.pages(kind="周边",delivery=True)
        self.assertTrue(leads)
        self.assertFalse(self.pages(kind="周边",delivery=True,maxPriceCents=10000))
        offer = leads[0]["hits"][0]["id"]
        with self.c:
            self.c.execute("UPDATE menu_offers SET seed=json_set(seed,'$.price',12.01) WHERE id=?", (offer,))
            store.bump(self.c)
        rows = self.pages(kind="周边",delivery=True,maxPriceCents=10000)
        self.assertTrue(rows)
        self.assertTrue(all(v["delivery"] and v["priceCents"]<=10000 for s in rows for v in s["hits"]))
        self.assertFalse(self.pages(kind="周边",delivery=True,maxPriceCents=1200))
        self.assertEqual(self.pages(kind="周边",delivery=True,maxPriceCents=1201)[0]["hits"][0]["id"],offer)
        self.assertIsNone(rows[0]["minPriceCents"])

    def test_matches_use_selection_predicates_not_search_or_top_three(self):
        with self.c:
            seed(self.c)
            ledger.mutate(self.c,"first","profile",dict(requestId=uuid4().hex,base=0,
                          data=dict(strictNoSpice=True,avoids=["花生"])))
        for who, filters in [("", {}), ("first",dict(strict=False)), ("second",dict(budget=12)),
                             ("",dict(exclude=["花生"],skipped=[uid(1)]))]:
            card = self.send(who,onlyActive=True,**filters)["items"][0]
            rank = self.send(who,path="/v2/selection",**filters)
            self.assertEqual(card["matched"], rank["total"])
            self.assertEqual((card["available"], card["minPriceCents"],card["maxPriceCents"]),(7,1000,1800))
            detail = self.send(who,placeId=card["placeId"],onlyActive=True,**filters)
            self.assertEqual(sum(r["matches"] for r in detail["items"]),rank["total"])
            self.assertEqual(detail["store"],card)
            self.assertNotIn("profile",str(detail))
        hit = self.send("first",q="宫保鸡丁",onlyActive=True)["items"][0]
        self.assertEqual((hit["hitCount"],hit["matched"],hit["available"]),(1,1,7))
        self.assertEqual(hit["hits"][0]["id"],uid(3))
        self.assertFalse(hit["hits"][0]["matches"])
        self.assertEqual(self.send(q="清淡",onlyActive=True)["items"][0]["hitCount"],4)

    def test_qualified_floor_and_third_cover_are_distinct_from_legacy_projection(self):
        with self.c:
            seed(self.c)
        first = self.send(onlyActive=True,skipped=[uid(1)])["items"][0]
        self.assertEqual((first["minPriceCents"],first["matchedMinPriceCents"]), (1000,1200))
        none = self.send(onlyActive=True,budget=9)["items"][0]
        self.assertEqual(none["matched"],0)
        self.assertIsNone(none["matchedMinPriceCents"])
        cards = self.pages(onlyImages=True)
        full = next(c for c in cards if c.get("thirdCover"))
        photos = full["covers"] + [full["thirdCover"]]
        self.assertEqual(len({p["sha256"] for p in photos}),3)
        rows = self.pages(placeId=full["placeId"])
        for p in photos:
            self.assertIn(p["offerId"],{x["id"] for x in rows})
            self.assertEqual(media.lookup(self.c,p["offerId"]),p)
        self.assertTrue(all(c["thirdCover"] is None for c in cards if c["hitCount"]<3))

    def test_expired_closed_and_cursor_conflicts(self):
        with self.c:
            seed(self.c)
        page = self.send(limit=1)
        cursor = page["nextCursor"]
        self.assertTrue(cursor)
        self.send("second",limit=1,cursor=cursor,expect=409)
        self.send(limit=1,cursor=cursor,q="别的",expect=409)
        self.send(limit=1,cursor=cursor,expect=200)
        self.time.return_value += 4*3600
        self.send(limit=1,cursor=cursor,expect=409)
        expired = self.send(placeName="一食堂")["items"][0]
        self.assertEqual((expired["expired"],expired["available"],expired["minPriceCents"]), (7,0,None))
        with self.c:
            self.c.execute("UPDATE menu_windows SET state='窗口暂停' WHERE stall='06 号窗口'")
            store.bump(self.c)
        self.send(catalog_version=page["catalog_version"],expect=409)
        card = self.send(placeName="一食堂")["items"][0]
        self.assertEqual((card["expired"],card["closed"]),(5,2))
        self.assertEqual(card["total"],sum(card[k] for k in
                         ("available","pending","expired","conflict","closed","unavailable")))

    def test_reject_ambiguous_identity_and_invalid_filters(self):
        self.send("Bearer expired",expect=401)
        self.send(yesterday=True,expect=401)
        self.send("second",uid="first",expect=403)
        self.send(params="owner=first",expect=403)
        for bad in (dict(cursor="x"),dict(limit=False),dict(limit=101),dict(onlyActive=0),
                    dict(maxPriceCents=True),dict(kind="未知"),dict(sort="推荐"),
                    dict(q=["a"]),dict(action="confirm"),dict(other=True)):
            self.send(expect=400,**bad)

    def test_alias_floor_synonym_and_media_withdrawal(self):
        first = self.send(limit=1,onlyImages=True)
        card = first["items"][0]
        offer = card["media"]["offerId"]
        with self.c:
            self.c.execute("INSERT OR REPLACE INTO venue_details VALUES(?,?,?,?)",
                           (offer,"东楼七层","",json.dumps(["春日香菜饭"])))
            store.bump(self.c)
        for term in ("芫荽","东楼七层","春日香菜饭"):
            result = self.send(q=term,placeId=card["placeId"])
            self.assertIn(offer,{i["id"] for i in result["items"]})
        with self.c:
            self.c.execute("BEGIN IMMEDIATE")
            media.change(self.c,"editor",offer,None,media.version(self.c),"撤回测试")
        self.send(media_version=first["media_version"],expect=409)
        self.assertEqual(self.send(q="春日香菜饭",onlyImages=True)["state"],"empty")
        plain = self.send(q="春日香菜饭")["items"][0]
        self.assertIsNone(plain["hits"][0]["media"])
        self.assertNotIn(offer,{pic["offerId"] for pic in plain["covers"]})

    def test_user_revision_invalidates_cursor_and_search_has_no_write(self):
        # WSGI opens separate connections. Compare external commits on this
        # observer rather than its own local count of modified rows.
        initial = self.c.execute("PRAGMA data_version").fetchone()[0]
        query = dict(who="first",limit=1)
        page = self.send(**query)
        self.assertEqual(self.send(**query),page)
        self.assertEqual(self.c.execute("PRAGMA data_version").fetchone()[0],initial)
        self.assertEqual(ledger.revision(self.c,"first"),0)
        with self.c:
            ledger.mutate(self.c,"first","profile",dict(base=0,requestId=uuid4().hex,data={"budget":12}))
        self.send(**query,cursor=page["nextCursor"],expect=409)
        self.assertNotEqual(self.send(**query)["version"],page["version"])
