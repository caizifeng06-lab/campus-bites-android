"""No file replacements or desktop automation. Run with the bundled document Python."""
from io import BytesIO
from unittest import TestCase, main
from zipfile import ZipFile

import delivery_docs as dd


class DeliveryDocs(TestCase):
    def setUp(self):
        self.history=dd.history()
        self.base=dd.documents()[1].read_bytes()
        self.first=self.history[0]

    def test_story_pages_keep_two_numbers_and_the_supplied_footer(self):
        dd.verify_page(1,2,"食间项目 用户故事 3 1. 【US01】菜单 2. 【US02】选餐")
        dd.verify_page(1,17,"食间项目 用户故事 18 【US31】管理 【US32】纯云")
        dd.verify_page(7,1,"软件测试用例 第 2 页 目录")
        for sample in ("食间项目 用户故事 30 【US01】【US02】",
                       "食间项目 用户故事 3 【US02】【US01】",
                       "食间项目 用户故事 3 【US01】",
                       "食间项目 用户故事 3 【US01】【US02】【US03】"):
            with self.assertRaises(ValueError):
                dd.verify_page(1,2,sample)

    def test_course_reference_and_execution_sequences_are_distinct(self):
        stories,order,links=dd.course_tables()
        dd.verify_tables(stories,order,links)
        for broken in (links[::-1],[links[0]|{"1号稿页码":"18"}]+links[1:],
                       [links[0]|{"验收条件":"US32-01 至 US32-04"}]+links[1:]):
            with self.assertRaises(ValueError):
                dd.verify_tables(stories,order,broken)
        with self.assertRaises(ValueError):
            dd.verify_tables(stories,order[::-1],links)

    def test_batch_grammar(self):
        for patch in (dict(id="??"),dict(head="not-a-commit"),dict(stories=["US99"]),
                      dict(issues=[0]),dict(tests=""),dict(evidence="C:\\private\\note.txt")):
            with self.subTest(patch),self.assertRaises(ValueError):
                dd.validate([self.first|patch])
        with self.assertRaises(ValueError):
            dd.validate([self.first,self.first])

    def test_outputs_have_distinct_purpose(self):
        texts=[dd.appendix(k,self.history) for k in dd.documents()]
        self.assertEqual(len(set(texts)),4)
        for text in texts:
            self.assertIn("不计入".encode(),text)
            for row in self.history:
                self.assertIn(row["head"].encode(),text)
                self.assertIn(row["pending"].encode(),text)

    def test_round_is_not_classified_as_development(self):
        text=dd.appendix(7,[self.first|dict(id="P0/R01")])
        self.assertNotIn("不计入".encode(),text)
        self.assertIn("P0/R01".encode(),text)
        self.assertNotIn("正式验收通过".encode(),text)

    def test_lossless_repeat_and_update(self):
        body=dd.appendix(1,self.history)
        updated=dd.rewrite(self.base,body)
        self.assertEqual(dd.rewrite(updated,body),updated)
        with ZipFile(BytesIO(self.base)) as src, ZipFile(BytesIO(updated)) as dest:
            self.assertEqual(src.namelist(),dest.namelist())
            for name in src.namelist():
                if name==dd.XML:
                    self.assertEqual(dd.original(src.read(name)),dd.original(dest.read(name)))
                else:
                    self.assertEqual(src.read(name),dest.read(name))
        changed=dd.rewrite(updated,dd.appendix(1,self.history+[self.first|dict(id="P2/R999")]))
        self.assertNotEqual(changed,updated)
        with self.assertRaises(ValueError):
            dd.rewrite(changed,body)

    def test_corruption_stops_update(self):
        with ZipFile(BytesIO(dd.rewrite(self.base,dd.appendix(1,self.history)))) as src:
            raw=src.read(dd.XML)
        with self.assertRaises(ValueError):
            dd.original(raw.replace(self.first["head"].encode(),b"deadbee"))


if __name__=="__main__":
    main()
