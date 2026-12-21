"""Course tables are evidence indexes, never authorization for a release."""
import csv
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import course_progress as cp


class CourseProgress(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.forms = self.root / "docs/course/forms"
        shutil.copytree(cp.ROOT / "docs/course/forms",self.forms)
        self.index = self.root / "docs/delivery/batches.json"
        self.index.parent.mkdir(parents=True)
        self.evidence = self.index.with_name("sample.md")
        self.evidence.write_text("仅用于测试",encoding="utf-8")
        self.batch = dict(id="T91", date="2026-12-22", title="受限返回", head="abcdef0",
                          stories=["US27"],changes="返回原目标",tests="隔离测试",observed="US27-03 取消后未新增收藏",
                          pending="双端待验",evidence="docs/delivery/sample.md",issues=[9])
        self.record = dict(批次="T91",条件编号="US27-01",环境="隔离 Android",设备="模拟器",
                           系统="API 35",操作="注册",实见="可跳过",待复验="重登",证据="docs/delivery/sample.md",
                           缺陷编号="UX01",发现版本="0.5.0",原偏差="没有入口",影响="无法跳过",修复提交="abcdef0")
        self.input(self.batch)
        self.log(self.record)

    def input(self,*entries):
        self.index.write_text(json.dumps(entries),encoding="utf-8")

    def log(self,*records):
        with (self.forms/"开发实测.csv").open("w",encoding="utf-8-sig",newline="") as out:
            writer = csv.DictWriter(out,fieldnames=cp.COLUMNS)
            writer.writeheader()
            writer.writerows(records)

    def rows(self,name):
        with (self.forms/(name+".csv")).open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))

    def snapshot(self):
        return {p.name:p.read_bytes() for p in self.forms.glob("*.csv")}

    def test_replay_preserves_history_and_does_not_mark_acceptance(self):
        old = self.snapshot()
        conditions = self.rows("逐项验收")
        self.assertTrue(cp.sync(self.root))
        self.assertEqual(old,self.snapshot())
        cp.sync(self.root,apply=True)
        after = self.snapshot()
        self.assertFalse(cp.sync(self.root,apply=True))
        self.assertEqual(after,self.snapshot())
        for name in ("成员与贡献","现场菜品核实","需求访谈","分级迭代","服务端复测明细"):
            self.assertEqual(old[name+".csv"],after[name+".csv"])
        for name in ("缺陷复测","迭代评审","设备验收","修订记录"):
            self.assertTrue(after[name+".csv"].startswith(old[name+".csv"]))
        updated = self.rows("逐项验收")
        self.assertEqual(len(updated),128)
        for a,b in zip(conditions,updated):
            for key in ("标题","条件编号","验收条件","验收人","日期","验收结论"):
                self.assertEqual(a[key],b[key])
            if a["条件编号"] not in ("US27-01","US27-03"):
                self.assertEqual(a,b)
        self.assertIn("可跳过",updated[4]["实际结果"])
        self.assertIn("取消后未新增收藏",updated[6]["实际结果"])
        self.assertEqual(self.rows("设备验收")[-1]["执行人"],"")
        self.assertNotIn("通过",self.rows("设备验收")[-1]["结论"])

    def test_summary_alone_does_not_create_case_or_defect(self):
        self.input(dict(self.batch,observed="设备流程尚未执行"))
        self.log()
        before = self.snapshot()
        cp.sync(self.root,apply=True)
        for f in ("逐项验收","设备验收","缺陷复测"):
            self.assertEqual(before[f+".csv"],self.snapshot()[f+".csv"])
        self.assertIn("受限返回",self.rows("用户故事登记")[1]["当前进度"])

    def test_append_batch_and_refresh_only_own_rows(self):
        cp.sync(self.root,apply=True)
        self.input(self.batch,dict(self.batch,id="T92",observed="US27-03 弱网返回空态"))
        cp.sync(self.root,apply=True)
        self.input(self.batch,dict(self.batch,id="T92",observed="US27-03 弱网可重试"))
        cp.sync(self.root,apply=True)
        result = self.rows("逐项验收")[6]["实际结果"]
        self.assertIn("取消后未新增收藏",result)
        self.assertIn("弱网可重试",result)
        self.assertNotIn("弱网返回空态",result)
        self.assertFalse(cp.sync(self.root))

    def test_invalid_evidence_and_malformed_batches_fail_before_write(self):
        before = self.snapshot()
        for args in (dict(head="other"),dict(stories=["US99"]),dict(date="2026-02-30"),
                     dict(issues=[True]),dict(issues=[-1]),dict(evidence="../sample.md"),
                     dict(evidence="docs/missing.md"),dict(observed="US01-01 假记录"),
                     dict(observed="US27-09 假记录"),dict(title="=1+1")):
            self.input(dict(self.batch,**args))
            with self.subTest(args=args), self.assertRaises(ValueError):
                cp.sync(self.root,apply=True)
            self.assertEqual(before,self.snapshot())
        self.input(self.batch,self.batch)
        with self.assertRaises(ValueError):
            cp.sync(self.root,apply=True)

    def test_conflicting_or_unscoped_notes(self):
        for records in ([self.record,self.record], [dict(self.record,批次="T90")],
                        [dict(self.record,条件编号="US02-01")],
                        [dict(self.record,证据="docs/missing.md")]):
            self.log(*records)
            with self.assertRaises(ValueError):
                cp.sync(self.root,apply=True)


if __name__ == "__main__":
    unittest.main()
