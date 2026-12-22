"""Local, shared Android + web review with a fresh AVD and disposable database."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch

from verify import ROOT, EV, Blocked, environment, guard, gate
from lab import PRIMARY, _private_home, adb, device
from client_lab import APK, sandbox
from review import certificate, current_candidate, launch, smoke
from verify_android import build

sys.path.append(str(ROOT / "console"))
from isolated_console import credentials, preflight, web

EMULATOR_PORT = 5584


@contextmanager
def student_accounts():
    """Use a private one-run file for the three students with prior activity."""
    if os.environ.get("CB_DEMO_ACCOUNTS"):
        yield "已有记录的学生账号请使用指定的私有文件。"
        return
    students = [{"user": f"diner{i}", "password": secrets.token_hex(8)} for i in range(1, 4)]
    with tempfile.TemporaryDirectory(prefix="cb-diners-") as folder:
        path = Path(folder) / "accounts.json"
        path.write_text(json.dumps(students), encoding="utf-8")
        with patch.dict(os.environ, CB_DEMO_ACCOUNTS=str(path)):
            yield "\n".join(f"已有记录   {r['user']:<12}   {r['password']}" for r in students)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deepseek", action="store_true", help="Allow consent-only DeepSeek suggestions")
    parser.add_argument("--smoke", type=Path, metavar="PRIVATE_DIR",
                        help="Start both services and verify the guest screen without printing credentials")
    args = parser.parse_args()
    if args.smoke:
        out = args.smoke.resolve()
        if args.deepseek or out == ROOT or ROOT in out.parents or out.exists():
            parser.error("use a new private directory outside the repository, without --deepseek")
    elif not sys.stdout.isatty():
        raise Blocked("请在本机交互终端启动，避免将临时凭据写入日志。")
    os.chdir(ROOT)
    guard(os.environ)
    preflight(EMULATOR_PORT, EMULATOR_PORT + 1)
    environment()
    certificate()
    candidate = current_candidate(EV)
    if candidate is None:
        build()
        candidate = APK
    gate.checkapk(candidate)
    print("调试包 SHA-256", gate.digest(candidate), flush=True)
    if args.deepseek:
        import assistant_key
        import meal_assistant
        meal_assistant.engine = meal_assistant.Assistant(assistant_key.load_key())

    sdk = Path(os.environ["ANDROID_HOME"])
    log = ROOT / "build/lab/dual-avd.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with _private_home(sdk.parent) as home, log.open("wb") as output, \
            device(sdk, home, EMULATOR_PORT, output, visible=not args.smoke, screen=PRIMARY) as serial:
        if "Success" not in adb(serial, "install", str(candidate)):
            raise Blocked("临时设备安装失败")
        with student_accounts() as students, sandbox([serial], catalog="demo") as (db, _, _, _):
            accounts = credentials(db)
            with web(db) as url:
                if args.smoke:
                    out.mkdir(parents=True, exist_ok=False)
                    smoke(serial, db, "demo", out, candidate)
                    return
                launch(serial)
                print(f"已打开独立设备 {serial} 和本机同库控制台 {url}")
                print("仅使用临时账号。请勿录制或分享下方口令。")
                print(students)
                print(accounts, flush=True)
                input("按 Enter 结束本次演示，关闭网页服务和临时设备并清理数据库。")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    except (Blocked, RuntimeError) as error:
        sys.exit(str(error))
