"""Explicit v1 Personal migration. No startup, network, file or console side effects."""
from collections import Counter
from datetime import date
from decimal import Decimal
import hashlib
import json
import uuid

if __package__:
    from . import ledger, policy
else:
    import ledger
    import policy

SCHEMA = """
CREATE TABLE IF NOT EXISTS legacy_imports(
    uid TEXT PRIMARY KEY REFERENCES users(uid), source_revision INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('imported','deleted','protected','quarantined')),
    stamp INTEGER NOT NULL, reasons TEXT NOT NULL
);
"""
# Frozen identifiers, not guesses based on a dish name or username.
EXAMPLES = frozenset({"01","02","03","04","05","06","07"})
FIELDS = {"version", "profile", "favorites", "blocked", "meals", "history"}


class Reject(Exception):
    """Only fixed codes can enter the audit counters."""


def migrated(conn, uid):
    # A restored marker by itself is not proof that the imported ledger survived.
    return conn.execute("""SELECT 1 FROM legacy_imports i JOIN ledger_heads h ON h.uid=i.uid
        WHERE i.uid=? AND typeof(h.revision)='integer' AND typeof(i.source_revision)='integer'
        AND i.source_revision BETWEEN 0 AND 9223372036854775806
        AND h.revision>0 AND (i.status='protected' OR
        (i.status IN ('imported','deleted') AND h.revision>=i.source_revision))""",
        (uid,)).fetchone() is not None


def _check(valid, code="invalid"):
    if not valid:
        raise Reject(code)


def _text(value, limit, empty=True):
    _check(isinstance(value, str) and len(value) <= limit and (empty or value.strip())
           and (not value or value.isprintable()))
    return value


def _object(pairs):
    item = dict(pairs)
    _check(len(item) == len(pairs), "duplicate_key")
    return item


def _parse(raw):
    _check(type(raw) is str and len(raw) <= 2*1024*1024, "invalid_envelope")
    try:
        data = json.loads(raw, object_pairs_hook=_object, parse_float=Decimal,
                          parse_constant=lambda _: _check(False, "invalid_number"))
    except (ValueError, RecursionError, ArithmeticError):
        raise Reject("invalid_json") from None
    _check(type(data) is dict and data.keys() == FIELDS and type(data["version"]) is int
           and data["version"] == 1 and type(data["profile"]) is dict
           and all(type(data[k]) is list for k in ("favorites","blocked","meals","history"))
           and len(data["history"]) <= 60, "invalid_envelope")
    return data


def _profile(values, cfg):
    defaults = dict(campus="粤海", place="", budget=None, likes=[], avoids=[], spice="")
    _check(values.keys() <= defaults.keys(), "invalid_profile")
    profile = defaults | values
    _text(profile["place"],120)
    budget = profile["budget"]
    _check(budget is None or (type(budget) is int and 1 <= budget <= 500), "bad_budget")
    _check(profile["spice"] in ["", *cfg["spice"]], "unsupported_spice")
    for key, rule in (("likes","tastes"), ("avoids","allergens")):
        labels = profile[key]
        _check(type(labels) is list and all(x in cfg[rule] for x in labels)
               and len(labels) == len(set(labels)), "unknown_preference")
    return profile


def _date_and_period(entry, cfg):
    _check(entry.get("period") in cfg["periods"], "invalid_period")
    value = _text(entry.get("day"), 10, False)
    try:
        _check(date.fromisoformat(value).isoformat() == value, "invalid_day")
    except ValueError:
        raise Reject("invalid_day") from None


def _canonical(offer, mapping):
    _text(offer, 128, False)
    _check(offer not in EXAMPLES, "example")
    _check(offer in mapping, "orphan")
    return mapping[offer]


def _meal(entry, cfg, mapping, repeated):
    base = dict(offer="", location="", price=None, rating="", note="", action="", comment="", source="手动录入")
    required = {"id","name","day","period","at"}
    _check(type(entry) is dict and required <= entry.keys() <= required | base.keys())
    row = base | entry
    for key, limit in (("id",128), ("name",100), ("source",120), ("location",256), ("comment",120)):
        _text(row[key], limit, key in ("location","comment"))
    _check(row["id"] not in repeated, "duplicate_meal")
    _check(type(row["at"]) is int and 0 <= row["at"] < 2**63)
    _date_and_period(row, cfg)
    _check(row["source"] not in ("教学样例","示例","demo"), "example")
    _check(row["source"] in ("手动录入","公开目录"))
    _text(row["offer"],128)
    if row["offer"]:
        row["offer"] = _canonical(row["offer"], mapping)
    else:
        _check(row["source"] == "手动录入", "orphan")
        _check(row["action"] != "只避开这道菜", "orphan")
    for key, rule in (("rating","ratings"), ("action","actions"), ("note","notes")):
        _check(row[key] in ["", *cfg[rule]], "invalid_feedback")
    price = row.pop("price")
    cents = None
    if price is not None:
        _check(type(price) in (int, Decimal) and 0 <= price <= 10000, "invalid_price")
        try:
            cents = int(price*100)
            _check(Decimal(cents) / 100 == price, "invalid_price")
        except ArithmeticError:
            raise Reject("invalid_price") from None
    # 0.4 Meal did not store specification or category. Today's menu cannot fill those historical fields.
    return dict(row, priceCents=cents, spec="", category="")


