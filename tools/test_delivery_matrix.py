"""Negative tests use generated inputs only. No test result is delivery evidence."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

import delivery_matrix as matrix


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.root = matrix.compile_plan()
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name)
        self.sha = "a" * 40

    def cases(self, level="P0"):
        return matrix.cases(self.root, level, "R01", self.sha)

    def test_source_closure(self):
        self.assertEqual(matrix.csv_text(self.root.index), matrix.INDEX.read_text(encoding="utf-8-sig"))
        self.assertEqual(len(self.root.index), 128)
        self.assertEqual(len(self.root.legacy), 25)
        self.assertEqual(len(self.root.raw), 18)
        self.assertTrue(all(row["场景"] for row in self.root.index))

    def test_cumulative(self):
        for level, required in zip(matrix.LEVELS, (72, 104, 128)):
            cases = self.cases(level)
            ids = [row["条件编号"] for row in cases]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(ids[:required], [r["条件编号"] for r in self.root.index[:required]])
            self.assertEqual(sum(i.startswith("OLD-") for i in ids), 25)
            counts = Counter(row["状态"] for row in cases)
            self.assertEqual(counts["FIELD_PENDING"], 3)
            self.assertEqual(counts["DEFERRED_EXTERNAL"], 6 if level == "P2" else 0)
            self.assertEqual(sum(i.startswith("MOCK-") for i in ids), 42 if level == "P2" else 0)
            self.assertTrue(all(row["状态"] == "NOT_RUN" for row in cases[:required]))

    def test_cannot_skip_fields_or_internal_mocks(self):
        for identifier, status in [("US10-02", "FIELD_PENDING"), ("US01-01", "FIELD_PENDING"),
                                   ("MOCK-US17-01", "DEFERRED_EXTERNAL"), ("US22-04", "DEFERRED_EXTERNAL")]:
            required = next(r for r in self.cases("P2") if r["条件编号"] == identifier)
            with self.subTest(identifier), self.assertRaises(ValueError):
                matrix.validate_result(required, dict(required, 状态=status), self.path)

    def test_missing_or_untrusted_evidence(self):
        original = self.cases()[0]
        actual = dict(original, 操作="读目录与审计", 实际="目录新版本已生效", 状态="PASS",
                      设备="隔离设备", 身份="游客", 前置="版本切换", HTTP="200")
        for name in ("", "tests/lost.log", "../report", "cases.csv", "tests/empty.log"):
            (self.path / "tests").mkdir(exist_ok=True)
            (self.path / "tests/empty.log").touch()
            with self.subTest(name), self.assertRaises(ValueError):
                matrix.validate_result(original, dict(actual, 证据路径=name), self.path)
        (self.path / "tests/ok.log").write_text("test")
        actual["证据路径"] = "tests/ok.log"
        matrix.validate_result(original, actual, self.path)
        for edit in [dict(提交="b" * 40), dict(实际="待填写"), dict(预期="降低要求"), dict(状态="FAIL")]:
            with self.subTest(edit), self.assertRaises(ValueError):
                matrix.validate_result(original, {**actual, **edit}, self.path)

    def test_new_round_never_overwrites(self):
        folder = self.path / "P0" / "R01"
        matrix.initialize(self.root, self.path, "P0", "R01", self.sha)
        self.assertTrue((folder / "cases.csv").is_file())
        with self.assertRaises(FileExistsError):
            matrix.initialize(self.root, self.path, "P0", "R01", self.sha)
        with self.assertRaises(ValueError):
            matrix.inspect_round(self.root, self.path, "P0", "R01")

    def test_cannot_relabel_round_or_remove_scope(self):
        folder = self.path / "P0" / "R01"
        matrix.initialize(self.root, self.path, "P0", "R01", self.sha)
        rows = matrix.read_csv(folder / "cases.csv")
        for row in rows:
            row["提交"] = "b" * 40
        (folder / "cases.csv").write_text(matrix.csv_text(rows), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "提交"):
            matrix.inspect_round(self.root, self.path, "P0", "R01")
        (folder / "cases.csv").write_text(matrix.csv_text(rows[:-1]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "清单"):
            matrix.inspect_round(self.root, self.path, "P0", "R01")

    def test_pending_issues(self):
        url = "https://github.com/caizifeng06-lab/campus-bites-android/issues/50"
        self.assertEqual(matrix.pending([{"IssueURL": url, "状态": "OPEN"}]), {url})
        self.assertEqual(matrix.pending([{"IssueURL": url, "状态": "OPEN"},
                                         {"IssueURL": url, "状态": "复测通过"}]), set())
        self.assertTrue(matrix.pending([{"IssueURL": "", "状态": "待发"}]))
        draft = {"条件编号": "US10-01", "IssueURL": "", "状态": "待发"}
        resolved = dict(draft, IssueURL=url, 状态="复测通过")
        self.assertEqual(matrix.pending([draft, resolved]), set())
        with self.assertRaises(ValueError):
            matrix.pending([{"IssueURL": "", "状态": "复测通过"}])

    def test_extend_same_round_keeps_prior_failure(self):
        matrix.initialize(self.root, self.path, "P0", "R01", self.sha)
        folder = self.path / "P0" / "R01"
        old = matrix.read_csv(folder / "cases.csv")
        old[0].update(状态="FAIL", 实际="TEST")
        (folder / "cases.csv").write_text(matrix.csv_text(old), encoding="utf-8")
        s = self.root.scenarios[0]
        self.root.scenarios.append(dict(s, 场景="NEW"))
        matrix.extend_round(self.root, self.path, "P0", "R01", self.sha)
        rows = {row["条件编号"]: row for row in matrix.read_csv(folder / "cases.csv")}
        self.assertEqual(rows["TASK-NEW"]["状态"], "NOT_RUN")
        self.assertEqual(rows[old[0]["条件编号"]]["状态"], "FAIL")
        self.assertEqual(matrix.read_csv(folder / "before-01/cases.csv"), old)

    def test_no_text_only_round(self):
        matrix.initialize(self.root, self.path, "P0", "R01", self.sha)
        folder = self.path / "P0" / "R01"
        rows = matrix.read_csv(folder / "cases.csv")
        for row in rows:
            if row["状态"] == "NOT_RUN":
                row.update(身份="TEST", 实际="TEST", 操作="TEST", 设备="TEST", 前置="TEST",
                           HTTP="TEST", 证据路径="tests/test.txt", 状态="PASS")
        (folder / "cases.csv").write_text(matrix.csv_text(rows), encoding="utf-8")
        (folder / "tests/test.txt").write_text("TEST")
        (folder / "summary.md").write_text("TEST")
        (folder / "checkpoint.json").write_text(
            matrix.json.dumps(dict(HEAD=self.sha, 数据版本="TEST", 上次成功命令="TEST", 下一动作="TEST", 未过项=[])))
        with self.assertRaisesRegex(ValueError, "PNG"):
            matrix.inspect_round(self.root, self.path, "P0", "R01")

    def test_no_partial_promotion(self):
        good = (True, self.sha)
        fail = (False, self.sha)
        other = (True, "b" * 40)
        self.assertFalse(matrix.promotes([good] * 5))
        self.assertFalse(matrix.promotes([good] * 5 + [fail, good]))
        self.assertFalse(matrix.promotes([good] * 5 + [other]))
        self.assertTrue(matrix.promotes([fail] * 4 + [good, good]))


if __name__ == "__main__":
    unittest.main()
