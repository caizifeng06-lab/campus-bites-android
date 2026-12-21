"""Shared, meal-specific campus menu. Mutations run in the caller's BEGIN IMMEDIATE."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import re
import time
import unicodedata
import uuid
from urllib.parse import parse_qsl

CAMPUSES = ("粤海", "丽湖")
PERIODS = ("早餐", "午餐", "晚餐", "夜宵")
WINDOW = ("窗口关闭", "窗口暂停", "窗口复业")
SUPPLY = ("新增", "核实供应", "价格变更", "重新供应")
TAGS = ("清淡", "家常", "浓味", "香辣", "少油", "甜口")
ALLERGENS = ("花生", "香菜", "牛肉", "海鲜", "鸡蛋", "猪肉")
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
  evidence_id TEXT NOT NULL REFERENCES menu_changes, PRIMARY KEY(offer_id,day,period)
);
"""


class Problem(Exception):
    def __init__(self, status, code, **extra):
        self.status = status
        self.body = dict(error=code, **extra)
        super().__init__(code)


def today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def normalized(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def identity(*fields):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, dump([normalized(f) for f in fields])))


def keys(item):
    venue = identity(item.get("kind", "校内"), item["campus"], item["place"])
    return venue, identity(venue, item["stall"]), identity(item["name"], item.get("category", "其他"))


def insert_offer(conn, item, version):
    venue, window, dish = keys(item)
    conn.execute("INSERT OR IGNORE INTO menu_places VALUES(?,?,?)", (venue, item["campus"], item["place"]))
    conn.execute("INSERT OR IGNORE INTO menu_windows(id,place_id,stall) VALUES(?,?,?)",
                 (window, venue, item["stall"]))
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


def select_items(conn, campus, day, period, uid=None):
    query = """SELECT o.id,o.seed,o.revision,w.state,c.status,c.cents,c.tags,c.known_free,c.verified_at
        FROM menu_offers o JOIN menu_windows w ON o.window_id=w.id
        JOIN menu_places p ON w.place_id=p.id
        LEFT JOIN menu_checks c ON c.offer_id=o.id AND c.epoch=w.epoch AND c.day=? AND c.period=?
        WHERE p.campus=?"""
    params = [day, period, campus]
    if uid is not None:
        query += " AND o.id=?"
        params.append(uid)
    active = day == today()
    for row in conn.execute(query + " ORDER BY o.rowid", params):
        item = json.loads(row["seed"])
        if item["kind"] != "校内":
            continue
        item.update(revision=row["revision"], status=row["state"] or "待核实",
                    tags=[], knownFree=[], verifiedAt=0, checked="", period="")
        if active and not row["state"] and row["status"]:
            item.update(status=row["status"], period=period, checked=day, verifiedAt=row["verified_at"],
                        tags=json.loads(row["tags"]), knownFree=json.loads(row["known_free"]))
            if row["cents"] is not None:
                item["price"] = row["cents"] / 100
        yield item


def public(conn, query):
    pairs = parse_qsl(query, strict_parsing=True, max_num_fields=3, errors="strict")
    params = dict(pairs)
    if (set(params) != {"day", "period", "campus"} or params["campus"] not in CAMPUSES
            or params["period"] not in PERIODS):
        raise Problem(400, "bad_query")
    try:
        if date.fromisoformat(params["day"]).isoformat() != params["day"]:
            raise ValueError
    except ValueError:
        raise Problem(400, "bad_query") from None
    return dict(params, version=current(conn), items=list(select_items(conn, **params)))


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


def from_request(op, item):
    if (op not in (*WINDOW, *SUPPLY, "暂停供应") or type(item) is not dict
            or item.get("kind", "校内") != "校内" or item.get("campus") not in CAMPUSES
            or item.get("period") not in PERIODS or type(item.get("revision")) is not int
            or not 0 <= item["revision"] <= 2**31-1 or type(item.get("checked")) is not str):
        raise Problem(400, "bad_change")
    values = dict(id=identifier(item.get("id")), name=field(item.get("name"), 80),
                  place=field(item.get("place"), 80), stall=field(item.get("stall", ""), 100, True),
                  spec=field(item.get("spec", ""), 100, True), campus=item["campus"],
                  checked=item["checked"], period=item["period"], revision=item["revision"],
                  tags=[], knownFree=[], status=op)
    if op in WINDOW and (not values["stall"] or AMBIGUOUS.search(values["stall"])):
        raise Problem(400, "ambiguous_window")
    if op in SUPPLY:
        price = item.get("price")
        if type(price) not in (int, float) or not 0 <= price <= 999.99 or round(price, 2) != price:
            raise Problem(400, "bad_price")
        values.update(price=price, status="供应", tags=labels(item.get("tags", []), TAGS),
                      knownFree=labels(item.get("knownFree", []), ALLERGENS))
    return values


def window_state(conn, item):
    row = conn.execute("SELECT state,epoch FROM menu_windows WHERE id=?", (keys(item)[1],)).fetchone()
    return (row["state"], row["epoch"]) if row else ("", 0)


