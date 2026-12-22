"""US13. A manually confirmed order and eating are independent assertions."""
import unittest
import test_ledger
import ledger


class ReportOrders(unittest.TestCase):
    setUp=test_ledger.Ledger.setUp
    post=test_ledger.Ledger.post
    get=test_ledger.Ledger.get
    denied=test_ledger.Ledger.denied

    def test_partial_import_and_isolation(self):
        profile=self.get()["profile"]
        data=dict(self.manual,day="",source="手录订单")
        result=self.post("orders",data)
        self.assertTrue(self.post("orders",data,result["requestId"],0)["replay"])
        r=self.get("report",range="unknown")["report"]
        self.assertEqual((r["ordered"],r["count"],r["liked"]),(1,0,0))
        self.assertEqual(self.get("report",range="last7")["report"]["ordered"],0)
        self.assertEqual(self.get("report",user=self.b)["report"]["ordered"],0)
        key=r["orders"][0]["id"]
        self.denied(404,self.post,"orders",dict(id=key,delete=True),user=self.b)
        self.post("orders",dict(id=key,day=self.day))
        self.assertEqual(self.get("report",range="last7")["report"]["ordered"],1)
        self.post("meals",dict(self.manual,rating="喜欢"))
        r=self.get("report")["report"]
        self.assertEqual((r["ordered"],r["count"],r["liked"]),(1,1,1))
        self.post("orders",dict(id=key,delete=True))
        self.assertEqual(self.get("report")["report"]["ordered"],0)
        self.assertEqual(self.get()["profile"],profile)
        ledger.check_snapshot(self.c,self.a["uid"])

    def test_merge_undo_and_distinct_records(self):
        same=lambda: self.post("meals",self.manual)["result"]["id"]
        first,second=same(),same()
        other=self.post("meals",dict(self.manual,name="豆浆"))["result"]["id"]
        self.denied(400,self.post,"meals",dict(id=first,merge=other))
        self.denied(400,self.post,"meals",dict(id=first,merge=first))
        merged=self.post("meals",dict(id=first,merge=second))
        self.assertEqual(self.get("report")["report"]["count"],2)
        self.post("undo",dict(target=merged["requestId"]))
        self.assertEqual(self.get("report")["report"]["count"],3)
        self.post("meals",dict(id=second,rating="喜欢"))
        self.denied(400,self.post,"meals",dict(id=first,merge=second))
