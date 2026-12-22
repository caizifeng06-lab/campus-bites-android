"""Verify that a real browser review changes the mobile HTTPS catalog, without an AVD."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPSHandler, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from dual_demo import credentials, preflight, student_accounts, web
from demo_catalog import database, NOON_SCOPE
from lab import create_tls, https
import server


def read_price(local, url):
    def get(path, params):
        with local.open(url + path + "?" + urlencode(params), timeout=10) as r:
            return json.load(r)

    boot = get("v2/bootstrap", {"campus": NOON_SCOPE["campus"]})
    versions = {k: boot[k] for k in ("config_version", "catalog_version", "media_version")}
    rows = get("v1/catalog", {**NOON_SCOPE, **versions})["items"]
    return next(o["price"] for o in rows if o["name"] == "宫保鸡丁")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="new private directory outside the checkout")
    out = parser.parse_args().evidence.resolve()
    if out.is_relative_to(ROOT):
        parser.error("keep evidence outside the repository")
    out.mkdir(parents=True, exist_ok=False)
    preflight()
    with TemporaryDirectory() as tmp, student_accounts(), database("demo") as (db, _):
        accounts = credentials(db)
        password = next(line.split()[-1] for line in accounts.splitlines() if "review_a" in line)
        cert = create_tls(Path(tmp))
        with https(server.application(db), cert) as (api, context), web(db) as url:
            local = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
            before = read_price(local, api)
            subprocess.run(
                [shutil.which("node"), "tests/shared.mjs", str(out)], cwd=ROOT / "console",
                input=json.dumps(dict(password=password, url=url)), text=True, timeout=70, check=True,
            )
            after = read_price(local, api)
            if (before, after) != (12, 13.5):
                raise RuntimeError("the mobile HTTPS view disagrees with console review")
            print("PASS: HTTPS catalog, web review, HTTPS re-read 12.00 -> 13.50")


if __name__ == "__main__":
    main()
