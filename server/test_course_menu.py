"""The course APK uses the ordinary cloud routes with explicit sample prices."""
from contextlib import closing
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from test_support import fixture, server
from test_ai_dispatch import response
import meal_assistant

LUNCH = dict(campus="粤海", day="2026-12-21", period="午餐", moneyVersion=2, budgetCents=1500, light=True)


class CourseMenu(TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.api = server.application(self.db)

    def call(self, path, body=None, *, course=True, token=None, code=200):
        raw = json.dumps(body).encode() if body is not None else b""
        path, _, query = path.partition("?")
        env = dict(REQUEST_METHOD="POST" if raw else "GET", PATH_INFO=path, QUERY_STRING=query,
                   CONTENT_LENGTH=str(len(raw)), CONTENT_TYPE="application/json")
        if course:
            env["QUERY_STRING"] += ("&" if query else "") + "cbMenu=course-v1"
        if token:
            env["HTTP_AUTHORIZATION"] = "Bearer "+token
        env["wsgi.input"] = BytesIO(raw)
        status = []
        data = json.loads(b"".join(self.api(env, lambda s, h: status.append(int(s[:3])))))
        self.assertEqual(status,[code],data.get("error"))
        return data

    def test_menu_is_request_scoped_and_does_not_verify_supply(self):
        normal = self.call("/v2/selection", LUNCH, course=False)
        self.assertEqual(normal["state"],"pending")
        for campus in ("粤海","丽湖"):
            for period in ("早餐","午餐","晚餐","夜宵"):
                page = self.call("/v2/selection",dict(LUNCH,campus=campus,period=period))
                self.assertGreater(page["total"],0,(campus,period))
                for row in page["items"]:
                    self.assertEqual(row["supplyState"],"course")
                    self.assertEqual(row["verifiedAt"],0)
                    self.assertEqual(row["knownFree"],[])
                    self.assertLessEqual(row["priceCents"],1500)
                    self.assertIn("清淡",row["tags"])
        self.assertEqual(normal,self.call("/v2/selection", LUNCH, course=False))
        with closing(server.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM menu_checks").fetchone()[0],0)

    def test_gateway_rejects_invalid_and_repeated_menu_parameters(self):
        for query in ("cbMenu=v2","cbMenu=course-v1&cbMenu=course-v1"):
            self.call("/v2/selection?"+query,LUNCH,course=False,code=400)
        self.assertEqual(self.call("/v2/selection",LUNCH,course=False)["state"],"pending")

    def test_menu_detail_price_boundaries_and_discovery(self):
        for cents in (949,950,951):
            page=self.call("/v2/selection",dict(LUNCH,budgetCents=cents))
            if cents<950:
                self.assertFalse(page["items"])
                continue
            item,=page["items"]
            self.assertEqual((item["name"],item["priceCents"]),("清汤抄手",950))
            url="/v2/offers/"+item["id"]+"?"+urlencode({k:LUNCH[k] for k in ("campus","day","period")})
            self.assertEqual(self.call(url)["item"]["priceCents"],950)
            self.assertEqual(self.call(url,course=False)["item"]["status"],"待核实")
        cards=self.call("/v2/directory",dict(LUNCH,onlyActive=True))
        self.assertTrue(cards["items"])
        for store in cards["items"]:
            self.assertGreater(store["courseAvailable"],0)
            self.assertEqual(store["available"],store["courseAvailable"])
        self.assertFalse(self.call("/v2/selection",dict(LUNCH,exclude=["花生"]))["items"])

    def test_compare_course_portions_without_changing_source_spec(self):
        page=self.call("/v2/selection",LUNCH)
        first,second=page["items"][:2]
        query=urlencode(dict(campus=LUNCH["campus"],day=LUNCH["day"],period=LUNCH["period"],
                             left=first["id"],right=second["id"]))
        pair=self.call("/v2/compare?"+query)
        self.assertEqual([item["spec"] for item in pair["items"]],["单份","单份"])
        self.assertEqual(pair["differenceCents"],-100)
        original=self.call("/v2/compare?"+query,course=False)
        self.assertIsNone(original["differenceCents"])
        self.assertEqual(original["items"][0]["spec"],"")

    def test_tool_search_and_confirm_use_the_same_dishes(self):
        with closing(server.connect(self.db)) as c,c:
            password=uuid4().hex
            server.create_user(c,"studentdemo",password)
            token=server.login(c,"studentdemo",password)["token"]
        page=self.call("/v2/selection", LUNCH,token=token)
        self.assertGreaterEqual(len(page["items"]),2)
        pins={key:page[key] for key in server.public_api.PINS}
        scope=dict(LUNCH,**pins,action="rank")
        with patch.object(meal_assistant,"engine",meal_assistant.Assistant("offline")), \
             patch.object(meal_assistant.http.client,"HTTPSConnection") as http:
            reply=http.return_value.getresponse.return_value
            reply.status=200
            reply.read.side_effect=[response("search_meals",{"limit":3}),response("show_results",{})]
            ai=self.call("/v2/ai/tools",dict(version=1,conversation={"version":1},consent=True,scope=scope,
                    requestId=str(uuid4()),text="午餐预算15元，想吃清淡一点，今天有什么推荐？"),token=token)
        self.assertEqual([r["id"] for r in page["items"]],[r["id"] for r in ai["items"]])
        row=ai["items"][0]
        context=dict(scope,revision=row["revision"])
        command=dict(requestId=str(uuid4()),base=0,data=dict(offer=row["id"],context=context))
        receipt=self.call("/v2/me/meals",command,token=token)
        self.assertEqual(receipt["result"]["priceCents"],row["priceCents"])
        self.assertTrue(self.call("/v2/me/meals",command,token=token)["replay"])
