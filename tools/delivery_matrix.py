"""Offline source trace and evidence checks. Does not certify human observations."""
import argparse
import csv
from dataclasses import dataclass
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FORMS = DOCS / "course/forms"
NEXT = DOCS / "next"
INDEX = DOCS / "delivery/trace.csv"
LEVELS = ("P0", "P1", "P2")
FIELD = {
    "US01-01": "一家食堂至少两个窗口，20–30道菜的现场价格、配料、时间、来源和照片",
    "US10-02": "真实5–10名学生交叉平衡试用，记录无提示完成、耗时与失败原因",
    "US10-03": "真人选中率、确认比例、复用、维护耗时、分母与观察期",
}
CORE = {
    "P0": "ENTRY PROFILE HERO RANK PICK STORE STARS ROUND",
    "P1": "EXPLORE INTENT REPORT SHARE PLAN ROOM HEAT ADMIN",
    "P2": "ORDER MENU MODEL BRIDGE BUDDY QUOTES CONTRACT",
}
MOCK = ("模拟可用", "关闭", "拒绝", "超时", "无效内容", "重复请求", "权限过期")
ISSUE = r"https://github\.com/caizifeng06-lab/campus-bites-android/issues/[1-9]\d*"
SHA = r"[0-9a-f]{40}"


@dataclass
class Plan:
    index: list
    scenarios: list
    legacy: dict
    raw: dict
    adapters: list
    focus: dict


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        data = list(csv.DictReader(stream))
    require(data and all(None not in row and None not in row.values() for row in data), f"CSV 列错位或空表 {path.name}")
    return data


def csv_text(rows):
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def table(name):
    rows = next(NEXT.glob(name + "*.md")).read_text(encoding="utf-8").splitlines()
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows if row.startswith("|")][2:]


def union(rows, key):
    return " ".join(dict.fromkeys(item for row in rows for item in row[key].split()))


def compile_plan():
    stories = read_csv(FORMS / "用户故事登记.csv")
    criteria = read_csv(FORMS / "逐项验收.csv")
    expected = [(s["编号"] + f"-0{i}", s["优先级"]) for s in stories for i in range(1, 5)]
    require(len(stories) == len({s["编号"] for s in stories}) == 32 and
            [sum(s["优先级"] == level for s in stories) for level in LEVELS] == [18, 8, 6] and
            [(r["条件编号"], r["优先级"]) for r in criteria] == expected, "登记表与逐项条件顺序或级别不符")
    levels = dict(expected)
    prose = (DOCS / "course/用户故事与验收.md").read_text(encoding="utf-8")
    evidence = dict(re.findall(r"^## (US\d\d)　.*?^\*\*交付证据\*\*　([^\n]+)", prose, re.M | re.S))
    require(len(evidence) == 32 and all(f'**{r["条件编号"]}**　{r["验收条件"]}' in prose for r in criteria),
            "课程正文和逐项表不一致")

    raw = {str(i): row for i, row in enumerate(table("04-"), 1)}
    adapters = table("P2外部接口")
    legacy = {c["id"]: c["expect"] for s in json.loads((ROOT / "tools/contract.json").read_text(encoding="utf-8"))
              for c in s["checks"]}
    require(len(raw) == 18 and len(legacy) == 25 and [row[0] for row in table("05-")] == list(legacy),
            "原始需求或旧25项变化，检查映射")
    require([row[0] for row in adapters] == [s["编号"] for s in stories if s["优先级"] == "P2"],
            "外接清单有变化")
    schedule = read_csv(FORMS / "分级迭代.csv")
    focus = {(r["级别"], r["轮次"]): r["侧重"] for r in schedule}
    require(all((p, f"R{i:02}") in focus for p in LEVELS for i in range(1, 7)), "分级迭代表不完整")

    scenarios = read_csv(INDEX.with_name("trace-scenarios.csv"))
    require(len(set(s["场景"] for s in scenarios)) == len(scenarios), "场景号重复")
    for key, source in (("条件编号", levels), ("04行", raw), ("05项", legacy)):
        diff = set(union(scenarios, key).split()) ^ set(source)
        require(not diff, f"{key} 对应关系缺失或多余 {sorted(diff)}")
    for number in ("01", "03"):
        lines = next(NEXT.glob(number + "-*.md")).read_text(encoding="utf-8").splitlines()
        mapped = {int(n) for n in union(scenarios, number + "行").split()}
        # 01 lines 131–309 are design/measurement targets. 03 covers implementation and gates.
        required = {i for i, line in enumerate(lines, 1) if
                    ((number == "01" and 131 <= i <= 309 and line and not line.startswith("#")) or
                     (number == "03" and 11 <= i <= 59 and line and not line.startswith("#")))}
        require(required <= mapped and all(0 < i <= len(lines) and lines[i-1] for i in mapped),
                f"{number} 行号变化或漏项 {sorted(required - mapped)}")

    for s in scenarios:
        require(all(s.values()), f"场景缺字段 {s['场景']}")
        # A joint scenario starts at its latest dependency, never before.
        s["级别"] = max(levels[key] for key in s["条件编号"].split())
    index = []
    for c in criteria:
        key = c["条件编号"]
        linked = [s for s in scenarios if key in s["条件编号"].split() and s["级别"] == c["优先级"]]
        require(linked, f"缺同级场景 {key}")
        index.append(dict(条件编号=key, 优先级=c["优先级"], 标题=c["标题"], 验收条件=c["验收条件"],
                          交付证据=evidence[key[:4]], **{k: union(linked, k) for k in
                          ("场景", "01行", "03行", "04行", "05项", "关联Issue")}))
    require(set(union([s for s in scenarios if s["级别"] == "P0"], "05项").split()) == set(legacy),
            "P0 未完整映射旧25项")
    return Plan(index, scenarios, legacy, raw, adapters, focus)


