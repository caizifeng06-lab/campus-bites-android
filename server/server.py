"""CampusBites WSGI API and local Android development server."""
from __future__ import annotations

import argparse
from collections import OrderedDict, deque
import threading
import getpass
import gzip
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http import HTTPStatus
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

if __package__:
    from . import catalog_store, import_schema, media, policy, public_api, venue, ledger, legacy, ranking
    from . import media_changes, directory, maintenance_groups, reviews, collections_api, companions, admin_api, order_import, meal_assistant
else:
    import catalog_store, import_schema, media, policy, public_api, venue, ledger, legacy, ranking
    import media_changes, directory, maintenance_groups, reviews, collections_api, companions, admin_api, order_import, meal_assistant

Problem = catalog_store.Problem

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
CREATE TABLE IF NOT EXISTS admin_access(
    uid TEXT PRIMARY KEY REFERENCES users(uid), enabled INTEGER NOT NULL, revision INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_expiry ON sessions(expires);
CREATE TABLE IF NOT EXISTS receipts (
    owner TEXT NOT NULL REFERENCES users(name), request_id TEXT NOT NULL,
    digest BLOB NOT NULL, revision INTEGER NOT NULL,
    PRIMARY KEY(owner, request_id)
);
""" + legacy.SCHEMA  # Session readiness also checks migration markers.


class RequestConnection(sqlite3.Connection):
    # One connection per request. Never change a global flag on the shared server.
    course_menu = False


def connect(path):
    conn = sqlite3.connect(path, factory=RequestConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA secure_delete=ON")
    # Bound storage for the coursework instance (default 4 KiB pages).
    conn.execute("PRAGMA max_page_count=131072")
    return conn


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as conn, conn:
        conn.executescript("BEGIN IMMEDIATE;\n" + "\n".join((
            SCHEMA, catalog_store.SCHEMA, import_schema.SCHEMA, media.SCHEMA, policy.SCHEMA, venue.SCHEMA,
            ledger.SCHEMA, maintenance_groups.SCHEMA, reviews.SCHEMA)))
        reviews.migrate_targets(conn)
        collections_api.install(conn)
        companions.install(conn)
        admin_api.install(conn)


def credentials(name, password):
    if not isinstance(name, str) or not re.fullmatch(USER, name):
        raise Problem(400, "bad_username")
    if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
        raise Problem(400, "bad_password")


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3,
                          maxmem=64 * 1024 * 1024, dklen=32)


def create_user(conn, name, password, role="student", campus=None):
    credentials(name, password)
    if role == "maintainer":
        campuses = policy.get(conn)["campuses"]
        campus = campus or campuses[0]
    if role == "maintainer" and campus not in campuses:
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
    if not admin_api.access(conn,row["uid"])[0]:
        raise Problem(401,"login_failed")
    ready(conn,row)
    secret = secrets.token_urlsafe(32)
    expires = int(time.time()) + SESSION_SECONDS
    conn.execute("DELETE FROM sessions WHERE expires <= ?", (int(time.time()),))
    conn.execute("INSERT INTO sessions VALUES(?,?,?)",
                 (hashlib.sha256(secret.encode()).digest(), name, expires))
    return dict(identity(conn,row),token=secret,expires=expires)


def require_fields(body, *names):
    if type(body) is not dict or set(body) != set(names):
        raise Problem(400, "bad_fields")


def ready(conn,user):
    has_legacy = (user["snapshot"] is not None or user["revision"] != 0 or
                  conn.execute("SELECT 1 FROM receipts WHERE owner=? LIMIT 1", (user["name"],)).fetchone() or
                  conn.execute("SELECT 1 FROM legacy_imports WHERE uid=?", (user["uid"],)).fetchone())
    if has_legacy and not legacy.migrated(conn,user["uid"]):
        raise Problem(503,"migration_required")
    ledger.check_snapshot(conn,user["uid"])


def identity(conn,user):
    scopes = []
    if user["role"]=="maintainer":
        scopes = [r[0] for r in conn.execute("SELECT campus FROM menu_scopes WHERE owner=? ORDER BY campus",
                                            (user["name"],))]
    return dict(uid=user["uid"], user=user["name"], role=user["role"], scopes=scopes,
                revision=ledger.revision(conn,user["uid"]))


class LoginLimit:
    """Per-worker burst guard. Deploy behind the administrator's shared rate limits."""
    def __init__(self):
        self.buckets = OrderedDict()
        self.lock = threading.Lock()

    def check(self,address,name):
        now=time.monotonic()
        with self.lock:
            for key,limit in (((address,None),80),((address,name),8)):
                entries=self.buckets.setdefault(key,deque())
                self.buckets.move_to_end(key)
                while entries and entries[0]<=now-60:
                    entries.popleft()
                if len(entries)>=limit:
                    raise Problem(429,"try_later",retryAfter=max(1,int(entries[0]+61-now)))
                entries.append(now)
            while len(self.buckets)>2048:
                self.buckets.popitem(last=False)

    def success(self,address,name):
        with self.lock:
            self.buckets.pop((address,name),None)


def session_user(conn,auth):
    if not auth.startswith("Bearer "):
        raise Problem(401, "session_expired")
    digest = hashlib.sha256(auth[7:].encode()).digest()
    user = conn.execute("""SELECT users.*,sessions.expires AS session_expiry,sessions.digest AS session_digest FROM sessions JOIN users ON sessions.owner=users.name
                           WHERE digest=? AND typeof(expires)='integer' AND expires>?""",
                        (digest, int(time.time()))).fetchone()
    if user is None or not admin_api.access(conn,user["uid"])[0]:
        raise Problem(401,"session_expired")
    return user


def route(conn, method, path, auth, body, query=""):
    if method == "POST" and path in ("/v1/register", "/v1/login"):
        require_fields(body, "user", "password")
        name, password = body["user"], body["password"]
        if path == "/v1/register":
            create_user(conn, name, password)
        return login(conn, name, password)

    if not auth and method=="POST" and path=="/v2/selection":
        return ranking.select(conn,None,body)
    if not auth and method=="POST" and path=="/v2/selection/inspect":
        return ranking.inspect_offers(conn,None,body)
    if not auth and method=="POST" and path=="/v2/directory":
        return directory.read(conn,None,body,query)
    if not auth and method=="GET" and path.startswith("/v2/reviews/"):
        return reviews.handle(conn,None,method,path,body,query)
    user=session_user(conn,auth)
    if method == "POST" and path == "/v1/logout":
        require_fields(body)
        conn.execute("DELETE FROM sessions WHERE digest=?", (user["session_digest"],))
        return {"ok": True}
    if path.startswith("/v1/data/"):
        if path.removeprefix("/v1/data/")!=user["name"]:
            raise Problem(403,"forbidden")
        raise Problem(410,"upgrade_required")
    ready(conn,user)
    if path.startswith("/v2/admin/"):
        return admin_api.route(conn,user,method,path,body,query,user["session_expiry"])
    area=path.split("/")[:3]
    if area[:2]==["","v2"] and len(area)==3:
        if area[2] in ("lists","plans"):
            return collections_api.route(conn,user,method,path,body,query)
        if area[2] in ("rooms","heat"):
            return companions.route(conn,user,method,path,body,query)
    if path.startswith("/v2/reviews/"):
        return reviews.handle(conn,user,method,path,body,query)
    if method=="POST" and path=="/v2/directory":
        return directory.read(conn,user,body,query)
    if path in ("/v2/media-missing","/v2/media-changes") or path.startswith("/v2/media-changes/"):
        return media_changes.handle(conn,user,method,path,body,query)
    if path=="/v2/groups" or path.startswith("/v2/groups/"):
        return maintenance_groups.handle(conn,user,method,path,body,query)
    if path == "/v1/changes" or path.startswith("/v1/changes/"):
        if query and (path.endswith(("/withdraw","/read")) or "groupId" in body):
            raise Problem(400,"bad_query")
        return catalog_store.changes(conn, method, path, user, body)
    if path=="/v2/ai/meal":
        return meal_assistant.route(user,method,body,query)
    if path=="/v2/ai/tools":
        if __package__:
            from . import ai_dispatch
        else:
            import ai_dispatch
        return ai_dispatch.run(conn,user,method,body,query,lambda:session_user(conn,auth))
    if path=="/v2/order-import":
        return order_import.route(conn,user,method,body,query)
    if path == "/v2/me" or path.startswith("/v2/me/"):
        if public_api.params(query).keys() & {"user","uid","owner"} or body.keys() & {"uid","user","owner"}:
            raise Problem(403,"forbidden")
        data = ledger.handle(conn,user,method,path,body,query)
        if method=="POST" and path=="/v2/me/meals" and not data.get("replay"):
            companions.on_meal(conn,user,body,data)
        if path=="/v2/me":
            data.update(identity(conn,user))
        # Subresources and receipts do not carry a profile, and a replay
        # may predate a campus switch. Read the current owner in this transaction.
        _,meta=public_api.context(conn,ledger.profile_campus(conn,user["uid"]))
        if method == "GET" and path in ("/v2/me", "/v2/me/meals"):
            media.project_meals(conn, data["meals"], meta["media_version"])
            ledger.project_places(conn,user["uid"],data["meals"])
        return {**meta,**data}
    if path=="/v2/selection/inspect" and method=="POST":
        return ranking.inspect_offers(conn,ledger.state(conn,user["uid"]),body)
    if path in ("/v2/selection","/v2/preview") and method=="POST":
        if body.keys() & {"uid","user","owner"}:
            raise Problem(403,"forbidden")
        state=ledger.state(conn,user["uid"])
        state["profileRevision"]=conn.execute(
            "SELECT coalesce(max(revision),0) FROM ledger_changes WHERE uid=? AND area='profile'",
            (user["uid"],)).fetchone()[0]
        fn=ranking.select if path=="/v2/selection" else ranking.preview
        return fn(conn,state,body)
    raise Problem(404, "unknown_endpoint")


def strict_object(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise Problem(400,"duplicate_keys")
    return obj


def reject_number(value):
    raise Problem(400,"invalid_number")


def application(db):
    initialize(db)
    limits = LoginLimit()

    def handle(env, start_response):
        try:
            method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
            # The public gateway forwards the query but drops custom headers.
            parts = env.get("QUERY_STRING", "").split("&")
            markers = [part for part in parts if part.partition("=")[0] == "cbMenu"]
            if markers and markers != ["cbMenu=course-v1"]:
                raise Problem(400, "bad_fields")
            query = "&".join(part for part in parts if part not in markers)
            length = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 <= length <= MAX_BODY:
                raise Problem(413, "too_large")
            if length and env.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/json":
                raise Problem(415, "json_required")
            raw = env["wsgi.input"].read(length) if length else b""
            if len(raw)!=length:
                raise Problem(400,"short_body")
            body = json.loads(raw.decode(),object_pairs_hook=strict_object,parse_constant=reject_number) if raw else {}
            if type(body) is not dict or (method=="GET" and body):
                raise Problem(400,"bad_fields")
            signing = method=="POST" and path in ("/v1/register","/v1/login")
            if signing:
                require_fields(body,"user","password")
                credentials(body["user"],body["password"])
                address=env.get("REMOTE_ADDR","")
                limits.check(address,body["user"])
            with closing(connect(db)) as conn, conn:
                # Only opt-in student menu surfaces. No moderation, catalogue
                # changes, review decisions or administrative operations.
                conn.course_menu = (
                    bool(markers) and (
                        path in ("/v1/menus", "/v1/catalog", "/v2/selection", "/v2/selection/inspect",
                                 "/v2/preview", "/v2/directory", "/v2/compare", "/v2/ai/tools") or
                        path.startswith(("/v2/offers/", "/v2/me/", "/v2/plans", "/v2/lists",
                                         "/v2/rooms", "/v2/heat"))
                    )
                )
                # Tool rounds own short reads and recheck the session after network I/O.
                if path!="/v2/ai/tools":
                    conn.execute("BEGIN" if method=="GET" or path in ("/v2/selection","/v2/preview","/v2/directory","/v2/selection/inspect","/v2/order-import","/v2/ai/meal") else "BEGIN IMMEDIATE")
                if method == "GET" and path == "/health":
                    result = {"status": "ok", "initialized": bool(catalog_store.current(conn))}
                elif method == "GET" and path.startswith("/v2/media/"):
                    mime, data = media.fetch(conn,path,public=True)
                    start_response("200 OK", [("Content-Type",mime), ("Content-Length",str(len(data))),
                                             ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff")])
                    return [data]
                elif method == "GET" and (path in ("/v1/menus","/v1/catalog","/v2/bootstrap",
                                                    "/v2/compare") or path.startswith("/v2/offers/")):
                    result = public_api.read(conn,path,query)
                    if path=="/v2/bootstrap" and meal_assistant.engine.key:
                        result["mealAssistant"]=dict(version=1,provider="DeepSeek",text=True,images=False,
                                                     toolsVersion=1,conversationVersion=1)
                else:
                    result = route(conn, method, path, env.get("HTTP_AUTHORIZATION",""), body,
                                   query)
            if signing:
                limits.success(address,body["user"])
            status = 200
        except Problem as err:
            status, result = err.status, err.body
        except (ValueError, RecursionError, OverflowError):
            status, result = 400, {"error": "invalid_json"}
        except PermissionError:
            status, result = 403, {"error": "forbidden"}
        except sqlite3.Error:
            status, result = 503, {"error": "storage_unavailable"}
        payload = json.dumps(result, ensure_ascii=False).encode()
        headers = [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")]
        # Only compress public responses. Android handles negotiated gzip transparently.
        if status==429:
            headers.append(("Retry-After",str(result["retryAfter"])))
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
    create.add_argument("--campus", required=True)
    grant = commands.add_parser("grant-campus")
    grant.add_argument("name")
    grant.add_argument("--campus", required=True)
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
            if args.campus not in policy.get(conn)["campuses"]:
                cli.error("Unknown campus")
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
