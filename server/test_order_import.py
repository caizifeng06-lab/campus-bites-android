"""US17 private drafts, list heuristics, authorization and atomic confirmation."""
import base64
import os
import subprocess
import unittest
from unittest.mock import patch

import catalog_store as store
import ledger
import order_import as scan
import server
import test_ledger


def item(**kw):
    return dict(dict(name="鸡蛋面",location="南门小店",day="",period="",priceCents=950,
                     sourceKey="d"*64,allowSimilar=False),**kw)


def batch(*rows):
    return dict(kind="order_import",version=1,confirmed=True,platform="meituan",items=list(rows))


def lines():
    return [(170,50,"南门小店",.94),(366,50,"（分店）",.79),(818,48,"已完成",.82),
            (172,107,"满减 5 元",.94),(259,211,"鸡蛋面",.86),(816,222,"¥9.50",.88),
            (816,262,"共1件",.95),(816,331,"再来一单",.87),
            (168,506,"北区饭堂",.88),(813,500,"已完成",.79),(170,558,"2026-01-02 12:16",.94),
            (816,688,"￥10.2",.88),(816,731,"共2件",.84),(59,795,"脆皮鸡...",.9),
            (277,795,"无需餐具",.97),(814,858,"再来一单",.97)]


class Parse(unittest.TestCase):
    def test_cards_not_discounts_or_tableware(self):
        rows=scan.cards(lines(),960)
        self.assertEqual(len(rows),2)
        self.assertEqual((rows[0]["location"],rows[0]["name"],rows[0]["priceCents"]),
                         ("南门小店（分店）","鸡蛋面",950))
        self.assertEqual((rows[0]["day"],rows[0]["period"]),("",""))
        self.assertEqual((rows[1]["name"],rows[1]["priceCents"],rows[1]["day"],rows[1]["period"]),
                         ("",1020,"2026-01-02","午餐"))
        self.assertIn("脆皮鸡",rows[1]["hint"])

    def test_uncertain_or_ambiguous_amount_and_names_are_not_guessed(self):
        for text,score in [("￥19",.3),("￥99.999",.88),("优惠￥9",.9)]:
            altered=lines()
            altered[4]=(259,211,"鸡蛋面",.3)
            altered[5]=(822,222,text,score)
            row=scan.cards(altered,960)[0]
            self.assertEqual((row["priceCents"],row["name"]),(None,""))
        self.assertIsNone(scan.cards(lines()+[(819,225,"¥12",.8)],960)[0]["priceCents"])

    def test_never_extract_contact_details_or_cancelled(self):
        altered=lines()
        altered[4]=(259,211,"收货地址 13900000000",.9)
        private=scan.cards(altered,960)
        self.assertNotIn("13900000000",str(private))
        altered[2]=(818,48,"已取消",.94)
        self.assertEqual(len(scan.cards(altered,960)),1)
        self.assertEqual(scan.cards([],960),[])