def target(conn, op, item):
    if item["checked"] != today():
        raise Problem(409, "stale_day")
    old = next(select_items(conn, item["campus"], item["checked"], item["period"], item["id"]), None)
    if op == "新增":
        if old or item["revision"] != 0 or uuid.UUID(item["id"]).version != 4 or conn.execute(
                "SELECT 1 FROM menu_ids WHERE legacy=?", (item["id"],)).fetchone():
            raise Problem(409, "changed")
        if conn.execute("""SELECT 1 FROM menu_offers o JOIN menu_dishes d ON d.id=o.dish_id
                        WHERE o.window_id=? AND d.name=? AND o.spec=?""",
                        (keys(item)[1], item["name"], item["spec"])).fetchone():
            raise Problem(409, "duplicate_offer")
    elif old is None or any(item[k] != old[k] for k in ("name", "place", "stall", "spec", "revision")):
        raise Problem(409, "changed")
    state, epoch = window_state(conn, item)
    if state and op not in WINDOW:
        raise Problem(409, "window_closed")
    if op == "窗口复业" and not state:
        raise Problem(409, "changed")
    return old, epoch


def create(conn, user, body):
    if (type(body) is not dict or set(body) -
            {"id","operation","proof","item","author","at","old","reviewed","reviewer","explanation","result"}):
        raise Problem(400, "bad_change")
    key = identifier(body.get("id"))
    proof = field(body.get("proof"), 160)
    op = body.get("operation")
    values = from_request(op, body.get("item"))
    request = dump([op, proof, values])
    row = conn.execute("SELECT * FROM menu_changes WHERE id=?", (key,)).fetchone()
    if row:
        if row["owner"] != user["name"] or row["request"] != request:
            raise Problem(409, "request_id_reused")
        return json.loads(row["record"])
    old, epoch = target(conn, op, values)
    item = dict(old or dict(kind="校内", category="其他", date=today(), source="校园维护组",
                            url="", price=None))
    item.update(values, verifiedAt=0)
    record = dict(id=key, author="维护者" if user["role"] == "maintainer" else "学生",
                  operation=op, item=item, proof=proof, old=old, at=time.time_ns()//1_000_000,
                  reviewer="", reviewed=0, result="待审核", explanation="")
    conn.execute("""INSERT INTO menu_changes(id,owner,campus,request,epoch,record) VALUES(?,?,?,?,?,?)""",
                 (key, user["name"], item["campus"], request, epoch, dump(record)))
    return record


def publish(conn, key, op, item, epoch):
    version = bump(conn)
    if op in WINDOW:
        wid = keys(item)[1]
        conn.execute("UPDATE menu_windows SET state=?,epoch=epoch+1 WHERE id=?",
                     ("" if op == "窗口复业" else op, wid))
        conn.execute("UPDATE menu_offers SET revision=? WHERE window_id=?", (version, wid))
    else:
        if op == "新增":
            seed = {k: item[k] for k in ("id","name","place","campus","stall","kind","spec","category","source","url","date")}
            insert_offer(conn, dict(seed, price=None), version)
        else:
            conn.execute("UPDATE menu_offers SET revision=? WHERE id=?", (version, item["id"]))
        cents = round(item["price"]*100) if item["price"] is not None else None
        conn.execute("""INSERT OR REPLACE INTO menu_checks VALUES(?,?,?,?,?,?,?,?,?,?)""",
                     (item["id"], item["checked"], item["period"], epoch, item["status"], cents,
                      dump(item["tags"]), dump(item["knownFree"]), int(time.time()), key))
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
        try:
            previous, epoch = target(conn, op, item)
            if epoch != row["epoch"]:
                raise Problem(409, "changed")
        except Problem as conflict:
            if conflict.status != 409:
                raise
            result = "版本冲突"
        else:
            version = publish(conn, key, op, item, epoch)
            result = "已采纳"
            record["old"] = previous
            record["item"] = next(select_items(conn, item["campus"], item["checked"], item["period"], item["id"]))
    record.update(result=result, reviewed=time.time_ns()//1_000_000, reviewer="维护者", explanation=reason)
    conn.execute("UPDATE menu_changes SET reviewer=?,record=?,version=? WHERE id=?",
                 (user["name"], dump(record), version, key))
    return record


def changes(conn, method, path, user, body):
    if path == "/v1/changes" and method == "POST":
        return create(conn, user, body)
    if path == "/v1/changes" and method == "GET":
        records = conn.execute("""SELECT record FROM menu_changes
            WHERE owner=? OR (?='maintainer' AND campus IN (SELECT campus FROM menu_scopes WHERE owner=?))
            ORDER BY rowid DESC LIMIT 200""", (user["name"], user["role"], user["name"]))
        return {"items": [json.loads(r["record"]) for r in records]}
    match = re.fullmatch(r"/v1/changes/([0-9a-f-]{36})(/review)?", path)
    if match:
        key = identifier(match[1])
        if match[2] and method == "POST":
            return review(conn, user, key, body)
        if not match[2] and method == "GET":
            row = conn.execute("""SELECT record FROM menu_changes WHERE id=? AND
                (owner=? OR (?='maintainer' AND campus IN (SELECT campus FROM menu_scopes WHERE owner=?)))""",
                               (key, user["name"], user["role"], user["name"])).fetchone()
            if row:
                return json.loads(row["record"])
    raise Problem(404, "unknown_endpoint")
