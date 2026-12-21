"""Loopback-only development service for the CampusBites Android emulator."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DEFAULT_DB = Path(os.getenv("LOCALAPPDATA", Path.home())) / "CampusBites" / "sync.sqlite3"
SESSION_SECONDS = 8 * 3600
MAX_BODY = 2 * 1024 * 1024
USER = r"[a-z0-9_]{3,24}"
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    name TEXT PRIMARY KEY, uid TEXT UNIQUE NOT NULL, salt BLOB NOT NULL,
    password_hash BLOB NOT NULL, role TEXT NOT NULL CHECK(role IN ('student','maintainer')),
    revision INTEGER NOT NULL DEFAULT 0, snapshot TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    digest BLOB PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(name), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    owner TEXT NOT NULL REFERENCES users(name), request_id TEXT NOT NULL,
    digest BLOB NOT NULL, revision INTEGER NOT NULL,
    PRIMARY KEY(owner, request_id)
);
"""


class Problem(Exception):
    def __init__(self, status, code, **extra):
        self.status = status
        self.body = dict(error=code, **extra)
        super().__init__(code)


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA secure_delete=ON")
    return conn


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as conn:
        conn.executescript(SCHEMA)


def credentials(name, password):
    if not isinstance(name, str) or not re.fullmatch(USER, name):
        raise Problem(400, "bad_username")
    if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
        raise Problem(400, "bad_password")


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3,
                          maxmem=64 * 1024 * 1024, dklen=32)


def create_user(conn, name, password, role="student"):
    credentials(name, password)
    salt = secrets.token_bytes(16)
    try:
        conn.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,?,?,?)",
                     (name, secrets.token_hex(16), salt, derive(password, salt), role))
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


def route(conn, method, path, auth, body):
    if method == "GET" and path == "/health":
        return {"status": "ok"}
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


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *args):
        pass  # No access log with usernames or request data.

    def process(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= MAX_BODY:
                raise Problem(413, "too_large")
            if length and self.headers.get_content_type() != "application/json":
                raise Problem(415, "json_required")
            body = json.loads(self.rfile.read(length).decode()) if length else {}
            with closing(connect(self.server.db)) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                result = route(conn, self.command, self.path, self.headers.get("Authorization", ""), body)
            status = 200
        except Problem as err:
            status, result = err.status, err.body
        except (ValueError, RecursionError):
            status, result = 400, {"error": "invalid_json"}
        except sqlite3.Error:
            status, result = 503, {"error": "storage_unavailable"}
        payload = json.dumps(result, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = do_PUT = do_DELETE = process


def service(db, port=8765):
    initialize(db)
    httpd = HTTPServer(("127.0.0.1", port), Handler)
    httpd.db = db
    return httpd


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=DEFAULT_DB)
    commands = cli.add_subparsers(required=True, dest="command")
    commands.add_parser("serve")
    commands.add_parser("create-maintainer").add_argument("name")
    args = cli.parse_args()
    if args.command == "serve":
        with service(args.db) as httpd:
            print("CampusBites development server: http://127.0.0.1:8765/health", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
    else:
        password = getpass.getpass("New local development password: ")
        if password != getpass.getpass("Repeat password: "):
            cli.error("Passwords do not match")
        initialize(args.db)
        with closing(connect(args.db)) as conn, conn:
            try:
                create_user(conn, args.name, password, role="maintainer")
            except Problem as err:
                cli.error(str(err))
        print("Created maintainer", args.name)


if __name__ == "__main__":
    main()
