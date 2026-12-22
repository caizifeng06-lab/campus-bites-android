"""Positive and negative controls for review records. No app, network or user data."""
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import experience as e

HOME = "app/src/main/java/cn/campusbites/Home.kt"
NOTE = "docs/reviews/example.md"
SAMPLE = """- 关联任务：#50
- 用户任务：学生在课间选择符合预算的菜
- 保留与风险：保留准确的授权图，防止无图挤占主区域
- 工程证据：示例测试报告 run.log，预算对照一致
- 前后对照：上版仅见一项，这次可见两个备选
- 设计与实装：参考 old.png 和 new.png，保留触控区
- 图片与演示：示例证据 mixed.png，检查混排与缺图
- 推荐与反馈：示例证据 rank.json，撤回后排序恢复
- 留存风险：实体设备的键盘位置仍需确认
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证
"""


class ExperienceTest(unittest.TestCase):
    def test_scopes(self):
        self.assertFalse(e.required(["README.md", "docs/050/handoff.md", "server/test_policy.py"]))
        self.assertIn(e.RANK,e.required(["server/ranking.py"]))
        self.assertIn(e.MEDIA,e.required(["server/media.py"]))
        self.assertIn(e.VISUAL,e.required(["app/src/main/res/values/styles.xml"]))
        for path in [HOME, "tools/review.py", "tools/demo_catalog.py", "server/test_ranking.py"]:
            self.assertTrue({e.VISUAL,e.RANK,e.MEDIA} <= e.required([path]))

    def test_complete(self):
        self.assertEqual([], e.validate(SAMPLE,e.required([HOME])))

    def test_missing_and_placeholders(self):
        fields=e.required([HOME])
        self.assertTrue(e.validate((e.ROOT/e.TEMPLATE).read_text(encoding="utf8"),fields))
        for line in SAMPLE.splitlines():
            with self.subTest(field=line.split("：")[0]):
                self.assertTrue(e.validate(SAMPLE.replace(line,""),fields))
                self.assertTrue(e.validate(SAMPLE.replace(line,line.split("：")[0]+"：TODO"),fields))
        self.assertTrue(e.validate("<!--\n"+SAMPLE+"-->",fields))
        self.assertTrue(e.validate("~~~\n"+SAMPLE+"~~~",fields))

    def test_gate_does_not_certify_a_pilot(self):
        fields=e.required([HOME])
        for title, claim, evidence in [("真人试点","有记录","试点证据"),("正式上线","已验证","上线证据")]:
            claimed=SAMPLE.replace(title+"：未验证",title+"："+claim)
            self.assertTrue(e.validate(claimed,fields))
            self.assertFalse(e.validate(claimed+"- "+evidence+"：示例 evidence.md\n",fields))

    def test_unverified_and_missing_proof(self):
        no_shots=SAMPLE.replace("old.png 和 new.png","两个版本的截图")
        self.assertTrue(e.validate(no_shots,e.required([HOME])))
        self.assertEqual([],e.validate(no_shots.replace("已审阅","未验证"),e.required([HOME])))
        self.assertTrue(e.validate(SAMPLE.replace("rank.json","仅口头确认"),e.required([HOME])))
        self.assertTrue(e.validate(SAMPLE.replace("run.log","通过"),e.required([HOME])))

    def test_only_changed_review_counts(self):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path=Path(tmp)/NOTE
            path.parent.mkdir(parents=True)
            path.write_text(SAMPLE,encoding="utf-8")
            self.assertEqual(0,e.check(["README.md"],Path(tmp)))
            self.assertEqual(1,e.check([HOME,e.TEMPLATE],Path(tmp)))
            self.assertEqual(0,e.check([HOME,NOTE],Path(tmp)))
            path.write_text("缺少证据",encoding="utf-8")
            self.assertEqual(1,e.check([HOME,NOTE],Path(tmp)))

    def test_index_ignores_unstaged_and_deleted_proof(self):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp)
            def git(*args):
                return e.git(*args,root=root)
            git("init","-q")
            (root/HOME).parent.mkdir(parents=True)
            (root/HOME).write_text("new",encoding="utf8")
            (root/NOTE).parent.mkdir(parents=True)
            (root/NOTE).write_text(SAMPLE,encoding="utf8")
            git("add",HOME)
            self.assertEqual(1,e.check_index(root))
            git("add",NOTE)
            (root/NOTE).write_text("unstaged",encoding="utf8")
            self.assertEqual(0,e.check_index(root))
            git("-c","user.name=Example","-c","user.email=test@example.invalid",
                "-c","commit.gpgsign=false","commit","-qm","test fixture")
            (root/HOME).write_text("changed",encoding="utf8")
            (root/NOTE).unlink()
            git("add","-u")
            self.assertEqual(1,e.check_index(root))


if __name__ == "__main__":
    unittest.main()
