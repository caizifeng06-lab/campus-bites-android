"""Check a freshly initialized candidate on loopback, never the active public site.

Usage: python3 -B verify_host.py /absolute/path/to/newly/extracted/package
No existing database is opened. No password, token or user content is printed.
"""
from contextlib import closing
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
from wsgiref.simple_server import make_server


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    for row in (root/"SHA256SUMS").read_text("ascii").splitlines():
        expected, name = row.split("  ", 1)
        file = (root/name).resolve(strict=True)
        if root not in file.parents or hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise RuntimeError("candidate digest mismatch")
    sys.path.insert(0, str(root/"code/console"))
    import connected_service as service
    with TemporaryDirectory(dir=root) as tmp:
        state = Path(tmp)/"preview"
        service.initialize(state, root/"seed.sqlite", (root/"seed.sha256").read_text("ascii").strip())
        os.environ["CB_CONSOLE_STATE"] = str(state)
        import hosted
        accounts = json.loads((state/"accounts.json").read_text("utf8"))
        with make_server("127.0.0.1", 0, hosted.application, handler_class=service.server.Handler) as srv:
            def fetch(route, expected=200, data=None, auth=None):
                with closing(HTTPConnection("127.0.0.1", srv.server_port, timeout=10)) as c:
                    headers = {"Origin":"https://campus-admin.qianban.cloud", "Content-Type":"application/json"}
                    if auth:
                        headers["Authorization"] = "Bearer " + auth
                    c.request("GET" if data is None else "POST", "/console-api"+route,
                              None if data is None else json.dumps(data).encode(), headers)
                    response = c.getresponse()
                    if response.status != expected:
                        raise RuntimeError("unexpected HTTP status %d" % response.status)
                    return json.loads(response.read())

            worker = Thread(target=srv.serve_forever, kwargs={"poll_interval":.05}, daemon=True)
            worker.start()
            try:
                fetch("/v2/admin/session", 401)
                token = fetch("/v1/login", data=dict(user="review_a",password=accounts["review_a"]))["token"]
                query = "?" + urlencode(dict(campus="粤海",period="午餐"))
                before = fetch("/v2/admin/summary"+query, auth=token)
                rows = fetch("/v2/admin/changes"+query, auth=token)["items"]
                pending = next(row for row in rows if row["result"]=="待审核")
                if pending["item"]["priceCents"] != 1350:
                    raise ValueError("unexpected initial offer")
                fetch("/v1/changes/"+pending["id"]+"/review",data=dict(ok=True,reason="食堂价签核对"),auth=token)
                current = fetch("/v1/catalog"+query+"&day="+before["day"])
                row = next(x for x in current["items"] if x["id"]==pending["item"]["id"])
                if row["priceCents"] != 1350:
                    raise ValueError("incorrect readback")
                fetch("/v2/admin/users", 403, auth=token)
                fetch("/v1/logout",data={},auth=token)
                fetch("/v2/admin/session",401,auth=token)
                print("PASS: hosted WSGI, login, summary, review 1350 fen, readback, role isolation, logout")
            finally:
                srv.shutdown()
                worker.join(5)


if __name__ == "__main__":
    main()
