"""Place-first discovery. All counts and matches belong to a single DB snapshot."""
from collections import Counter, defaultdict
import hashlib
import re

if __package__:
    from . import catalog_store as store, ledger, public_api, ranking, reviews
else:
    import catalog_store as store
    import ledger
    import public_api
    import ranking
    import reviews

Problem = store.Problem
FILTERS = {"kind", "placeId", "placeName", "stall", "q", "category", "sort", "maxPriceCents",
           "onlyActive", "onlyImages", "delivery", "limit", "cursor", "rating_version"}


def _require(ok):
    if not ok:
        raise Problem(400, "bad_directory")


def _search_rank(item, words, fields):
    """A dish-name hit takes precedence over text in the establishment name."""
    if not words:
        return 0
    choices = (
        ("菜名", [item["name"]]),
        ("别名", item["aliases"]),
        ("窗口", [item["stall"]]),
        ("类别", [item["category"]]),
        ("标签", item["tags"]),
        ("地点", [item["place"], item["floor"], item["audience"]]),
    )
    for rank, (field, values) in enumerate(choices):
        if field in fields and any(word in store.normalized(value) for value in values for word in words):
            return rank
    return None


def _matches_filter(item, body):
    for key, field in (("placeName","place"), ("stall","stall"), ("category","category")):
        if body.get(key) and item[field] != body[key]:
            return False
    if body.get("onlyImages") and not item["media"]:
        return False
    if body.get("onlyActive") and item["supplyState"] not in ("verified", "course"):
        return False
    if body.get("delivery") and not item.get("delivery"):
        return False
    if "maxPriceCents" in body:
        price = item["priceCents"]
        if price is None or price > body["maxPriceCents"]:
            return False
    return True


def _sort_key(item, sort):
    if sort in ("价格升序","价格降序"):
        value = item["priceCents"]
        return value is None, (value or 0) * (1 if sort == "价格升序" else -1), item["id"]
    if sort == "核实时间":
        return -item["verifiedAt"], item["id"]
    return not item["matches"], item["supplyState"] not in ("verified", "course"), item["id"]


def _window_key(item):
    # Keep unknown counters separate by their reference text without inventing IDs.
    return item["windowId"] is None, item["stall"], item["windowId"] or ""


def _location_hint(items, windows):
    """Only repeat a common address/floor or a known counter from this branch."""
    if items[0]["kind"] == "周边":
        addresses = {r["stall"].strip() for r in items}
        return addresses.pop() if len(addresses) == 1 else ""
    floors = {r.get("floor", "").strip() for r in items}
    if len(floors) == 1 and "" not in floors:
        return floors.pop()
    active = any(w["available"] for w in windows.values())
    names = sorted({w["stall"] for w in windows.values()
                    if w["windowId"] and (not active or w["available"])})
    return names[0] + ("等" if len(names) > 1 else "") if names else ""


def _card(items, hits, summary):
    first = items[0]
    counts = Counter(row["supplyState"] for row in items)
    # A whole-window action can affect several offers. Count offers throughout.
    reasons = Counter((row["supplyState"], row["status"]) for row in items)
    prices = [row["priceCents"] for row in items if row["supplyState"] in ("verified", "course")]
    windows = {}
    for row in items:
        key = _window_key(row)
        window = windows.setdefault(key,dict(windowId=row["windowId"], stall=row["stall"], total=0,
                                             available=0, matched=0))
        window["total"] += 1
        window["available"] += row["supplyState"] in ("verified", "course")
        window["matched"] += row["matches"]
    # The cover describes this place, never a replacement for a missing dish photograph.
    covers = []
    candidates = sorted((r for r in items if r["media"]), key=lambda r:(
        r["media"]["kind"] != "本店实拍", r["supplyState"] not in ("verified", "course"), r["id"]))
    for row in candidates:
        if not any(photo["sha256"]==row["media"]["sha256"] for photo in covers):
            covers.append(row["media"])
        if len(covers) == 3:
            break
    return dict(placeId=first["placeId"], place=first["place"], campus=first["campus"], kind=first["kind"],
                total=len(items), available=counts["verified"] + counts["course"],
                courseAvailable=counts["course"], matched=sum(r["matches"] for r in items),
                pending=counts["pending"], expired=counts["expired"], closed=counts["closed"],
                unavailable=counts["unavailable"], conflict=counts["conflict"],
                closedOffers=reasons["closed", "窗口关闭"], pausedWindowOffers=reasons["closed", "窗口暂停"],
                soldOut=reasons["unavailable", "售罄"], pausedOffers=reasons["unavailable", "暂停供应"],
                locationHint=_location_hint(items, windows),
                minPriceCents=min(prices,default=None), maxPriceCents=max(prices,default=None),
                matchedMinPriceCents=min((r["priceCents"] for r in items if r["matches"]),default=None),
                verifiedAt=max(r["verifiedAt"] for r in items),
                windows=[windows[k] for k in sorted(windows)], media=covers[0] if covers else None,
                # Keep the original two-photo contract for older clients.
                covers=covers[:2], thirdCover=covers[2] if len(covers)>2 else None,
                hitCount=len(hits), hits=hits[:2], ratingSummary=summary)


