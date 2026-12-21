"""Authenticated, revisioned venue corrections. Caller owns BEGIN IMMEDIATE."""
import argparse
from contextlib import closing
import getpass
import json
from pathlib import Path
import sqlite3

if __package__:
    from . import catalog_store as store, policy
else:
    import catalog_store as store
    import policy

SCHEMA = """
CREATE TABLE IF NOT EXISTS venue_details(
    offer_id TEXT PRIMARY KEY REFERENCES menu_offers,
    floor TEXT NOT NULL, audience TEXT NOT NULL, aliases TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS venue_audit(
    version INTEGER PRIMARY KEY, offer_id TEXT NOT NULL REFERENCES menu_offers,
    actor TEXT NOT NULL, stamp INTEGER NOT NULL, reason TEXT NOT NULL,
    before TEXT NOT NULL, after TEXT NOT NULL, affected TEXT NOT NULL,
    rollback_of INTEGER REFERENCES venue_audit(version)
);
CREATE INDEX IF NOT EXISTS venue_target ON venue_audit(offer_id,version);
"""


def decorate(conn, item):
    """Do not infer a shared window from a floor, an address, or absent data."""
    item.update(floor="", audience="", aliases=[], placeId=None)
    try:
        row = conn.execute("""SELECT w.place_id,d.floor,d.audience,d.aliases FROM menu_offers o
            JOIN menu_windows w ON o.window_id=w.id LEFT JOIN venue_details d ON d.offer_id=o.id
            WHERE o.id=?""", (item["id"],)).fetchone()
    except sqlite3.OperationalError as exc:
        # Legacy schema inspection only. Surface other DB errors instead of hiding them.
        if str(exc) not in ("no such table: menu_offers", "no such table: venue_details"):
            raise
        return item
    if row:
        item.update(placeId=row[0], floor=row[1] or "", audience=row[2] or "",
                    aliases=json.loads(row[3] or "[]"))
    return item


def _places(conn, campus, kind):
    return conn.execute("""SELECT DISTINCT p.id,p.name FROM menu_places p
        JOIN menu_windows w ON w.place_id=p.id JOIN menu_offers o ON o.window_id=w.id
        WHERE p.campus=? AND json_extract(o.seed,'$.kind')=?""", (campus, kind))


def _windows(conn, place):
    return conn.execute("SELECT id,stall FROM menu_windows WHERE place_id=?", (place,))


def _resolve(rows, value, proposed):
    key = store.normalized(value)
    matches = [uid for uid, name in rows if store.normalized(name) == key]
    if len(matches) > 1 or (not matches and any(uid == proposed for uid, _ in rows)):
        raise store.Problem(409, "ambiguous_or_reserved_name")
    return matches[0] if matches else proposed


def keys(conn, item):
    """Resolve a new offer against today's names, without remapping historical identifiers."""
    place, _, dish = store.keys(item)
    place = _resolve(list(_places(conn, item["campus"], item.get("kind", "校内"))), item["place"], place)
    stall = item["stall"]
    window = _resolve(list(_windows(conn, place)), stall, store.identity(place, stall))
    return place, window, dish


def _context(conn, token, offer_id):
    actor = policy.operator(conn, token)
    row = conn.execute("""SELECT p.campus,p.id,p.name,w.id,w.stall,json_extract(o.seed,'$.kind')
        FROM menu_offers o JOIN menu_windows w ON o.window_id=w.id
        JOIN menu_places p ON w.place_id=p.id WHERE o.id=?""", (offer_id,)).fetchone()
    if not row:
        raise store.Problem(404, "unknown_offer")
    campus, pid, place, wid, stall, kind = row
    policy._authorize(conn, actor, campus)
    item = decorate(conn, dict(id=offer_id, place=place, stall=stall, campus=campus, kind=kind))
    return actor, item, wid


def history(conn, token, offer_id):
    _context(conn, token, offer_id)
    entries = []
    for row in conn.execute("""SELECT * FROM venue_audit WHERE offer_id=? ORDER BY version DESC""",
                            (offer_id,)):
        entry = dict(row)
        for name in ("before", "after", "affected"):
            entry[name] = json.loads(entry[name])
        entries.append(entry)
    return entries


def _text(value, length, optional=False):
    text = store.field(value, length, optional)
    if any(c in text for c in "<>"):
        raise store.Problem(400, "bad_venue")
    return text


