"""Per-campus configuration. Writers use the caller's BEGIN IMMEDIATE transaction."""
import argparse
from contextlib import closing
import datetime as dt
import getpass
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS config_sites(campus TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS config_drafts(
  id INTEGER PRIMARY KEY, actor TEXT NOT NULL, campus TEXT REFERENCES config_sites,
  base INTEGER NOT NULL, patch TEXT NOT NULL, starts INTEGER, ends INTEGER,
  state TEXT NOT NULL DEFAULT 'draft'
);
CREATE TABLE IF NOT EXISTS config_releases(
  campus TEXT REFERENCES config_sites, version INTEGER NOT NULL,
  starts INTEGER NOT NULL, ends INTEGER, previous INTEGER,
  reviewer TEXT NOT NULL, draft INTEGER REFERENCES config_drafts,
  payload TEXT NOT NULL, PRIMARY KEY(campus, version),
  FOREIGN KEY(campus, previous) REFERENCES config_releases(campus, version)
);
CREATE TABLE IF NOT EXISTS config_audit(
  id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, actor TEXT NOT NULL,
  campus TEXT NOT NULL REFERENCES config_sites, action TEXT NOT NULL,
  draft INTEGER REFERENCES config_drafts, version INTEGER
);
"""

# Legacy releases predate public place reviews. Project the defaults without
# rewriting their immutable payload or changing any existing campus version.
REVIEW_DEFAULTS = dict(reviewMinCount=5, reviewTrendDays=30, reviewPriorWeight=10,
                       reviewRateLimit=10, reviewBurstLimit=20, reviewWeightPercent=70)


def now():
    return int(time.time())


def _require(value, code):
    if not value:
        raise ValueError(code)


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _sites(conn):
    return [r[0] for r in conn.execute("SELECT campus FROM config_sites ORDER BY rowid")]


def _release(conn, campus, at):
    row = conn.execute("""SELECT version,payload,previous FROM config_releases
                          WHERE campus=? AND starts<=? AND (ends IS NULL OR ends>?)""",
                       (campus, at, at)).fetchall()
    _require(len(row) == 1, "missing_or_ambiguous_policy")
    return row[0]


def get(conn, campus=None):
    sites = _sites(conn)
    _require(sites, "policy_uninitialized")
    campus = sites[0] if campus is None else campus
    version, payload, _ = _release(conn, campus, now())
    cfg = REVIEW_DEFAULTS | json.loads(payload)
    _validate_reviews(cfg)
    return dict(cfg, config_version=version, schema_version=2,
                campus=campus, campuses=sites)


def _local(cfg, at):
    return dt.datetime.fromtimestamp(at + (cfg["utcOffset"] - cfg["dayStart"]) * 60, dt.timezone.utc)


def today(conn, campus=None):
    return _local(get(conn, campus), now()).date().isoformat()


def _period(cfg, at):
    local = _local(cfg, at)
    minute = local.hour * 60 + local.minute
    return next((name for name, (a, b) in cfg["slots"].items() if a <= minute < b), None)


def current_period(conn, campus=None):
    return _period(get(conn, campus), now())


def expires(conn, campus, verified_at, *, until_period_end=False, verified_version=0):
    """Earliest applicable expiry. Later edits cannot prolong an existing check."""
    cfg = get(conn, campus)
    if type(verified_version) is not int or not 0 <= verified_version <= cfg["config_version"]:
        return verified_at
    check_time = _local(cfg, verified_at)
    day = check_time.date().isoformat()
    period = _period(cfg, verified_at)
    if not period or day in cfg["holidays"]:
        return verified_at
    minutes = cfg["slots"][period][1] - check_time.hour * 60 - check_time.minute
    limit = verified_at + minutes * 60 - check_time.second
    # Releases and checks have second precision. Use the approval version to order
    # ties, or the earliest possible version for legacy checks. An effective release
    # replaced within its first second has a direct successor at that instant.
    # Cancelled future intervals also have ends=starts, but no such successor.
    rows = conn.execute("""SELECT r.starts,r.payload FROM config_releases r
                           WHERE r.campus=? AND r.starts<? AND r.version>=?
                           AND (r.ends IS NULL OR (r.ends>=? AND (r.ends>r.starts OR EXISTS(
                               SELECT 1 FROM config_releases n WHERE n.campus=r.campus
                               AND n.previous=r.version AND n.starts=r.ends))))
                           ORDER BY r.starts,r.version""", (campus, limit, verified_version, verified_at))
    for starts, payload in rows:
        historical = json.loads(payload)
        if day in historical["holidays"] or any(
                cfg[k] != historical[k] for k in ("slots", "utcOffset", "dayStart")):
            limit = min(limit, max(verified_at, starts))
        elif not until_period_end:
            limit = min(limit, max(starts, verified_at + historical["ttlSeconds"]))
    return limit


def active(conn, campus, day, period, verified_at, *, until_period_end=False, verified_version=0):
    stamp = now()
    if type(verified_at) is not int or not 0 < verified_at <= stamp:
        return False
    cfg = get(conn, campus)
    return (period in cfg["periods"] and _period(cfg, verified_at) == period and
            _local(cfg, verified_at).date().isoformat() == day and
            stamp < expires(conn, campus, verified_at, until_period_end=until_period_end,
                            verified_version=verified_version))


def _int(value, lo, hi):
    _require(type(value) is int and lo <= value <= hi, "integer_out_of_range")


def _text(s, n=48):
    _require(type(s) is str and s == s.strip() and 0 < len(s) <= n and
             not re.search(r"[<>{}\\\x00-\x1f]|(?:javascript|vbscript|data|file|https?)\s*:", s, re.I),
             "invalid_plain_text")


def _keys(d, keys):
    _require(type(d) is dict and set(d) == set(keys), "invalid_object_keys")


REVIEW_LIMITS = {"reviewMinCount": (5,2**31-1), "reviewTrendDays": (1,3650),
                 "reviewWeightPercent": (0,100)}


def _validate_reviews(cfg):
    for key, initial in REVIEW_DEFAULTS.items():
        _int(cfg.get(key,initial), *REVIEW_LIMITS.get(key,(1,2**31-1)))


def _validate(conn, campus, cfg):
    _validate_reviews(cfg)
    for k, lo, hi in (("minimumClient", 5, 100000), ("utcOffset", -720, 840), ("dayStart", 0, 1439),
                      ("ttlSeconds", 1, 86400), ("recentDays", 1, 90), ("feedbackThreshold", 2, 20), ("topN", 1, 3),
                      ("defaultBudget", 1, 500)):
        _int(cfg[k], lo, hi)
    for k in ("periods", "tags", "allergens", "spice", "categories", "cuisines", "placeTypes", "hierarchy",
              "states", "units", "specs", "tastes", "searchFields", "sorts", "homeSections", "ratings",
              "notes", "actions", "budgets", "holidays"):
        values = cfg[k]
        _require(type(values) is list and (k == "holidays" or values) and len(values) <= 512, k)
        for value in values:
            if k == "budgets":
                _int(value, 1, 500)
            else:
                _text(value)
            if k == "holidays":
                _require(dt.date.fromisoformat(value).isoformat() == value, k)
        _require(len(set(values)) == len(values), "duplicate_" + k)
    _require(cfg["budgets"] == sorted(cfg["budgets"]), "unordered_budgets")
    _require(set(cfg["tastes"]) <= set(cfg["tags"]), "unknown_taste")
    capabilities = {
        "spice": {"不辣", "爱辣"},
        "searchFields": {"菜名", "地点", "窗口", "别名", "类别"},
        "sorts": {"综合", "价格升序", "价格降序", "核实时间"},
        "homeSections": {"条件", "首选", "备选", "公告"},
        "ratings": {"喜欢", "一般", "不喜欢"},
        "actions": {"仅记录", "只避开这道菜", "以后少油"},
        "placeTypes": {"校内", "周边"},
        "states": {"待核实", "供应", "暂停供应", "窗口暂停", "窗口关闭", "售罄"},
    }
    for key, allowed in capabilities.items():
        _require(set(cfg[key]) <= allowed, "unsupported_" + key)
    _require("仅记录" in cfg["actions"], "missing_record_only")
    _require("条件" in cfg["homeSections"], "filters_required")
    _require(cfg["replacementOrder"] == ["sameWindow", "price", "id"], "unsafe_replacement")
    _require(cfg["listScope"] in ("campus", "place"), "unknown_scope")
    _require(cfg["imageMode"] in ("approved", "none", "photo"), "unknown_image_mode")
    _keys(cfg["slots"], cfg["periods"])
    last = 0
    for period in cfg["periods"]:
        slot = cfg["slots"][period]
        _require(type(slot) is list and len(slot) == 2, "invalid_slot")
        _int(slot[0], last, 1439)
        _int(slot[1], slot[0] + 1, 1440)
        last = slot[1]
    _keys(cfg["weights"], ["like", "favorite", "lessOil", "recent", "yesterday", "noSpice", "spicy", "pinned"])
    for k, v in cfg["weights"].items():
        lo, hi = (-100, 0) if k in ("recent", "yesterday", "noSpice") else (0, 100)
        _int(v, lo, hi)
    _keys(cfg["flags"], ["showImages", "showNotice", "showReasons"])
    _require(all(type(flag) is bool for flag in cfg["flags"].values()), "invalid_flag")
    _keys(cfg["empty"], ["offline", "pending", "filtered", "exhausted"])
    for text in [*cfg["empty"].values(), cfg["help"], cfg["ingredientHint"]]:
        _text(text, 300)
    if cfg["announcement"] != "":
        _text(cfg["announcement"], 300)
    _require(type(cfg["synonyms"]) is dict and len(cfg["synonyms"]) <= 512, "invalid_synonyms")
    vocabulary = cfg["allergens"] + cfg["tags"] + cfg["categories"] + cfg["cuisines"]
    for word, ref in cfg["synonyms"].items():
        _text(word)
        _require(word not in vocabulary and ref in vocabulary, "invalid_reference")
    ids = set()
    _require(type(cfg["pins"]) is list and len(cfg["pins"]) <= 50, "invalid_pins")
    for pin in cfg["pins"]:
        _keys(pin, ["id", "from", "to"])
        _text(pin["id"], 128)
        _int(pin["from"], 0, 2**40)
        _int(pin["to"], pin["from"] + 1, 2**40)
        _require(pin["id"] not in ids and conn.execute("""SELECT 1 FROM menu_offers o
                 JOIN menu_windows w ON w.id=o.window_id JOIN menu_places p ON p.id=w.place_id
                 WHERE o.id=? AND p.campus=?""", (pin["id"], campus)).fetchone(), "invalid_pin_reference")
        ids.add(pin["id"])


def _audit(conn, actor, campus, action, draft_id=None, version=None):
    conn.execute("INSERT INTO config_audit(stamp,actor,campus,action,draft,version) VALUES(?,?,?,?,?,?)",
                 (now(), actor, campus, action, draft_id, version))


def install(conn):
    """Explicit, idempotent seed step. Serving code never reads the seed."""
    if _sites(conn):
        return
    path = Path(__file__).resolve().parents[1] / "tools/defaults.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    cfg = REVIEW_DEFAULTS | data["configuration"]
    for site in data["campuses"]:
        _text(site)
        _validate(conn, site, cfg)
        conn.execute("INSERT INTO config_sites VALUES(?)", (site,))
        conn.execute("INSERT INTO config_releases VALUES(?,1,0,NULL,NULL,'migration',NULL,?)", (site, _encode(cfg)))
        _audit(conn, "migration", site, "install", version=1)


def operator(conn, token):
    row = conn.execute("SELECT owner FROM sessions WHERE digest=? AND expires>?",
                       (hashlib.sha256(token.encode()).digest(), now())).fetchone()
    if not row:
        raise PermissionError("session_expired")
    return row[0]


def _authorize(conn, actor, site):
    if not conn.execute("""SELECT 1 FROM users u JOIN menu_scopes s ON u.name=s.owner
                            WHERE u.role='maintainer' AND u.name=? AND s.campus=?""", (actor, site)).fetchone():
        raise PermissionError("scope_denied")


def _check(conn, campus, base, patch, starts, ends):
    stamp = now()
    _int(base, 1, 2**62)
    version, old, _ = _release(conn, campus, stamp)
    _require(version == base, "version_conflict")
    before = REVIEW_DEFAULTS | json.loads(old)
    _require(type(patch) is dict and patch and patch.keys() <= before.keys(), "unknown_config_keys")
    after = before | patch
    _validate(conn, campus, after)
    _require(before != after, "no_change")
    if starts is not None:
        _int(starts, stamp, 2**40)
    if ends is not None:
        _int(ends, (starts or stamp) + 1, 2**40)
    _require(not conn.execute("""SELECT 1 FROM config_releases WHERE campus=? AND starts>?
                                AND (ends IS NULL OR ends>starts)""", (campus, stamp)).fetchone(), "pending_interval")
    return before, after


def draft(conn, actor, campus, base, patch, starts=None, ends=None):
    _authorize(conn, actor, campus)
    _check(conn, campus, base, patch, starts, ends)
    cursor = conn.execute("""INSERT INTO config_drafts(actor,campus,base,patch,starts,ends)
                             VALUES(?,?,?,?,?,?)""", (actor, campus, base, _encode(patch), starts, ends))
    _audit(conn, actor, campus, "draft", cursor.lastrowid, base)
    return cursor.lastrowid


def _draft(conn, actor, draft_id):
    row = conn.execute("SELECT actor,campus,base,patch,starts,ends,state FROM config_drafts WHERE id=?",
                       (draft_id,)).fetchone()
    _require(row and row[6] == "draft", "missing_or_closed_draft")
    _authorize(conn, actor, row[1])
    return row


def preview(conn, actor, draft_id):
    author, site, base, patch, start, end, _ = _draft(conn, actor, draft_id)
    before, after = _check(conn, site, base, json.loads(patch), start, end)
    return dict(author=author, campus=site, base=base, starts=start, ends=end,
                diff={k: dict(before=v, after=after[k]) for k, v in before.items() if after[k] != v})


def withdraw(conn, actor, draft_id):
    _, site, base, *_ = _draft(conn, actor, draft_id)
    conn.execute("UPDATE config_drafts SET state='withdrawn' WHERE id=?", (draft_id,))
    _audit(conn, actor, site, "withdraw", draft_id, base)


def _append(conn, site, version, reviewer, draft_id, start, end, payload, action):
    conn.execute("UPDATE config_releases SET ends=? WHERE campus=? AND version=?", (start, site, version))
    new = conn.execute("SELECT MAX(version)+1 FROM config_releases WHERE campus=?", (site,)).fetchone()[0]
    conn.execute("INSERT INTO config_releases VALUES(?,?,?,?,?,?,?,?)",
                 (site, new, start, end, version, reviewer, draft_id, payload))
    _audit(conn, reviewer, site, action, draft_id, new)
    return new


def publish(conn, reviewer, draft_id):
    author, site, base, patch, start, end, _ = _draft(conn, reviewer, draft_id)
    if reviewer == author:
        raise PermissionError("self_review")
    _authorize(conn, author, site)
    before, after = _check(conn, site, base, json.loads(patch), start, end)
    conn.execute("UPDATE config_drafts SET state='published' WHERE id=?", (draft_id,))
    new = _append(conn, site, base, reviewer, draft_id, start or now(), end, _encode(after), "publish")
    if end is not None:
        _append(conn, site, new, reviewer, draft_id, end, None, _encode(before), "schedule_restore")
    return new


def rollback(conn, reviewer, campus, base):
    _authorize(conn, reviewer, campus)
    _int(base, 1, 2**62)
    stamp = now()
    version, payload, previous = _release(conn, campus, stamp)
    _require(version == base, "version_conflict")
    # Cancelling a future release keeps today's values. Rolling back a release
    # that already took effect restores its predecessor and cancels any queued expiry.
    pending = conn.execute("""SELECT a.action FROM config_releases r JOIN config_audit a
                             ON r.campus=a.campus AND r.version=a.version
                             WHERE r.campus=? AND r.starts>? AND (r.ends IS NULL OR r.ends>r.starts)
                             AND a.action IN ('publish','schedule_restore') ORDER BY r.starts LIMIT 1""",
                           (campus, stamp)).fetchone()
    if not pending or pending[0] == "schedule_restore":
        _require(previous, "no_previous_version")
        payload = conn.execute("SELECT payload FROM config_releases WHERE campus=? AND version=?",
                               (campus, previous)).fetchone()[0]
    _validate(conn, campus, json.loads(payload))
    if pending:
        conn.execute("UPDATE config_releases SET ends=starts WHERE campus=? AND starts>?", (campus, stamp))
    return _append(conn, campus, version, reviewer, None, stamp, None, payload, "rollback")


def history(conn, actor, campus):
    _authorize(conn, actor, campus)
    return [dict(zip(("id", "stamp", "actor", "action", "draft", "version", "patch"), row))
            for row in conn.execute("""SELECT a.id,a.stamp,a.actor,a.action,a.draft,a.version,d.patch
                FROM config_audit a LEFT JOIN config_drafts d ON d.id=a.draft WHERE a.campus=? ORDER BY a.id""",
                                     (campus,))]


def provision(conn, actor, reviewer, campus, base):
    """Expand the shared registry without delegating any privilege."""
    _text(campus, 24)
    _int(base, 1, 2**62)
    sites = _sites(conn)
    _require(sites and campus not in sites, "unknown_or_duplicate_site")
    if actor == reviewer:
        raise PermissionError("self_review")
    for site in sites:
        _authorize(conn, actor, site)
        _authorize(conn, reviewer, site)
    stamp = now()
    _require(not conn.execute("""SELECT 1 FROM config_releases WHERE starts>?
                                AND (ends IS NULL OR ends>starts)""", (stamp,)).fetchone(), "pending_interval")
    version, template, _ = _release(conn, sites[0], stamp)
    _require(version == base, "version_conflict")
    cfg = dict(REVIEW_DEFAULTS | json.loads(template), pins=[], announcement="", holidays=[])
    _validate(conn, campus, cfg)
    conn.execute("INSERT INTO config_sites VALUES(?)", (campus,))
    conn.execute("INSERT INTO config_releases VALUES(?,1,?,NULL,NULL,?,NULL,?)",
                 (campus, stamp, reviewer, _encode(cfg)))
    _audit(conn, actor, campus, "request_site", version=1)
    _audit(conn, reviewer, campus, "provision", version=1)
    for site in sites:
        version, payload, _ = _release(conn, site, stamp)
        _append(conn, site, version, reviewer, None, stamp, None, payload, "registry_change")
    return 1


def cli():
    parser = argparse.ArgumentParser(description="Manage CampusBites configuration in an explicitly selected database.")
    parser.add_argument("--db", type=Path, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("show", "history", "draft", "rollback", "provision"):
        command = commands.add_parser(name)
        command.add_argument("campus")
        if name in ("draft", "rollback", "provision"):
            command.add_argument("base", type=int)
        if name == "draft":
            command.add_argument("patch", type=Path)
            command.add_argument("--starts", type=int)
            command.add_argument("--ends", type=int)
    for name in ("preview", "withdraw", "publish"):
        commands.add_parser(name).add_argument("id", type=int)
    args = parser.parse_args()
    token = getpass.getpass("Maintainer session token: ")
    if args.action == "provision":
        second = getpass.getpass("Second maintainer session token: ")
    with closing(sqlite3.connect(args.db.resolve(strict=True).as_uri()+"?mode=rw", uri=True)) as conn, conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        actor = operator(conn, token)
        if args.action == "show":
            _authorize(conn, actor, args.campus)
            result = get(conn, args.campus)
        elif args.action == "provision":
            result = provision(conn, actor, operator(conn, second), args.campus, args.base)
        elif args.action == "history":
            result = history(conn, actor, args.campus)
        elif args.action == "draft":
            data = json.loads(args.patch.read_text(encoding="utf-8-sig"))
            result = draft(conn, actor, args.campus, args.base, data, args.starts, args.ends)
        elif args.action == "rollback":
            result = rollback(conn, actor, args.campus, args.base)
        else:
            result = {"preview": preview, "publish": publish, "withdraw": withdraw}[args.action](conn, actor, args.id)
    print(_encode(result))


if __name__ == "__main__":
    cli()
