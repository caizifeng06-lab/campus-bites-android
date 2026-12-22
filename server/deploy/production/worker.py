"""Runs without privileges in a disposable mount, PID and network namespace."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tarfile
import zipfile

db = "/job/sync.sqlite3"

def require(condition):
    if not condition:
        raise ValueError("release rejected")

def unpack():
    size = 0
    requirements = []
    with tarfile.open("/upload", "r|gz") as archive:
        for item in archive:
            size += item.size
            require(item.isreg() and 0 <= item.size and size < 96 << 20)
            require(re.fullmatch(r"server/[a-zA-Z0-9_]+\.py|tools/(?:migrate\.py|import_media\.py|import_private\.py|defaults\.json)|revision|wheels/[a-zA-Z0-9][\w.+-]*\.whl", item.name))
            path = Path("/job", item.name)
            path.parent.mkdir(exist_ok=True)
            content = archive.extractfile(item).read()
            if item.name == "revision":
                require(re.fullmatch(b"[a-f0-9]{40}", content))
            if path.suffix == ".whl":
                with zipfile.ZipFile(io.BytesIO(content)) as wheel:
                    size += sum(i.file_size for i in wheel.infolist())
                    require(size < 256 << 20)
                requirements.append(str(path) + " --hash=sha256:" + hashlib.sha256(content).hexdigest())
            with path.open("xb") as dest:
                dest.write(content)
    require(Path("/job/server/server.py").is_file() and Path("/job/revision").is_file())
    if requirements:
        Path("/tmp/requirements").write_text("\n".join(requirements))
        subprocess.run(["/base/bin/python", "-I", "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
                        "--no-index", "--no-deps", "--no-cache-dir", "--require-hashes", "--only-binary=:all:",
                        "--target=/job/packages", "-r", "/tmp/requirements"], check=True)

def verify():
    with sqlite3.connect(db) as c:
        require(c.execute("pragma integrity_check").fetchone() == ("ok",))
        require(not c.execute("pragma foreign_key_check").fetchone())
        c.execute("pragma journal_mode=delete")
        return c.execute("select count(*) from users").fetchone()[0]

def migrate(action):
    users = verify()
    sys.path[:0] = ["/release/server", "/release/tools", "/release/packages"]
    import server
    if action == "migrate":
        import migrate as catalog
        import import_private
        catalog.run(db)
        require(not import_private.run(db)["quarantined"])
        require(not import_private.run(db, publish=True)["quarantined"])
    else:
        server.initialize(db)
    # Probe the app on a disposable snapshot, including the anonymous access boundary.
    app = server.application(db)
    for path, status in [("/health", 200), ("/v2/bootstrap", 200), ("/v2/me", 401)]:
        result = []
        env = dict(REQUEST_METHOD="GET", PATH_INFO=path, QUERY_STRING="", CONTENT_LENGTH="0")
        env["wsgi.input"] = io.BytesIO()
        body = json.loads(b"".join(app(env, lambda s, h: result.append(int(s[:3])))))
        require(result == [status])
        if path == "/v2/bootstrap":
            require(body["schema_version"] == 2)
        if path == "/health":
            require(body["initialized"])
    require(verify() == users)

if __name__ == "__main__":
    action = sys.argv[1]
    if action == "unpack":
        unpack()
    elif action == "backup":
        with sqlite3.connect("file:/data/sync.sqlite3?mode=ro", uri=True) as src, sqlite3.connect(db) as dst:
            src.backup(dst)
        verify()
    else:
        migrate(action)
