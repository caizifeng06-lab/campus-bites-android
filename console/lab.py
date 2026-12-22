"""Loopback-only console fixture. No user-supplied DB or production endpoint."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tools"))

import server
from demo_catalog import database
from isolated_console import API_PORT, credentials, preflight, web


def run(with_web=False):
    if with_web:
        if not sys.stdout.isatty():
            sys.exit("请在本机交互终端打开，避免将临时凭据写入日志。")
        preflight()
    with database("demo" if with_web else "fixed") as (db, _clock):
        accounts = credentials(db, tests=not with_web)
        if with_web:
            with web(db) as url:
                print(f"本机临时库 · 请用以下临时账号访问 {url}\n{accounts}", flush=True)
                input("请勿填写个人信息。按 Enter 结束并清理。")
        else:
            with server.service(db, API_PORT) as httpd:
                print(f"CampusBites test service on 127.0.0.1:{API_PORT}", flush=True)
                httpd.serve_forever()


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--web", action="store_true", help="Start local console and its temporary service")
        run(parser.parse_args().web)
    except (KeyboardInterrupt, EOFError):
        pass
    except RuntimeError as error:
        sys.exit(str(error))
