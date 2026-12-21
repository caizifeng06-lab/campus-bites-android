"""Only challenge the evidence index. This never starts a server, app or browser."""
from copy import deepcopy
import json
import unittest

import web_contract_table as table


class TableTests(unittest.TestCase):
    def setUp(self):
        self.rows=deepcopy(table.read())

    def test_source_and_scope(self):
        table.validate(self.rows)
        self.assertEqual({r["级别"] for r in self.rows},{"P0","P1","P2"})
        self.assertGreaterEqual(len(self.rows),40)

    def test_no_missing_row(self):
        with self.assertRaises(ValueError):
            table.validate(self.rows[:-1])
        with self.assertRaises(ValueError):
            table.validate(self.rows+self.rows[:1])

    def test_missing_contract_or_unsafe_content(self):
        for key,value in (("返回样例","非 JSON"),("参数类型与单位",""),("拒绝",""),("实测证据","C:\\private\\raw"),
                          ("Issue","https://example.org/41"),("提交号","已发布"),("测试命令","")):
            rows=deepcopy(self.rows)
            rows[0][key]=value
            with self.subTest(key),self.assertRaises(ValueError):
                table.validate(rows)

    def test_mock_cannot_count_as_live(self):
        self.rows[0].update(Web模拟="PASS",接口状态="已验证",实测证据="docs/console/testing.md")
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_pending_http_never_counts_as_contract_test(self):
        target=next(row for row in self.rows if row["接口状态"]=="待实现")
        target["服务实测"]="PASS"
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_proposed_write_safeguards(self):
        target=next(row for row in self.rows if row["接口状态"]=="待实现" and row["方法"]=="POST")
        target["参数类型与单位"]="role:str"
        with self.assertRaises(ValueError):
            table.validate(self.rows)

    def test_selection_and_inspection_are_distinct_contracts(self):
        rows={r["编号"]:r for r in self.rows}
        self.assertIn("TRIAL",rows)
        self.assertIn("INSPECT",rows)
        for name,field,value in [
                ("TRIAL","路径","/v2/preview"),
                ("INSPECT","路径","/v2/selection"),
                ("INSPECT","方法","GET"),
                ("SELECT","返回样例",'{"items":[]}'),
                ("TRIAL","返回样例",'{"suggestion":{"deltaCents":100}}'),
                ("INSPECT","返回样例",'{"items":[{"matches":false}]}'),
                ("WITHDRAW","返回样例",'{"state":"withdrawn","explanation":"曾采纳"}')]:
            revised=deepcopy(self.rows)
            next(r for r in revised if r["编号"]==name)[field]=value
            with self.subTest(name=name,field=field),self.assertRaises(ValueError):
                table.validate(revised)

    def test_no_private_proxy_or_superseded_body(self):
        receipt=next(r for r in self.rows if r["编号"]=="RECEIPT")
        sample=json.loads(receipt["返回样例"])
        self.assertIn("liveMealId",sample)
        self.assertNotIn("result",sample)
        receipt["返回样例"]=json.dumps(dict(sample,result={"source":"粘贴"}))
        with self.assertRaises(ValueError):
            table.validate(self.rows)
        for path in ("/v2/me","/v2/me/meals"):
            revised=table.read()
            revised[0].update(路径=path,Web接入="lab 已放行")
            with self.subTest(path=path),self.assertRaises(ValueError):
                table.validate(revised)

    def test_pending_conditions_are_not_a_verified_contract(self):
        row=next(r for r in self.rows if r["编号"]=="PRICE")
        row.update(接口状态="已验证",超时="待测，先查原申请",服务实测="PASS")
        with self.assertRaises(ValueError):
            table.validate(self.rows)


if __name__=="__main__":
    unittest.main()