def cases(plan, level, iteration, sha):
    require(level in LEVELS and re.fullmatch(r"R(?:0[1-9]|[1-9]\d+)", iteration)
            and re.fullmatch(SHA, sha), "需要 P0/P1/P2、R01 起的轮次与完整提交 SHA")
    rows = []
    active = [s for s in plan.scenarios if s["级别"] <= level]

    def add(key, expectation, action, related, state="NOT_RUN"):
        raw = [plan.raw[n][0] for n in union(related, "04行").split()]
        rows.append(dict(优先级=level, 轮次=iteration, 条件编号=key, 提交=sha, 设备="", 身份="", 前置="",
                         操作=action, 预期=expectation, 实际="", 状态=state, 证据路径="", IssueURL="",
                         修复提交="", 复测结果="", 入口=union(related, "入口"), HTTP="", 偏差="",
                         关联场景=union(related, "场景"), 原稿来源=" / ".join(raw), 关联Issue=union(related, "关联Issue")))

    def matches(key):
        return [s for s in active if key in s["条件编号"].split()]

    for c in plan.index:
        if c["优先级"] > level:
            continue
        key = c["条件编号"]
        target = c["验收条件"]
        if key in FIELD:
            target = "本期仅隔离演练、记录模板和可复现步骤。现场实测另列。" + target
        if level != "P2" and key in ("US32-01", "US08-01", "US08-04"):
            target = f"截至 {level} 已纳入的能力。" + target
        add(key, target, "", matches(key))
    for s in active:
        add("TASK-" + s["场景"], s["判据"], s["操作"], [s])
    for old, expectation in plan.legacy.items():
        add("OLD-" + old, expectation, "python tools/verify.py --all",
            [s for s in active if old in s["05项"].split()])
    for key, task in FIELD.items():
        add("FIELD-" + key, task, "另行安排，不能以演练代替", matches(key), "FIELD_PENDING")
    if level == "P2":
        for us, adapter, fields, errors, pending in plan.adapters:
            for i, category in enumerate(MOCK, 1):
                add(f"MOCK-{us}-{i:02}", f"{fields}。专项异常含{errors}。核对真实界面、HTTP 分类、请求次数、写入前后及回退。",
                    f"{adapter} / {category}", matches(us + "-01"))
            if us in ("US17", "US18"):
                pending += "，获准脱敏样本至少10张，记录逐字段准确率、耗时及手改量"
            add("EXT-" + us, pending, adapter, matches(us + "-01"), "DEFERRED_EXTERNAL")
    return rows


