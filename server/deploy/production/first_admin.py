"""Once only, as the service user, from a reviewed release. Password via stdin."""
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, "/opt/campus-bites/current/server")
import server

def provision(db, name, password):
    with closing(server.connect(db)) as c, c:
        c.execute("BEGIN IMMEDIATE")
        if (c.execute("SELECT 1 FROM admin_operators").fetchone() or
                c.execute("SELECT 1 FROM users WHERE role='maintainer'").fetchone()):
            raise RuntimeError("Existing management identity. No changes made.")
        if set(server.policy.get(c)["campuses"]) != {"粤海", "丽湖"}:
            raise RuntimeError("Unexpected campus list")
        server.create_user(c, name, password, "maintainer", campus="粤海")
        c.execute("INSERT INTO menu_scopes VALUES(?,?)", (name, "丽湖"))
        c.execute("INSERT INTO admin_operators SELECT uid FROM users WHERE name=?", (name,))
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Integrity check failed")

if __name__ == "__main__":
    db = Path("/var/lib/campus-bites/sync.sqlite3").resolve(strict=True)
    provision(db, sys.stdin.readline().strip(), sys.stdin.readline().strip())
    print("One operator created. Two campus scopes.")
