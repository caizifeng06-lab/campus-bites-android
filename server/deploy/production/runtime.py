"""Project service entrypoint inside its read-only service root."""
import http.client
import json
from pathlib import Path
import socket
import sys
import time

sys.path[:0] = ["/release/server", "/release/packages"]
import server
import meal_assistant
import gateway

settings = json.loads(Path("/settings").read_text())
class Provider(http.client.HTTPSConnection):
    def __init__(self, host, timeout=None):
        if host != "api.deepseek.com":
            raise ValueError("provider unavailable")
        super().__init__(host, timeout=settings["timeout"])

    def connect(self):
        # The local relay is a Unix socket. HTTPConnection.connect would set TCP_NODELAY.
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(self.timeout)
            sock.connect("/run/provider.sock")
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)

class Transport:
    HTTPSConnection = Provider

if settings["enabled"]:
    meal_assistant.http = type("ProviderHTTP", (), {"client": Transport})
    meal_assistant.engine = meal_assistant.Assistant(Path("/provider-key").read_text().strip(), settings["limit"])

database = Path("/var/lib/campus-bites/sync.sqlite3")
backend = server.application(database)
console = gateway.make_app(database)
GROUPS = {"login", "register", "catalog", "menus", "media", "bootstrap", "admin", "me",
          "ai", "reviews", "changes", "selection", "preview", "order-import", "directory"}

def app(env, start_response):
    # Never record paths, identifiers, query parameters, IPs, headers, bodies or model text.
    started = time.monotonic()
    parts = env.get("PATH_INFO", "").split("/")
    group = parts[2] if len(parts) > 2 and parts[2] in GROUPS else "other"

    def report(status, headers, exc_info=None):
        elapsed = int(1000 * (time.monotonic() - started))
        code = int(status.split()[0])
        if code >= 400 or elapsed >= 2000:
            print(f"CB_EVENT {group} {code} {elapsed}ms", file=sys.stderr, flush=True)
        return start_response(status, headers, exc_info)

    # The production vhost preserves the prefix and supplies a fixed Host.
    # Never let a request on that host bypass the console gateway.
    if env.get("HTTP_HOST") == "campus-admin.qianban.cloud":
        return console(env, report)
    if env.get("PATH_INFO", "").startswith("/console-api"):
        report("404 Not Found", [("Content-Type","application/json"),("Cache-Control","no-store")])
        return [b'{"error":"unknown_endpoint"}']
    return backend(env, report)
