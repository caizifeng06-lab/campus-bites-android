"""CampusBites WSGI API and local Android development server."""
from __future__ import annotations

import argparse
import getpass
import gzip
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from functools import cache
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qsl
from wsgiref.simple_server import WSGIRequestHandler, make_server

if __package__:
    from . import catalog_store
else:
    import catalog_store

Problem = catalog_store.Problem

DEFAULT_DB = Path(os.getenv("LOCALAPPDATA", Path.home())) / "CampusBites" / "sync.sqlite3"
SESSION_SECONDS = 8 * 3600
MAX_BODY = 2 * 1024 * 1024
USER = r"[a-z0-9_]{3,24}"
ASSETS = Path(__file__).resolve().parents[1] / "app/src/main/assets"
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    name TEXT PRIMARY KEY, uid TEXT UNIQUE NOT NULL, salt BLOB NOT NULL,
    password_hash BLOB NOT NULL, role TEXT NOT NULL CHECK(role IN ('student','maintainer')),
    revision INTEGER NOT NULL DEFAULT 0, snapshot TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    digest BLOB PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(name), expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_expiry ON sessions(expires);
CREATE TABLE IF NOT EXISTS receipts (
    owner TEXT NOT NULL REFERENCES users(name), request_id TEXT NOT NULL,
    digest BLOB NOT NULL, revision INTEGER NOT NULL,
    PRIMARY KEY(owner, request_id)
);
"""


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA secure_delete=ON")
    # Bound storage for the coursework instance (default 4 KiB pages).
    conn.execute("PRAGMA max_page_count=131072")
    return conn


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as conn, conn:
        conn.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + catalog_store.SCHEMA)
        catalog_store.import_seeds(conn, catalog()[1])
        return dict(conn.execute("SELECT legacy,offer_id FROM menu_ids"))


def credentials(name, password):
    if not isinstance(name, str) or not re.fullmatch(USER, name):
        raise Problem(400, "bad_username")
    if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
        raise Problem(400, "bad_password")


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3,
                          maxmem=64 * 1024 * 1024, dklen=32)


def create_user(conn, name, password, role="student", campus="粤海"):
    credentials(name, password)
    if role == "maintainer" and campus not in catalog_store.CAMPUSES:
        raise Problem(400, "bad_campus")
    salt = secrets.token_bytes(16)
    try:
        conn.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,?,?,?)",
                     (name, secrets.token_hex(16), salt, derive(password, salt), role))
        if role == "maintainer":
            conn.execute("INSERT INTO menu_scopes VALUES(?,?)", (name, campus))
    except sqlite3.IntegrityError:
        raise Problem(409, "username_taken") from None


def login(conn, name, password):
    credentials(name, password)
    row = conn.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
    actual = derive(password, row["salt"] if row else bytes(16))
    if not row or not secrets.compare_digest(row["password_hash"], actual):
        raise Problem(401, "login_failed")
    secret = secrets.token_urlsafe(32)
    expires = int(time.time()) + SESSION_SECONDS
    conn.execute("DELETE FROM sessions WHERE expires <= ?", (int(time.time()),))
    conn.execute("INSERT INTO sessions VALUES(?,?,?)",
                 (hashlib.sha256(secret.encode()).digest(), name, expires))
    return dict(user=name, uid=row["uid"], role=row["role"], token=secret,
                expires=expires, revision=row["revision"], hasData=row["snapshot"] is not None)


def require_fields(body, *names):
    if type(body) is not dict or set(body) != set(names):
        raise Problem(400, "bad_fields")


def modify(conn, user, method, body):
    fields = ["requestId", "base"]
    if method == "PUT":
        fields.append("data")
    require_fields(body, *fields)
    key, base, data = body["requestId"], body["base"], body.get("data")
    if type(key) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{16,64}", key):
        raise Problem(400, "bad_request_id")
    if type(base) is not int or base < 0:
        raise Problem(400, "bad_base")
    if method == "PUT" and (type(data) is not str or type(json.loads(data)) is not dict):
        raise Problem(400, "bad_snapshot")

    owner, head = user["name"], user["revision"]
    fingerprint = hashlib.sha256(json.dumps([method, base, data]).encode()).digest()
    receipt = conn.execute("SELECT * FROM receipts WHERE owner=? AND request_id=?",
                           (owner, key)).fetchone()
    if receipt:
        if not secrets.compare_digest(receipt["digest"], fingerprint):
            raise Problem(409, "request_id_reused", revision=head)
        # A lost reply can be replayed. Never replay an obsolete body after a deletion.
        if receipt["revision"] == head:
            return dict(revision=head, replay=True)
        raise Problem(409, "changed", revision=head)
    if base != head:
        raise Problem(409, "changed", revision=head)
    # DELETE leaves a revision tombstone. Receipts never store personal records.
    conn.execute("UPDATE users SET snapshot=?, revision=revision+1 WHERE name=?", (data, owner))
    conn.execute("INSERT INTO receipts VALUES(?,?,?,?)", (owner, key, fingerprint, head + 1))
    return dict(revision=head + 1, replay=False)


@cache
def catalog():
    items = {}
    for filename, kind in (("szu.json", "校内"), ("nearby.json", "周边")):
        for row in json.loads((ASSETS / filename).read_text(encoding="utf-8")):
            # Match Domain.kt decodeMenu / Java UUID.nameUUIDFromBytes.
            price = "null" if row["price"] is None else str(float(row["price"]))
            key = "|".join([kind, row["campus"], row["place"], row["stall"],
                            row["name"], row["spec"], row["url"], price])
            uid = str(uuid.UUID(bytes=hashlib.md5(key.encode(), usedforsecurity=False).digest(), version=3))
            items.setdefault(uid, dict(row, id=uid, kind=kind, status="待核实"))
    version = hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()[:16]
    return version, list(items.values())


def stable_baseline(bindings, baseline):
    """Use the same public IDs for discovery and meal confirmation after seed updates."""
    rows = baseline[1]
    if all(bindings[r["id"]] == r["id"] for r in rows):
        return baseline
    mapped = {bindings[r["id"]]: dict(r, id=bindings[r["id"]]) for r in rows}
    version = hashlib.sha256(json.dumps(mapped, sort_keys=True).encode()).hexdigest()[:16]
    return version, list(mapped.values())


def menus(query, baseline=None):
    pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=6, errors="strict")
    params = dict(pairs)
    if (len(params) != len(pairs) or set(params) - {"kind", "campus", "place", "q", "offset", "limit"}
            or any(not v.strip() or len(v) > 80 for v in params.values())
            or params.get("kind", "校内") not in ("校内", "周边")
            or params.get("campus", "粤海") not in ("粤海", "丽湖")):
        raise Problem(400, "bad_query")
    offset, limit = params.get("offset", "0"), params.get("limit", "30")
    if not offset.isdecimal() or not limit.isdecimal() or not 1 <= int(limit) <= 100:
        raise Problem(400, "bad_query")
    offset, limit = int(offset), int(limit)
    version, rows = baseline or catalog()
    q = params.get("q", "").strip().casefold()
    matches = [r for r in rows if all(r[k] == params[k] for k in ("kind", "campus", "place") if k in params)
               and any(q in r[k].casefold() for k in ("name", "place", "stall", "category"))]
    return dict(version=version, total=len(matches), offset=offset, limit=limit,
                items=matches[offset:offset + limit])


def route(conn, method, path, auth, body):
    if method == "POST" and path in ("/v1/register", "/v1/login"):
        require_fields(body, "user", "password")
        name, password = body["user"], body["password"]
        if path == "/v1/register":
            create_user(conn, name, password)
        return login(conn, name, password)

    if not auth.startswith("Bearer "):
        raise Problem(401, "session_expired")
    digest = hashlib.sha256(auth[7:].encode()).digest()
    user = conn.execute("""SELECT users.* FROM sessions JOIN users ON sessions.owner=users.name
                           WHERE digest=? AND expires>?""", (digest, int(time.time()))).fetchone()
    if user is None:
        raise Problem(401, "session_expired")
    if path == "/v1/changes" or path.startswith("/v1/changes/"):
        return catalog_store.changes(conn, method, path, user, body)
    if method == "POST" and path == "/v1/logout":
        require_fields(body)
        conn.execute("DELETE FROM sessions WHERE digest=?", (digest,))
        return {"ok": True}
    match = re.fullmatch("/v1/data/(" + USER + ")", path)
    if not match or method not in ("GET", "PUT", "DELETE"):
        raise Problem(404, "unknown_endpoint")
    if user["name"] != match.group(1):
        raise Problem(403, "forbidden")
    if method == "GET":
        require_fields(body)
        return dict(revision=user["revision"], data=user["snapshot"])
    return modify(conn, user, method, body)


def application(db):
    baseline = stable_baseline(initialize(db), catalog())

    def handle(env, start_response):
        try:
            method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
            length = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 <= length <= MAX_BODY:
                raise Problem(413, "too_large")
            if length and env.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/json":
                raise Problem(415, "json_required")
            if method == "GET" and path == "/v1/menus":
                result = menus(env.get("QUERY_STRING", ""), baseline)
            else:
                body = json.loads(env["wsgi.input"].read(length).decode()) if length else {}
                with closing(connect(db)) as conn, conn:
                    if method == "GET" and path == "/health":
                        conn.execute("SELECT 1 FROM users LIMIT 1")
                        result = {"status": "ok"}
                    else:
                        conn.execute("BEGIN" if method == "GET" else "BEGIN IMMEDIATE")
                        if method == "GET" and path == "/v1/catalog":
                            result = catalog_store.public(conn, env.get("QUERY_STRING", ""))
                        else:
                            result = route(conn, method, path, env.get("HTTP_AUTHORIZATION", ""), body)
            status = 200
        except Problem as err:
            status, result = err.status, err.body
        except (ValueError, RecursionError):
            status, result = 400, {"error": "invalid_json"}
        except sqlite3.Error:
            status, result = 503, {"error": "storage_unavailable"}
        payload = json.dumps(result, ensure_ascii=False).encode()
        headers = [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")]
        # Only compress public responses. Android handles negotiated gzip transparently.
        if method == "GET" and path in ("/v1/catalog", "/v1/menus") and status == 200:
            headers.append(("Vary", "Accept-Encoding"))
            encodings = [s.strip().lower() for s in env.get("HTTP_ACCEPT_ENCODING", "").split(",")]
            if "gzip" in encodings and len(payload) >= 1024:
                payload = gzip.compress(payload, compresslevel=4, mtime=0)
                headers.append(("Content-Encoding", "gzip"))
        headers.append(("Content-Length", str(len(payload))))
        start_response(f"{status} {HTTPStatus(status).phrase}", headers)
        return [payload]

    return handle


class Handler(WSGIRequestHandler):
    timeout = 8

    def log_message(self, *args):
        pass  # No access log with usernames or request data.


def service(db, port=8765):
    return make_server("127.0.0.1", port, application(db), handler_class=Handler)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=DEFAULT_DB)
    commands = cli.add_subparsers(required=True, dest="command")
    commands.add_parser("serve")
    create = commands.add_parser("create-maintainer")
    create.add_argument("name")
    create.add_argument("--campus", choices=catalog_store.CAMPUSES, default="粤海")
    grant = commands.add_parser("grant-campus")
    grant.add_argument("name")
    grant.add_argument("--campus", choices=catalog_store.CAMPUSES, required=True)
    args = cli.parse_args()
    if args.command == "serve":
        with service(args.db) as httpd:
            print("CampusBites development server: http://127.0.0.1:8765/health", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
    elif args.command == "grant-campus":
        initialize(args.db)
        with closing(connect(args.db)) as conn, conn:
            if not conn.execute("SELECT 1 FROM users WHERE name=? AND role='maintainer'", (args.name,)).fetchone():
                cli.error("Existing maintainer required")
            conn.execute("INSERT OR IGNORE INTO menu_scopes VALUES(?,?)", (args.name, args.campus))
    else:
        password = getpass.getpass("New local development password: ")
        if password != getpass.getpass("Repeat password: "):
            cli.error("Passwords do not match")
        initialize(args.db)
        with closing(connect(args.db)) as conn, conn:
            try:
                create_user(conn, args.name, password, role="maintainer", campus=args.campus)
            except Problem as err:
                cli.error(str(err))
        print("Created maintainer", args.name)


if __name__ == "__main__":
    main()
