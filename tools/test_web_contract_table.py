"""Only challenge the evidence index. This never starts a server, app or browser."""
from copy import deepcopy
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


if __name__=="__main__":
    unittest.main()
