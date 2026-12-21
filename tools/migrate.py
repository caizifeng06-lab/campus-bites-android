"""Controlled, offline one-time import. Never run by WSGI or application startup."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from decimal import Decimal
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import catalog_store as store

PIN = "1beef199e448b22560f57f55f451a0be9cc72ec7"
FILES = (
    ("szu", "校内", "36d25e873e61a365834ce4d8f28bc9913ac16fb3a524d74b771482dbc0370ee4"),
    ("nearby", "周边", "444ce3e061d43ad803ceb6ee8964d2b2d72383defae7f9928ca8d5e370a79faa"),
)


@lru_cache(maxsize=2)
def blob(name, expected):
    source = f"{PIN}:app/src/main/assets/{name}.json"
    data = subprocess.check_output(["git", "show", source], cwd=ROOT)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Source digest mismatch: {source}")
    return data


def rows():
    result = []
    for name, kind, expected in FILES:
        for row in json.loads(blob(name, expected)):
            # Exactly the Java nameUUIDFromBytes contract from 0.4. Never used for new offers.
            price = "null" if row["price"] is None else str(float(row["price"]))
            key = "|".join([kind, row["campus"], row["place"], row["stall"], row["name"],
                            row["spec"], row["url"], price])
            uid = uuid.UUID(bytes=hashlib.md5(key.encode(), usedforsecurity=False).digest(), version=3)
            result.append(dict(row, id=str(uid), kind=kind, status="待核实"))
    if (len({r["id"] for r in result}) != 545 or
            Counter(r["kind"] for r in result) != {"校内": 325, "周边": 220}):
        raise ValueError("Legacy inventory mismatch")
    return result


def cents(price):
    if price is None:
        return None
    if type(price) not in (int, float):
        raise ValueError("Invalid price")
    amount = Decimal(str(price)) * 100
    if not amount.is_finite() or amount < 0 or amount != int(amount):
        raise ValueError("Invalid cents")
    return int(amount)


def load(conn, rows):
    """Caller owns transaction. Prefer known IDs over structural alias matches.

    Every old ID has an immutable source observation. An already imported ID
    can never overwrite a newer reference. A new ID may replace the reference
    only when its exact offer is unique and no human edits/checks exist.
    """
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Empty or duplicate source IDs")
    offers = {r["id"]: r for r in conn.execute("SELECT * FROM menu_offers")}
    ids = dict(conn.execute("SELECT legacy,offer_id FROM menu_ids"))
    retired = set(dict(conn.execute("SELECT offer_id,version FROM menu_retired")))
    checked = {r[0] for r in conn.execute("SELECT DISTINCT offer_id FROM menu_checks")}
    previous = dict(conn.execute("SELECT legacy,raw FROM menu_sources"))
    # A historical observation may have been archived while a human revision
    # was already in force. Only a source that actually matches the current
    # canonical seed can grant an automatic update on a subsequent import.
    source_version = {}
    for legacy, raw, version, auto in conn.execute("SELECT legacy,raw,imported_version,auto FROM menu_sources"):
        target = ids[legacy]
        source_version.setdefault(target, -1)
        if auto and dict(json.loads(raw), id=target) == json.loads(offers[target]["seed"]):
            source_version[target] = max(version, source_version[target])
    index = defaultdict(list)
    for k, row in offers.items():
        index[row["window_id"], row["dish_id"], row["spec"]].append(k)
    protected = set()
    aliases = []
    pending = []
    batch = {}
    seen = set()
    for row in rows:
        uid = row["id"]
        cents(row["price"])
        if uid in previous and json.loads(previous[uid]) != row:
            raise ValueError(f"Source ID reused with different content: {uid}")
        _, window, dish = store.keys(row)
        key = window, dish, row["spec"]
        target = ids.get(uid)
        if target is None:
            matches = index[key]
            if len(matches) > 1 or key in batch:
                raise ValueError(f"Ambiguous offer {uid}: {matches or [batch[key]]}")
            batch[key] = uid
            if not matches:
                pending.append(row)
                continue
            target = matches[0]
            aliases.append((uid, target))
        seen.add(target)
        current = offers[target]
        if (target in retired or target in checked or
                current["revision"] > source_version.get(target, 0) or
                (uid in ids and dict(row, id=target) != json.loads(current["seed"]))):
            protected.add(target)
        elif uid not in ids:
            pending.append(row)

    conn.executemany("INSERT INTO menu_ids VALUES (?,?)", aliases)
    version = store.import_seeds(conn, pending)
    bindings = dict(conn.execute("SELECT legacy,offer_id FROM menu_ids"))
    for r in rows:
        if r["id"] not in previous:
            conn.execute("""INSERT INTO menu_sources
                (legacy,kind,source,url,source_date,currency,cents,raw,imported_version,auto)
                VALUES (?,?,?,?,?,'CNY',?,?,?,?)""",
                (r["id"], r["kind"], r["source"], r["url"], r.get("date") or None,
                 cents(r["price"]), store.dump(r), version, int(bindings[r["id"]] not in protected)))
    count = conn.execute("SELECT COUNT(*) FROM menu_offers").fetchone()[0]
    if (any(r["id"] not in bindings for r in rows) or
            len(bindings) != len(ids) + len(aliases) + count - len(offers) or
            conn.execute("PRAGMA foreign_key_check").fetchone()):
        raise ValueError("Offer/alias reconciliation failed")
    return dict(total=len(rows), added=count-len(offers), aliases=len(aliases),
                retired=len(seen & retired), protected=len(protected), version=version)


def reconcile(conn, source):
    import media
    result = []
    for row in source:
        uid = row["id"]
        item = conn.execute("""SELECT o.seed, o.id, o.spec, p.campus, p.name AS place, w.stall,
            d.name, d.category, s.raw, s.cents, t.version AS retired, w.state, w.epoch
            FROM menu_sources s JOIN menu_ids i USING(legacy) JOIN menu_offers o ON i.offer_id=o.id
            JOIN menu_windows w ON w.id=o.window_id JOIN menu_places p ON p.id=w.place_id
            JOIN menu_dishes d ON d.id=o.dish_id LEFT JOIN menu_retired t ON o.id=t.offer_id
            WHERE s.legacy=?""", (uid,)).fetchone()
        if not item or json.loads(item["raw"]) != row or item["cents"] != cents(row["price"]):
            raise ValueError(f"Unreconciled source row {uid}")
        offer = item["id"]
        target = json.loads(item["seed"])
        if target["id"] != offer:
            raise ValueError(f"Bad canonical ID {uid}")
        target.update({key: item[key] for key in ("spec","campus","place","stall","name","category")})
        checks = [dict(c) for c in conn.execute("""SELECT day,period,status,cents,epoch,verified_at
            FROM menu_checks WHERE offer_id=? ORDER BY day,period""", (offer,))]
        inventory = media.inventory(conn, offer)
        public = media.lookup(conn, offer)
        delta = [k for k in sorted(row.keys() | target.keys()) if row.get(k) != target.get(k)]
        notes = []
        if offer != uid:
            notes.append("旧编号映射到稳定供给")
        if delta:
            notes.append("保留目标已有字段 " + ",".join(delta))
        if item["retired"] is not None:
            notes.append(f"保留删除版本 {item['retired']}")
        if item["state"]:
            notes.append("保留窗口状态 " + item["state"])
        if checks:
            notes.append("核实记录独立保留")
        if public and inventory["status"] != "approved":
            raise ValueError(f"Unapproved public image {offer}")
        known = row["kind"] == "校内" and bool(item["stall"]) and not store.AMBIGUOUS.search(item["stall"])
        result.append(dict(legacy_id=uid, offer_id=offer, kind=row["kind"], source=row["source"],
                           source_date=row.get("date") or "", old_fields=store.dump(row),
                           target_fields=store.dump(target), price_cents=item["cents"],
                           window_known=int(known), checks=store.dump(checks),
                           media=store.dump(dict(inventory, published=bool(public))),
                           difference="；".join(notes) or "一致",
                           decision="保留现状并归档来源" if notes else "参考资料，待核实"))
    return result


def _apply(db, out, preview):
    import import_media
    import policy
    import server
    source = rows()
    server.initialize(db)
    with closing(server.connect(db)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        store.migrate_epochs(conn)
        stats = load(conn, source)
        policy.install(conn)
        stats.update(preview=preview, media=import_media.load(conn, source))
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Foreign key error after importing dependencies")
        if out is not None:
            report = reconcile(conn, source)
            if stats["added"] == len(report) and any(r["old_fields"] != r["target_fields"] for r in report):
                raise ValueError("Fresh import changed a source field")
            folder = Path(out)
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / "reconciliation.csv").open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=list(report[0]))
                writer.writeheader()
                writer.writerows(report)
    return stats


def run(db, out=None, preview=False):
    db = Path(db).resolve()
    if out is not None and db == (Path(out) / "reconciliation.csv").resolve():
        raise ValueError("Database and report must be different files")
    if not preview:
        return _apply(db, out, False)
    # Preview executes all writes on a disposable SQLite snapshot. WAL-aware,
    # no DDL, writes or newly created database file at the requested path.
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "preview.sqlite"
        if db.exists():
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as original, \
                    closing(sqlite3.connect(copy)) as dest:
                original.backup(dest)
        return _apply(copy, out, True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, required=True, help="explicit isolated SQLite database path")
    cli.add_argument("--out", type=Path, required=True, help="directory for reconciliation.csv")
    cli.add_argument("--preview", action="store_true", help="use a temporary snapshot, leave target untouched")
    args = cli.parse_args()
    print(json.dumps(run(args.db, args.out, args.preview), ensure_ascii=False))
