"""One-time, pinned 0.4 import; authenticated operator commands for migrated media."""
import argparse
from contextlib import closing
from functools import cache
import getpass
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import media
import server

PIN = "1beef199e448b22560f57f55f451a0be9cc72ec7"
CATALOG = "app/src/main/java/cn/campusbites/PhotoCatalog.kt"
DRAWABLE = "app/src/main/res/drawable-nodpi/"
CREDITS = "docs/图片来源.md"
FIELDS = ("kind", "campus", "place", "stall", "name", "spec")


def dimensions(data):
    """Read only PNG IHDR or JPEG frame size from the fixed legacy source."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        return ("image/png", *struct.unpack_from(">II", data, 16))
    if data.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 <= len(data) and data[i] == 255:
            segment = data[i+1]
            size = int.from_bytes(data[i+2:i+4], "big")
            if size < 2 or i + 2 + size > len(data):
                break
            if segment in (192, 193, 194):
                height, width = struct.unpack_from(">HH", data, i+5)
                return "image/jpeg", width, height
            i += 2 + size
    raise ValueError("Invalid legacy image")


@cache
def source():
    # Read only migration blobs. git archive also inspects unrelated paths in sparse checkouts.
    entries = subprocess.check_output(["git","ls-tree","-r","-z",PIN,"--",CATALOG,DRAWABLE,CREDITS],
                                      cwd=ROOT).split(b"\0")
    objects = {}
    for entry in entries:
        if entry:
            info,name=entry.split(b"\t",1)
            objects[name.decode("utf-8")]=info.split()[2]
    packet = subprocess.check_output(["git","cat-file","--batch"],cwd=ROOT,
                                     input=b"".join(key+b"\n" for key in objects.values()))
    data_by_name = {}
    with io.BytesIO(packet) as stream:
        for name,key in objects.items():
            oid,kind,length=stream.readline().split()
            if oid!=key or kind!=b"blob":
                raise ValueError("Unexpected migration input")
            data_by_name[name]=stream.read(int(length))
            if stream.read(1)!=b"\n":
                raise ValueError("Incomplete migration blob")
    assets, bindings, blobs = {}, {}, {}
    catalog = data_by_name[CATALOG].decode("utf-8")
    credit_rows = re.findall(r"\(<(https://[^>]+)>\) \| (ref_\w+) \| ([^|]+) \| \[([^\]]+)\]\(<(https://[^>]+)>\)",
                             data_by_name[CREDITS].decode("utf-8"))
    credits = {key: [author, url, label, terms] for url, key, author, label, terms in credit_rows}

    def blob(path):
        data = data_by_name[DRAWABLE + path]
        digest = hashlib.sha256(data).hexdigest()
        blobs[digest] = (*dimensions(data), data)
        return digest

    for key, record in re.findall(r"val (ref_\w+)=Visual.Reference\(Credit\(R.drawable.\1, (.+)\)\)", catalog):
        metadata = json.loads("[" + record + "]")
        if key in assets or credits.get(key) != metadata:
            raise ValueError("Photo credit mismatch: " + key)
        author, url, label, terms = metadata
        item = dict(kind="同款参考", author=author, source=url, license=label, terms=terms)
        if not media.licensed(item):
            raise ValueError("Unrecognized license: " + key)
        assets[key] = (blob(key + ".jpg"), "同款参考", *metadata, "approved")
    if len(assets) != 90 or len(blobs) != 90 or len(credit_rows) != 90:
        raise ValueError("Expected 90 distinct reference photos and credits")

    for fields, target in re.findall(r"put\(PhotoKey\((.+)\), (.+)\)", catalog):
        key = tuple(json.loads("[" + fields + "]"))
        if key in bindings or len(key) != len(FIELDS):
            raise ValueError("Duplicate or invalid media key")
        illustration = re.fullmatch(r"Visual\.Illustration\((\d+)\)", target)
        if illustration:
            tile = int(illustration[1])
            if not 0 <= tile <= 33:
                raise ValueError("Unknown tile")
            sheet = "food_extra.png" if tile >= 18 else ("food_more.png" if tile >= 9 else "food_sheet.png")
            target = f"illustration_{tile}"
            # Preserve the historical sheet and exact tile number privately, never serve the sheet.
            url = f"git:{PIN}:{DRAWABLE}{sheet}#tile={tile}"
            if target not in assets:
                assets[target] = (blob(sheet), "AI 示意", "未核实", url, "未核实", "", "quarantine")
        bindings[key] = target
    if set(bindings.values()) != set(assets):
        raise ValueError("Dangling photo bindings")
    return assets, bindings, blobs


def load(conn, rows):
    """Caller owns the transaction and must import menu_ids first."""
    if not conn.in_transaction:
        raise RuntimeError("media import requires a transaction")
    assets, bindings, blobs = source()
    ids = dict(conn.execute("SELECT legacy,offer_id FROM menu_ids"))
    plan, seen = {}, set()
    for row in rows:
        key = tuple(row[k] for k in FIELDS)
        if key in seen or row["id"] not in ids:
            raise ValueError("Ambiguous or unmapped source")
        seen.add(key)
        if key in bindings:
            uid = ids[row["id"]]
            if uid in plan or not row["url"]:
                raise ValueError("Conflicting media mapping")
            plan[uid] = bindings[key]
    illustrations = sum(key.startswith("illustration_") for key in plan.values())
    if (len(plan), illustrations, len(rows)) != (123, 7, 545):
        raise ValueError("Unbalanced media import")
    now = int(time.time())
    conn.executemany("INSERT INTO media_blobs VALUES(?,?,?,?,?) ON CONFLICT(sha256) DO NOTHING",
                     ((sha, *blob) for sha, blob in blobs.items()))
    conn.executemany("INSERT INTO media_assets VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(asset) DO NOTHING",
                     ((key, *asset, "0.4@" + PIN, now) for key, asset in assets.items()))
    existing = dict(conn.execute("SELECT offer_id,asset FROM offer_media WHERE position=0"))
    new = [(uid, key) for uid, key in plan.items() if uid not in existing]
    if new:
        revision = media.version(conn) + 1
        conn.execute("INSERT INTO media_releases VALUES(?,?,?,'import',?,NULL,NULL,NULL)",
                     (revision, "migration", now, PIN))
        conn.executemany("INSERT INTO offer_media(offer_id,asset,revision) VALUES(?,?,?)",
                         ((uid, key, revision) for uid, key in new))
    return dict(photos=sum(a[1] == "同款参考" for a in assets.values()),
                reference=len(plan)-illustrations, illustration=illustrations,
                missing=len(rows)-len(plan), added=len(new))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", required=True, type=Path)
    cli.add_argument("action", choices=("history", "replace", "withdraw", "rollback", "revoke"))
    cli.add_argument("--offer")
    cli.add_argument("--asset")
    cli.add_argument("--base", type=int)
    cli.add_argument("--reason")
    cli.add_argument("--publish", action="store_true", help="Preview is the default")
    args = cli.parse_args()
    if not args.db.is_file():
        cli.error("Existing migrated database required")
    if (args.action != "revoke") != bool(args.offer) or (args.action in ("replace", "revoke")) != bool(args.asset):
        cli.error("Expect offer for all actions except revoke, and asset only for replace/revoke")
    token = getpass.getpass("Maintainer session token: ")
    digest = hashlib.sha256(token.encode()).digest()
    with closing(server.connect(args.db)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        auth = conn.execute("SELECT owner FROM sessions WHERE digest=? AND expires>?",
                            (digest, int(time.time()))).fetchone()
        if not auth:
            cli.error("Valid session required")
        actor = auth[0]
        try:
            if args.action == "history":
                result = media.history(conn, actor, args.offer)
            elif args.action == "revoke":
                result = media.revoke_asset(conn, actor, args.asset, args.base, args.reason, preview=not args.publish)
            else:
                result = media.change(conn, actor, args.offer, args.asset, args.base, args.reason,
                                      preview=not args.publish, rollback=args.action == "rollback")
        except media.Problem as error:
            cli.error(str(error))
        print(json.dumps(dict(media_version=media.version(conn), result=result), ensure_ascii=False))


if __name__ == "__main__":
    main()
