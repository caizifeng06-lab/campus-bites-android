"""BASE: independently reproduce the pinned 0.4.0 failures, never candidates.

Run with JDK 21, Windows SDK 35.0.0 and the original offline Gradle cache
and debug signing key. Inputs in baseline_inputs are the two unmodified
independent Kotlin test sources. No prior reports or public server are needed.
"""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile
import threading
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PIN = "1beef199e448b22560f57f55f451a0be9cc72ec7"
APK_SHA = "bcb3fe6db31a4f48933d26626ed2043ddb70f95f90eb01ad22ec68c264d27489"
TEST_SHA = {
    "AuditTest.kt": "8a1e5749102bb23d4ff94f91723f5714ec7d2aeb41e155476ee5cd36dbe24868",
    "CompactTest.kt": "1fa3ebbeba5ee0aef874d24392ecac9a654ad216fa0350160ce6c39cfdd5571f",
}
GRADLE = ["gradlew.bat", "--offline", "--console=plain", "--no-daemon", "-Pkotlin.compiler.execution.strategy=in-process"]
CASES = {
    "A1": ("editingLikesShouldKeepExplicitMealConstraints", 68,
           "Filters=Filters(campus=粤海, place=, period=午餐, budget=15, light=false, exclude=[花生],",
           "java.lang.AssertionError"),
    "A2": ("profileUndoKeepsTemporary", 133,
           "profile undo=Filters(campus=粤海, place=, period=午餐, budget=15, light=false, exclude=[],",
           "java.lang.AssertionError"),
    "A3": ("changingDefaultBudget", 141, "budget saved=18 applied=15",
           "java.lang.AssertionError: expected:<18> but was:<15>"),
    "B": ("batchThenSoldOut", 59, "Replacement=[黑椒牛柳饭:06 号窗口]",
          "org.junit.ComparisonFailure: expected:<0[1]> but was:<0[5]>"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(work, log, args, expected=0):
    print("BASE", log.name, *args, flush=True)
    with log.open("wb") as stream:
        result = sp.run(args, cwd=work, stdout=stream, stderr=sp.STDOUT)
    text = log.read_text(encoding="utf-8", errors="replace")
    require(result.returncode == expected and text.strip(),
            f"{log}: expected exit {expected}, got {result.returncode}\n{text[-1200:]}")
    return text


def junit(work, out, expected_tests, extra=False):
    ids = []
    failed = {}
    report = work / "app/build/test-results/testDebugUnitTest"
    for source in sorted(report.glob("TEST-*.xml")):
        target = out / "results" / source.name
        require(not target.exists(), f"stale or duplicate report {target}")
        shutil.copyfile(source, target)
        suite = ET.parse(target).getroot()
        tests = suite.findall("testcase")
        require(len(tests) == int(suite.get("tests")) > 0 and
                int(suite.get("skipped")) == int(suite.get("errors")) == 0 and
                not suite.findall(".//skipped") and not suite.findall(".//error") and
                int(suite.get("failures")) == len(suite.findall(".//failure")), target)
        for test in tests:
            test_id = test.get("classname") + "." + test.get("name")
            ids.append(test_id)
            if test.find("failure") is not None:
                failed[test_id] = test.find("failure")
    require(len(ids) == len(set(ids)) == expected_tests, ids)
    expected = {"cn.campusbites.AuditTest." + case[0] for case in CASES.values()} if extra else set()
    require(set(failed) == expected, f"unexpected failed set: {sorted(failed)}")
    if extra:
        xml = out / "results/TEST-cn.campusbites.AuditTest.xml"
        printed = ET.parse(xml).getroot().findtext("system-out")
        observations = {}
        for key, (method, line, output, message) in CASES.items():
            test = "cn.campusbites.AuditTest." + method
            failure = failed[test]
            require(f"{test}(AuditTest.kt:{line})" in failure.text and
                    failure.get("message") == message and output in printed, f"{key} mismatch")
            observations[key] = dict(test=test, assertion=line, message=message,
                                     actual=next(s for s in printed.splitlines() if output in s))
        save(out / "reproduced.json", observations)
    return sorted(ids)


def audit(work, out):
    # Only the extracted, post-build test copy uses an injected localhost endpoint.
    sys.path.insert(0, str(work / "server"))
    import server
    require(Path(server.__file__).resolve() == work / "server/server.py", "wrong service")
    for name, expected in TEST_SHA.items():
        source = (ROOT / "tools/baseline_inputs" / name).read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(source).hexdigest() == expected, f"modified input {name}")
        (work / "app/src/test/java/cn/campusbites" / name).write_bytes(source)
    resources = work / "app/src/test/resources"
    resources.mkdir(exist_ok=True)
    db = work / "sandbox.sqlite"
    with server.service(db, 0) as http:
        with closing(server.connect(db)) as conn, conn:
            server.create_user(conn, "reviewer", "fixtureonly", "maintainer")
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            endpoint = f"http://127.0.0.1:{http.server_port}/v1/"
            gradle = work / "app/build.gradle"
            original = b"https://api.qianban.cloud/campus-bites/v1/"
            require(gradle.read_bytes().count(original) == 1, "unexpected old API endpoint")
            gradle.write_bytes(gradle.read_bytes().replace(original, endpoint.encode()))
            # Recreate the six GET responses from the frozen version. Do not
            # query the live API or depend on the current public catalog.
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            rows = []
            for offset in range(0, 600, 100):
                with client.open(endpoint + f"menus?limit=100&offset={offset}", timeout=15) as resp:
                    page = json.load(resp)
                require(page["offset"] == offset and page["version"] == "8a510983f27bdccf"
                        and page["total"] == 545, "catalog version or offset mismatch")
                rows.extend(page["items"])
                save(resources / f"page{offset}.json", page)
            require(len(rows) == len({x["id"] for x in rows}) == 545, "missing rows")
            save(out / "catalog.json", dict(source="loopback", version=page["version"], rows=len(rows)))
            log = run(work, out / "audit.log", GRADLE + ["testDebugUnitTest", "--tests", "*AuditTest",
                                                          "--tests", "*CompactTest"], expected=1)
            require("13 tests completed, 4 failed" in log and
                    "Execution failed for task ':app:testDebugUnitTest'" in log, "wrong Gradle failure")
        finally:
            http.shutdown()
            worker.join()
    ids = junit(work, out, 13, extra=True)
    shots = ["before", "after", "undo04", "different", "example", "zero", "launch04",
             "compact", "compact-profile", "compact-discover"]
    for name in shots:
        source = work / "app/build/previews" / f"{name}.png"
        require(source.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), f"missing shot {name}")
        shutil.copyfile(source, out / "screens" / source.name)
    return ids


