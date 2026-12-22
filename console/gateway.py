"""Same-origin WSGI entry point for the separately deployed administration site.

From the repository root use console.gateway.make_app(Path(...)) once per worker.
Serve on loopback behind the site's HTTPS reverse proxy. Preserve the full
/console-api/... path, Origin and Authorization. Never send this prefix to
the static SPA fallback. Apply real-client login limits at the edge too, since
all requests from a local proxy share the service's per-address burst limit.

Do not replace the Android service with this entry point. There are no demo
seeds, default database paths, forwarded identities or remote HTTP upstreams.
"""
from http import HTTPStatus
from io import BytesIO
import json
from pathlib import Path
import re

# The existing isolated CLI imports server.py directly. A WSGI loader launched
# from the repository root imports it as a member of the server namespace.
import server
if not hasattr(server, "application"):
    from server import server


PREFIX = "/console-api"
ORIGIN = "https://campus-admin.qianban.cloud"
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_UID = r"[A-Za-z0-9_-]{1,128}"
_GET = re.compile("|".join((
    r"/v1/(?:menus|catalog)", r"/v2/bootstrap",
    rf"/v2/media/{_UID}/[0-9]+/[a-f0-9]{{64}}",
    r"/v2/admin/(?:session|summary|users|audit|media|review-reports|venues|venue-changes)",
    rf"/v2/admin/changes(?:/{_UUID})?",
    rf"/v2/admin/config(?:/history|/drafts(?:/{_UUID})?)?",
    rf"/v2/media-changes/{_UUID}", r"/v2/reviews/queue",
)))
_POST = re.compile("|".join((
    r"/v1/(?:login|logout)", rf"/v1/changes(?:/{_UUID}/review)?",
    rf"/v2/admin/users/{_UID}/access", rf"/v2/admin/audit/{_UUID}/revert",
    rf"/v2/admin/config/(?:preview|drafts(?:/{_UUID}/(?:review|withdraw))?)",
    rf"/v2/admin/venue-changes(?:/preview|/{_UUID}/review)?",
    rf"/v2/admin/media/{_UUID}/actions", rf"/v2/media-changes(?:/{_UUID}/withdraw)?",
    rf"/v2/reviews/{_UUID}/decide",
)))


def _error(start, status, code, extra=()):
    data = json.dumps({"error":code}, separators=(",",":")).encode()
    headers = [("Content-Type","application/json; charset=utf-8"),
               ("Content-Length",str(len(data))), ("Cache-Control","no-store"),
               ("X-Content-Type-Options","nosniff")]
    start(f"{status} {HTTPStatus(status).phrase}", headers + list(extra))
    return [data]


def _call(api, env):
    # Buffer the bounded response before committing any headers. The existing
    # service returns one JSON or image chunk, never a streaming response.
    reply = []
    def capture(status, headers):
        reply.append((status, headers))

    parts = api(env, capture)
    try:
        data = b"".join(parts)
    finally:
        if hasattr(parts, "close"):
            parts.close()
    (status, headers), = reply
    return status, headers, data


def _internal(api, method, path, auth, address):
    return _call(api, {
        "REQUEST_METHOD":method, "PATH_INFO":path, "QUERY_STRING":"",
        "REMOTE_ADDR":address, "HTTP_AUTHORIZATION":auth, "CONTENT_LENGTH":"0",
        "wsgi.input":BytesIO(),
    })


def make_app(db: Path):
    """Build a single restricted adapter, sharing the backend's login limiter."""
    api = server.application(db)

    def gateway(env, start_response):
        method = env.get("REQUEST_METHOD","")
        request_path = env.get("PATH_INFO","")
        if not request_path.startswith(PREFIX + "/"):
            return _error(start_response,404,"unknown_endpoint")
        path = request_path[len(PREFIX):]
        methods = [verb for verb,pattern in (("GET",_GET),("POST",_POST)) if pattern.fullmatch(path)]
        if not methods:
            return _error(start_response,404,"unknown_endpoint")
        if method not in methods:
            return _error(start_response,405,"method_not_allowed",[("Allow",", ".join(methods))])
        if (method == "POST" or "HTTP_ORIGIN" in env) and env.get("HTTP_ORIGIN") != ORIGIN:
            return _error(start_response,403,"origin_forbidden")
        length = env.get("CONTENT_LENGTH") or "0"
        if not re.fullmatch("[0-9]{1,12}",length) or env.get("HTTP_TRANSFER_ENCODING"):
            return _error(start_response,400,"bad_length")
        if int(length) > server.MAX_BODY:
            return _error(start_response,413,"too_large")
        if method == "POST":
            if env.get("QUERY_STRING"):
                return _error(start_response,400,"bad_query")
            if env.get("CONTENT_TYPE","").split(";")[0].strip().lower() != "application/json":
                return _error(start_response,415,"json_required")
        elif int(length):
            return _error(start_response,400,"bad_fields")

        # Only pass the fields the service consumes. In particular, forwarding
        # headers and cookies can never grant access or select a rate bucket.
        forwarded = {key:env[key] for key in (
            "REQUEST_METHOD","REMOTE_ADDR","CONTENT_TYPE","CONTENT_LENGTH",
            "QUERY_STRING","HTTP_AUTHORIZATION","HTTP_ACCEPT_ENCODING","wsgi.input",
        ) if key in env}
        forwarded["PATH_INFO"] = path
        address = forwarded.get("REMOTE_ADDR","")
        auth = forwarded.get("HTTP_AUTHORIZATION","")
        try:
            # Some shared endpoints also support student clients on Android.
            # Reuse the service's live role, campus and revocation checks here.
            if path.startswith(("/v1/changes","/v2/media-changes","/v2/reviews/")):
                checked, _, _ = _internal(api,"GET","/v2/admin/session",auth,address)
                if not checked.startswith("200 "):
                    code = int(checked.split()[0])
                    if code in (401,403):
                        return _error(start_response,code,"session_expired" if code==401 else "forbidden")
                    return _error(start_response,503,"service_unavailable")
            status, headers, data = _call(api,forwarded)
            if path == "/v1/login" and status.startswith("200 "):
                identity = json.loads(data)
                if identity.get("role") != "maintainer" or not identity.get("scopes"):
                    # Revoke only this newly created session, never the user's
                    # pre-existing Android session. Do not release its token.
                    _internal(api,"POST","/v1/logout","Bearer "+identity["token"],address)
                    return _error(start_response,403,"no_scope")
        except Exception:
            return _error(start_response,503,"service_unavailable")

        if not any(key.lower()=="x-content-type-options" for key,_ in headers):
            headers = [*headers,("X-Content-Type-Options","nosniff")]
        start_response(status,headers)
        return [data]

    return gateway
