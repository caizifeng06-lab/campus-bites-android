"""Read a live audit snapshot and print a compensating price proposal. No writes."""
import argparse
from contextlib import closing
from getpass import getpass
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import catalog_store as store
import policy


def read(db, token, change_id, proof):
    """Use a single read-only snapshot, rechecking the actor's current campus grant."""
    key = store.identifier(change_id)
    proof = store.field(proof, 100)
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        row = conn.execute("""SELECT c.record,c.version,c.campus,c.epoch
            FROM sessions s JOIN users u ON s.owner=u.name
            JOIN menu_scopes a ON a.owner=u.name JOIN menu_changes c ON a.campus=c.campus
            WHERE s.digest=? AND s.expires>? AND u.role='maintainer' AND c.id=?
            AND c.reviewer IS NOT NULL AND c.version IS NOT NULL""",
            (hashlib.sha256(token.encode()).digest(), int(time.time()), key)).fetchone()
        if not row:
            raise store.Problem(403, "no_authorized_approval")
        audit = json.loads(row["record"])
        old, after = audit.get("old"), audit.get("item")
        if (audit.get("id") != key or audit.get("result") != "已采纳" or audit.get("operation") != "价格变更"
                or not old or not after or old.get("price") is None or old["price"] == after.get("price")
                or old.get("status") != "供应" or after.get("status") != "供应"
                or after.get("revision") != row["version"] or after.get("campus") != row["campus"]
                or any(old.get(k) != after.get(k) for k in ("id","campus","checked","period","epoch"))
                or old.get("epoch") != row["epoch"]):
            raise store.Problem(409, "no_reversible_price")
        for item in (old, after):
            if not policy.active(conn, row["campus"], item["checked"], item["period"], item["verifiedAt"]):
                raise store.Problem(409, "expired_evidence")
        current, epoch = store.target(conn, "价格变更", after)
        if (epoch != row["epoch"] or any(current.get(k) != after.get(k) for k in
                ("status","price","tags","knownFree","verifiedAt","period","checked")) or
                not conn.execute("""SELECT 1 FROM menu_checks
                    WHERE offer_id=? AND day=? AND period=? AND epoch=? AND evidence_id=?""",
                    (after["id"], after["checked"], after["period"], epoch, key)).fetchone()):
            raise store.Problem(409, "superseded_evidence")
        # Restore the old price alone. Keep the latest ingredient evidence.
        item = {k:current[k] for k in ("id","campus","kind","name","place","stall","spec","checked",
                                     "period","revision","tags","knownFree")}
        item["price"] = old["price"]
        store.from_request(conn, "价格变更", item)
        return dict(id=str(uuid.uuid4()), operation="价格变更", item=item, proof=f"回退 {key} · {proof}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, required=True)
    cli.add_argument("--change", required=True, help="Approved price change UUID")
    cli.add_argument("--proof", required=True, help="Current price verification, at most 100 characters")
    args = cli.parse_args()
    try:
        draft = read(args.db, getpass("Maintainer session token: "), args.change, args.proof)
    except (store.Problem, sqlite3.Error, ValueError) as exc:
        cli.error(str(exc))
    print(json.dumps(draft, ensure_ascii=False))
