"""Exercise dist-connected with a temporary state, real gateway and a loopback-only test proxy."""
import argparse
from contextlib import contextmanager, closing
import hashlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist-connected"
HOST = "127.0.0.1"
ORIGIN = "https://campus-admin.qianban.cloud"
CSP = ("default-src 'self'; connect-src 'self'; img-src 'self' data: blob:; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; "
       "object-src 'none'; base-uri 'none'; form-action 'none'")


@contextmanager
def running(srv):
    worker = Thread(target=srv.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    worker.start()
    try:
        yield
    finally:
        srv.shutdown()
        worker.join(timeout=5)


@contextmanager
def site(upstream):
    class TestEdge(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def dispatch(self):
            if self.headers.get("Host") != host or self.headers.get("Origin", origin) != origin:
                return self.send_error(403)
            path = urlsplit(self.path).path
            if path.startswith("/console-api/"):
                fields = {k: self.headers[k] for k in ('Content-Type', 'Authorization') if self.headers.get(k)}
                # Only map the browser's own loopback origin in this offline test adapter.
                if self.headers.get('Origin'):
                    fields['Origin'] = ORIGIN
                size = int(self.headers.get("Content-Length", "0"))
                if size < 0 or size > 2 * 1024 * 1024:
                    return self.send_error(413)
                with closing(HTTPConnection(HOST, upstream.server_port, timeout=20)) as conn:
                    conn.request(self.command, self.path, self.rfile.read(size) if size else None, fields)
                    resp = conn.getresponse()
                    status, mime, body = resp.status, resp.getheader("Content-Type"), resp.read()
            elif self.command == "GET" and (path == "/" or path in assets):
                src = DIST / "index.html" if path == "/" else assets[path]
                status, body = 200, src.read_bytes()
                mime = {".js": "text/javascript", ".css": "text/css"}.get(src.suffix) or mimetypes.guess_type(src)[0]
            else:
                return self.send_error(404)
            self.send_response(status)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_GET = dispatch

    assets = {"/" + f.relative_to(DIST).as_posix(): f for f in DIST.rglob("*") if f.is_file()}
    with ThreadingHTTPServer((HOST, 0), TestEdge) as srv:
        host = f'{HOST}:{srv.server_port}'
        origin = "http://" + host
        with running(srv):
            yield origin + "/"


def read_price(srv):
    def get(path, query):
        with closing(HTTPConnection(HOST, srv.server_port, timeout=10)) as conn:
            conn.request("GET", "/console-api/" + path + "?" + urlencode(query))
            resp = conn.getresponse()
            if resp.status != 200:
                raise RuntimeError(f"catalog request failed: {path} {resp.status}")
            return json.loads(resp.read())

    boot = get("v2/bootstrap", {"campus": "粤海"})
    args = {k: boot[k] for k in ("config_version", "catalog_version", "media_version", "day")}
    rows = get("v1/catalog", dict(campus="粤海", period="午餐", **args))["items"]
    return next(o["price"] for o in rows if o["name"] == "宫保鸡丁"), boot["catalog_version"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not (DIST/"index.html").is_file():
        parser.error("run npm run build:connected first")
    output = args.output.resolve()
    if output == HERE.parent or HERE.parent in output.parents:
        parser.error("use a new private folder outside the checkout")
    output.mkdir(parents=True, exist_ok=False)
    import connected_service as service

    with TemporaryDirectory() as folder:
        state = Path(folder).resolve()/"state"
        service.initialize(state)
        accounts = json.loads((state/"accounts.json").read_text("utf8"))
        with service.service(state, 0) as srv, running(srv), site(srv) as url:
            before, base = read_price(srv)
            subprocess.run(
                [shutil.which("node"), "tests/connected.mjs"], cwd=HERE,
                input=json.dumps(dict(url=url, accounts=accounts, output=str(output))).encode(),
                timeout=150, check=True,
            )
            after, version = read_price(srv)
        with service.service(state, 0) as srv, running(srv):
            if (before, after, version) != (12, 13.5, base+1) or read_price(srv) != (after, version):
                raise RuntimeError("price or revision not persisted")
        report = dict(index=hashlib.sha256((DIST/"index.html").read_bytes()).hexdigest(),
                      before=before, after=after, revisionDelta=version-base, restart="PASS", environment="loopback")
        (output/"result.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(json.dumps(report))


if __name__ == "__main__":
    main()
