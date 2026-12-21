"""Loopback-only console fixture. No user-supplied DB or production endpoint."""
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))

import policy
import server
from test_support import NOON, migrate
from test_ranking import seed


def run():
    with tempfile.TemporaryDirectory(prefix="campus-console-") as folder, patch.object(policy, "now", return_value=NOON):
        db = Path(folder) / "lab.sqlite3"
        # Migrate only pinned public repository fixtures into this fresh temporary file.
        migrate.run(db)
        with closing(server.connect(db)) as conn, conn:
            seed(conn)
            # Only ephemeral identities, never shipped to the static site.
            for name, scope in (("review_a", "粤海"), ("review_b", "粤海"), ("review_c", "丽湖"), ("learner", None)):
                server.create_user(conn, name, "local-demo-only", "maintainer" if scope else "student", campus=scope)
        with server.service(db, 18765) as httpd:
            print("CampusBites test service on 127.0.0.1:18765", flush=True)
            httpd.serve_forever()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