def _validate(conn, item, wid, patch):
    if type(patch) is not dict or not patch or patch.keys() - {"place","stall","floor","audience","aliases"}:
        raise store.Problem(400, "bad_venue_fields")
    clean = {}
    for key, value in patch.items():
        if key == "aliases":
            if not isinstance(value, list) or len(value) > 10:
                raise store.Problem(400, "bad_aliases")
            value = [_text(v, 80) for v in value]
            if len(set(map(store.normalized, value))) != len(value):
                raise store.Problem(400, "bad_aliases")
        else:
            value = _text(value, 100 if key == "stall" else 80, key in ("floor","audience"))
        if value != item[key]:
            clean[key] = value
    if not clean:
        raise store.Problem(409, "unchanged_venue")
    pid = item["placeId"]
    if "place" in clean:
        places = list(_places(conn, item["campus"], item["kind"]))
        if _resolve(places, clean["place"], "") not in ("", pid):
            raise store.Problem(409, "duplicate_place")
    if "stall" in clean:
        if (item["kind"] != "校内" or not item["stall"].strip() or
                any(store.AMBIGUOUS.search(s) for s in (item["stall"], clean["stall"]))):
            raise store.Problem(400, "ambiguous_window")
        if _resolve(list(_windows(conn, pid)), clean["stall"], "") not in ("", wid):
            raise store.Problem(409, "duplicate_window")
    return clean


def change(conn, token, offer_id, base, patch, reason, *, preview=False, rollback=None):
    if not conn.in_transaction:
        raise RuntimeError("BEGIN IMMEDIATE required")
    actor, item, wid = _context(conn, token, offer_id)
    if type(base) is not int or base != store.current(conn):
        raise store.Problem(409, "stale_catalog", catalog_version=store.current(conn))
    reason = _text(reason, 200)
    if rollback is not None:
        if type(rollback) is not int or patch:
            raise store.Problem(400, "bad_rollback")
        prior = conn.execute("SELECT before,after FROM venue_audit WHERE offer_id=? AND version=?",
                             (offer_id, rollback)).fetchone()
        if not prior or any(item[k] != v for k,v in json.loads(prior[1]).items()):
            raise store.Problem(409, "venue_has_changed")
        patch = json.loads(prior[0])
    changes = _validate(conn, item, wid, patch)
    previous = {k:item[k] for k in changes}
    affected = [offer_id]
    if "place" in changes:
        affected = [r[0] for r in conn.execute("""SELECT o.id FROM menu_offers o
            JOIN menu_windows w ON o.window_id=w.id WHERE w.place_id=? ORDER BY o.id""", (item["placeId"],))]
    elif "stall" in changes:
        affected = [r[0] for r in conn.execute("SELECT id FROM menu_offers WHERE window_id=? ORDER BY id", (wid,))]
    info = dict(version=base+1, actor=actor, offer_id=offer_id, before=previous, after=changes,
                affected=affected, rollback_of=rollback, reason=reason, preview=preview)
    if preview:
        return info
    version = store.bump(conn)
    if "place" in changes:
        conn.execute("UPDATE menu_places SET name=? WHERE id=?", (changes["place"], item["placeId"]))
    if "stall" in changes:
        conn.execute("UPDATE menu_windows SET stall=? WHERE id=?", (changes["stall"], wid))
    if changes.keys() & {"floor","audience","aliases"}:
        final = item | changes
        conn.execute("""INSERT INTO venue_details VALUES(?,?,?,?) ON CONFLICT(offer_id)
            DO UPDATE SET floor=excluded.floor,audience=excluded.audience,aliases=excluded.aliases""",
                     (offer_id, final["floor"], final["audience"], store.dump(final["aliases"])))
    conn.executemany("UPDATE menu_offers SET revision=? WHERE id=?", ((version,uid) for uid in affected))
    conn.execute("INSERT INTO venue_audit VALUES(?,?,?,?,?,?,?,?,?)",
                 (version,offer_id,actor,policy.now(),reason,store.dump(previous),
                  store.dump(changes),store.dump(affected),rollback))
    return info


def cli():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--db", type=Path, required=True)
    args.add_argument("--offer", required=True)
    args.add_argument("--base", type=int)
    args.add_argument("--reason")
    args.add_argument("--publish", action="store_true", help="Default is a read-only preview")
    command = args.add_mutually_exclusive_group(required=True)
    command.add_argument("--patch", type=Path)
    command.add_argument("--rollback", type=int)
    command.add_argument("--history", action="store_true")
    opt = args.parse_args()
    token = getpass.getpass("Maintainer session token: ")
    with closing(sqlite3.connect(opt.db.resolve(strict=True).as_uri()+"?mode=rw", uri=True)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            if opt.history:
                result = history(conn, token, opt.offer)
            else:
                patch = json.loads(opt.patch.read_text(encoding="utf-8-sig")) if opt.patch else {}
                result = change(conn, token, opt.offer, opt.base, patch, opt.reason,
                                preview=not opt.publish, rollback=opt.rollback)
        except (PermissionError, store.Problem, ValueError) as exc:
            args.error(str(exc))
        payload = dict(catalog_version=store.current(conn), result=result)
    print(store.dump(payload))


if __name__ == "__main__":
    cli()
