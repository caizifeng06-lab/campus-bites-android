"""Course tables are evidence indexes, never authorization for a release."""
import csv
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import course_progress as cp


class FormalRounds(unittest.TestCase):
    """Dry runs over invented entries, never a real course form."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.forms = self.root/"docs/course/forms"
        self.forms.mkdir(parents=True)
        self.index = self.root/"docs/delivery/batches.json"
        self.index.parent.mkdir(parents=True)
        self.index.with_name("sample.md").write_text("合成记录",encoding="utf8")
        self.entry = dict(id="P0/R01",date="2026-12-22",title="隔离轮次",head="a"*40,
                          stories=["US27"],changes="待复验",tests="独立检查",
                          observed="US27-03 不可生成开发观察",pending="试点未执行",
                          evidence="docs/delivery/sample.md",issues=[48])
        self.stories = [f"US{i:02}" for i in range(1,33)]
        self.criteria = [f"{s}-0{i}" for s in self.stories for i in range(1,5)]
        self.table("开发实测",cp.COLUMNS)
        self.table("用户故事登记",["编号","当前进度","证据链接"],self.stories)
        self.table("逐项验收",["条件编号","实际结果","版本或提交","设备或环境","证据或缺陷链接"],self.criteria)
        self.table("迭代评审","轮次 日期 软件版本 本轮目标 关联故事 完成与证据 未完成与原因 改动决定 下轮验收方法".split())
        self.table("修订记录","文档 日期 文档版本 修订说明 对应软件版本或提交".split())
        for name in ("缺陷复测","设备验收","服务端复测明细","分级迭代"):
            self.table(name,["原始记录"],["保留"])

    def table(self,name,fields,keys=()):
        with (self.forms/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as out:
            writer = csv.writer(out)
            writer.writerow(fields)
            writer.writerows([k]+[""]*(len(fields)-1) for k in keys)

    def entries(self,*rows):
        self.index.write_text(json.dumps(rows,ensure_ascii=False),encoding="utf8")

    def test_all_levels_are_validation_only(self):
        old = {p:p.read_bytes() for p in self.forms.iterdir()}
        self.entries(*(self.entry | {"id":key} for key in ("P0/R01","P1/R09","P2/R10","P0/R120")))
        self.assertFalse(cp.sync(self.root))
        self.assertEqual(old,{p:p.read_bytes() for p in old})

    def test_round_does_not_generate_an_observation_or_a_batch(self):
        dev = [dict(self.entry,id=f"D{i:02}",observed=f"US27-03 开发{i}") for i in range(1,17)]
        self.entries(*dev)
        baseline = cp.sync(self.root)
        self.entries(*dev[:8],self.entry,*dev[8:])
        active = cp.batches(self.root,self.stories)
        self.assertEqual(list(active),[r["id"] for r in dev])
        notes = cp.observations(self.root,self.forms,active,self.criteria)
        self.assertEqual([r["批次"] for r in notes],list(active))
        self.assertEqual(baseline,cp.sync(self.root))

    def test_only_canonical_positive_round_ids_can_have_one_slash(self):
        for key in ("P3/R01","D01/R01","P0/R0","P0/R00","P1/R1","P2/R001","P2/R01/",
                    "P0/R01b","P0/R０１","P0/R1２","p0/R01","P0//R01","P0/R-2","P0/../R01"):
            self.entries(dict(self.entry,id=key))
            with self.subTest(key=key),self.assertRaises(ValueError):
                cp.sync(self.root)

    def test_both_record_types_require_unique_ids_evidence_and_safe_fields(self):
        for key in ("P0/R01","D16"):
            sample = dict(self.entry,id=key)
            for patch in (dict(head="bad"),dict(date="2026-13-01"),dict(stories=["US27","US27"]),
                          dict(stories=["US33"]),dict(issues=[True]),dict(evidence="docs/not-found.md"),
                          dict(title="=123"),dict(changes="待核查 /home/test/data"),
                          dict(tests="日志 /Users/example/raw"),dict(observed="Bearer token"),
                          dict(pending=""),dict(extra="unexpected")):
                self.entries(sample | patch)
                with self.subTest(key=key,fields=list(patch)),self.assertRaises(ValueError):
                    cp.sync(self.root)
            self.entries(sample,sample)
            with self.assertRaises(ValueError):
                cp.sync(self.root)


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