def initialize(plan, root, level, iteration, sha):
    rows = cases(plan, level, iteration, sha)
    folder = root / level / iteration
    require(not folder.resolve().is_relative_to(ROOT), "原始轮次材料放在工作树外")
    folder.mkdir(parents=True, exist_ok=False)
    for name in ("screens", "video", "tests"):
        (folder / name).mkdir()
    for filename in ("template.csv", "cases.csv"):
        (folder / filename).write_text(csv_text(rows), encoding="utf-8-sig", newline="")
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
    checkpoint = dict(分支=branch or "DETACHED", HEAD=sha, 级别=level, 轮次=iteration,
                      数据版本="", 上次成功命令="", 未过项=[r["条件编号"] for r in rows if r["状态"] == "NOT_RUN"],
                      Issue链接=[], 下一动作="")
    (folder / "checkpoint.json").write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "issues.csv").write_text("条件编号,IssueURL,复现,预期,实际,证据路径,影响,根因,修复,复测条件,状态\n", encoding="utf-8-sig")
    focus = plan.focus.get((level, iteration), "继续修复与累计复验")
    (folder / "summary.md").write_text(f"# {level}/{iteration} {focus}\n\n{sha}\n", encoding="utf-8")
    print(f"{folder}  {len(rows)} 行，{focus}，未执行")


def extend_round(plan, root, level, iteration, sha):
    """Append new tasks at the same commit, keeping the prior template and all evidence."""
    fresh = cases(plan, level, iteration, sha)
    folder = root / level / iteration
    require(not folder.resolve().is_relative_to(ROOT), "原始轮次材料放在工作树外")
    current = read_csv(folder / "cases.csv")
    frozen = read_csv(folder / "template.csv")
    checkpoint = json.loads((folder / "checkpoint.json").read_text(encoding="utf-8-sig"))
    require(len(frozen) == len(current) and checkpoint["HEAD"] == sha, "原清单缺行或提交已变化")
    by_key = {r["条件编号"]: r for r in fresh}
    added = set(by_key) - {r["条件编号"] for r in frozen}
    require(added and all(key.startswith("TASK-") for key in added), "没有可追加的新场景")
    for old, result in zip(frozen, current):
        key = old["条件编号"]
        target = by_key[key]
        for name in ("优先级", "轮次", "条件编号", "提交", "预期"):
            require(old[name] == result[name] == target[name], f"{key} 原始条件变化，请独立复验")
    backup = folder / f"before-{len(list(folder.glob('before-*'))) + 1:02}"
    backup.mkdir()
    for name in ("template.csv", "cases.csv", "checkpoint.json"):
        shutil.copyfile(folder / name, backup / name)
    (folder / "template.csv").write_text(csv_text(fresh), encoding="utf-8-sig", newline="")
    for result in current:
        target = by_key[result["条件编号"]]
        for key in ("设备", "身份", "前置", "操作", "实际", "状态", "证据路径", "IssueURL",
                    "修复提交", "复测结果", "HTTP", "偏差"):
            target[key] = result[key]
    (folder / "cases.csv").write_text(csv_text(fresh), encoding="utf-8-sig", newline="")
    checkpoint["未过项"].extend(sorted(added))
    (folder / "checkpoint.json").write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")


def filled(value):
    return bool(value.strip()) and value.strip().lower() not in {
        "未填写", "待填写", "待测", "待补", "待定", "tbd", "todo", "-", "pass", "通过", "同上", "未执行", "not_run"
    }


