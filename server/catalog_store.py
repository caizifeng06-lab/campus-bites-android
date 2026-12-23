"""Shared, meal-specific campus menu. Mutations run in the caller's BEGIN IMMEDIATE."""
from __future__ import annotations

import json
import re
import time
import unicodedata
import uuid
from decimal import Decimal

REFERENCE = "周边纠错"
WINDOW = ("窗口关闭", "窗口暂停", "窗口复业")
SUPPLY = ("新增", "核实供应", "价格变更", "重新供应")
UNAVAILABLE = ("暂停供应", "售罄")
STAPLES = ("饭类", "面食", "粥", "无主食")
AMBIGUOUS = re.compile(r"^[一二三四五六0-9]+楼$|[、,，/]|[一二三四五六七八九十0-9]号?[-至~—和及][一二三四五六七八九十0-9]|教师窗口|花宝街|广式夜茶")
SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_head (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL
);
INSERT OR IGNORE INTO menu_head VALUES(1,0);
CREATE TABLE IF NOT EXISTS menu_scopes (
  owner TEXT REFERENCES users(name), campus TEXT NOT NULL, PRIMARY KEY(owner,campus)
);
CREATE TABLE IF NOT EXISTS menu_places (
  id TEXT PRIMARY KEY, campus TEXT NOT NULL, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_windows (
  id TEXT PRIMARY KEY, place_id TEXT NOT NULL REFERENCES menu_places,
  stall TEXT NOT NULL, state TEXT NOT NULL DEFAULT '', epoch INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS menu_dishes (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_offers (
  id TEXT PRIMARY KEY, window_id TEXT NOT NULL REFERENCES menu_windows,
  dish_id TEXT NOT NULL REFERENCES menu_dishes, spec TEXT NOT NULL,
  seed TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS menu_lookup ON menu_offers(window_id,dish_id,spec);
CREATE TABLE IF NOT EXISTS admin_venue_reset(
  offer_id TEXT PRIMARY KEY REFERENCES menu_offers, version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_ids (
  legacy TEXT PRIMARY KEY, offer_id TEXT NOT NULL REFERENCES menu_offers
);
CREATE TABLE IF NOT EXISTS menu_changes (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(name),
  campus TEXT NOT NULL, request TEXT NOT NULL, epoch INTEGER NOT NULL,
  record TEXT NOT NULL, reviewer TEXT REFERENCES users(name), version INTEGER
);
CREATE INDEX IF NOT EXISTS menu_by_campus ON menu_changes(campus);
CREATE INDEX IF NOT EXISTS menu_by_author ON menu_changes(owner);
CREATE TABLE IF NOT EXISTS menu_checks (
  offer_id TEXT NOT NULL REFERENCES menu_offers, day TEXT NOT NULL, period TEXT NOT NULL,
  epoch INTEGER NOT NULL, status TEXT NOT NULL, cents INTEGER,
  tags TEXT NOT NULL, known_free TEXT NOT NULL, verified_at INTEGER NOT NULL,
  evidence_id TEXT NOT NULL REFERENCES menu_changes, PRIMARY KEY(offer_id,day,period,epoch)
);
"""


class Problem(Exception):
    def __init__(self, status, code, **extra):
        self.status = status
        self.body = dict(error=code, **extra)
        super().__init__(code)


if __package__:
    from . import policy, media, venue, maintenance_groups, course_dishes
else:
    import policy, media, venue, maintenance_groups, course_dishes


def migrate_epochs(conn):
    """Under the migration transaction, retain every serving generation after a reopening."""
    pk=[r[1] for r in conn.execute("PRAGMA table_info(menu_checks)") if r[5]]
    if pk==["offer_id","day","period","epoch"]:
        return
    if pk!=["offer_id","day","period"]:
        raise ValueError("Unexpected menu_checks schema")
    conn.execute("ALTER TABLE menu_checks RENAME TO menu_checks_040")
    conn.execute(SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS menu_checks"):].strip())
    conn.execute("INSERT INTO menu_checks SELECT * FROM menu_checks_040")
    conn.execute("DROP TABLE menu_checks_040")


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def normalized(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def identity(*fields):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, dump([normalized(f) for f in fields])))


def keys(item):
    venue = identity(item.get("kind", "校内"), item["campus"], item["place"])
    return venue, identity(venue, item["stall"]), identity(item["name"], item.get("category", "其他"))


def insert_offer(conn, item, version, use_live=False):
    place_id, window, dish = venue.keys(conn,item) if use_live else keys(item)
    conn.execute("INSERT OR IGNORE INTO menu_places VALUES(?,?,?)", (place_id, item["campus"], item["place"]))
    conn.execute("INSERT OR IGNORE INTO menu_windows(id,place_id,stall) VALUES(?,?,?)",
                 (window, place_id, item["stall"]))
    conn.execute("INSERT OR IGNORE INTO menu_dishes VALUES(?,?,?)", (dish, item["name"], item["category"]))
    conn.execute("INSERT INTO menu_offers VALUES(?,?,?,?,?,?)",
                 (item["id"], window, dish, item["spec"], dump(item), version))
    conn.execute("INSERT INTO menu_ids VALUES(?,?)", (item["id"], item["id"]))


def current(conn):
    return conn.execute("SELECT version FROM menu_head").fetchone()[0]


def bump(conn):
    conn.execute("UPDATE menu_head SET version=version+1")
    return current(conn)


def import_seeds(conn, rows):
    """Import the complete baseline. Keep identity even if the legacy URL/price UUID changes."""
    initial = not conn.execute("SELECT 1 FROM menu_offers LIMIT 1").fetchone()
    bindings = {r["legacy"]: r["offer_id"] for r in conn.execute("SELECT * FROM menu_ids")}
    existing = {r["id"]: r for r in conn.execute("SELECT * FROM menu_offers")}
    # Reserve known bindings before matching any newly computed identifiers.
    reserved = {bindings[r["id"]] for r in rows if r["id"] in bindings}
    changed = None
    for row in rows:
        uid = row["id"]
        canonical = bindings.get(uid)
        if canonical is None and not initial:
            _, window, dish = keys(row)
            matches = [r["id"] for r in existing.values() if r["id"] not in reserved and
                       (r["window_id"], r["dish_id"], r["spec"]) == (window, dish, row["spec"])]
            if len(matches) > 1:
                raise ValueError("ambiguous offer migration")
            if matches:
                canonical = matches[0]
                reserved.add(canonical)
                conn.execute("INSERT INTO menu_ids VALUES(?,?)", (uid, canonical))
        if canonical is None:
            if changed is None:
                changed = bump(conn)
            insert_offer(conn, row, 0 if initial else changed)
        else:
            seed = dump(dict(row, id=canonical))
            if existing[canonical]["seed"] != seed:
                if changed is None:
                    changed = bump(conn)
                conn.execute("UPDATE menu_offers SET seed=?,revision=? WHERE id=?", (seed, changed, canonical))
                # An edited baseline must not reuse now-unverified ingredient declarations.
                conn.execute("DELETE FROM menu_checks WHERE offer_id=?", (canonical,))
    return current(conn)


def _cents(price):
    return None if price is None else int(Decimal(str(price)) * 100)


def _ingredients(conn, row, item, day, period):
    """Price approval must never start another lifetime for existing ingredient claims."""
    if row["status"] != "供应":
        return
    evidence = json.loads(row["ingredient_record"] or "{}")
    if evidence.get("state") == "cleared":
        item["ingredientState"] = "cleared"
        return
    stamp = evidence.get("verifiedAt")
    if not evidence and row["operation"] in ("核实供应", "新增", "重新供应"):
        # Legacy supply confirmations had a single proof. Legacy price edits did not
        # distinguish new evidence from copied fields, so do not trust them here.
        stamp = row["verified_at"]
    if type(stamp) is not int or not 0 < stamp <= row["verified_at"]:
        return
    tags, free = json.loads(row["tags"]), json.loads(row["known_free"])
    staple = evidence.get("stapleDeclaration")
    if not (tags or free or staple in STAPLES) and evidence.get("state") != "expired":
        return
    version = evidence.get("verifiedConfigVersion", 0) if evidence else row["verified_version"]
    end = policy.expires(conn, row["campus"], stamp, verified_version=version)
    item.update(ingredientVerifiedAt=stamp, ingredientExpiresAt=end)
    if not policy.active(conn, row["campus"], day, period, stamp, verified_version=version):
        item["ingredientState"] = "expired"
    elif evidence.get("state") != "expired":
        item.update(ingredientState="verified", tags=tags, knownFree=free)
        # A dish category (or a price-only edit) is never evidence of a side of rice.
        origin_version = evidence.get("stapleVersion")
        if (staple in STAPLES and type(origin_version) is int and origin_version > 0
                and evidence.get("state") == "verified" and item["status"] == "供应"):
            item.update(hasStaple=staple!="无主食", stapleKind=staple if staple!="无主食" else "",
                        stapleSource="本餐配料复核", stapleVersion=origin_version)


def _supply(conn, row, item, day, period):
    """Expose only a verified meal-specific quote or the distinct historical reference."""
    reference = _cents(item["price"])
    item.update(hasStaple=None, stapleKind="", stapleSource="", stapleVersion=0)
    item.update(referencePriceCents=reference, priceCents=reference, supplySource="",
                supplyState="closed" if row["state"] else "pending", supplyIssue="",
                lastVerifiedAt=0, lastExpiresAt=0, verifiedAt=0, expiresAt=0,
                ingredientState="unknown", ingredientVerifiedAt=0, ingredientExpiresAt=0,
                status=row["state"] or "待核实", tags=[], knownFree=[], checked="", period="")
    if row["state"] or not row["status"]:
        return
    verified = row["verified_at"]
    if type(verified) is not int or not 0 < verified <= policy.now():
        item.update(supplyState="conflict", supplyIssue="invalid_time")
        return
    sold = row["status"] == "售罄"
    version = row["verified_version"]
    end = policy.expires(conn, row["campus"], verified, until_period_end=sold, verified_version=version)
    item.update(lastVerifiedAt=verified, lastExpiresAt=end)
    if not row["proof_matches"] or item["kind"] != "校内":
        item.update(supplyState="conflict", supplyIssue="invalid_evidence")
        return
    item["supplySource"] = "维护者复核"
    if not policy.active(conn, row["campus"], day, period, verified,
                         until_period_end=sold, verified_version=version):
        item["supplyState"] = "expired"
        _ingredients(conn, row, item, day, period)
        return
    price = row["cents"] if row["status"] == "供应" else None
    if row["status"] == "供应" and (type(price) is not int or price < 0):
        item.update(supplyState="conflict", supplyIssue="missing_price")
        return
    item.update(status=row["status"], period=period, checked=day, verifiedAt=verified,
                expiresAt=end,
                supplyState="verified" if row["status"] == "供应" else "unavailable",
                priceCents=price, price=price/100 if price is not None else None)
    _ingredients(conn, row, item, day, period)


def select_items(conn, campus, day, period, uid=None, include_nearby=False):
    """Single authoritative offer projection shared by every read and write."""
    query = """SELECT o.id,o.seed,o.revision,o.spec,w.state,w.epoch,w.id AS wid,w.stall,
        p.id AS pid,p.name AS place,p.campus,d.name,d.category,c.status,c.cents,c.tags,c.known_free,c.verified_at,
        CASE WHEN json_valid(a.record) THEN json_extract(a.record,'$.ingredients') END AS ingredient_record,
        CASE WHEN json_valid(a.record) THEN coalesce(json_extract(a.record,'$.verifiedConfigVersion'),0)
            ELSE 0 END AS verified_version,
        CASE WHEN json_valid(a.request) THEN json_extract(a.request,'$[0]') END AS operation,
        CASE WHEN json_valid(a.request) THEN
             a.campus=p.campus AND a.epoch=w.epoch AND a.reviewer<>a.owner AND a.version IS NOT NULL
             AND json_extract(a.request,'$[2].id')=o.id AND json_extract(a.request,'$[2].checked')=c.day
             AND json_extract(a.request,'$[2].period')=c.period END AS proof_matches
        FROM menu_offers o JOIN menu_windows w ON o.window_id=w.id
        JOIN menu_places p ON w.place_id=p.id JOIN menu_dishes d ON o.dish_id=d.id
        LEFT JOIN menu_checks c ON c.offer_id=o.id AND c.epoch=w.epoch AND c.day=? AND c.period=?
          AND NOT EXISTS (SELECT 1 FROM admin_venue_reset v LEFT JOIN menu_changes prior ON prior.id=c.evidence_id
                          WHERE v.offer_id=o.id AND (prior.version IS NULL OR prior.version<=v.version))
        LEFT JOIN menu_changes a ON a.id=c.evidence_id
        LEFT JOIN menu_retired r ON r.offer_id=o.id
        WHERE r.offer_id IS NULL"""
    params = [day, period]
    if campus is not None:
        query += " AND p.campus=?"
        params.append(campus)
    if uid is not None:
        query += " AND o.id=?"
        params.append(uid)
    scopes = {}
    for row in conn.execute(query + " ORDER BY o.rowid", params):
        item = json.loads(row["seed"])
        if item["kind"] != "校内" and not include_nearby:
            continue
        for key in ("name","place","stall","spec","campus","category"):
            item[key] = row[key]
        window = row["wid"] if (item["kind"] == "校内" and row["stall"]
                                  and not AMBIGUOUS.search(row["stall"])) else None
        if row["campus"] not in scopes:
            scopes[row["campus"]] = policy.get(conn,row["campus"])
        cfg = scopes[row["campus"]]
        photo = media.display(conn,row["id"],cfg)
        venue.decorate(conn,item)
        item.update(revision=row["revision"], placeId=row["pid"], windowId=window,
                    epoch=row["epoch"], media=photo)
        _supply(conn, row, item, day, period)
        # Imported references start at revision zero. Never override a maintainer decision.
        if getattr(conn, "course_menu", False) and row["revision"] == 0:
            quote = course_dishes.sample(item, period)
            if quote:
                now = policy.now()
                local = policy._local(cfg, now)
                if day == local.date().isoformat() and period in cfg["periods"]:
                    cents, tags = quote
                    expiry = now + 86400 - (local.hour*3600 + local.minute*60 + local.second)
                    item.update(status="供应", supplyState="course", supplySource="课程参考",
                                spec=item["spec"] or "单份",
                                priceCents=cents, price=cents/100, checked=day, period=period,
                                expiresAt=expiry, tags=[tag for tag in tags if tag in cfg["tags"]])
        yield item


def field(value, limit, optional=False):
    if (not isinstance(value, str) or len(value) > limit or not value.isprintable()
            or (not optional and not value.strip())):
        raise Problem(400, "bad_change")
    value.encode("utf-8")
    return value.strip()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f-]{36}", value) or str(uuid.UUID(value)) != value:
        raise Problem(400, "bad_change")
    return value


def labels(value, allowed):
    if (not isinstance(value, list) or len(value) > len(allowed) or
            any(v not in allowed for v in value) or len(set(value)) != len(value)):
        raise Problem(400, "bad_change")
    return value


def from_request(conn, op, item):
    config = policy.get(conn)
    if (op not in (*WINDOW, *SUPPLY, *UNAVAILABLE, REFERENCE) or type(item) is not dict
            or item.get("kind", "校内") != ("周边" if op==REFERENCE else "校内") or item.get("campus") not in config["campuses"]
            or type(item.get("revision")) is not int
            or not 0 <= item["revision"] <= 2**31-1 or type(item.get("checked")) is not str):
        raise Problem(400, "bad_change")
    config = policy.get(conn,item["campus"])
    if item.get("period") not in config["periods"]:
        raise Problem(400, "bad_change")
    values = dict(id=identifier(item.get("id")), name=field(item.get("name"), 80),
                  place=field(item.get("place"), 80), stall=field(item.get("stall", ""), 100, True),
                  spec=field(item.get("spec", ""), 100, True), campus=item["campus"],
                  checked=item["checked"], period=item["period"], revision=item["revision"],
                  tags=[], knownFree=[], status=op)
    if op in WINDOW and (not values["stall"] or AMBIGUOUS.search(values["stall"])):
        raise Problem(400, "ambiguous_window")
    if op not in SUPPLY and ("ingredientMode" in item or "ingredientProof" in item):
        raise Problem(400, "bad_ingredient_mode")
    if "stapleDeclaration" in item:
        if (op not in SUPPLY or item.get("ingredientMode")!="verify"
                or item["stapleDeclaration"] not in STAPLES):
            raise Problem(400, "bad_staple")
        values["stapleDeclaration"] = item["stapleDeclaration"]
    if op in SUPPLY or op==REFERENCE:
        price = item.get("price")
        if type(price) not in (int, float) or not 0 <= price <= 999.99 or round(price, 2) != price:
            raise Problem(400, "bad_price")
        if op==REFERENCE:
            values.update(price=price,kind="周边",status="待核实")
            return values
        if isinstance(item.get("tags"),list) and "不辣" in item.get("tags",[]) and "香辣" in item.get("tags",[]):
            raise Problem(400, "contradictory_spice")
        values.update(price=price, status="供应", tags=labels(item.get("tags", []), config["tags"]),
                      knownFree=labels(item.get("knownFree", []), config["allergens"]))
        if "ingredientMode" in item or "ingredientProof" in item:
            mode = item.get("ingredientMode")
            if mode not in ("omit", "clear", "verify"):
                raise Problem(400, "bad_ingredient_mode")
            supplied = bool(values["tags"] or values["knownFree"] or "stapleDeclaration" in values)
            if (mode == "verify") != supplied or (mode != "verify" and "ingredientProof" in item):
                raise Problem(400, "bad_ingredient_mode")
            if mode != "omit" and not {"tags","knownFree"} <= item.keys():
                raise Problem(400, "bad_ingredient_mode")
            values["ingredientMode"] = mode
            if mode == "verify":
                values["ingredientProof"] = field(item.get("ingredientProof"), 160)
        elif (op == "价格变更" and (values["tags"] or values["knownFree"])
              and not {"tags","knownFree"} <= item.keys()):
            # A partial legacy echo is never a replacement for either declaration.
            # Keep this distinction in the canonical idempotency request.
            values["partialEcho"] = True
    return values


def window_id(conn, item):
    row = conn.execute("SELECT window_id FROM menu_offers WHERE id=?",(item["id"],)).fetchone()
    return row[0] if row else venue.keys(conn,item)[1]


def window_state(conn, item):
    row = conn.execute("SELECT state,epoch FROM menu_windows WHERE id=?", (window_id(conn,item),)).fetchone()
    return (row["state"], row["epoch"]) if row else ("", 0)


def target(conn, op, item):
    if op!=REFERENCE and (item["checked"] != policy.today(conn,item["campus"]) or
                         item["period"] != policy.current_period(conn,item["campus"])):
        raise Problem(409, "stale_day")
    old = next(select_items(conn, item["campus"], item["checked"], item["period"], item["id"],include_nearby=op==REFERENCE), None)
    if op == "新增":
        if old or item["revision"] != 0 or uuid.UUID(item["id"]).version != 4 or conn.execute(
                "SELECT 1 FROM menu_ids WHERE legacy=?", (item["id"],)).fetchone():
            raise Problem(409, "changed")
        if conn.execute("""SELECT 1 FROM menu_offers o JOIN menu_dishes d ON d.id=o.dish_id
                        WHERE o.window_id=? AND d.name=? AND o.spec=?""",
                        (venue.keys(conn,item)[1], item["name"], item["spec"])).fetchone():
            raise Problem(409, "duplicate_offer")
    elif old is None or any(item[k] != old[k] for k in ("name", "place", "stall", "spec", "revision")):
        raise Problem(409, "changed")
    if op==REFERENCE and old["kind"]!="周边":
        raise Problem(400,"bad_change")
    state, epoch = window_state(conn, item)
    if state and op not in WINDOW:
        raise Problem(409, "window_closed")
    if op == "窗口复业" and not state:
        raise Problem(409, "changed")
    if op in WINDOW and not old["windowId"]:
        raise Problem(400, "ambiguous_window")
    if op in ("价格变更", "售罄") and old["status"] != "供应":
        raise Problem(409, "not_available")
    if op in ("核实供应", "暂停供应") and old["status"] in UNAVAILABLE:
        raise Problem(409, "restore_required")
    if op == "重新供应" and old["status"] not in UNAVAILABLE and not (
            old["status"] == "待核实" and epoch > 0):
        raise Problem(409, "not_paused")
    return old, epoch


def _scope(conn, owner, campus):
    if not conn.execute("""SELECT 1 FROM menu_scopes s JOIN users u ON u.name=s.owner
                           WHERE s.owner=? AND s.campus=? AND u.role='maintainer'""",
                        (owner, campus)).fetchone():
        raise Problem(403, "forbidden")


def _conflict_snapshot(conn, op, item, code):
    """Read the same campus and offer inside the failing transaction, never at GET time."""
    campus = item["campus"]
    row = next(select_items(conn,campus,policy.today(conn,campus),policy.current_period(conn,campus),
                            item["id"],include_nearby=op==REFERENCE),None)
    current_offer = None
    if row:
        current_offer = {k:row[k] for k in ("id","revision","status","checked","period")}
        current_offer["priceCents"] = row["priceCents"] if row["status"]=="供应" else None
    return dict(conflictReason=code,current=current_offer)


def _plan(conn, key, op, proof, values, old, *, approving=False):
    """Build an audit-only proof and the labels that may be stored with this check."""
    tags, free = values["tags"], values["knownFree"]
    mode = values.get("ingredientMode", "omit")
    if "ingredientMode" not in values and (tags or free) and op != "价格变更":
        # Legacy supply confirmations supplied both kinds of evidence in one proof.
        mode = "verify"
    audit = dict(mode=mode, state="unknown", verifiedAt=0, origin="", proof="")
    if mode == "verify":
        audit.update(origin=key, proof=values.get("ingredientProof", proof))
        if "stapleDeclaration" in values:
            audit["stapleDeclaration"] = values["stapleDeclaration"]
        if approving:
            audit.update(state="verified", verifiedAt=policy.now())
    elif mode == "clear":
        audit["state"] = "cleared"
    elif op == "价格变更":
        if tags or free:
            # Old clients echo a complete item. A subset may remove a declaration
            # but can neither introduce a new one nor renew any old assertion.
            if not set(tags) <= set(old["tags"]) or not set(free) <= set(old["knownFree"]):
                raise Problem(409 if approving else 400, "ingredient_proof_required")
            if values.get("partialEcho"):
                tags, free = old["tags"], old["knownFree"]
        else:
            tags, free = old["tags"], old["knownFree"]
        previous = conn.execute("""SELECT a.id,a.record FROM menu_checks c
                                   JOIN menu_changes a ON c.evidence_id=a.id
                                   WHERE c.offer_id=? AND c.day=? AND c.period=? AND c.epoch=?""",
                                (old["id"],old["checked"],old["period"],old["epoch"])).fetchone()
        approved = json.loads(previous["record"])
        source = approved.get("ingredients")
        # Never copy a different author's proof into an applicant's readable record.
        if old["ingredientVerifiedAt"]:
            audit["origin"] = source["origin"] if source else previous["id"]
            # A new price cannot move an older ingredient check across a policy change.
            audit["verifiedConfigVersion"] = (source or approved).get("verifiedConfigVersion", 0)
            if source and old["hasStaple"] is not None:
                audit.update(stapleDeclaration=source["stapleDeclaration"],stapleVersion=source["stapleVersion"])
        audit.update(state=old["ingredientState"], verifiedAt=old["ingredientVerifiedAt"])
    return audit, tags, free


def create(conn, user, body):
    if (type(body) is not dict or set(body) -
            {"id","operation","proof","item","author","at","old","reviewed","reviewer","explanation","result",
             "requestId","baseRevision","reason","groupId"}):
        raise Problem(400, "bad_change")
    key = identifier(body.get("id",body.get("requestId")))
    proof = field(body.get("proof",body.get("reason")), 160)
    if body.get("requestId",key) != key or field(body.get("reason",proof), 160) != proof:
        raise Problem(400, "bad_change")
    op = body.get("operation")
    values = from_request(conn, op, body.get("item"))
    if user["role"] == "maintainer":
        _scope(conn, user["name"], values["campus"])
    base = body.get("baseRevision",values["revision"])
    if type(base) is not int or base != values["revision"]:
        raise Problem(409, "changed", **_conflict_snapshot(conn,op,values,"changed"))
    group = identifier(body["groupId"]) if "groupId" in body else None
    request = dump([op, proof, values, group] if group else [op, proof, values])
    association = {}
    row = conn.execute("SELECT * FROM menu_changes WHERE id=?", (key,)).fetchone()
    if row:
        if row["owner"] != user["name"] or row["request"] != request:
            raise Problem(409, "request_id_reused")
        record = json.loads(row["record"])
        location = record["old"] or record["item"]
    else:
        if group:
            association = maintenance_groups.membership(conn,user,group,values["campus"])
            if conn.execute("""SELECT 1 FROM menu_changes WHERE owner=? AND request=?
                    AND json_extract(record,'$.result')='待审核'""",(user["name"],request)).fetchone():
                raise Problem(409,"duplicate_change")
        try:
            old, epoch = target(conn, op, values)
        except Problem as conflict:
            if conflict.status==409:
                conflict.body.update(_conflict_snapshot(conn,op,values,conflict.body["error"]))
            raise
        if old:
            location = old
        else:
            place, wid, _ = venue.keys(conn, values)
            window = wid if values["stall"] and not AMBIGUOUS.search(values["stall"]) else None
            location = dict(placeId=place, windowId=window)
    if any(body["item"][k] != location.get(k) for k in ("placeId","windowId") if k in body["item"]):
        raise Problem(409, "changed", **_conflict_snapshot(conn,op,values,"changed"))
    if row:
        return record
    audit, tags, free = _plan(conn, key, op, proof, values, old)
    item = dict(old or dict(location, kind="校内", category="其他", date=policy.today(conn,values["campus"]), source="校园维护组",
                            url="", price=None))
    item.update(values)
    item.pop("stapleDeclaration", None)
    if audit["mode"] in ("clear","verify"):
        item.update(hasStaple=None,stapleKind="",stapleSource="",stapleVersion=0)
    item.pop("partialEcho", None)
    item.pop("ingredientProof", None)
    item.pop("ingredientMode", None)
    item.update(verifiedAt=0, expiresAt=0, price=values.get("price"), priceCents=_cents(values.get("price")),
                tags=tags, knownFree=free, supplyState="pending", supplySource="",
                ingredientState=audit["state"], ingredientVerifiedAt=audit["verifiedAt"],
                ingredientExpiresAt=old["ingredientExpiresAt"] if audit["verifiedAt"] else 0)
    record = dict(id=key, requestId=key, traceId=key, baseRevision=values["revision"], ingredients=audit,
                  author="维护者" if user["role"] == "maintainer" else "学生",
                  operation=op, item=item, proof=proof, old=old, at=time.time_ns()//1_000_000,
                  reviewer="", reviewed=0, result="待审核", explanation="", **association)
    conn.execute("""INSERT INTO menu_changes(id,owner,campus,request,epoch,record) VALUES(?,?,?,?,?,?)""",
                 (key, user["name"], item["campus"], request, epoch, dump(record)))
    return record


def publish(conn, key, op, item, epoch):
    version = bump(conn)
    if op==REFERENCE:
        # Only the reference changes. Keep the historical source intact in menu_sources.
        source = json.loads(conn.execute("SELECT seed FROM menu_offers WHERE id=?", (item["id"],)).fetchone()[0])
        source.update(price=item["price"], source="审核更正 · "+source["source"].removeprefix("审核更正 · "),
                      date=policy.today(conn,item["campus"]))
        conn.execute("UPDATE menu_offers SET seed=?,revision=? WHERE id=?", (dump(source),version,item["id"]))
    elif op in WINDOW:
        wid = window_id(conn,item)
        conn.execute("UPDATE menu_windows SET state=?,epoch=epoch+1 WHERE id=?",
                     ("" if op == "窗口复业" else op, wid))
        conn.execute("UPDATE menu_offers SET revision=? WHERE window_id=?", (version, wid))
    else:
        if op == "新增":
            seed = {k: item[k] for k in ("id","name","place","campus","stall","kind","spec","category","source","url","date")}
            insert_offer(conn, dict(seed, price=None), version, use_live=True)
        else:
            conn.execute("UPDATE menu_offers SET revision=? WHERE id=?", (version, item["id"]))
        cents = _cents(item["price"]) if op in SUPPLY else None
        conn.execute("""INSERT OR REPLACE INTO menu_checks VALUES(?,?,?,?,?,?,?,?,?,?)""",
                     (item["id"], item["checked"], item["period"], epoch, item["status"], cents,
                      dump(item["tags"]), dump(item["knownFree"]), policy.now(), key))
    return version


def review(conn, user, key, body):
    if user["role"] != "maintainer":
        raise Problem(403, "forbidden")
    row = conn.execute("""SELECT c.* FROM menu_changes c JOIN menu_scopes s ON c.campus=s.campus
                          WHERE c.id=? AND s.owner=?""", (key, user["name"])).fetchone()
    if not row or row["owner"] == user["name"]:
        raise Problem(403, "forbidden")
    if type(body) is not dict or set(body) != {"ok", "reason"} or type(body["ok"]) is not bool:
        raise Problem(400, "bad_change")
    reason = field(body["reason"], 160)
    record = json.loads(row["record"])
    if record["result"] != "待审核":
        if (row["reviewer"] == user["name"] and record["explanation"] == reason and
                body["ok"] == (record["result"] != "已驳回")):
            return record
        raise Problem(409, "already_reviewed")
    op, item = record["operation"], record["item"]
    version = None
    result = "已驳回"
    if body["ok"]:
        if record["author"] == "维护者":
            _scope(conn, row["owner"], row["campus"])
        try:
            previous, epoch = target(conn, op, item)
            if epoch != row["epoch"]:
                raise Problem(409, "changed")
            values = json.loads(row["request"])[2]
            audit, tags, free = _plan(conn, key, op, record["proof"], values, previous, approving=True)
        except Problem as conflict:
            if conflict.status != 409:
                raise
            context = _conflict_snapshot(conn,op,item,conflict.body["error"])
            if op == "售罄" and conflict.body["error"] in ("stale_day","not_available"):
                conflict.body.update(context)
                raise
            record.update(context)
            result = "版本冲突"
        else:
            item.update(tags=tags, knownFree=free)
            if op in SUPPLY or op in UNAVAILABLE:
                verified_version = policy.get(conn, item["campus"])["config_version"]
                record["verifiedConfigVersion"] = verified_version
                if audit["mode"] == "verify":
                    audit["verifiedConfigVersion"] = verified_version
            record["ingredients"] = audit
            version = publish(conn, key, op, item, epoch)
            if audit["mode"]=="verify" and "stapleDeclaration" in audit:
                audit["stapleVersion"] = version
            result = "已采纳"
            # The readback below must see the same approval as other readers.
            conn.execute("UPDATE menu_changes SET reviewer=?,version=?,record=? WHERE id=?",
                         (user["name"],version,dump(record),key))
            record["old"] = previous
            record["item"] = next(select_items(conn, item["campus"], item["checked"], item["period"], item["id"],include_nearby=op==REFERENCE))
    record.update(result=result, reviewed=time.time_ns()//1_000_000, reviewer="维护者", explanation=reason)
    conn.execute("UPDATE menu_changes SET reviewer=?,record=?,version=? WHERE id=?",
                 (user["name"], dump(record), version, key))
    return record


def changes(conn, method, path, user, body):
    if path == "/v1/changes" and method == "POST":
        return create(conn, user, body)
    if path == "/v1/changes" and method == "GET":
        records = conn.execute("""SELECT owner,record,r.change_id FROM menu_changes c
            LEFT JOIN menu_change_reads r ON r.change_id=c.id
            WHERE owner=? OR (?='maintainer' AND campus IN (SELECT campus FROM menu_scopes WHERE owner=?))
            ORDER BY c.rowid DESC LIMIT 200""", (user["name"], user["role"], user["name"]))
        items = []
        for row in records:
            item=json.loads(row["record"])
            mine=row["owner"]==user["name"]
            items.append(dict(item,mine=mine,canReview=not mine and item["result"]=="待审核",
                              **maintenance_groups.flags(item,mine,row["change_id"])))
        return {"items": items}
    match = re.fullmatch(r"/v1/changes/([0-9a-f-]{36})(/review|/withdraw|/read)?", path)
    if match:
        key = identifier(match[1])
        if match[2] and method == "POST":
            if match[2] != "/review":
                return maintenance_groups.acknowledge(conn,user,key,match[2][1:],body)
            return review(conn, user, key, body)
        if not match[2] and method == "GET":
            row = conn.execute("""SELECT owner,record,r.change_id FROM menu_changes c
                LEFT JOIN menu_change_reads r ON r.change_id=c.id WHERE c.id=? AND
                (owner=? OR (?='maintainer' AND campus IN (SELECT campus FROM menu_scopes WHERE owner=?)))""",
                               (key, user["name"], user["role"], user["name"])).fetchone()
            if row:
                item = json.loads(row["record"])
                if "groupId" in item:
                    item.update(maintenance_groups.flags(item,row["owner"]==user["name"],row["change_id"]))
                return item
    raise Problem(404, "unknown_endpoint")
