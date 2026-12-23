"""Read-only server ranking and previews. The caller holds one SQLite snapshot."""
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from itertools import groupby

if __package__:
    from . import explore, catalog_store as store, policy, public_api as api, reviews
else:
    import explore
    import catalog_store as store
    import policy
    import public_api as api
    import reviews

Problem = store.Problem
FIELDS = {"campus", "period", "day", "budget", "budgetCents", "moneyVersion", "place", "light", "strict", "yesterday", "exclude",
          "skipped", "seen", "previous", "action", "offer", "revision", "rating_version", *api.PINS,
          "explore","lockTag","anchor","yesterdayPlace","avoidCategories","softLikes"}


def _check(condition, error="bad_selection"):
    if not condition:
        raise Problem(400, error)


def _id(value):
    try:
        return store.identifier(value)
    except ValueError:
        raise Problem(400, "bad_identifier") from None


def _list(values):
    _check(type(values) is list and len(values) <= 10000 and
           all(type(x) is str for x in values) and len(values) == len(set(values)))
    return values


def limit_cents(data, key="budget", maximum=50000, *, nullable=False):
    """Accept old whole-yuan writes at the boundary only. Never round either wire format."""
    old, cents = data.get(key), data.get(key+"Cents")
    for name, value, cap in ((key, old, maximum//100), (key+"Cents", cents, maximum)):
        if name in data and not (nullable and value is None):
            _check(type(value) is int and 1 <= value <= cap, "bad_budget")
    if old is not None:
        _check(cents is None or cents == old*100, "bad_budget")
        return old*100
    return cents


def _request(conn, state, body, *, require_version=False):
    _check(type(body) is dict and not body.keys() - FIELDS)
    _check(all(type(body.get(k)) is str and body[k] for k in ("campus", "day", "period")))
    try:
        day = date.fromisoformat(body["day"])
    except ValueError:
        raise Problem(400, "bad_day") from None
    _check(day.isoformat() == body["day"] and day.toordinal() > 90)
    for k in (*api.PINS, "revision"):
        if require_version or k in body:
            _check(type(body.get(k)) is int and body[k] >= 0, "missing_or_invalid_revision")
    cfg, meta = api.context(conn, body["campus"], body)
    meta["rating_version"] = reviews.version(conn)
    if "rating_version" in body:
        _check(type(body["rating_version"]) is int and body["rating_version"]>=1, "missing_or_invalid_revision")
        # A rating change never invalidates a previously selected meal or a personal write.
        if not require_version and body["rating_version"]!=meta["rating_version"]:
            raise Problem(409,"changed",**meta)
    _check(body["period"] in cfg["periods"])
    meta.update(day=body["day"], period=body["period"])
    profile = (state or {}).get("profile", {})
    effective = {}
    for key in ("light", "strict", "yesterday", "yesterdayPlace", "explore"):
        value = body.get(key, False)
        _check(type(value) is bool)
        effective[key] = value
    # A temporary request can add restrictions but never relax the profile.
    # The old spice preference still affects ranking only.
    strict_profile = profile.get("strictNoSpice", False)
    _check(type(strict_profile) is bool, "bad_restriction")
    effective["strictSource"] = "profile" if strict_profile else "meal" if effective["strict"] else "default"
    effective["strict"] = strict_profile or effective["strict"]
    if (effective["yesterday"] or effective["yesterdayPlace"]) and state is None:
        raise Problem(401, "login_required")
    lock = body.get("lockTag","")
    _check(type(lock) is str and (not lock or effective["explore"] and lock in cfg["tags"]))
    anchor = _id(body["anchor"]) if "anchor" in body else ""
    _check(not anchor or effective["explore"])
    likes = _list(body.get("softLikes",[]))
    excluded = _list(body.get("avoidCategories",[]))
    _check(set(likes)<=set(cfg["tags"]) and set(excluded)<=set(cfg["categories"]),"unknown_restriction")
    effective.update(lockTag=lock,anchor=anchor,softLikes=likes,avoidCategories=excluded)
    history = explore.recent(conn,state,body["day"])
    effective.update(yesterdayPlaces=history["places"],unknownYesterdayPlaces=history["unknown"])
    _check(type(body.get("moneyVersion",1)) is int and body.get("moneyVersion",1) in (1,2), "bad_budget")
    cents, source = limit_cents(body), "meal"
    if cents is None:
        cents, source = limit_cents(profile,nullable=True), "profile"
    if cents is None:
        cents, source = limit_cents(cfg,"defaultBudget"), "default"
    budget = cents//100 if cents%100 == 0 else None
    place = body.get("place", profile.get("place", "") if profile.get("campus") == body["campus"] else "")
    _check(type(place) is str and len(place) <= 100 and place == place.strip() and place.isprintable())
    temporary = _list(body.get("exclude", []))
    _check(set(temporary) <= set(cfg["allergens"]), "unknown_restriction")
    avoids = sorted(set(temporary) | set(profile.get("avoids", [])))
    if (not set(avoids) <= set(cfg["allergens"]) or
            (effective["strict"] and "不辣" not in cfg["tags"]) or
            (effective["light"] and "清淡" not in cfg["tags"])):
        raise Problem(409, "reconfirm_restriction")
    action = body.get("action", "rank")
    _check(action in ("rank", "confirm", "replace", "batch"))
    seen = [_id(k) for k in _list(body.get("seen", []))]
    skipped = [_id(k) for k in _list(body.get("skipped", []))]
    if action == "replace":
        previous = _id(body.get("previous"))
        if previous not in skipped:
            skipped.append(previous)
    effective.update(budget=budget, budgetCents=cents, budgetSource=source, place=place, exclude=temporary,
                     avoids=avoids, skipped=skipped, seen=seen,
                     profileAvoids=profile.get("avoids", []), profileLikes=profile.get("likes", []),
                     profileSpice=profile.get("spice", ""),
                     avoidedMealSources=[dict(mealId=m["id"],offer=m["offer"])
                                         for m in (state or {}).get("meals", [])
                                         if m.get("action") == "只避开这道菜" and m.get("id") and m.get("offer")],
                     lessOilSources=[m["id"] for m in (state or {}).get("meals", [])
                                     if m.get("action") == "以后少油" and m.get("id")])
    return cfg, meta, effective


def _signals(cfg, meta, state, rows):
    member = state or {}
    eaten = member.get("meals", [])
    today = date.fromisoformat(meta["day"])
    prior_day = (today - timedelta(days=1)).isoformat()
    start = (today - timedelta(days=cfg["recentDays"])).isoformat()
    yesterday = [m for m in eaten if m["day"] == prior_day]
    prior_ids = {m["offer"] for m in yesterday if m["offer"]}
    dishes = {(m["name"].strip(), m.get("category", ""), m.get("spec", ""))
              for m in yesterday if m["offer"]}
    # Older receipts may lack category/spec. Stable IDs can resolve a live variant.
    dishes.update((r["name"].strip(), r["category"], r["spec"]) for r in rows if r["id"] in prior_ids)
    typed = {store.normalized(m["name"]) for m in yesterday if not m["offer"]}
    blocked = set(member.get("blocked", []))
    blocked.update(m["offer"] for m in eaten if m.get("action") == "只避开这道菜")
    oil_source = next((m for m in eaten if m.get("action") == "以后少油"),None)
    return dict(less_oil=oil_source is not None, oil_source=oil_source,
                blocked=blocked, favorites=set(member.get("favorites", [])),
                profile=member.get("profile", {}), dishes=dishes, typed=typed, prior_ids=prior_ids,
                recent={m["offer"] for m in eaten if start <= m["day"] <= meta["day"]},
                pins={p["id"] for p in cfg["pins"] if p["from"] <= meta["server_time"] < p["to"]})


def _yesterday(row, signals):
    name = row["name"].strip()
    return (row["id"] in signals["prior_ids"] or
            (name, row["category"], row["spec"]) in signals["dishes"] or
            store.normalized(name) in signals["typed"] or
            (row["spec"] and store.normalized(name+"（"+row["spec"]+"）") in signals["typed"]))


def _unavailable(row, meta):
    if row["kind"] != "校内":
        return "仅供参考"
    if row.get("supplyIssue") == "missing_price":
        return "缺价"
    if row["status"] != "供应":
        return row["status"]
    if (row["period"] != meta["period"] or row["checked"] != meta["day"] or
            not row["verifiedAt"] <= meta["server_time"] < row["expiresAt"]):
        return "已过期"
    if type(row["priceCents"]) is not int or row["priceCents"] < 0:
        return "缺价"
    return None


def _exclude(row, f, signals, batch):
    if f.get("lockTag") and f["lockTag"] not in row["tags"]:
        return "不含锁定标签"
    if row["category"] in f.get("avoidCategories",[]):
        return "本餐排除类别"
    if f.get("yesterdayPlace") and row.get("placeId") in f["yesterdayPlaces"]:
        return "昨天已去过"
    if f["place"] and row["place"] != f["place"]:
        return "地点不符"
    if row["id"] in f["skipped"]:
        return "本餐已跳过"
    if row["id"] in signals["blocked"]:
        return "已避雷"
    if not set(f["avoids"]) <= set(row["knownFree"]):
        return "忌口冲突或配料未知"
    if f["strict"] and ("不辣" not in row["tags"] or "香辣" in row["tags"]):
        return "未确认不辣"
    if f["light"] and "清淡" not in row["tags"]:
        return "不符合清淡要求"
    if f["yesterday"] and _yesterday(row, signals):
        return "昨天已吃过"
    if batch and row["id"] in f["seen"]:
        return "本轮已看过"
    if row["priceCents"] > f["budgetCents"]:
        return "超预算"
    return None


def _offer_points(conn, rows, cfg):
    """One score per eligible dish. The shop's direct review never affects this signal."""
    percent = cfg["reviewWeightPercent"]
    if not rows or not percent:
        return {}
    deviations = reviews.deviations(conn,"offer",[row["id"] for row in rows])
    points = {}
    for key,delta in deviations.items():
        # Remove subtraction noise near a half-cent before rounding the final contribution.
        value = (Decimal(str(round(delta,12)))*percent/100).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
        if value:
            points[key] = float(max(-1,min(1,value)))
    return points


def _ranked(row, cfg, f, signals, previous, omit=None):
    reasons = []
    if previous is not None:
        if not previous["windowId"] or not row["windowId"]:
            reasons.append("窗口待核实")
        elif previous["windowId"] == row["windowId"]:
            reasons.append("同窗口替换")
        else:
            reasons.append("换到其他窗口")
    weights = cfg["weights"]
    tags = set(row["tags"]) & set(cfg["tags"])
    profile = signals["profile"]
    matches = [tag for tag in sorted(tags.intersection(profile.get("likes", [])))
               if omit != "like:"+tag][:2]
    factors = [dict(key="like:"+tag,label="偏好"+tag,source="profile",points=weights["like"])
               for tag in matches]
    sources = dict(favorite="favorites", lessOil="feedback", recent="meals", yesterday="meals",
                   noSpice="profile", spicy="profile", pinned="campus")
    if matches:
        reasons.append("偏好" + "、".join(matches))
    for applies, key, reason in (
        (row["id"] in signals["favorites"], "favorite", "已收藏"),
        (signals["less_oil"] and "少油" in tags, "lessOil", "按反馈优先少油"),
        (row["id"] in signals["recent"], "recent", "近期吃过"),
        (_yesterday(row, signals), "yesterday", "昨天吃过"),
        (profile.get("spice")=="不辣" and "香辣" in tags, "noSpice", "含辣，按偏好扣分"),
        (profile.get("spice")=="爱辣" and "香辣" in tags and "香辣" not in matches, "spicy", "偏好辣味"),
        (row["id"] in signals["pins"], "pinned", "校区推荐"),
    ):
        if applies and key != omit:
            points = min(weights[key], 1) if key == "pinned" else weights[key]
            if points:
                factors.append(dict(key=key, label=reason, source=sources[key], points=points))
            reasons.append(reason)
    if previous is None:
        for key,label,points,source in explore.bonuses(row,signals,f,tags,omit):
            if key!=omit:
                factors.append(dict(key=key,label=label,source=source,points=points))
                reasons.append(label)
    quality = signals.get("offerPoints",{}).get(row["id"])
    if quality and omit!="offerRating":
        label = "菜品口碑高于同校平均" if quality>0 else "菜品口碑低于同校平均"
        factors.append(dict(key="offerRating",source="reviews",points=quality,label=label))
        reasons.append(label)
    if f["avoids"]:
        reasons.append("已筛除忌口和配料未知项")
    if f["strict"]:
        reasons.append("已确认不辣")
    if f["light"]:
        reasons.append("清淡")
    if f["yesterday"]:
        reasons.append("昨天未记录")
    reasons.append("预算内")
    return dict(row, score=sum(x["points"] for x in factors), reasons=reasons, factors=factors)


def _order(row):
    return -row["score"], row["priceCents"], row["id"]


def _ordered(rows, f, meal_priority=frozenset()):
    ordered = sorted(rows,key=_order)
    if meal_priority:
        # Compare this request's taste matches before scores. Neither the stored
        # profile nor exploration can move an unmatched dish ahead of a match.
        def hits(row):
            return len(meal_priority.intersection(row["tags"]))
        ordered.sort(key=hits, reverse=True)
        if f.get("explore"):
            return [row for _,group in groupby(ordered,hits) for row in explore.diversify(list(group))]
    return explore.diversify(ordered) if f.get("explore") else ordered


def _gap(cents):
    if not cents:
        return "刚好到预算上限"
    amount = f"{cents//100}.{cents%100:02}".rstrip("0").rstrip(".")
    return "比预算少 "+amount+" 元"


def _why(first, other, alternate, signals):
    """Explain the actual visible pair. Demotion alone does not prove a pair reversal."""
    labels = {"profile":"口味档案", "meal":"本餐要求", "favorites":"我的收藏",
              "meals":"就餐记录", "reviews":"菜品评价", "campus":"校区推荐", "feedback":"用餐反馈"}
    details = []
    for factor in first["factors"]:
        label = factor["label"]
        if factor["key"]=="lessOil":
            meal = signals["oil_source"]
            note = "觉得太油，" if meal.get("note")=="太油" else ""
            source = ("吃"+meal["name"]+"时，" if meal.get("name") else "用餐时，")
            label = "你"+source+note+"选择了以后少油"
        if factor["points"]>0:
            effect = ("不考虑这项，会排到第 "+str(factor["withoutRank"])+" 位"
                      if factor["promoted"] else "不考虑这项，仍是首选")
            details.append(labels[factor["source"]]+" · "+label+"。"+effect+"。")
        else:
            details.append(labels[factor["source"]]+" · "+label+"。")
    if first.get("comparison"):
        details.append("就餐记录 · 不考虑近期重复，这道菜会排到第 "+
                       str(first["comparison"]["withoutRank"])+" 位。")
    first["whyDetails"] = details + ["当餐价格 · "+_gap(first["budgetGapCents"])+"。"]
    if not other:
        return "只有这一道符合本餐条件。"
    rival = other["name"]
    if rival==first["name"]:
        rival = "另一份"+rival+"（"+other["stall"]+" "+other["spec"]+"）"
    requested = signals.get("mealPriority", frozenset())
    if first["score"]==other["score"] and (
            len(requested.intersection(first["tags"])) == len(requested.intersection(other["tags"]))):
        gap = other["priceCents"]-first["priceCents"]
        if not gap:
            return "和"+rival+"同价，偏好匹配也并列。"
        return ("和"+rival+"匹配度并列，这份便宜 "+str(gap//100)+"."+f"{gap%100:02}"+" 元。")
    for factor in sorted(first["factors"],key=lambda x:x["points"],reverse=True):
        positions = alternate[factor["key"]]
        if factor["promoted"] and positions[other["id"]] < positions[first["id"]]:
            if factor["key"].startswith("meal:") and factor["key"][5:] in requested:
                return "这份符合你这餐的「"+factor["key"][5:]+"」偏好。不考虑这项，"+rival+"会排在它前面。"
            return "这份"+factor["label"]+"。不考虑这项，"+rival+"会排在它前面。"
    for factor in other["factors"]:
        positions = alternate[factor["key"]]
        if factor["points"] < 0 and positions[other["id"]] < positions[first["id"]]:
            return rival+"有一项不利条件（"+factor["label"]+"）。不考虑这项，它会排在前面。"
    return "结合本次偏好和记录，这份比"+rival+"更合适。"


def _explain(choices, cfg, f, signals, action):
    """Recompute across the same eligible population, including unseen rows."""
    visible = choices[:min(cfg["topN"], 3)]
    normal = action in ("rank", "batch")
    requested = (signals or {}).get("mealPriority", frozenset())
    alternate = {}
    minimum = min((row["priceCents"] for row in choices), default=None)
    for rank, row in enumerate(visible, 1):
        gap = f["budgetCents"]-row["priceCents"]
        row.update(rank=rank, budgetGapCents=gap)
        for factor in row["factors"]:
            key = factor["key"]
            if normal and key not in alternate:
                # Removing a taste may admit a third tag into the two counted preferences.
                rescored = (_ranked(other, cfg, f, signals, None, key) for other in choices)
                remaining = requested - {key[5:]} if key.startswith("meal:") else requested
                alternate[key] = {other["id"]: pos for pos, other in
                                  enumerate(_ordered(rescored,f,remaining), 1)}
            without = alternate[key][row["id"]] if normal else rank
            factor.update(withoutRank=without, promoted=normal and without > rank and factor["points"] > 0)
        promoted = [x for x in row["factors"] if x["promoted"]]
        positive = [x for x in row["factors"] if x["points"] > 0]
        if action == "replace":
            fact = row["reasons"][0]
        elif action == "confirm":
            fact = "已核对本餐条件"
        elif promoted:
            # Prefer a signal that actually breaks the tie against the closest rival.
            def priority(x):
                positions = alternate[x["key"]]
                reversed_pair = rank < len(choices) and positions[choices[rank]["id"]] < x["withoutRank"]
                explicit = x["key"].startswith("meal:") and x["key"][5:] in requested
                return explicit, reversed_pair, x["withoutRank"], x["points"]
            decisive = max(promoted, key=priority)
            fact = decisive["label"]+"，因此排到前面"
        elif rank == 1 and signals["recent"] and row["id"] not in signals["recent"] and any(
                r["id"] in signals["recent"] for r in choices):
            restored = _ordered((_ranked(other,cfg,f,signals,None,"recent") for other in choices),f,requested)
            position = next(i for i,other in enumerate(restored,1) if other["id"] == row["id"])
            if position > 1:
                row["comparison"] = dict(key="recent",label="近期吃过",source="meals",withoutRank=position)
                fact = "避开近期吃过的菜，减少重复"
            elif positive:
                fact = positive[0]["label"]
            elif row["priceCents"] == minimum:
                fact = f"{len(choices)} 道中价格最低"
            else:
                fact = f"符合条件的 {len(choices)} 道之一"
        elif positive:
            fact = positive[0]["label"]
        elif f["light"]:
            fact = "符合清淡要求"
        elif f["strict"]:
            fact = "已核实不辣"
        elif len(choices) == 1:
            fact = "仅这道符合条件"
        elif row["priceCents"] == minimum:
            fact = f"{len(choices)} 道中价格最低"
        else:
            fact = f"符合条件的 {len(choices)} 道之一"
        if f.get("lockTag") and normal:
            fact = "保留"+f["lockTag"]+" · "+fact
        row["shortReason"] = fact+" · "+_gap(gap)
    if normal and visible:
        visible[0]["whyAhead"] = _why(visible[0],visible[1] if len(visible)>1 else None,alternate,signals)
    return visible


def _fingerprint(meta, revision, body, choices, failures):
    # A reproducibility key, never a credential. No input content goes to logs.
    snapshot = ["explain-1", [meta[k] for k in (*api.PINS,"rating_version")], revision, body, dict(failures),
                [[row["id"], row["revision"], row["priceCents"], row["expiresAt"],
                  [[x["key"], x["points"]] for x in row["factors"]]] for row in choices]]
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _eligible(conn, offer_id, cfg, meta, state, f, body, purpose):
    _check(body.get("offer", offer_id) == offer_id, "wrong_offer")
    row = api.detail(conn, meta["campus"], meta["day"], meta["period"], _id(offer_id))
    if row["revision"] != body["revision"]:
        raise Problem(409, "changed", revision=row["revision"])
    if purpose == "marks":
        return row
    signals = _signals(cfg, meta, state, [row])
    reason = _unavailable(row, meta) or _exclude(row, f, signals, False)
    if reason:
        raise Problem(409, "no_longer_eligible", reason=reason)
    return _ranked(row, cfg, f, signals, None)


def validate(conn, state, offer_id, context, purpose):
    """Check just this item, never implicitly substitute another affordable meal."""
    _check(purpose in ("marks", "meals"))
    cfg, meta, f = _request(conn, state, context, require_version=True)
    row = _eligible(conn, offer_id, cfg, meta, state, f, context, purpose)
    return {k: v for k, v in row.items() if k not in ("score", "reasons", "factors")}


def feedback_suggestion(state, cfg):
    """A repeated note alone is never a ranking signal. Apply only by explicit consent."""
    meals = (state or {}).get("meals", [])
    if "以后少油" not in cfg["actions"] or any(m.get("action") == "以后少油" for m in meals):
        return None
    sources = {m["id"]:m for m in meals if m.get("note") == "太油" and m.get("id")}
    if len(sources) >= cfg["feedbackThreshold"]:
        # Never replace an explicit dish restriction with a general soft preference.
        target = next((key for key,m in sources.items() if m.get("action","") in ("","仅记录")), None)
        if target:
            return dict(action="以后少油", sources=list(sources), mealId=target,
                        threshold=cfg["feedbackThreshold"], campus=cfg["campus"],
                        config_version=cfg["config_version"])
    return None


def _trial(rows, meta, f, signals, batch, key, value):
    """Only relax one expressly editable condition, never allergens, skips or verification."""
    trial = dict(f, **{key:value})
    added = sorted((r for r in rows if not _unavailable(r,meta)
                    and not _exclude(r,trial,signals,batch)), key=lambda r:(r["priceCents"],r["id"]))
    return dict(key=key, value=value, addedCount=len(added),
                added=[{k:r[k] for k in ("id","name","priceCents","place","stall","spec","revision")}
                       for r in added[:3]])


def select(conn, state, body, *, meal_priority=()):
    return _selection(conn, state, body, meal_priority=meal_priority)[0]


def _selection(conn, state, body, *, meal_priority=(), snapshot=None):
    """Keep all eligible rows for comparisons without publishing the hidden candidates."""
    confirming = type(body) is dict and body.get("action") == "confirm"
    cfg, meta, f = _request(conn, state, body, require_version=confirming)
    previous = None
    failures = Counter()
    suggestion = None
    if confirming:
        signals = None
        choices = [_eligible(conn, body.get("offer", body.get("previous")), cfg, meta, state, f, body, "meals")]
        status = "ok"
    else:
        if snapshot is None:
            rows = list(store.select_items(conn, meta["campus"], meta["day"], meta["period"]))
        else:
            # The caller holds a single read transaction. Freeze the clock and
            # supply projection as well, including image and ingredient expiry.
            meta, rows = snapshot
        signals = _signals(cfg, meta, state, rows)
        requested = frozenset(meal_priority).intersection(f["softLikes"])
        signals["mealPriority"] = requested
        if f["explore"]:
            signals["activity"]=explore.recent(conn,state,meta["day"])
            signals["anchor"]=next((r for r in rows if r["id"]==f["anchor"]),None)
        if body.get("action") == "replace":
            previous = next((r for r in rows if r["id"] == body["previous"]), None)
            if previous is None:
                raise Problem(404, "offer_gone")
        available = 0
        choices = []
        batch = body.get("action") == "batch"
        for row in rows:
            reason = _unavailable(row, meta)
            if not reason:
                available += 1
                reason = _exclude(row, f, signals, batch)
            if reason:
                failures[reason] += 1
                if reason == "超预算" and row["priceCents"] <= 50000 and (
                        suggestion is None or (row["priceCents"],row["id"]) <
                        (suggestion["priceCents"],suggestion["id"])):
                    suggestion = dict(id=row["id"], name=row["name"], priceCents=row["priceCents"])
            else:
                choices.append(row)
        # Hold the same contribution map for every counterfactual ordering.
        if previous is None:
            signals["offerPoints"] = _offer_points(conn,choices,cfg)
        choices = [_ranked(row,cfg,f,signals,previous) for row in choices]
        if previous:
            window = previous["windowId"]
            choices.sort(key=lambda r: (-len(requested.intersection(r["tags"])),
                                        not (window and window == r["windowId"]), r["priceCents"], r["id"]))
        else:
            choices = _ordered(choices,f,requested)
        if choices:
            status = "ok"
        elif not available:
            status = "pending"
        elif failures["本轮已看过"]:
            status = "exhausted"
        else:
            status = "filtered"
        if status != "filtered":
            suggestion = None
    trials = []
    if status == "filtered":
        if suggestion:
            price = suggestion["priceCents"]
            # A legacy integer-only client cannot express a fractional trial. New clients
            # opt in even for default or whole-yuan limits, before the first price gap.
            legacy = body.get("moneyVersion",1)==1 and "budgetCents" not in body and f["budget"] is not None
            target = ((price+99)//100)*100 if legacy else price
            trial = _trial(rows,meta,f,signals,batch,"budgetCents",target)
            trial.update(budgetCents=target,deltaCents=target-f["budgetCents"])
            if target%100 == 0:
                suggestion["budget"] = target//100
            if legacy:
                trial.update(key="budget",value=target//100)
            suggestion.update(trial, priceOverCents=price-f["budgetCents"])
            trials.append(trial)
        for key, value in (("place",""),("light",False)):
            if f[key]:
                trial = _trial(rows,meta,f,signals,batch,key,value)
                if trial["addedCount"]:
                    trials.append(trial)
    items = api.rated_offers(conn,_explain(choices,cfg,f,signals,body.get("action","rank")))
    revision = (state or {}).get("revision")
    yesterday = (date.fromisoformat(meta["day"])-timedelta(days=1)).isoformat()
    return dict(meta, effective=f, state=status, items=items, total=len(choices),
                exploration=dict(samples=(signals or {}).get("activity",{}).get("samples",0)),
                profileRevision=(state or {}).get("profileRevision",revision),
                requestVersion=_fingerprint(meta,revision,body,choices,failures), explanationVersion="explain-1",
                yesterdayRecords=sum(m["day"] == yesterday for m in (state or {}).get("meals",[])),
                feedbackSuggestion=feedback_suggestion(state, cfg),
                failures=dict(failures), reasons=items[0]["reasons"] if items else list(failures),
                suggestion=suggestion, trials=trials, message=cfg["empty"].get(status, ""),
                ingredientHint=cfg["ingredientHint"] if f["avoids"] else ""), choices


def inspect_offers(conn,state,body):
    """Explain a detail or comparison without amending the current choice/history."""
    _check(type(body) is dict and set(body)=={"context","offers"})
    context, refs = body["context"], body["offers"]
    _check(type(context) is dict and all(k in context for k in api.PINS))
    cfg,meta,f = _request(conn,state,context)
    _check(type(refs) is list and 1<=len(refs)<=2)
    seen = set()
    rows = []
    for ref in refs:
        _check(type(ref) is dict and set(ref)=={"id","revision"} and type(ref["revision"]) is int
               and ref["revision"]>=0)
        key = _id(ref["id"])
        _check(key not in seen)
        seen.add(key)
        item = api.detail(conn,meta["campus"],meta["day"],meta["period"],key)
        if item["revision"] != ref["revision"]:
            raise Problem(409,"changed")
        rows.append(item)
    signals = _signals(cfg,meta,state,rows)
    result = []
    for row in rows:
        unavailable = _unavailable(row,meta)
        reason = unavailable or _exclude(row,f,signals,False)
        gap = None if unavailable else f["budgetCents"]-row["priceCents"]
        if reason is None:
            ranked = _ranked(row,cfg,f,signals,None)
            facts = [s for s in ranked["reasons"] if s!="预算内"]
            reason = " · ".join([*facts,_gap(gap)])
            allowed = True
        else:
            allowed = False
        result.append(dict(id=row["id"],revision=row["revision"],matches=allowed,
                           matchReason=reason,budgetGapCents=gap))
    return dict(meta,items=result)


def _visible_change(start, end):
    """The card reports the first changed slot, never an apparent shift by name."""
    def offer(row):
        return {k:row[k] for k in ("id", "name", "place", "placeId", "stall", "windowId", "spec", "priceCents")}

    old, new = start["items"], end["items"]
    change = {"from":None, "to":None, "index":None}
    for i in range(max(len(old), len(new))):
        left = offer(old[i]) if i < len(old) else None
        right = offer(new[i]) if i < len(new) else None
        if left == right:
            continue
        change.update({"from":left, "to":right, "index":i+1})
        if not new:
            break
        same_name = left and right and left["name"] == right["name"]
        def label(item):
            if not same_name:
                return item["name"]
            return item["name"] + "（" + " · ".join(
                item[k] for k in ("place", "stall", "spec") if item[k]) + "）"
        slot = "首选" if not i else f"首选未变，第 {i} 个备选"
        if left and right:
            text = slot + "从" + label(left) + "换成" + label(right) + "。"
        elif left:
            text = slot + "不再显示" + label(left) + "。"
        else:
            text = slot + "是" + label(right) + "。"
        return dict(change, kind="alternatives" if i else "first", message=text)
    if not new:
        return dict(change, kind="empty", message="本餐没有符合条件的菜。")
    if end["total"] == 1:
        return dict(change, kind="unchanged", message="只有一道菜符合条件，无法比较名次。")
    return dict(change, kind="unchanged", message="当前显示的顺序未变。")


def _feedback_effect(original, proposed, before, record_only, after, eligible, blocked):
    """Compare A→B (record or remove a prior scope) and B→C (scope only)."""
    old = (original or {}).get("action") or "仅记录"
    action = proposed.get("action") or "仅记录"
    record = _visible_change(before, record_only)
    feedback = _visible_change(record_only, after)
    remaining = record_only["effective"]["lessOilSources"]
    if original is None:
        prefix = "只记这餐，"
    elif old == "以后少油":
        prefix = "撤掉这次少油选择后，" + ("其他少油选择仍生效，" if remaining else "")
    elif old == "只避开这道菜":
        prefix = "撤掉这次避开设置后，"
        if proposed["offer"] in blocked:
            prefix += "单独设置的避雷仍生效，"
        elif any(s["offer"] == proposed["offer"] for s in record_only["effective"]["avoidedMealSources"]):
            prefix += "其他记录仍会避开这道菜，"
    else:
        prefix = "保留原就餐记录，"
    record["message"] = prefix + record["message"]

    if action == "只避开这道菜":
        # Compare all eligible IDs, including a confirmed dish below the fold.
        if not any(r["id"] == proposed["offer"] for r in eligible):
            feedback.update(kind="excluded", message="已设置，本餐本来就不在候选中。")
        else:
            if feedback["kind"] == "unchanged":
                feedback["kind"] = "excluded"
            feedback["message"] = "排除这道菜后，" + feedback["message"]
    elif action == "以后少油":
        if remaining:
            feedback["message"] = "其他记录的少油偏好仍生效，" + feedback["message"]
        elif feedback["kind"] == "unchanged" and len(eligible) > 1 and not any(
                "少油" in row["tags"] for row in eligible):
            feedback.update(kind="insufficient", message="候选菜缺少少油标签，无法据此区分。")
        else:
            feedback["message"] = "优先少油后，" + feedback["message"]
    else:
        feedback["message"] = "这次感受只作记录，不额外调整推荐。"
    summary = record["message"] if action == "仅记录" else feedback["message"]
    if original and action == old and action != "仅记录":
        summary = "保留原来的选择，" + ("推荐顺序未变。" if after["items"] else "本餐没有符合条件的菜。")
    return dict(version=1, mode="edit" if original else "create", action=action,
                mealId=proposed.get("id"), offer=proposed["offer"], summary=summary,
                record=record, feedback=feedback, remainingLessOilSources=remaining)


def preview(conn, state, body):
    if state is None:
        raise Problem(401, "login_required")
    _check(type(body) is dict and not body.keys()-{"context","offer","action","keep","mealId","rating","note","base"})
    if "base" in body:
        _check(type(body["base"]) is int and body["base"] >= 0, "bad_base")
        if body["base"] != state["revision"]:
            raise Problem(409,"changed", revision=state["revision"])
    meal_id = body.get("mealId")
    if "mealId" in body:
        _check(type(meal_id) is str and 0 < len(meal_id) <= 128)
    context = body.get("context")
    # A saved meal has its own immutable snapshot. The preview still compares
    # today's same menu versions, even when there was never a bound offer.
    _check(type(context) is dict and all(k in context for k in api.PINS), "missing_or_invalid_revision")
    cfg, meta, f = _request(conn, state, context, require_version=meal_id is None)
    action, keep = body.get("action", ""), body.get("keep", True)
    _check(type(keep) is bool and (action == "" or action in cfg["actions"]))
    for key, choices in (("rating", "ratings"), ("note", "notes")):
        _check(body.get(key, "") == "" or body[key] in cfg[choices])
    meals = list(state["meals"])
    item = None
    if meal_id is not None:
        item = next((m for m in meals if m["id"] == meal_id), None)
        if item is None or item["offer"] != body.get("offer", item["offer"]):
            raise Problem(404, "unknown_meal")
        if not item["offer"] and action == "只避开这道菜":
            raise Problem(400, "missing_offer")
        index = meals.index(item)
        meals[index] = item | {k:body[k] for k in ("rating","note","action") if k in body}
    else:
        row = _eligible(conn, body.get("offer"), cfg, meta, state, f, context, "meals")
        index = len(meals)
        meals.append(dict(offer=row["id"], name=row["name"], category=row["category"], spec=row["spec"],
                          day=meta["day"], action=action, note=body.get("note", ""), rating=body.get("rating","")))
    proposed = meals[index]
    updated = dict(state, meals=meals)
    control = meals.copy()
    control[index] = dict(proposed, action="仅记录")
    rows = list(store.select_items(conn, meta["campus"], meta["day"], meta["period"]))
    snapshot = (meta, rows)
    query = dict(context, action="rank")
    before, _ = _selection(conn, state, query, snapshot=snapshot)
    record_only, eligible = _selection(conn, dict(state, meals=control), query, snapshot=snapshot)
    after, _ = _selection(conn, updated, query, snapshot=snapshot)
    effect = _feedback_effect(item, proposed, before, record_only, after, eligible, state.get("blocked", []))
    forecast = None
    if meal_id is None:
        next_query = {k:meta[k] for k in ("campus", "day", "period", *api.PINS)}
        next_query["exclude"] = f["exclude"] if keep else []
        forecast, _ = _selection(conn, updated, next_query, snapshot=snapshot)
    return dict(meta, base=state.get("revision",0), before=before, recordOnly=record_only,
                after=after, next=forecast, message=effect["summary"], effect=effect)