def validate_result(expected, row, folder):
    key = expected["条件编号"]
    for name in ("优先级", "轮次", "条件编号", "提交", "预期", "关联场景", "原稿来源"):
        require(expected[name] == row[name], f"{key} {name} 与本轮不符")
    status = row["状态"]
    if expected["状态"] != "NOT_RUN":
        require(status == expected["状态"], f"{key} 必须单列 {expected['状态']}")
        return
    require(status in ("PASS", "FAIL", "BLOCKED", "NOT_RUN"), f"{key} 不接受 {status}")
    if status == "NOT_RUN":
        return
    for name in ("设备", "身份", "前置", "操作", "实际", "证据路径"):
        require(filled(row[name]), f"{key} 缺少 {name}")
    for ref in row["证据路径"].split("|"):
        path = (folder / ref).resolve()
        require(any(path.is_relative_to((folder / d).absolute()) for d in ("screens", "video", "tests"))
                and path.is_file() and path.stat().st_size, f"{key} 缺证或超出本轮目录 {ref}")
    if status in ("FAIL", "BLOCKED") or row["修复提交"]:
        require(row["IssueURL"] or row["偏差"].startswith("待发"), f"{key} 缺 Issue 或待发草稿")
    if row["IssueURL"]:
        require(all(re.fullmatch(ISSUE, x) for x in row["IssueURL"].split("|")), f"{key} Issue URL 不符")
    if row["修复提交"]:
        require(re.fullmatch(SHA, row["修复提交"]) and filled(row["复测结果"]), f"{key} 修复缺少提交或复测")
    if key.startswith(("TASK-", "MOCK-")):
        require(filled(row["HTTP"]), f"{key} 缺 HTTP 结果或未发请求原因")


def pending(rows):
    unresolved = set()
    for row in rows:
        link = row["IssueURL"]
        draft = "待发-" + row.get("条件编号", "")
        if row["状态"] == "待发":
            unresolved.add(draft)
        elif re.fullmatch(ISSUE, link):
            unresolved.discard(draft)
            if row["状态"] == "复测通过":
                unresolved.discard(link)
            else:
                unresolved.add(link)
        else:
            raise ValueError("缺有效 IssueURL")
    return unresolved


