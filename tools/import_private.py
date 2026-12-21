"""Offline private migration for an explicit, already initialized database."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import legacy
import ledger


def run(db, publish=False, excluded_uids=()):
    source = Path(db).resolve(strict=True).as_uri()
    # Preview runs on an in-memory copy. Neither schema nor private rows on the source change.
    with closing(sqlite3.connect(source+"?mode=rw", uri=True) if publish
                 else sqlite3.connect(":memory:")) as conn, conn:
        if not publish:
            with closing(sqlite3.connect(source+"?mode=ro", uri=True)) as old:
                old.backup(conn)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript("BEGIN IMMEDIATE;\n" + legacy.SCHEMA + ledger.SCHEMA)
        result = legacy.migrate(conn, excluded_uids=excluded_uids)
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Private migration failed foreign key verification")
        return dict(result, preview=not publish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--excluded-uids", type=Path, help="Private JSON array of known test UIDs")
    parser.add_argument("--publish", action="store_true", help="Commit changes instead of previewing them")
    options = parser.parse_args()
    try:
        identities = (json.loads(options.excluded_uids.read_text(encoding="utf-8-sig"))
                      if options.excluded_uids else [])
        if type(identities) is not list or not all(type(i) is str and i.strip() for i in identities):
            raise ValueError()
        print(json.dumps(run(options.db, options.publish, set(identities)), sort_keys=True))
    except (ValueError, OSError, sqlite3.Error, RuntimeError):
        parser.error("Migration aborted. Check database schema, permissions and exclusion file.")
