"""Read-only evidence checks for CampusBites. Only the reviewer judges product quality."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
GUIDE = "docs/体验验收.md"
TEMPLATE = "docs/reviews/TEMPLATE.md"
VISUAL, MEDIA, RANK = "设计与实装", "图片与演示", "推荐与反馈"
COMMON = ("关联任务", "用户任务", "保留与风险", "工程证据", "前后对照", "留存风险")
STATES = {
    "工程结论": {"通过", "未通过", "未验证"},
    "体验结论": {"已审阅", "需改进", "未验证"},
    "真人试点": {"有记录", "未验证"},
    "正式上线": {"已验证", "未验证"},
}
PREVIEW = {"RunDemo.cmd", "RunServer.cmd", "tools/review.py", "tools/client_lab.py", "tools/demo_catalog.py",
           "tools/lab.py", "server/test_ranking.py"}
DATA = {"tools/defaults.json", "tools/migrate.py", "tools/import_media.py",
        "tools/import_private.py", "tools/revert_offer.py"}


def required(paths):
    fields = set()
    for path in paths:
        name = Path(path).name.lower()
        if path.endswith(".md"):
            continue
        app = path.startswith(("app/src/main/", "app/src/debug/", "app/src/release/"))
        server = path.startswith("server/") and not name.startswith("test_")
        if not (app or server or path in DATA or path in PREVIEW or
                path in {"app/build.gradle", "app/build.gradle.kts"}):
            continue
        fields.update(COMMON)
        fields.update(STATES)
        if app or path.startswith("app/") or path in PREVIEW:
            fields.add(VISUAL)
        if path in PREVIEW or path in DATA or re.search(
                r"media|photo|image|catalog|discovery|home|content|cloudapi|journal|public_api|policy|venue|drawable",path.lower()):
            fields.add(MEDIA)
        if path in PREVIEW or path in DATA or re.search(
                r"rank|pref|profile|home|feedback|choice|ledger|journal|policy|bites\.kt|public_api|server\.py|contract",name):
            fields.add(RANK)
    return fields


def validate(text, fields):
    # Fenced examples and comments are not review evidence.
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)
    text = re.sub(r"(?ms)^ *(?:\x60{3}|~{3}).*?(?:^ *(?:\x60{3}|~{3}) *$|\Z)", "", text)
    values = {}
    errors = []
    for line in text.splitlines():
        found = re.fullmatch(r"\s*-\s*([^：:]+)[：:]\s*(.*)",line)
        if not found:
            continue
        key, value = (s.strip() for s in found.groups())
        if key in values and key in fields:
            errors.append("重复字段 " + key)
        values[key] = value
    for key in sorted(fields):
        value = values.get(key, "")
        if key in STATES:
            if value not in STATES[key]:
                errors.append(key + " 需填写 " + " / ".join(sorted(STATES[key])))
        elif key == "关联任务":
            if not re.search(r"#[1-9]\d*\b", value):
                errors.append("关联任务缺少有效的 #编号")
        elif (len(re.sub(r"[\W_]", "", value)) < 6 or
              re.search(r"<[^>]*>|待填|待补充|\b(?:TODO|TBD|FIXME)\b",value,re.I)):
            errors.append(key + " 缺失或仍为占位，请写出观察或具体阻塞")
    if values.get("工程结论") == "通过" and not valid_proof(values.get("工程证据","")):
        errors.append("工程通过需在工程证据附报告、日志或 Issue 引用")
    if values.get("体验结论") == "已审阅":
        for key in fields.intersection({VISUAL, MEDIA, RANK}):
            if not valid_proof(values.get(key,"")):
                errors.append(key + " 需附实际证据引用，未核实时标记未验证")
        if VISUAL in fields and not re.search(
                r"https://|\.(?:png|webp|jpe?g|mp4|html|pdf)\b",values.get(VISUAL,""),re.I):
            errors.append("设计与实装需附实际屏幕或对照报告路径")
    for state, proof in (("真人试点","试点证据"), ("正式上线","上线证据")):
        if values.get(state) in {"有记录","已验证"} and not valid_proof(values.get(proof,"")):
            errors.append(state + " 声明需附 " + proof + " 及可追溯依据")
    return errors


def valid_proof(value):
    return (len(value.strip()) >= 6 and not re.search(r"<[^>]*>|待填|TODO|TBD",value,re.I)
            and bool(re.search(r"#[1-9]\d*|https://|\.(?:md|csv|json|xml|log|txt|html|pdf|png|jpe?g|webp|mp4)\b",value,re.I)))


def git(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root)


def changes(base):
    revision = git("rev-parse","--verify","--end-of-options",base+"^{commit}").decode().strip()
    diff = git("diff","--name-only","--no-renames","-z",revision,"--")
    new = git("ls-files","--others","--exclude-standard","-z")
    return {p.decode("utf-8") for p in (diff+new).split(b"\0") if p}


def check(paths, root=ROOT, staged=False):
    fields = required(paths)
    if not fields:
        print("未检测到需附产品记录的路径。仍需按 AGENTS.md 核对实际影响。")
        return 0
    print("本次需核对 " + "、".join(sorted(fields)))
    notes = sorted(p for p in paths if re.fullmatch(r"docs/reviews/[^/]+\.md",p)
                   and p!=TEMPLATE and (staged or ((root/p).is_file() and not (root/p).is_symlink())))
    if not notes:
        print("缺少本次体验记录。复制 " + TEMPLATE + " 为同目录内独立的 .md 文件。")
        return 1
    problems = []
    for path in notes:
        if staged:
            content = git("show", ":"+path, root=root).decode("utf-8-sig")
        else:
            if root.resolve() not in (root/path).resolve().parents:
                return 1
            content = (root/path).read_text(encoding="utf-8-sig")
        problems.extend(path + " · " + e for e in validate(content,fields))
    if problems:
        print("\n".join(problems))
        return 1
    print("记录格式齐全。未验证、需改进和未通过必须单列，不能据此自动判断体验、发布或签收。")
    return 0


def check_index(root):
    # Inspect the actual index, even when only part of a file is staged.
    raw = git("diff","--cached","--no-renames","--name-only","-z", root=root)
    paths = {p.decode("utf-8") for p in raw.split(b"\0") if p}
    notes = {p for p in paths if p.startswith("docs/reviews/")}
    if notes:
        tracked = git("ls-files","--cached","-z","--","docs/reviews/",root=root)
        paths -= notes - {p.decode("utf-8") for p in tracked.split(b"\0") if p}
    return check(paths,root,staged=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["start","check"])
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--base", default="HEAD", help="commit or ref to compare with the current tree")
    mode.add_argument("--staged",action="store_true",help="check only staged changes in the current repository")
    args=parser.parse_args()
    if args.mode=="start":
        print((ROOT/"AGENTS.md").read_text(encoding="utf-8-sig"))
        print("本轮先写清用户任务、上版保留项和验证方式。参见 " + GUIDE)
        return 0
    if args.staged:
        return check_index(Path(subprocess.check_output(["git","rev-parse","--show-toplevel"]).decode().strip()))
    return check(changes(args.base))


if __name__=="__main__":
    sys.exit(main())