def issues(folder):
    with (folder / "issues.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require({"条件编号", "IssueURL", "状态"} <= set(reader.fieldnames or ()), "缺 Issue 清单字段")
        return list(reader)


def primary_png(path):
    with path.open("rb") as stream:
        return stream.read(24) == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x05\xa0\x00\x00\x0c\x80"


def inspect_round(plan, root, level, iteration, *, historical=False):
    folder = root / level / iteration
    actual = read_csv(folder / "cases.csv")
    checkpoint = json.loads((folder / "checkpoint.json").read_text(encoding="utf-8-sig"))
    sha = checkpoint["HEAD"]
    frozen = read_csv(folder / "template.csv")
    require(frozen[0]["提交"] == sha and frozen[0]["优先级"] == level and frozen[0]["轮次"] == iteration,
            "轮次或提交与原始清单不符")
    expected = frozen if historical else cases(plan, level, iteration, sha)
    require(frozen == expected, "清单已变更，保留旧轮结果并按新条件复验")
    require(len(actual) == len(expected) and all(list(r)[:15] == list(expected[0])[:15] for r in actual),
            "清单行数或前15列不一致")
    for want, row in zip(expected, actual):
        validate_result(want, row, folder)
    done = {row["状态"] for row in actual}
    require(done & {"FAIL", "PASS"}, "无实际执行结果")
    core = {"TASK-" + name for p, tasks in CORE.items() if p <= level for name in tasks.split()}
    ran = {r["条件编号"] for r in actual if r["状态"] in ("PASS", "FAIL", "BLOCKED")}
    require(core <= ran, f"缺本轮核心任务 {sorted(core - ran)}")
    issue_rows = issues(folder)
    defects = {r["条件编号"] for r in actual if r["状态"] in ("FAIL", "BLOCKED")}
    require(defects <= {r["条件编号"] for r in issue_rows}, "失败或阻塞项需在 issues.csv 中登记")
    require(all(filled(checkpoint[k]) for k in ("数据版本", "上次成功命令", "下一动作")), "checkpoint 缺少版本、命令或下一动作")
    summary = (folder / "summary.md").read_text(encoding="utf-8-sig")
    require(any(filled(line) and not line.startswith("#") and line != sha for line in summary.splitlines()),
            "缺本轮实测分析")
    require(any(primary_png(p) for p in (folder / "screens").rglob("*.png")), "缺主机原尺寸 PNG")
    require(any(p.stat().st_size for p in (folder / "video").rglob("*.mp4")), "缺 APK 录像")
    require(any(p.is_file() and p.stat().st_size for p in (folder / "tests").rglob("*")), "缺回归证据")
    return (not checkpoint["未过项"] and not pending(issue_rows)
            and not done.intersection({"FAIL", "BLOCKED", "NOT_RUN"})
            and not any(r["偏差"].startswith("待发") for r in actual)), sha


def promotes(results):
    if len(results) < 6 or not results[-1][0] or not results[-2][0]:
        return False
    before, after = results[-2][1], results[-1][1]
    if not (re.fullmatch(SHA, before) and re.fullmatch(SHA, after)):
        return False
    if before == after:
        return True
    # Retaining round reviews or adding tests must not count as changing the product.
    change = subprocess.run(["git", "diff", "--quiet", before, after, "--", ".",
                             ":(exclude)docs/reviews/**", ":(exclude)tools/test_*.py",
                             ":(exclude)app/src/test/**", ":(exclude)server/test_*.py"],
                            cwd=ROOT, stderr=subprocess.DEVNULL)
    return change.returncode == 0


def gate(plan, root, through):
    for level in LEVELS[:LEVELS.index(through) + 1]:
        rounds = sorted((p.name for p in (root / level).iterdir() if re.fullmatch(r"R\d+", p.name)),
                        key=lambda name: int(name[1:]))
        require(rounds == [f"R{i:02}" for i in range(1, len(rounds)+1)], f"{level} 轮次不连续")
        results = [inspect_round(plan, root, level, r, historical=i < len(rounds)-2)
                   for i, r in enumerate(rounds)]
        journal = [row for r in rounds for row in issues(root / level / r)]
        require(not pending(journal), f"{level} 存在未复测通过的 Issue 或待发草稿")
        require(promotes(results), f"{level} 不足六轮或末两轮未在同一产品版本累计全过")
        print(f"{level} {len(results)} 轮，末两轮清单齐全 {results[-1][1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("index").add_argument("--write", action="store_true", help="重建仓库内 trace.csv")
    for name in ("init", "extend", "check", "gate"):
        cmd = actions.add_parser(name)
        cmd.add_argument("level", choices=LEVELS)
        if name != "gate":
            cmd.add_argument("iteration")
        cmd.add_argument("--root", type=Path, required=True, help="工作树外的 rounds 目录")
    args = parser.parse_args()
    plan = compile_plan()
    text = csv_text(plan.index)
    if args.command == "index" and args.write:
        INDEX.write_text(text, encoding="utf-8-sig", newline="")
    require(INDEX.read_text(encoding="utf-8-sig") == text, "trace.csv 已过时，核对来源后使用 index --write")
    if args.command == "index":
        print(f"{len(plan.index)} 条条件，{len(plan.scenarios)} 个场景，{len(plan.raw)} 项原始需求，{len(plan.legacy)} 项旧回归")
    elif args.command in ("init", "extend"):
        if args.level != "P0":
            gate(plan, args.root, LEVELS[LEVELS.index(args.level)-1])
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        action = initialize if args.command == "init" else extend_round
        action(plan, args.root, args.level, args.iteration, head)
    elif args.command == "check":
        complete, sha = inspect_round(plan, args.root, args.level, args.iteration)
        require(complete, f"{sha} 尚有失败、阻塞、未执行或待发项")
        print(f"{sha} 累计清单齐全。仍须复核实际画面、证据和缺陷状态。")
    else:
        gate(plan, args.root, args.level)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(f"未通过 {exc}")
