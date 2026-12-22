"""An isolated persistent review instance. Never accepts a production database.

On the development checkout with pinned Git history and demo media:
  python -B console/connected_service.py seed --output /private/new.sqlite
Only the trusted digest (stdout) and seed are needed on the review host, plus
console/{gateway,connected_service}.py and the standard-library server modules:
  python3 -B console/connected_service.py init --state /private/new-preview \
      --seed /private/new.sqlite --sha256 <trusted-digest>
  python3 -B console/connected_service.py serve --state /private/new-preview --port 18835

For local use, init without --seed builds the same fresh seed. Keep state outside
any public static tree. Read accounts.json privately and remove it after handoff.
Serve behind the approved HTTPS proxy only. The simulated meal clock advances
from noon on the fixture day. OS time, session expiry and rate limits stay real.
"""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4
from wsgiref.simple_server import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import catalog_store
import policy
import server

SEED_ID = 0x43425331
STATE_ID = 0x43424431
NOON = int(datetime(2026, 12, 21, 12, tzinfo=timezone(timedelta(hours=8))).timestamp())
ROLES = {"review_a":"粤海", "review_b":"粤海", "review_c":"丽湖", "operator_a":"粤海"}


def _external(path):
    path = Path(path)
    if (not path.is_absolute() or path.resolve() != path or path.is_relative_to(ROOT)
            or not path.name or not path.parent.is_dir() or path.is_symlink()
            or any(re.search(r"(?:^|[-_.])(prod|production|live|www|public|public_html)(?:$|[-_.])",
                             part, re.I) for part in path.parts)):
        raise ValueError("use a fresh absolute private path outside all application and serving trees")
    return path


def _private(path, *, directory=False):
    s = path.lstat()
    if not (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1):
        raise ValueError("expected private state without links")
    if os.name == "posix" and (s.st_uid != os.geteuid() or s.st_mode & 0o077):
        raise ValueError("state must be owned by this user, mode 0700 directory, 0600 files")


def _new(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                            0o600), "wb")


def readonly(path):
    return sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)


def _hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _seed(path):
    # The checkout and migration tooling are needed only here, never at startup.
    sys.path.insert(0, str(ROOT / "tools"))
    import demo_catalog
    with patch.dict(os.environ, GIT_NO_LAZY_FETCH="1"):
        os.environ.pop("CB_DEMO_ACCOUNTS", None)
        with demo_catalog.database("demo") as (source, _), closing(server.connect(source)) as c:
            with c:
                # All fixture actors are attribution-only, including the two demo maintainers.
                c.execute("UPDATE users SET salt=randomblob(16),password_hash=randomblob(32)")
                c.execute(f"PRAGMA application_id={SEED_ID}")
                if c.execute("SELECT count(*) FROM sessions").fetchone()[0]:
                    raise ValueError("unexpected sessions in fixture")
            with closing(sqlite3.connect(path)) as out:
                c.backup(out)


def export_seed(output):
    output = _external(output)
    with _new(output):
        pass
    _seed(output)
    return _hash(output)


def _provision(conn):
    if (conn.execute("PRAGMA application_id").fetchone()[0] != SEED_ID
            or conn.execute("PRAGMA quick_check").fetchone()[0] != "ok"
            or conn.execute("PRAGMA foreign_key_check").fetchone()
            or conn.execute("SELECT 1 FROM sessions").fetchone()
            or conn.execute("SELECT 1 FROM admin_operators").fetchone()
            or conn.execute("SELECT count(*) FROM users").fetchone()[0] != 66):
        raise ValueError("expected a pristine offline review seed")
    accounts = {}
    for name, campus in ROLES.items():
        password = secrets.token_urlsafe(24)
        server.create_user(conn, name, password, "maintainer", campus=campus)
        accounts[name] = password
    conn.execute("INSERT INTO admin_operators SELECT uid FROM users WHERE name='operator_a'")
    row = next(r for r in catalog_store.select_items(conn,"粤海",policy.today(conn),"午餐")
               if r["name"]=="宫保鸡丁" and r["stall"]=="06 小炒" and r["priceCents"]==1200)
    catalog_store.create(conn, dict(name="diner1",role="student"), dict(
        id=str(uuid4()), operation="价格变更", proof="午餐窗口公示价",
        item=dict(row, price=13.5, tags=[], knownFree=[], ingredientMode="omit")))
    return accounts


