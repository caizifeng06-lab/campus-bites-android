"""US10 in-process rehearsal. No field data, external URL or database path accepted."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median
from urllib.parse import urlencode

from demo_catalog import DISHES, MAIN, NOON, NOON_SCOPE, database, media, ranking, server


class HardStop(Exception):
    """Abort before another task or publishing an apparently valid aggregate."""


def require(condition, code):
    if not condition:
        raise HardStop(code)


def rate(n, d):
    return dict(numerator=n, denominator=d, value=round(n / d, 4) if d else None)


def eligible(row, rules):
    # Independent oracle for the guest tasks, not the ranking implementation.
    tags = set(row["tags"])
    avoids = set(rules.get("exclude", []))
    return (row["kind"] == "校内" and row["place"] == MAIN and row["windowId"]
            and row["campus"] == NOON_SCOPE["campus"] and row["period"] == NOON_SCOPE["period"]
            and row["checked"] == NOON_SCOPE["day"] and row["status"] == "供应"
            and row["supplyState"] == "verified" and row["verifiedAt"] <= NOON < row["expiresAt"]
            and type(row["priceCents"]) is int and 0 < row["priceCents"] <= rules["budget"] * 100
            and (not rules.get("strict") or ("不辣" in tags and "香辣" not in tags))
            and (not rules.get("light") or "清淡" in tags)
            and (not avoids or (row["ingredientState"] == "verified"
                                and row["ingredientVerifiedAt"] <= NOON < row["ingredientExpiresAt"]
                                and avoids <= set(row["knownFree"])
                                and avoids <= set(row.get("declaredFree", row["knownFree"])))))


COLUMNS = ("id", "revision", "name", "spec", "campus", "kind", "place", "stall", "windowId",
           "source", "status", "priceCents", "supplyState", "period", "checked", "verifiedAt",
           "expiresAt", "ingredientState", "ingredientVerifiedAt", "ingredientExpiresAt", "knownFree", "tags")


def freeze(conn):
    snapshot = server.public_api.read(conn, "/v1/catalog", urlencode(NOON_SCOPE))
    pins = {key: snapshot[key] for key in (*server.public_api.PINS, "rating_version")}
    expected = {d.uid: d for d in DISHES if d.place == MAIN and d.period == NOON_SCOPE["period"]
                and d.status == "供应"}
    rows = []
    for item in snapshot["items"]:
        if item["place"] != MAIN or item["status"] != "供应":
            continue
        dish = expected.pop(item["id"], None)
        require(dish and eligible(item, {"budget": 500}) and item["priceCents"] == dish.cents
                and (item["stall"], item["name"], item["spec"]) == (dish.stall, dish.name, dish.spec)
                and set(item["knownFree"]) == set(dish.free.split()) and set(item["tags"]) == set(dish.tags.split()),
                "SOURCE_MISMATCH")
        photo = item["media"]
        if photo:
            require(photo["kind"] == "同款参考" and photo["status"] == "approved"
                    and photo["offerId"] == dish.uid and photo["asset"] == dish.asset
                    and media.licensed(photo), "WRONG_BINDING")
            mime, data = media.fetch(conn, photo["url"], public=True)
            require(mime.startswith("image/") and sha256(data).hexdigest() == photo["sha256"], "IMAGE_BYTES")
        row = {key: item[key] for key in COLUMNS}
        row.update(entry=" / ".join((item["campus"], MAIN, dish.stall)),
                   declaredFree=dish.free.split(),
                   referenceHash=photo["sha256"] if photo else None)
        rows.append(row)
    rows.sort(key=lambda r: (r["stall"], r["name"], r["spec"], r["id"]))
    n = len(rows)
    windows = []
    for stall in sorted({r["stall"] for r in rows}):
        group = [r for r in rows if r["stall"] == stall]
        windows.append(dict(stall=stall, offers=len(group),
                            pictures=rate(sum(bool(r["referenceHash"]) for r in group), len(group))))
    require(not expected and 20 <= n <= 30 and len(windows) >= 2 and snapshot["server_time"] == NOON, "SCOPE")
    with_image = sum(bool(r["referenceHash"]) for r in rows)
    digest = sha256(json.dumps([pins, rows], sort_keys=True).encode()).hexdigest()
    return dict(hash=digest, versions=pins, items=rows, windows=windows, serverTime=NOON,
                pictures=rate(with_image, n), pictureGapTo80=max(0, ceil(.8*n)-with_image), rendered=None,
                ingredientEvidence=rate(sum(r["ingredientState"] == "verified" and bool(r["knownFree"])
                                            for r in rows), n))


def checked(conn, role, menu, rules, allowed, **action):
    pins = menu["versions"]
    query = NOON_SCOPE | dict(place=MAIN) | rules | pins | action
    result = ranking.select(conn, None, query)
    prefix = role + "/" + action.get("action", "rank") + "/"
    require(all(result[k] == v for k, v in pins.items()) and result["server_time"] == NOON, prefix+"VERSION")
    items = result["items"]
    for item in items:
        ref = allowed.get(item["id"])
        require(ref and all(ref[k] == item.get(k) for k in COLUMNS) and eligible(item, rules),
                prefix+"HARD_OR_SNAPSHOT")
        gap = rules["budget"] * 100 - ref["priceCents"]
        gap_text = "刚好到预算上限" if gap == 0 else f"比预算少 {gap/100:g} 元"
        require(item["budgetGapCents"] == gap and item["shortReason"].endswith(" · "+gap_text),
                prefix+"EXPLANATION")
    require(result["total"] == len(allowed) and len(items) == min(3, len(allowed))
            and len({r["id"] for r in items}) == len(items), prefix+"MISSING_OR_DUPLICATE")
    return items


def alternatives(conn, role, menu, rules):
    valid = {r["id"]: r for r in menu["items"] if eligible(r, rules)}
    original = checked(conn, role, menu, rules, valid)[0]
    previous = original["id"]
    del valid[previous]
    top = checked(conn, role, menu, rules, valid, action="replace", previous=previous)
    expected = sorted(valid, key=lambda k: (valid[k]["windowId"] != original["windowId"],
                                             valid[k]["priceCents"], k))
    require([r["id"] for r in top] == expected[:3], role+"/REPLACE_ORDER")
    for item in top:
        label = "同窗口替换" if item["windowId"] == original["windowId"] else "换到其他窗口"
        require(item["shortReason"].startswith(label), role+"/WRONG_WINDOW_REASON")
    # Audit every additional candidate, including alternatives hidden behind a batch change.
    offers = {r["id"]: r for r in top}
    while len(offers) < len(valid):
        rest = {k: v for k, v in valid.items() if k not in offers}
        batch = checked(conn, role, menu, rules, rest, action="batch", skipped=[previous], seen=list(offers))
        offers.update({r["id"]: r for r in batch})
    return original, valid, offers, [r["id"] for r in top]


# Purely fictional input vectors. Times, taps, answers and person-minutes are not measurements.
# Negative seconds = STOP, 120 = timeout, 0 = no eligible alternative after the original sold out.
# LIST (seconds,actions), APP (seconds,actions), index in APP results, hint, can repeat a factor.
CASES = (
    (dict(budget=15, light=True, exclude=["花生"]), (42, 6), (20, 3), 0, False, True),
    (dict(budget=12, strict=True), (38, 5), (25, 4), 2, False, True),
    (dict(budget=18, exclude=["鸡蛋"]), (27, 4), (29, 4), 1, False, False),
    (dict(budget=16), (35, 5), (37, 6), 3, True, True),
    (dict(budget=15, strict=True, exclude=["花生"]), (33, 5), (22, 3), 0, False, True),
    (dict(budget=14, light=True), (38, 5), (-31, 6), None, False, False),
    (dict(budget=18, light=True, strict=True), (120, 9), (31, 5), 0, False, True),
    (dict(budget=9), (0, 1), (0, 1), None, False, False),
)
# understands undo, willing to share, willing tomorrow, private/public distinction,
# finds by store, actual voluntary reuse in D1..D7, choices, confirmed meals.
ANSWERS = (
    (True, True, True, True, True, True, 3, 2),
    (False, False, True, True, False, False, 0, 0),
    (True, False, False, False, True, False, 0, 0),
    (True, None, True, True, True, None, None, None),
    (True, True, True, True, True, True, 2, 2),
    (False, False, False, False, False, False, 0, 0),
    (True, True, True, True, True, True, 1, 0),
    (None, None, None, None, None, None, None, None),
)


def exercise(conn, menu):
    tasks, answers = [], []
    for index, (rules, plain, app, pick, hint, explain) in enumerate(CASES):
        role = f"SIM-{index + 1:02}"
        original, valid, offers, top = alternatives(conn, role, menu, rules)
        previous = original["id"]
        for order, arm in enumerate(("LIST", "APP") if index % 2 == 0 else ("APP", "LIST"), 1):
            seconds, actions = plain if arm == "LIST" else app
            require(bool(valid) == bool(seconds), role+"/SCENARIO_INCONSISTENT")
            outcome = ("EMPTY" if not valid else "TIMEOUT" if seconds >= 120
                       else "STOP" if seconds < 0 else "PICK")
            chosen = None
            if outcome == "PICK":
                # The control scans the ordinary, unranked list in window/name/spec order.
                chosen = (next(r["id"] for r in menu["items"] if r["id"] in valid)
                          if arm == "LIST" else list(offers)[pick])
                require(chosen in valid and eligible(valid[chosen], rules), role+"/INVALID_PICK")
                if arm == "APP":
                    checked(conn, role, menu, rules, {chosen: valid[chosen]}, action="confirm",
                            skipped=[previous], offer=chosen, revision=valid[chosen]["revision"])
            tasks.append(dict(role=role, arm=arm, order=order, menuHash=menu["hash"], conditions=rules,
                              previous=previous, eligible=list(valid), eligibleWindows=len({r["windowId"] for r in valid.values()}),
                              top=top if arm == "APP" else [], picked=chosen, outcome=outcome,
                              seconds=abs(seconds), actions=actions, hinted=arm == "APP" and hint,
                              failure={"EMPTY": "NONE", "STOP": "QUIT", "TIMEOUT": "NAV"}.get(outcome),
                              sameWindow=valid[chosen]["windowId"] == original["windowId"] if chosen else None,
                              confirmChecked=bool(chosen and arm == "APP"),
                              reason=offers[chosen]["shortReason"] if chosen and arm == "APP" else None,
                              budgetGapCents=offers[chosen]["budgetGapCents"] if chosen and arm == "APP" else None,
                              repeatedFactor="预算余量" if chosen and arm == "APP" and explain else None))
        keys = ("knowsUndo", "wouldShare", "wouldReturnTomorrow", "privatePublic", "findStore",
                "reuse", "choices", "confirmed")
        answers.append(dict(role=role, **dict(zip(keys, ANSWERS[index], strict=True))))
    return tasks, answers


def metrics(tasks):
    n = len(tasks)
    picks = [t for t in tasks if t["outcome"] == "PICK"]
    m = len(picks)
    values = dict(selected=rate(m, n), compliant=rate(m, n), timeSample=m,
                  medianSeconds=median(t["seconds"] for t in picks) if picks else None,
                  medianActions=median(t["actions"] for t in picks) if picks else None,
                  sameWindow=rate(sum(t["sameWindow"] for t in picks), m),
                  twoWindows=rate(sum(t["eligibleWindows"] >= 2 for t in tasks), n),
                  abandoned=rate(sum(t["outcome"] == "STOP" for t in tasks), n),
                  failures=dict(Counter(t["failure"] for t in tasks if t["failure"])))
    if tasks and tasks[0]["arm"] == "APP":
        values.update(topThree=rate(sum(t["picked"] in t["top"] for t in picks), n),
                      explained=rate(sum(bool(t["repeatedFactor"]) for t in picks), m),
                      unpromptedReason=rate(sum(not t["hinted"] and bool(t["repeatedFactor"]) for t in picks), n))
    return values


def followup(answers):
    result = {}
    for key in ("knowsUndo", "wouldShare", "wouldReturnTomorrow", "privatePublic", "findStore", "reuse"):
        known = [r[key] for r in answers if r[key] is not None]
        result[key] = rate(sum(known), len(known))
    known = [r for r in answers if r["choices"] is not None and r["confirmed"] is not None]
    result.update(unknownReuse=len(answers)-result["reuse"]["denominator"], mealRespondents=len(known),
                  confirmed=rate(sum(r["confirmed"] for r in known), sum(r["choices"] for r in known)))
    return result


def run():
    with database("demo") as (path, _), closing(server.connect(path)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        menu = freeze(conn)
        tasks, answers = exercise(conn, menu)
    arms = {arm: [t for t in tasks if t["arm"] == arm] for arm in ("LIST", "APP")}
    paired = [a["seconds"] - b["seconds"] for a, b in zip(arms["LIST"], arms["APP"], strict=True)
              if a["role"] == b["role"] and a["picked"] and b["picked"]]
    # Model 2 min overhead per window plus 0.5 min per offer.
    costs = [dict(stall=w["stall"], checked=w["offers"], personMinutes=2 + .5*w["offers"])
             for w in menu["windows"]]
    total = sum(w["personMinutes"] for w in costs)
    files = [Path(__file__), Path(__file__).with_name("demo_catalog.py"), Path(ranking.__file__)]
    return dict(mode="SYNTHETIC_ONLY", fieldStatus="FIELD_PENDING", realParticipants=0, humanResults=None,
                fileHashes={p.name: sha256(p.read_bytes()).hexdigest() for p in files},
                menu=menu, tasks=tasks, answers=answers, syntheticRoles=len(answers),
                metrics={arm: metrics(rows) for arm, rows in arms.items()},
                byOrder={arm: [metrics([t for t in rows if t["order"] == i]) for i in (1, 2)]
                         for arm, rows in arms.items()},
                paired=dict(completed=len(paired), assigned=len(answers), listMinusAppSeconds=paired,
                            medianSeconds=median(paired) if paired else None),
                followup=followup(answers), observationDays=7, hardViolations=0,
                maintenance=dict(windows=costs, personMinutes=total, meals=1, checked=len(menu["items"]),
                                 meanPerMeal=total, medianPerMeal=total))


if __name__ == "__main__":
    import argparse
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        print(json.dumps(run(), ensure_ascii=False, indent=2))
    except HardStop as exc:
        print(json.dumps(dict(mode="SYNTHETIC_ONLY", fieldStatus="FIELD_PENDING",
                              status="STOP_HARD_VIOLATION", failure=str(exc)), ensure_ascii=False))
        raise SystemExit(1) from None