def baseline(work, out):
    archive = work / "source.tar"
    sp.run(["git", "-c", "core.autocrlf=false", "archive", "--format=tar", "-o", str(archive), PIN],
           cwd=ROOT, check=True)
    with tarfile.open(archive) as source:
        require(source.pax_headers["comment"] == PIN, "baseline pin mismatch")
        source.extractall(work, filter="data")
    # Git for Windows may expand text=auto to native CRLF on archive.
    # Restore these two files from the original LF blobs, verifying that
    # only line endings differed before byte-for-byte package comparison.
    for asset in ("szu.json", "nearby.json"):
        rel = f"app/src/main/assets/{asset}"
        raw = sp.check_output(["git", "show", f"{PIN}:{rel}"], cwd=ROOT)
        require((work / rel).read_bytes().replace(b"\r\n", b"\n") == raw, rel)
        (work / rel).write_bytes(raw)
    build = run(work, out / "android.log", GRADLE + ["testDebugUnitTest", "assembleDebug", "lintDebug"])
    require("BUILD SUCCESSFUL" in build, "missing build result")
    android = junit(work, out, 79)
    lint = out / "lint-results-debug.txt"
    shutil.copyfile(work / "app/build/reports/lint-results-debug.txt", lint)
    require(lint.read_text().strip() == "No issues found.", "unexpected lint results")
    apk = work / "app/build/outputs/apk/debug/app-debug.apk"
    signer = Path(os.environ["ANDROID_HOME"]) / "build-tools/35.0.0/apksigner.bat"
    signature = run(work, out / "signature.log", [str(signer), "verify", "--verbose", str(apk)])
    require("Verified using v2 scheme (APK Signature Scheme v2): true" in signature, "unsigned")
    head = sp.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    save(out / "build.json", dict(commit=PIN, verification_commit=head, expected=APK_SHA, apk=digest(apk)))
    require(digest(apk) == APK_SHA, f"baseline APK mismatch: {digest(apk)}")
    shutil.copyfile(apk, out / "baseline-040.apk")
    backend = run(work, out / "backend.log", [sys.executable, "-m", "unittest", "discover", "-s", "server", "-v"])
    tests = re.findall(r"^test\w+ \(([\w.]+)\) \.\.\. ok$", backend, re.M)
    require(len(tests) == len(set(tests)) == 15 and "Ran 15 tests in" in backend and
            backend.strip().endswith("\nOK"), "backend suite incomplete")
    study = run(work, out / "study.log", [sys.executable, "study/analyze.py", "--self-test"])
    require("统计脚本自测通过" in study, "study test failed")
    extra = audit(work, out)
    save(out / "test-ids.json", dict(android=android, backend=sorted(tests), extra=extra))
    return len(android) + len(tests) + len(extra)


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "results").mkdir()
    (out / "screens").mkdir()
    os.environ.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    temp = Path(os.environ["ANDROID_HOME"]).resolve().parent
    with tempfile.TemporaryDirectory(dir=temp, prefix="cb04-") as work:
        count = baseline(Path(work), out)
    save(out / "result.json", dict(id="BASE", count=count, skipped=0,
         observed=f"{PIN} 原测 79 + 15、统计、lint 通过，APK v2 SHA256 {APK_SHA}。"
                  "隔离补测 13 项，9 项通过，精确复现 A1、A2、A3、B 四项旧错误。"))


if __name__ == "__main__":
    main()