def initialize(state, seed=None, sha256=None):
    state = _external(state)
    if state.exists():
        raise FileExistsError("state already exists")
    if seed is None:
        if sha256 is not None:
            raise ValueError("--sha256 requires --seed")
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp).resolve() / "seed.sqlite"
            return initialize(state, fresh, export_seed(fresh))
    seed = _external(seed)
    if not seed.is_file() or not re.fullmatch(r"[a-f0-9]{64}", sha256 or "") or _hash(seed)!=sha256:
        raise ValueError("missing seed or invalid trusted SHA-256")
    state.mkdir(mode=0o700)
    _private(state, directory=True)
    db = state / "console.sqlite"
    with _new(db) as target, seed.open("rb") as original:
        for block in iter(lambda: original.read(1024*1024), b""):
            target.write(block)
    if _hash(db) != sha256:
        raise ValueError("seed changed during copy")
    # No path supplied by a caller is opened for SQLite writes; only the new copy.
    with closing(server.connect(db)) as c, c, patch.object(policy,"now",lambda:NOON):
        c.execute("BEGIN IMMEDIATE")
        accounts = _provision(c)
        with _new(state/"accounts.json") as out:
            out.write((json.dumps(accounts,indent=2)+"\n").encode("utf-8"))
        c.execute("CREATE TABLE console_demo_v1 (started INTEGER NOT NULL)")
        c.execute("INSERT INTO console_demo_v1 VALUES (?)", (int(time.time()),))
        c.execute(f"PRAGMA application_id={STATE_ID}")


@contextmanager
def demo_clock(state):
    state = _external(state)
    _private(state,directory=True)
    db = state / "console.sqlite"
    _private(db)
    for child in state.iterdir():
        _private(child)
    with closing(readonly(db)) as c:
        if c.execute("PRAGMA application_id").fetchone()[0] != STATE_ID:
            raise ValueError("not an initialized console sandbox")
        started, = c.execute("SELECT started FROM console_demo_v1").fetchone()
    # Single-purpose process only. No replacement of time.time / monotonic.
    with patch.object(policy,"now",lambda: NOON + max(0, int(time.time()) - started)):
        yield db


@contextmanager
def service(state, port):
    if __package__:
        from . import gateway
    else:
        import gateway
    with demo_clock(state) as db:
        application = gateway.make_app(db)
        with make_server("127.0.0.1",port,application,handler_class=server.Handler) as httpd:
            yield httpd


def main():
    parser = argparse.ArgumentParser(description="Persistent isolated console review")
    sub = parser.add_subparsers(dest="command",required=True)
    sub.add_parser("seed").add_argument("--output",type=Path,required=True)
    init = sub.add_parser("init")
    init.add_argument("--state",type=Path,required=True)
    init.add_argument("--seed",type=Path)
    init.add_argument("--sha256")
    run = sub.add_parser("serve")
    run.add_argument("--state",type=Path,required=True)
    run.add_argument("--port",type=int,required=True)
    args = parser.parse_args()
    if os.name=="posix":
        os.umask(0o077)
    if args.command=="seed":
        print(export_seed(args.output))
    elif args.command=="init":
        initialize(args.state,args.seed,args.sha256)
        print("Initialized. Read accounts.json privately; never publish it.")
    else:
        if not 1024<=args.port<=65535:
            parser.error("use an unprivileged port")
        with service(args.state,args.port) as httpd:
            print(f"Listening on 127.0.0.1:{args.port}/console-api",flush=True)
            httpd.serve_forever()


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,sqlite3.Error,RuntimeError):
        sys.exit("Unable to start sandbox. Verify fresh paths, permissions, seed digest and local port.")
