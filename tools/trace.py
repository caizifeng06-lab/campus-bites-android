"""S0: reconcile old test outcomes and the proposed targets. Never credits a new test."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/050"
ART = "build/acceptance/artifacts"
COLUMNS = "旧用例ID 旧结果 原断言 处置 理由与新版验收断言 新用例ID 基线复跑报告 目标报告".split()
SIZES = {"android": 79, "backend": 15, "extra": 13}
REGRESSIONS = {
    "cn.campusbites.AuditTest.editingLikesShouldKeepExplicitMealConstraints": "A1",
    "cn.campusbites.AuditTest.profileUndoKeepsTemporary": "A2",
    "cn.campusbites.AuditTest.changingDefaultBudget": "A3",
    "cn.campusbites.AuditTest.batchThenSoldOut": "B",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def reports(base):
    """Read the evidence independently of the baseline manifest."""
    tests = {k: {} for k in SIZES}
    failed = set()
    for path in sorted((base / "results").glob("*.xml")):
        suite = ET.parse(path).getroot()
        name = suite.attrib["name"]
        group = "extra" if name in {"cn.campusbites.AuditTest", "cn.campusbites.CompactTest"} else "android"
        cases = suite.findall("testcase")
        require(path.name == f"TEST-{name}.xml" and cases and len(cases) == int(suite.attrib["tests"]),
                f"Invalid JUnit report {path}")
        require(suite.attrib["errors"] == suite.attrib["skipped"] == "0" and
                int(suite.attrib["failures"]) == len(suite.findall("testcase/failure")),
                f"Incomplete JUnit suite {name}")
        for case in cases:
            key = name + "." + case.attrib["name"]
            require(case.attrib["classname"] == name and key not in tests[group], f"Duplicate or misfiled {key}")
            require(case.find("skipped") is None and case.find("error") is None, f"Missing verdict for {key}")
            tests[group][key] = f"results/{path.name}"
            if case.find("failure") is not None:
                failed.add(key)
    require(failed == set(REGRESSIONS), f"Unexpected baseline failure set {sorted(failed)}")
    log = (base / "backend.log").read_text(encoding="utf-8-sig")
    require(re.search(r"^Ran 15 tests in .+\n\nOK$", log, re.M), "Incomplete backend suite")
    for line in log.splitlines():
        if line.startswith("test"):
            result = re.fullmatch(r"(test\w+) \(([\w.]+)\) \.\.\. ok", line)
            require(result and result[2].endswith("." + result[1]) and result[2] not in tests["backend"],
                    f"Invalid backend test {line}")
            tests["backend"][result[2]] = "backend.log"
    require({k: len(v) for k, v in tests.items()} == SIZES, "Unexpected test count")
    return tests


def reconcile(base):
    tests = reports(base)
    manifest = json.loads((base / "test-ids.json").read_text(encoding="utf-8-sig"))
    require(set(manifest) == set(SIZES), "Unexpected test groups")
    for group in tests:
        require(isinstance(manifest[group], list) and sorted(manifest[group]) == sorted(tests[group]),
                f"{group} report and manifest differ")
    contract = json.loads((ROOT / "tools/contract.json").read_text(encoding="utf-8-sig"))
    targets = {c["id"] for s in contract if s["id"] != "S0" for c in s["checks"]}
    strategies, totals = Counter(), Counter()
    mapping = {}
    for filename, expected in (("trace.csv", tests["android"] | tests["backend"]),
                               ("audit-trace.csv", tests["extra"])):
        seen = set()
        with (DOCS / filename).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            require(next(reader) == COLUMNS, f"Bad header in {filename}")
            for row in reader:
                where = f"{filename} line {reader.line_num}"
                require(len(row) == len(COLUMNS) and all(x.strip() for x in row), f"Incomplete row at {where}")
                old, verdict, assertion, strategy, reason, new, report, target = row
                require(old in expected and old not in seen and new not in mapping, f"ID mismatch at {where}")
                require(report == f"{ART}/BASE/{expected[old]}", f"Wrong old report at {where}")
                require(verdict == ("FAIL" if old in REGRESSIONS else "PASS"), f"Wrong verdict at {where}")
                key = new.partition("-")[0]
                require(key in targets and re.fullmatch(r"[A-Z]+-(?!00)\d{2}", new) and
                        target == f"{ART}/{key}/result.json", f"Invalid new target at {where}")
                if old in REGRESSIONS:
                    label = REGRESSIONS[old]
                    require(assertion.startswith(label + " ") and key == ("SWAP" if label == "B" else "PREF"),
                            f"Wrong defect mapping at {where}")
                require(strategy in {"保留", "迁移", "替换"} and reason != assertion, f"Invalid disposition at {where}")
                strategies[strategy] += 1
                totals[key] += 1
                seen.add(old)
                mapping[new] = old
        require(seen == set(expected), f"Unmapped tests in {filename}: {set(expected) - seen}")
    return {"baseline_counts": SIZES, "expected_old_failures": REGRESSIONS, "strategies": strategies,
            "planned_by_check": totals, "planned_to_baseline": mapping}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    base = parser.parse_args().base.resolve(strict=True)
    output = base / "trace-check.json"
    output.unlink(missing_ok=True)
    summary = reconcile(base)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Mapped baseline outcomes {SIZES}, including A1/A2/A3/B. New targets require independent execution.")


if __name__ == "__main__":
    main()
