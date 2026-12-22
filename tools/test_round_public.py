"""Use only synthetic worktrees, private rounds and hand-checked mock decisions."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import course_progress as cp
import delivery_matrix as dm
import round_public as pub


class PublicRound(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base/"checkout"
        self.forms = self.root/"docs/course/forms"
        self.folder = base/"rounds/P0/R01"
        self.review = self.root/"docs/reviews/P0-R01.md"
        self.index = self.review.with_suffix(".csv")
        self.batches = self.root/"docs/delivery/batches.json"
        for path in (self.forms,self.folder/"screens",self.folder/"tests",self.folder/"video",
                     self.review.parent,self.batches.parent):
            path.mkdir(parents=True)
        self.sha = "a"*40
        self.url = cp.ISSUES+"48"
        self.review.write_text("# P0/R01 独立实测\n"+self.sha+"\n",encoding="utf8")
        self.batch = dict(id="P0/R01",date="2026-12-21",title="正常路径",head=self.sha[:7],
                          stories=["US01"],changes="修复复查",tests="实装回归",observed="首屏偏差",
                          pending="保留失败待复验",issues=[48],evidence="docs/reviews/P0-R01.md")
        self.dump(self.batches,[self.batch])
        self.table("逐项验收","条件编号 优先级 标题 验收条件 验收结论 实际结果 版本或提交 设备或环境 证据或缺陷链接 验收人 日期 Issue",
                   [dict(条件编号=f"US01-0{i}",优先级="P0",验收条件=f"条件{i}",实际结果="保留原记载",
                         验收结论="待验收",验收人="留给教师") for i in range(1,5)])
        self.table("分级迭代","级别 轮次 侧重 实现基准 复测提交 累计验收范围 失败与根因 Issue_URL 改进或新增测试 截图或录像 回归证据 结论 连续通过轮数 是否晋级",
                   [dict(级别="P0",轮次="R01",侧重="正常路径",累计验收范围="P0",结论="未执行",是否晋级="否")])
        self.table("迭代评审","轮次 日期 软件版本 本轮目标 关联故事 完成与证据 未完成与原因 成员实际贡献 教师或同学反馈 改动决定 下轮验收方法",
                   [dict(轮次="旧轮",教师或同学反馈="保留")])
        self.table("修订记录","文档 日期 文档版本 修订说明 作者 复核人 对应软件版本或提交")
        self.table("缺陷复测","缺陷号 故事和条件 发现版本 环境 前置条件 步骤 预期 实际 影响 复现频率 修复提交 复测日期 复测结果 证据链接")
        plan = dm.Plan(dm.read_csv(self.forms/"逐项验收.csv"),[
            dict(场景=n,级别="P0",条件编号="US01-01",判据="目标",操作="实操",入口="选餐",
                 关联Issue="#48",**{"04行":"1"}) for n in dm.CORE["P0"].split()],{},{"1":["测试"]},[],{})
        mock = patch.object(dm,"compile_plan",return_value=plan)
        mock.start()
        self.addCleanup(mock.stop)
        self.rows = dm.cases(plan,"P0","R01",self.sha)
        self.save("template.csv",self.rows)
        for i,row in enumerate(self.rows):
            if i in (1,3) or row["状态"]!="NOT_RUN":
                continue
            row.update(身份="测试学生",设备="隔离 API 35",前置="首次",操作="登录",实际="可见",
                       HTTP="GET /v2/me 200",证据路径="screens/proof.png|tests/ok.log",状态="PASS")
        self.rows[2].update(实际="按钮被挡",状态="FAIL",IssueURL=self.url,偏差="遮挡",
                            修复提交="b"*40,复测结果="修复版待复测")
        self.save("cases.csv",self.rows)
        self.issues = [dict(条件编号="US01-03",IssueURL=self.url,复现="点登录",预期="完整",实际="按钮被挡",
                           证据路径="screens/proof.png",影响="登录",根因="软键盘",修复="滚动",
                           复测条件="大字号",状态="待复测")]
        self.save("issues.csv",self.issues)
        self.cp = dict(级别="P0",轮次="R01",HEAD=self.sha,分支="DETACHED",数据版本="测试库",
                       上次成功命令="本地检查",未过项=["US01-02","US01-03","US01-04"],
                       Issue链接=[self.url],下一动作="复测")
        self.dump(self.folder/"checkpoint.json",self.cp)
        (self.folder/"summary.md").write_text("# P0/R01\n实测有偏差",encoding="utf8")
        (self.folder/"screens/proof.png").write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d49484452000005a000000c80"))
        (self.folder/"video/record.mp4").write_bytes(b"mock")
        (self.folder/"tests/ok.log").write_bytes(b"mock")

    def dump(self,path,obj):
        path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")

    def table(self,name,columns,rows=()):
        names = [c.replace("_"," ") for c in columns.split()]
        with (self.forms/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as out:
            writer = csv.DictWriter(out,names)
            writer.writeheader()
            writer.writerows(rows)

    def save(self,name,rows):
        (self.folder/name).write_text(dm.csv_text(rows),encoding="utf-8-sig",newline="")

    def files(self,path):
        return {p:p.read_bytes() for p in path.rglob("*") if p.is_file()}

    def run_sync(self,apply=True):
        return pub.sync(self.folder,root=self.root,apply=apply)

    def refused(self):
        before = self.files(self.root)
        with self.assertRaises(ValueError):
            self.run_sync()
        self.assertEqual(before,self.files(self.root))

    def test_dry_run_apply_idempotence_protection_and_no_inferred_result(self):
        originals = self.files(self.folder)
        before = self.files(self.root)
        self.assertEqual(len(self.run_sync(False)),6)
        self.assertEqual(before,self.files(self.root))
        self.run_sync()
        self.assertEqual(originals,self.files(self.folder))
        self.assertEqual(dm.read_csv(self.index),self.rows)
        read=lambda name:cp.read(self.forms/(name+".csv"))[1]
        cond=read("逐项验收")
        for row,expected in zip(cond,("PASS","NOT_RUN","FAIL","NOT_RUN")):
            self.assertIn("〔P0/R01〕",row["实际结果"])
            self.assertIn(expected,row["实际结果"])
            self.assertIn("保留原记载",row["实际结果"])
            self.assertEqual((row["验收结论"],row["验收人"]),("待验收","留给教师"))
        self.assertIn("FIELD_PENDING",cond[0]["实际结果"])
        level=read("分级迭代")[0]
        self.assertEqual((level["是否晋级"],level["连续通过轮数"]),("否",""))
        self.assertIn("FAIL",level["回归证据"])
        self.assertEqual(read("迭代评审")[0]["教师或同学反馈"],"保留")
        self.assertFalse(read("迭代评审")[1]["成员实际贡献"])
        self.assertFalse(read("修订记录")[0]["作者"])
        defect=read("缺陷复测")[0]
        self.assertIn("FAIL",defect["复测结果"])
        self.assertFalse(defect["复测日期"])
        self.assertIn("按钮被挡",defect["实际"])
        self.assertFalse(self.run_sync())
        self.rows[2].update(状态="PASS",实际="改为通过")
        self.save("cases.csv",self.rows)
        self.dump(self.folder/"checkpoint.json",dict(self.cp,未过项=["US01-02","US01-04"]))
        self.refused()

    def test_invalid_round_checkpoint_or_review(self):
        for patch_ in (dict(HEAD="b"*40),dict(轮次="R02"),dict(级别="P1"),
                       dict(未过项=[]),dict(Issue链接=[]),dict(分支="")):
            self.dump(self.folder/"checkpoint.json",self.cp|patch_)
            self.refused()
        self.dump(self.folder/"checkpoint.json",self.cp)
        for patch_ in (dict(id="P1/R01"),dict(head="b"*7),dict(issues=[]),dict(title="=1")):
            self.dump(self.batches,[self.batch|patch_])
            self.refused()
        self.dump(self.batches,[self.batch])
        for data in ("# P0/R01", "# P0/R02\n"+self.sha, "# P0/R01（进行中）\n"+self.sha):
            self.review.write_text(data,encoding="utf8")
            self.refused()
        self.review.unlink()
        self.refused()

    def test_redaction_and_formula_in_any_observation_including_not_run_and_defects(self):
        for value in (" =1","＋SUM(1)","-2","@cmd","\u200b=1","a\n=1","D:/private/x",r"C:\Users\u",
                      "/home/a","/tmp/test","../x","ssh://host","a@example.invalid","13812345678",
                      "138 1234 5678","学号 123456","2024010203","Bearer abc","github_pat_abc",
                      "api_key=secret","token:abc","密码：abc","-----BEGIN OPENSSH PRIVATE KEY-----",
                      "账号：example","file:///private/proof","192.168.1.2","伪造〔P0/R01〕"):
            with self.subTest(value=value):
                self.rows[1]["实际"]=value
                self.save("cases.csv",self.rows)
                self.refused()
        self.rows[1]["实际"]=""
        self.save("cases.csv",self.rows)
        self.issues[0]["影响"]="手机号 13812345678"
        self.save("issues.csv",self.issues)
        self.refused()

    def test_reject_escapes_duplicate_headers_forged_metadata_and_missing_core_evidence(self):
        for ref in ("tests/../tests/ok.log","tests//ok.log","../other.csv","tests/missing.log",
                    "tests/ok.log:stream","tests/%2e%2e/ok.log",str(self.folder/"tests/ok.log")):
            self.rows[1]["证据路径"]=ref
            self.save("cases.csv",self.rows)
            self.refused()
        self.rows[1]["证据路径"]=""
        self.save("cases.csv",self.rows)
        raw=self.folder/"cases.csv"
        raw.write_text(dm.csv_text(self.rows).replace("HTTP,偏差","HTTP,HTTP"),encoding="utf8")
        self.refused()
        self.save("cases.csv",self.rows)
        (self.folder/"video/record.mp4").unlink()
        self.refused()

    def test_existing_index_or_manual_collision_never_mutated(self):
        self.index.write_text("旧版失败",encoding="utf8")
        self.refused()
        self.index.unlink()
        self.table("修订记录","文档 日期 文档版本 修订说明 作者 复核人 对应软件版本或提交",
                   [dict(文档版本="P0/R01",文档="课稿",作者="保留")])
        self.refused()

    def test_bad_location_rejected(self):
        for dest in (self.root/"rounds/P0/R01",self.folder.parent/"R00",self.folder.parent/"R1",
                     self.folder.parents[1]/"P1/R01",self.folder.parents[1]/"P0/../P0/R01"):
            with self.subTest(dest=dest.name),self.assertRaises(ValueError):
                pub.sync(dest,root=self.root,apply=True)

    def test_legacy_artifact_names_are_exact_and_other_private_paths_stay_denied(self):
        def validate(name):
            path = self.folder / "tests/legacy/artifacts" / name
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_text("fixture",encoding="utf8")
            pub.validate_values([dict(证据路径=path.relative_to(self.folder).as_posix())],self.folder)
        for name in ("PRIVATE/result.json","PRIVATE/tests.log","PRIVATE/https.json",
                     "NODISK/nodisk-after-process-death.png","NODISK/nodisk-cloud-return.png",
                     "NODISK/nodisk-second-account.png","NODISK/nodisk-first-account.png"):
            validate(name)
        for name in ("PRIVATE/other.json","other/PRIVATE/result.json","NODISK/sk-abcdefghijklmnop.log",
                     "NODISK/nodisk-second-account-copy.png","other/NODISK/nodisk-first-account.png"):
            with self.assertRaises(ValueError):
                validate(name)

    def test_valid_technical_facts_and_long_relative_path(self):
        p=self.folder/"tests/retest/P0/R01/tests/legacy/artifacts/CONSIST/clients.json"
        p.parent.mkdir(parents=True)
        p.write_text("mock",encoding="utf8")
        self.rows[0].update(实际="2026-12-21 午餐，已看 1/3。APK SHA256 "+"a"*64,
                            证据路径=p.relative_to(self.folder).as_posix())
        self.save("cases.csv",self.rows)
        self.run_sync()
        self.assertEqual(dm.read_csv(self.index),self.rows)

    def test_manual_or_concurrent_changes_preserved_and_partial_write_rolled_back(self):
        original=self.files(self.root)
        manual=self.forms/"迭代评审.csv"
        original[manual]+=b"\r\n"
        real_replace=pub.replace
        def concurrent_change(path,data):
            real_replace(path,data)
            if path==self.forms/"逐项验收.csv":
                manual.write_bytes(original[manual])
        with patch.object(pub,"replace",side_effect=concurrent_change),self.assertRaises(ValueError):
            self.run_sync()
        self.assertEqual(original,self.files(self.root))

    def test_changed_case_after_inspection_refused_before_writing(self):
        real_batch=pub.batch_for
        def changed(*args):
            result=real_batch(*args)
            self.rows[2]["实际"]="已经改变"
            self.save("cases.csv",self.rows)
            return result
        with patch.object(pub,"batch_for",side_effect=changed):
            self.refused()

    def test_unsafe_identity_and_common_secrets(self):
        for hidden in ("张三","测试学生 姓名：示例","学生 user@example.invalid","临时 138-1234-5678",
                       "密钥 abcdef","ssh-rsa abcdef","Token abcdef","测试用户 P@ss"):
            with self.subTest(hidden=hidden):
                self.rows[0]["身份"]=hidden
                self.save("cases.csv",self.rows)
                self.refused()


if __name__=="__main__":
    unittest.main()