class Import(unittest.TestCase):
    setUp=test_ledger.Ledger.setUp
    post=test_ledger.Ledger.post
    get=test_ledger.Ledger.get
    denied=test_ledger.Ledger.denied

    def test_batch_replay_private_and_undo(self):
        data=batch(item(),item(sourceKey="e"*64,name="粥",priceCents=None,day=self.day))
        r=self.post("orders",data)
        self.assertTrue(self.post("orders",data,r["requestId"],0)["replay"])
        self.assertEqual(self.get("report",user=self.b)["report"]["ordered"],0)
        report=self.get("report")["report"]
        self.assertEqual((report["ordered"],report["count"],report["liked"]),(2,0,0))
        self.assertEqual(self.get("report",range="unknown")["report"]["ordered"],1)
        self.assertTrue(all(o["source"]=="美团订单" for o in report["orders"]))
        ledger.check_snapshot(self.c,self.a["uid"])
        self.post("undo",dict(target=r["requestId"]))
        self.assertEqual(self.get("report")["report"]["ordered"],0)

    def test_confirmation_and_duplicates(self):
        for data in (batch(),batch(item(priceCents=True)),batch(item(period="错")),
                     batch(item(day="2099-01-01")),batch(item(),item()),
                     batch(item())|dict(confirmed=False),batch(item())|dict(platform="jd"),
                     batch(item(jpeg="unknown")),batch(item(name="",location=""))):
            self.denied(400,self.post,"orders",data)
        self.post("orders",batch(item()))
        self.denied(409,self.post,"orders",batch(item(allowSimilar=True)))
        self.denied(409,self.post,"orders",batch(item(sourceKey="e"*64)))
        self.post("orders",batch(item(sourceKey="e"*64,allowSimilar=True)))
        self.post("orders",batch(item()),user=self.b)
        self.assertEqual(self.get("report",user=self.b)["report"]["ordered"],1)

    def test_edit_remove_and_reimport_when_undated(self):
        self.post("orders",batch(item(name="")))
        row=self.get("report")["report"]["orders"][0]
        self.post("orders",dict(id=row["id"],name="新名字",period="",priceCents=951))
        updated=self.get("report")["report"]["orders"][0]
        self.assertEqual((updated["source"],updated["priceCents"],updated["sourceKey"]),
                         ("美团订单",951,"d"*64))
        self.post("orders",dict(id=row["id"],delete=True))
        self.post("orders",batch(item(name="")))
        self.assertEqual(self.get("report")["report"]["ordered"],1)

    @patch("order_import.run_ocr")
    def test_recrop_width_or_spaces_prompt_never_merge(self,ocr):
        ocr.return_value=lines(),960
        saved="南门 小店(分店)"
        self.post("orders",batch(item(location=saved)))
        row=self.scan()["items"][0]
        self.assertTrue(row["similar"])
        self.assertFalse(row["duplicate"])
        edited=item(location=row["location"],sourceKey=row["sourceKey"])
        self.denied(409,self.post,"orders",batch(edited))
        self.assertEqual(self.get("report")["report"]["ordered"],1)
        self.post("orders",batch(edited|dict(allowSimilar=True)))
        report=self.get("report")["report"]
        self.assertEqual(report["ordered"],2)
        self.assertCountEqual([o["location"] for o in report["orders"]],[saved,row["location"]])

    def test_similar_excludes_distinct_branches_dates_or_amounts(self):
        left=item(location="南门 Ａ 店（西区）",day="2026-01-03")
        right=item(location="南门a店(西区)")
        self.assertTrue(scan.similar(left,right))
        for delta in (dict(location="南门A店(东区)"),dict(location=""),dict(priceCents=949),
                      dict(priceCents=None),dict(day="2026-01-02")):
            self.assertFalse(scan.similar(left,right|delta))

    def scan(self,**overrides):
        req=dict(version=1,kind="order_import",consent=True,platform="meituan",
                 jpeg=base64.b64encode(b"\xff\xd8\xffdummy\xff\xd9").decode())
        return scan.route(self.c,self.a,"POST",req|overrides,"")

    @patch("order_import.run_ocr")
    def test_refusal_invalid_provider_and_auth(self,ocr):
        self.denied(401,server.route,self.c,"POST","/v2/order-import","",{})
        self.denied(403,self.scan,consent=False)
        self.denied(400,self.scan,version=True)
        self.denied(400,self.scan,jpeg="bad")
        self.denied(400,self.scan,uid="other")
        for platform in ("eleme","jd"):
            self.denied(503,self.scan,platform=platform)
        ocr.assert_not_called()

    @patch("order_import.run_ocr")
    def test_draft_only_no_write_and_identical_reupload(self,ocr):
        ocr.return_value=lines(),960
        rev=self.get()["revision"]
        rows=self.scan()["items"]
        self.assertEqual(self.get()["revision"],rev)
        self.assertEqual(self.get("report")["report"]["ordered"],0)
        self.post("orders",batch(item(sourceKey=rows[0]["sourceKey"])))
        self.assertTrue(self.scan()["items"][0]["duplicate"])
        self.assertFalse(self.scan()["items"][1]["duplicate"])

    def test_disabled_timeout_and_malformed_worker(self):
        with patch.dict(os.environ,{"CB_ORDER_PYTHON":""}):
            self.denied(503,self.scan)
        with patch.dict(os.environ,{"CB_ORDER_PYTHON":__import__("sys").executable}),patch.object(subprocess,"run") as run:
            with scan._SLOT,self.assertRaises(store.Problem) as err:
                self.scan()
            self.assertEqual(err.exception.status,429)
            self.assertGreater(err.exception.body["retryAfter"],0)
            run.assert_not_called()
            run.side_effect=subprocess.TimeoutExpired("worker",20)
            self.denied(504,self.scan)
            run.side_effect=None
            run.return_value=subprocess.CompletedProcess([],0,stdout=b"[]")
            self.denied(502,self.scan)