def _place_order(card, sort):
    if sort in ("价格升序", "价格降序"):
        value = card["minPriceCents"] if sort=="价格升序" else card["maxPriceCents"]
        order = value is None, (value or 0) * (1 if sort == "价格升序" else -1)
    elif sort == "核实时间":
        order = (-card["verifiedAt"],)
    else:
        order = not card["matched"], not card["available"]
    return (*order,card["place"],card["placeId"])


def _page(items, body, meta, version):
    start = 0
    limit = body.get("limit",20)
    if body.get("cursor"):
        match = re.fullmatch(r"([1-9][0-9]{0,8})-([0-9a-f]{24})", body["cursor"])
        _require(match)
        start = int(match[1])
        if match[2] != version:
            raise Problem(409, "changed", **meta)
        _require(start % limit == 0 and start < len(items))
    end = start+limit
    return dict(meta, total=len(items), state="ok" if items else "empty", version=version,
                nextCursor=f"{end}-{version}" if end<len(items) else "", items=items[start:end])


def read(conn, user, body, query):
    if {"uid","user","owner"} & (body.keys() | public_api.params(query).keys()):
        raise Problem(403,"forbidden")
    _require(not query and body.get("action","rank") in ("rank","batch","replace"))
    _require(not {"offer","revision"} & body.keys())
    scope = {k:v for k,v in body.items() if k not in FILTERS}
    account = user["uid"] if user else None
    state = ledger.state(conn,account) if user else None
    cfg, meta, conditions = ranking._request(conn,state,scope)
    # Reviews are a fourth, independent snapshot only on surfaces displaying them.
    meta["rating_version"] = reviews.version(conn)
    if "rating_version" in body:
        _require(type(body["rating_version"]) is int and body["rating_version"]>=1)
        if body["rating_version"]!=meta["rating_version"]:
            raise Problem(409,"changed",**meta)
    for k in ("onlyActive","onlyImages","delivery"):
        _require(type(body.get(k,False)) is bool)
    for k in ("placeName","q","stall","category","cursor","placeId","sort"):
        value = body.get(k,"")
        _require(type(value) is str and len(value)<=128 and value.isprintable())
    kind, place = body.get("kind","校内"), body.get("placeId")
    sort = body.get("sort","")
    _require(kind in cfg["placeTypes"] and (not sort or sort in cfg["sorts"]))
    if place:
        store.identifier(place)
    limit = body.get("limit",20)
    _require(type(limit) is int and 1<=limit<=100)
    if "maxPriceCents" in body:
        maximum = body["maxPriceCents"]
        _require(type(maximum) is int and 0<=maximum<=1_000_000)
    term = store.normalized(body.get("q",""))
    words = {term} if term else set()
    for alias, canonical in cfg["synonyms"].items():
        if store.normalized(alias)==term:
            words.add(store.normalized(canonical))
    fields = set(cfg["searchFields"]) | {"标签"}
    rows = list(store.select_items(conn,meta["campus"],meta["day"],meta["period"],
                                   include_nearby=kind=="周边"))
    signals = ranking._signals(cfg,meta,state,rows)
    groups = defaultdict(list)
    relevance = {}
    # Even unchanged version numbers cannot keep an expired supply or image alive.
    snapshot = [account, state["revision"] if state else None,
                {k:v for k,v in body.items() if k not in ("cursor","rating_version")},
                [meta[k] for k in public_api.PINS]]
    for row in rows:
        if row["kind"] != kind or (place and row["placeId"]!=place):
            continue
        eligible = not ranking._unavailable(row,meta)
        # "Seen" suppresses only the current recommendation batch. Explicit skips persist.
        row["matches"] = eligible and not ranking._exclude(row,conditions,signals,False)
        groups[row["placeId"]].append(row)
        snapshot.append((row["id"],row["revision"],row["supplyState"],row["ingredientState"],row["matches"],
                         (row["media"] or {}).get("url")))
        if _matches_filter(row,body):
            rank = _search_rank(row,words,fields)
            if rank is not None:
                relevance[row["id"]] = rank
    if place and not groups:
        raise Problem(404,"place_gone")
    # A rolling trend can expire even without a write. Bind both the visible
    # summaries and the version to the cursor, never to the supply or dish IDs.
    summaries = reviews.summaries(conn,"place",list(groups))
    snapshot.extend((meta["rating_version"],summaries))
    # Project both scores once per matched offer, not once per card or window.
    rated = public_api.rated_offers(conn,(r for r in rows if r["id"] in relevance),summaries)
    visible = {r["id"]:r for r in rated}
    snapshot.append([(r["id"],r["ratingSummary"]["trend"]) for r in rated])
    version = hashlib.sha256(store.dump(snapshot).encode()).hexdigest()[:24]
    cards = []
    for place_id,offers in groups.items():
        hits = sorted((visible[r["id"]] for r in offers if r["id"] in relevance),
                      key=lambda r:(relevance[r["id"]],_sort_key(r,sort)))
        if not hits and not place:
            continue
        card = _card(offers,hits,summaries[place_id])
        if place:
            hits.sort(key=_window_key)
            return dict(_page(hits,body,meta,version), store=card)
        cards.append(card)
    cards.sort(key=lambda card:(relevance[card["hits"][0]["id"]],_place_order(card,sort)))
    return _page(cards,body,meta,version)
