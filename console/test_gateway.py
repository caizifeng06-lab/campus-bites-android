"""Exercise the console boundary using disposable local WSGI requests only."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
if __package__:
    from . import gateway
else:
    import gateway

server = gateway.server
BASE = "/console-api"
ORIGIN = "https://campus-admin.qianban.cloud"


def invoke(app, path, body=None, *, method=None, origin=ORIGIN, token=None, **headers):
    raw = json.dumps(body).encode() if body is not None else b""
    route, _, query = path.partition("?")
    env = {
        "REQUEST_METHOD": method or ("POST" if body is not None else "GET"),
        "PATH_INFO": route, "QUERY_STRING": query, "REMOTE_ADDR": "127.0.0.1",
        "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json",
        "wsgi.input": BytesIO(raw),
    }
    if origin is not None:
        env["HTTP_ORIGIN"] = origin
    if token:
        env["HTTP_AUTHORIZATION"] = "Bearer " + token
    env.update(headers)
    response = []

    def start(status, fields):
        response.append((int(status.split()[0]), dict(fields)))

    data = b"".join(app(env, start))
    (status, meta), = response
    if meta["Content-Type"].startswith("application/json"):
        data = json.loads(data)
    return status, meta, data


class ConsoleGateway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.db = Path(tmp.name) / "temporary.sqlite"
        cls.service = staticmethod(gateway.make_app(cls.db))
        cls.password = secrets.token_urlsafe(24)
        with closing(server.connect(cls.db)) as db, db:
            server.policy.install(db)
            server.catalog_store.bump(db)
            server.create_user(db, "reviewer", cls.password, "maintainer", "粤海")
            server.create_user(db, "pupil", cls.password)

    def request(self, path, body=None, expected=200, **kwargs):
        status, headers, data = invoke(self.service, BASE + path, body, **kwargs)
        self.assertEqual(expected, status, path)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        return data

    def test_login_real_session_scope_logout_and_no_private_projections(self):
        account = self.request("/v1/login", dict(user="reviewer", password=self.password))
        key = account["token"]
        self.assertEqual(self.request("/v2/admin/session", token=key)["scopes"], ["粤海"])
        self.request("/v2/admin/users", expected=403, token=key)
        self.request("/v2/admin/changes?" + urlencode({"campus":"丽湖"}), expected=403, token=key)
        self.request("/v2/admin/summary?" + urlencode({"campus":"粤海","period":"午餐"}), token=key)
        self.request("/v2/me", expected=404, token=key)
        self.assertTrue(self.request("/v1/logout", {}, token=key)["ok"])
        self.request("/v2/admin/session", expected=401, token=key)

    def test_student_login_revoked_without_returning_token_or_disabling_android(self):
        with closing(server.connect(self.db)) as db, db:
            phone = server.login(db,"pupil",self.password)["token"]
        failure = self.request("/v1/login",dict(user="pupil",password=self.password),403)
        self.assertEqual({"error":"no_scope"}, failure)
        for path in ("/v1/changes", "/v2/media-changes"):
            self.request(path,{},403,token=phone)
        self.request("/v2/admin/session",expected=403,token=phone)
        self.request("/v2/me",expected=404,token=phone)
        with closing(server.connect(self.db)) as db:
            self.assertEqual(1,db.execute("SELECT count(*) FROM sessions WHERE owner='pupil'").fetchone()[0])
        android = server.application(self.db)
        self.assertEqual(200,invoke(android,"/v2/me",token=phone,origin=None)[0])
        self.assertEqual(200,invoke(android,"/v1/logout",{},token=phone,origin=None)[0])

    def test_boundary_no_other_prefix_or_private_or_unlisted_operations(self):
        for path in ("/","/index.html","/v1/login","/_lab/v2/bootstrap","/console-api","/console-apiX/v2/bootstrap"):
            self.assertEqual(404,invoke(self.service,path)[0],path)
        for path in ("/health","/v1/data/pupil","/v1/register","/v2/me","/v2/me/meals","/v2/me/orders",
                     "/v2/selection","/v2/heat/read","/v2/order-import","/v2/ai/meal","/v2/reviews/mine",
                     "/v2/admin/unknown","/v2/admin/users/someone",
                     "/v2/admin/session/","//v2/bootstrap","/v2/../v2/bootstrap","/v2%2fbootstrap",
                     "/v2/admin/session\n","/v2/media/private","/v2/media/o/1/"+"a"*63):
            self.request(path, expected=404)
        for path in ("/v1/register","/v2/ai/meal","/v2/ai/tools","/v2/order-import","/v2/me/profile","/v2/lists/open",
                     "/v2/rooms/join","/v2/admin/unknown","/v2/admin/config/drafts/bad/review"):
            self.request(path,{},404)
        for path in ("/v1/login","/v1/changes","/v2/media-changes"):
            self.request(path,expected=405)
        self.request("/v2/admin/session",{},405)
        self.request("/v2/bootstrap",expected=405,method="OPTIONS")
        self.request("/v1/logout",{},405,method="DELETE")

    def test_origins_content_and_no_fallback(self):
        for origin in (None,"","null","http://campus-admin.qianban.cloud",
                       ORIGIN+"/",ORIGIN+".example",ORIGIN+", "+ORIGIN):
            self.request("/v1/login",{},403,origin=origin,HTTP_X_FORWARDED_HOST=ORIGIN)
            self.request("/v1/logout",{},403,origin=origin)
            if origin is not None:
                self.request("/v2/bootstrap",expected=403,origin=origin)
        self.request("/v1/login?extra=1",{},400)
        self.request("/v1/logout",{},415,CONTENT_TYPE="text/plain")
        self.request("/v1/login",{},413,CONTENT_LENGTH=str(server.MAX_BODY+1))
        self.request("/v2/bootstrap",{},400,method="GET")
        boot = self.request("/v2/bootstrap",origin=None)
        self.request("/v1/menus?" + urlencode({"campus":"粤海","kind":"周边"}),origin=None)
        self.request("/v1/catalog?" + urlencode({"campus":"粤海","period":"午餐","day":boot["day"]}))

    def test_shared_per_worker_limit_cannot_be_reset_by_forwarded_headers(self):
        limits = server.LoginLimit()
        for _ in range(80):
            limits.check("127.0.0.1",secrets.token_hex(8))
        with patch.object(server,"LoginLimit",return_value=limits):
            app = gateway.make_app(self.db)
        status, headers, data = invoke(app,BASE+"/v1/login",dict(user="reviewer",password=self.password),
                                      HTTP_X_FORWARDED_FOR="192.0.2.1",HTTP_FORWARDED="for=192.0.2.2")
        self.assertEqual(429,status)
        self.assertEqual(int(headers["Retry-After"]),data["retryAfter"])
        self.assertNotIn("token",data)

    def test_console_endpoints_have_exact_verbs_and_paths(self):
        key = str(uuid4())
        reads = [
            "/v2/admin/session","/v2/admin/summary","/v2/admin/users","/v2/admin/audit",
            "/v2/admin/changes","/v2/admin/changes/"+key,"/v2/admin/config",
            "/v2/admin/config/drafts","/v2/admin/config/drafts/"+key,"/v2/admin/config/history",
            "/v2/admin/venues","/v2/admin/venue-changes","/v2/admin/media","/v2/admin/review-reports",
            "/v2/media-changes/"+key,"/v2/reviews/queue",
        ]
        writes = [
            "/v1/changes","/v1/changes/"+key+"/review","/v2/admin/users/opaque_id/access",
            "/v2/admin/audit/"+key+"/revert","/v2/admin/config/drafts","/v2/admin/config/preview",
            "/v2/admin/config/drafts/"+key+"/review","/v2/admin/config/drafts/"+key+"/withdraw",
            "/v2/admin/venue-changes","/v2/admin/venue-changes/preview",
            "/v2/admin/venue-changes/"+key+"/review","/v2/admin/media/"+key+"/actions",
            "/v2/media-changes","/v2/media-changes/"+key+"/withdraw","/v2/reviews/"+key+"/decide",
        ]
        for path in reads:
            self.request(path,expected=401)
        for path in writes:
            self.request(path,{},401)

    def test_public_image_binary_and_revoked_response(self):
        path = "/v2/media/"+str(uuid4())+"/2/"+"a"*64
        image = (Path(__file__).resolve().parents[1]/"tools/demo-media/ref_wontons-1920.jpg").read_bytes()
        with patch.object(server.media,"fetch",return_value=("image/jpeg",image)) as fetch:
            status, headers, data = invoke(self.service,BASE+path,origin=None)
            self.assertEqual((200,"image/jpeg",len(image)),(status,headers["Content-Type"],len(data)))
            self.assertTrue(data==image)
            self.assertTrue(fetch.call_args.kwargs["public"])
            self.assertEqual(fetch.call_args.args[1],path)
        self.request(path,expected=404,origin=None)

    def test_no_internal_error_details_or_forwarded_identity(self):
        seen = []

        def broken(env, start):
            seen.append(env)
            raise RuntimeError("private-storage-detail")

        with patch.object(server,"application",return_value=broken):
            service = gateway.make_app(self.db)
        status, _, result = invoke(service,BASE+"/v2/bootstrap",HTTP_X_FORWARDED_FOR="192.0.2.9",
                                   HTTP_X_REAL_IP="192.0.2.7",HTTP_COOKIE="ignored",HTTP_FORWARDED="for=proxy")
        self.assertEqual(503,status)
        self.assertEqual({"error":"service_unavailable"},result)
        self.assertEqual("127.0.0.1",seen[0]["REMOTE_ADDR"])
        for key in ("HTTP_COOKIE","HTTP_X_FORWARDED_FOR","HTTP_X_REAL_IP","HTTP_FORWARDED"):
            self.assertNotIn(key,seen[0])


if __name__ == "__main__":
    unittest.main()
