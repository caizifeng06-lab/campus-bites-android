"""S0 DESIGN: run interactive prototype paths and freeze future Android assertions."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/050"
TEST = ROOT / "tools/design.cjs"
PATHS = {
    "entry", "direct", "cancel", "favorite", "changed", "read记录", "read我的",
    "details", "skip", "budget", "record", "offline", "empty",
}
DESIGN_IDS = {
    "ENTRY": 2, "GUEST": 3, "NODISK": 1, "PREF": 2, "SWAP": 3,
    "RECORD": 3, "EMPTY": 2, "UI": 3, "PAIR": 1, "FAULT": 1,
}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def freeze(text):
    cases = re.findall(r"^\| (D-[A-Z]+-\d\d) \| ([^|\n]+) \| ([^|\n]+) \|$", text, re.M)
    required = [f"D-{name}-{n:02d}" for name, size in DESIGN_IDS.items()
                for n in range(1, size + 1)]
    if sorted(c[0] for c in cases) != sorted(required) or any(
            not step.strip() or not expectation.strip() for _, step, expectation in cases):
        raise ValueError("Design acceptance matrix incomplete")
    scales = ("1.0", "1.3", "2.0")
    if "| 宽度 dp | " + " | ".join(scales) + " |" not in text:
        raise ValueError("Missing font scales")
    matrix = []
    for width, position in [(320, "底栏"), (390, "底栏"), (600, "侧栏")]:
        if f"| {width} | " + " | ".join([position] * len(scales)) + " |" not in text:
            raise ValueError(f"Invalid navigation at {width} dp")
        for scale in scales:
            for page in ("欢迎", "登录", "选餐", "受限返回"):
                matrix.append(dict(widthDp=width, fontScale=scale, navigation=position, page=page))
    return dict(scope="S3–S5 待实测", cases=[dict(id=k, steps=s, expected=e) for k, s, e in cases],
                requiredScreens=matrix)


def verify(out):
    out.mkdir(parents=True, exist_ok=True)
    node = shutil.which("node")
    if not node:
        print("Node.js is required for prototype checks", file=sys.stderr)
        return 75
    plan = freeze((DOCS / "design.md").read_text(encoding="utf-8"))
    save(out / "required.json", plan)
    run = subprocess.run([node, str(TEST)], check=True, stdout=subprocess.PIPE, timeout=60)
    paths = json.loads(run.stdout)
    if (len(paths) != len(PATHS) or {p["id"] for p in paths} != PATHS
            or not all(p["actual"].strip() and p["steps"] and p["expected"].strip() for p in paths)):
        raise ValueError("Missing prototype paths or observations")
    save(out / "prototype.json", paths)
    evidence = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (DOCS / "design.html", DOCS / "design.md", TEST, Path(__file__).resolve())}
    observed = (f"原型 {len(paths)} 条路径通过，含三入口、游客返回、下架拦截、四页与详情。"
                f"冻结 {len(plan['cases'])} 条交互判据及 {len(plan['requiredScreens'])} 个待验画面。"
                "不计作 Android 实测。")
    save(out / "result.json", dict(id="DESIGN", count=len(paths), skipped=0, observed=observed,
                                    node=subprocess.check_output([node, "-v"], text=True).strip(),
                                    sha256=evidence))
    print(observed)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    sys.exit(verify(parser.parse_args().output))
