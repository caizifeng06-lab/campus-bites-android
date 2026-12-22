"""Synthetic identities and an explicit test-only clock, never loaded by WSGI."""
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import migrate
import policy
import server

NOON = int(datetime(2026, 12, 21, 12, tzinfo=timezone(timedelta(hours=8))).timestamp())


def fixture(case, db=None):
    if db is None:
        folder = tempfile.TemporaryDirectory()
        case.addCleanup(folder.cleanup)
        db = Path(folder.name)/'fixture.sqlite'
    case.clock = patch.object(policy, 'now', return_value=NOON)
    case.time = case.clock.start()
    case.addCleanup(case.clock.stop)
    migrate.run(db)
    return db


def maintainers(conn):
    for actor in ['editor','approver']:
        conn.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,X'00',X'00','maintainer')",
                     (actor,actor))
        conn.execute("INSERT INTO menu_scopes VALUES(?,?)",(actor,'粤海'))


def assert_unrated_view(test, visible, frozen):
    """Require both public projections without leaking either into immutable review snapshots."""
    empty = dict(count=0,average=None,distribution=[],sample="暂无评分",tags=[],trend=None)
    for name in ("ratingSummary","placeRatingSummary"):
        test.assertNotIn(name,frozen)
        test.assertEqual(visible[name],empty)
    test.assertEqual(visible,dict(frozen,ratingSummary=empty,placeRatingSummary=empty))