def _history(entry, cfg, mapping, sequence):
    _check(type(entry) is dict and {"day","period","ids"} <= entry.keys() <= {"day","period","ids","chosen"})
    _date_and_period(entry, cfg)
    ids = entry["ids"]
    _check(type(ids) is list and 1 <= len(ids) <= 3)
    canonical = [_canonical(k, mapping) for k in ids]
    _check(len(canonical) == len(set(canonical)), "duplicate_history_id")
    chosen = _text(entry.get("chosen", ""),128)
    _check(not chosen or chosen in ids, "invalid_choice")
    return dict(day=entry["day"], period=entry["period"], ids=canonical,
                chosen=mapping[chosen] if chosen else "", at=0,
                id=str(uuid.uuid5(uuid.NAMESPACE_OID, f"legacy-history-{sequence}")))


def _normalize(conn, raw, revision, mapping, reasons):
    data = _parse(raw)
    campus = data["profile"].get("campus", "粤海")
    _check(campus in policy.get(conn)["campuses"], "unknown_campus")
    cfg = policy.get(conn, campus)
    state = dict(revision=revision, profile=_profile(data["profile"], cfg))
    for key in ("favorites","blocked"):
        marks = set()
        for value in data[key]:
            try:
                uid = _canonical(value, mapping)
                _check(uid not in marks, "duplicate_mark")
                marks.add(uid)
            except Reject as problem:
                reasons[str(problem)] += 1
        state[key] = sorted(marks)
    counts = Counter(x["id"] for x in data["meals"] if type(x) is dict and type(x.get("id")) is str)
    repeated = {k for k,n in counts.items() if n > 1}
    for key in ("meals","history"):
        state[key] = []
        for index, entry in enumerate(data[key]):
            try:
                value = (_meal(entry, cfg, mapping, repeated) if key == "meals"
                         else _history(entry, cfg, mapping, index))
                state[key].append(value)
            except Reject as problem:
                reasons[str(problem)] += 1
    return state


def _source(conn, uid, raw, revision):
    _check(type(revision) is int and 0 <= revision < 2**63-1, "invalid_revision")
    # A torn restore can expose an old snapshot alongside a newer delete receipt.
    # The v1 owner FK is resolved solely through the current row's immutable UID.
    receipts = conn.execute("""SELECT DISTINCT r.digest,r.revision FROM receipts r
        JOIN users u ON u.name=r.owner WHERE u.uid=? AND
        r.revision=(SELECT MAX(revision) FROM receipts WHERE owner=u.name)""", (uid,)).fetchall()
    if receipts:
        latest = receipts[0][1]
        _check(type(latest) is int and 0 < latest < 2**63-1, "receipt_conflict")
        cleared = hashlib.sha256(json.dumps(["DELETE", latest-1, None]).encode()).digest()
        # A verified delete wins ties. A newer snapshot with no corresponding
        # write receipt is not a trustworthy replacement for deleted data.
        if latest >= revision and any(row[0] == cleared for row in receipts):
            return None, latest
        _check(latest == revision and len(receipts) == 1 and type(raw) is str, "receipt_conflict")
        saved = hashlib.sha256(json.dumps(["PUT", latest-1, raw]).encode()).digest()
        _check(receipts[0][0] == saved, "receipt_conflict")
    _check(raw is None or revision > 0, "invalid_revision")
    return raw, revision


def migrate(conn, *, excluded_uids=()):
    """One transaction per operator invocation. Never log account identifiers or snapshot values."""
    if not conn.in_transaction:
        raise RuntimeError("BEGIN IMMEDIATE required")
    mapping = dict(conn.execute("SELECT legacy,offer_id FROM menu_ids"))
    if not mapping or not policy.get(conn)["campuses"]:
        raise RuntimeError("Migrate and validate catalog and policy before private data")
    accepted = dict(favorites=0, blocked=0, history=0, meals=0)
    report = dict(imported=0, deleted=0, replayed=0, protected=0, quarantined=0, scanned=0)
    reasons = Counter()
    for uid, revision, raw, done in conn.execute("""SELECT u.uid,u.revision,u.snapshot,i.status
        FROM users u LEFT JOIN legacy_imports i ON i.uid=u.uid
        WHERE u.snapshot IS NOT NULL OR u.revision<>0 OR i.uid IS NOT NULL OR
        EXISTS(SELECT 1 FROM receipts WHERE owner=u.name) ORDER BY u.uid"""):
        report["scanned"] += 1
        if done:
            if done != "quarantined" and not migrated(conn, uid):
                raise RuntimeError("Incomplete private ledger after restore")
            report["replayed"] += 1
            continue
        local = Counter()
        try:
            _text(uid, 128, False)
            _check(uid not in excluded_uids, "excluded_identity")
            raw, revision = _source(conn, uid, raw, revision)
            if ledger.revision(conn, uid):
                status = "protected"
            else:
                if raw is None:
                    state = dict(revision=revision, profile=dict(campus="", place="", budget=None,
                                 likes=[], avoids=[], spice=""),
                                 favorites=[], blocked=[], meals=[], history=[])
                    status = "deleted"
                else:
                    state = _normalize(conn, raw, revision, mapping, local)
                    status = "imported"
                if not ledger.import_legacy(conn, uid, state):
                    status = "protected"
                else:
                    state["meals"].sort(key=lambda row: row["at"], reverse=True)
                    if ledger.state(conn, uid) != state:
                        raise RuntimeError("Private migration readback failed")
                    for key in accepted:
                        accepted[key] += len(state[key])
        except Reject as problem:
            local[str(problem)] += 1
            status = "quarantined"
        conn.execute("INSERT INTO legacy_imports VALUES(?,?,?,?,?)",
                     (uid, revision if type(revision) is int else -1, status, policy.now(), json.dumps(local)))
        report[status] += 1
        reasons.update(local)
    return dict(report, reasons=dict(reasons), accepted=accepted)
