"""Sync development evidence into existing course forms. Run without flags for a dry check.

docs/delivery/batches.json is the batch index. A line in observed beginning with
"USxx-yy " supplies a condition observation. For devices, defects and named
server reruns add one reviewed row per batch/condition in 开发实测.csv instead.
The formal verdict, reviewer, field, interview and round tables are never filled.
Formal P0/R01-style entries are validated alongside batches, then excluded from development updates.
"""
import argparse
import csv
from datetime import date
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = "批次 条件编号 环境 设备 系统 操作 实见 待复验 证据 缺陷编号 发现版本 原偏差 影响 修复提交 服务端实测通过项".split()
BATCH = "id date title head stories changes tests observed pending evidence issues".split()
FORMS = ("用户故事登记","逐项验收","迭代评审","修订记录","设备验收","缺陷复测","服务端复测明细")
ISSUES = "https://github.com/caizifeng06-lab/campus-bites-android/issues/"
SHA = r"[a-f0-9]{7,40}"
ROUND = r"P[012]/R(?:0[1-9]|[1-9][0-9]+)"


def require(value, msg):
    if not value:
        raise ValueError(msg)


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        columns = reader.fieldnames
    require(columns and all(None not in row and None not in row.values() for row in rows),
            f"{path.name} 字段错位")
    return columns, rows


def evidence(root, location):
    path = (root/location).resolve()
    require(location.startswith("docs/") and "\\" not in location and ".." not in location.split("/")
            and path.is_relative_to((root/"docs").resolve()) and path.is_file()
            and path.stat().st_size and path.suffix in (".md",".csv",".json"), f"缺少公开证据 {location}")
    return "../../"+location[5:]


def safe(value):
    require(isinstance(value,str) and not value.lstrip().startswith(("=","+","-","@"))
            and not re.search(r"/Users/|/home/",value)
            and not re.search(r"(?i)bearer\s+|github_pat_|gh[pousr]_[a-z0-9]{20}|private key|[A-Z]:[\\/]",value),
            "请检查表格公式、个人路径或未脱敏字段")


def batches(root, stories):
    """Validate the complete ledger, returning only development batches for projection."""
    source = root/"docs/delivery/batches.json"
    all_entries = json.loads(source.read_text(encoding="utf-8-sig"))
    require(isinstance(all_entries,list) and all_entries,"批次必须是非空数组")
    result = {}
    seen = set()
    for b in all_entries:
        require(isinstance(b,dict) and set(b)==set(BATCH),"批次字段与约定不符")
        for key in set(BATCH)-{"stories","issues"}:
            safe(b[key])
            require(b[key].strip(), f"批次缺少 {key}")
        key = b["id"]
        formal = re.fullmatch(ROUND,key)
        require((formal or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,31}",key)) and key not in seen,
                "无效或重复批号")
        seen.add(key)
        require(date.fromisoformat(b["date"]).isoformat()==b["date"] and re.fullmatch(SHA,b["head"]),key+" 日期或提交无效")
        require(isinstance(b["stories"],list) and b["stories"] and all(isinstance(s,str) and s in stories for s in b["stories"])
                and len(set(b["stories"]))==len(b["stories"]), key+" 故事不符")
        require(isinstance(b["issues"],list) and all(type(v) is int and v>0 for v in b["issues"]),key+" Issue 无效")
        link = evidence(root,b["evidence"])
        if not formal:
            result[key] = dict(b,link=link)
    return result


def observations(root, forms, index, criteria):
    columns, rows = read(forms/"开发实测.csv")
    require(columns==COLUMNS, "开发实测字段不符")
    known = set()
    for batch in index.values():
        for line in batch["observed"].splitlines():
            match = re.fullmatch(r"(US\d\d-\d+)[ 　]+(.+)",line.strip())
            if match:
                rows.append(dict(dict.fromkeys(COLUMNS,""),批次=batch["id"],条件编号=match[1],
                                 实见=match[2],待复验=batch["pending"],证据=batch["evidence"]))
    for row in rows:
        for value in row.values():
            safe(value)
        bid, cid = row["批次"],row["条件编号"]
        require(bid in index and cid in criteria and cid[:4] in index[bid]["stories"],
                f"{bid} 不含此条件 {cid}")
        require((bid,cid) not in known and row["实见"].strip(), f"{bid} {cid} 实测缺失或重复")
        known.add((bid,cid))
        if row["设备"]:
            require(row["操作"] and row["系统"], "设备实测缺少系统或步骤")
        if row["缺陷编号"]:
            require(all(row[k] for k in ("原偏差","影响","操作","环境")) and
                    (not row["修复提交"] or re.fullmatch(SHA,row["修复提交"])), "缺陷证据不全")
        row["链接"] = evidence(root,row["证据"])
    return rows


def annotate(row, col, bid, text):
    """Preserve the original cell and notes from other batches verbatim."""
    if not text:
        return
    prefix = "〔开发 "+bid+"〕"
    lines = row[col].split(" ｜ ") if row[col] else []
    enriched = prefix+" ".join(text.splitlines())
    for i,old in enumerate(lines):
        if old.startswith(prefix):
            lines[i] = enriched
            break
    else:
        lines.append(enriched)
    row[col] = " ｜ ".join(lines)


def upsert(table, keys, values):
    columns, rows = table
    require(set(values)<=set(columns), "附表列名变动，请核对")
    matches = [r for r in rows if all(r[k]==values[k] for k in keys)]
    require(len(matches)<=1, f"附表有重复键 {keys}")
    if matches:
        matches[0].update(values)
    else:
        rows.append(dict.fromkeys(columns,"") | values)


def sync(root=ROOT,apply=False):
    forms = root/"docs/course/forms"
    tables = {name:read(forms/(name+".csv")) for name in FORMS}
    stories = {r["编号"]:r for r in tables["用户故事登记"][1]}
    criteria = {r["条件编号"]:r for r in tables["逐项验收"][1]}
    require(len(stories)==32 and len(criteria)==128 and
            list(criteria)==[s+f"-0{i}" for s in stories for i in range(1,5)],"故事索引不符")
    index = batches(root,stories)
    facts = observations(root,forms,index,criteria)
    if not index:
        return []
    for bid,b in index.items():
        label = "开发批次 "+bid
        title = b["title"]
        version = "关联提交 "+b["head"]
        links = " | ".join([b["link"]]+[ISSUES+str(i) for i in b["issues"]])
        for key in b["stories"]:
            story = stories[key]
            annotate(story,"当前进度",bid,f"{title}，待分级复验")
            annotate(story,"证据链接",bid,b["link"])
        upsert(tables["迭代评审"],["轮次"],dict(轮次=label+"（不计正式轮次）",日期=b["date"],
               软件版本=version,本轮目标=title,关联故事="、".join(b["stories"]),
               完成与证据=" ".join((b["tests"],b["observed"],links)),未完成与原因=b["pending"],
               改动决定=b["changes"],下轮验收方法="按逐项验收表补证并累计复验。"))
        upsert(tables["修订记录"],["文档"],dict(文档="课程附表 · "+label,日期=b["date"],
               文档版本=bid,修订说明=title+"。"+b["changes"]+" "+b["link"],对应软件版本或提交=b["head"]))
    for note in facts:
        bid,cid = note["批次"],note["条件编号"]
        b,row = index[bid],criteria[cid]
        link = note["链接"]
        text = note["实见"]
        if note["待复验"]:
            text += " 尚待"+note["待复验"]
        for col,value in (("实际结果",text), ("版本或提交","关联 "+b["head"]),
                          ("设备或环境",note["环境"]),("证据或缺陷链接",link)):
            annotate(row,col,bid,value)
        if note["设备"]:
            upsert(tables["设备验收"],["用例"],dict(用例=f"开发-{bid}-{cid}",故事=cid[:4],
                操作=note["操作"],预期=row["验收条件"],版本="关联 "+b["head"],设备型号=note["设备"],
                系统版本=note["系统"],日期=b["date"],实际=note["实见"],结论="开发观察，未作整轮判定",
                证据或缺陷=link,复测=note["待复验"]))
        if note["缺陷编号"]:
            upsert(tables["缺陷复测"],["缺陷号"],dict(缺陷号=note["缺陷编号"]+"-开发-"+bid,
                故事和条件=cid,发现版本=note["发现版本"],环境=note["环境"],步骤=note["操作"],
                预期=row["验收条件"],实际=note["原偏差"],影响=note["影响"],修复提交=note["修复提交"],
                复测日期=b["date"],复测结果="开发复测。"+text,证据链接=link))
        if note["服务端实测通过项"]:
            for method in note["服务端实测通过项"].split("|"):
                require(re.fullmatch(r"test_\w+\.\w+\.test_\w+",method), "测试方法标识无效")
                module,name = method.rsplit(".",1)
                upsert(tables["服务端复测明细"],["范围","模块与测试类","方法"],dict(
                    日期=b["date"],模块与测试类=module,方法=name,状态="开发复测通过",
                    范围=f"开发 {bid} · {cid} · {link}"))
    updates = {}
    for name,(fields,rows) in tables.items():
        path = forms/(name+".csv")
        before = path.read_bytes()
        output = StringIO(newline="")
        writer = csv.DictWriter(output,fieldnames=fields,lineterminator="\r\n" if b"\r\n" in before else "\n")
        writer.writeheader()
        writer.writerows(rows)
        after = output.getvalue().encode("utf-8-sig")
        if before!=after:
            updates[path] = after
    if apply:
        for path,raw in updates.items():
            with NamedTemporaryFile(dir=forms,delete=False) as out:
                out.write(raw)
            Path(out.name).replace(path)
    return [p.name for p in updates]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true",help="更新开发附表，默认只检查")
    args = parser.parse_args()
    changed = sync(apply=args.apply)
    if changed:
        print("已同步" if args.apply else "待同步", "、".join(changed))
    else:
        print("开发批次及条件记录一致。正式验收另行核对。")
    raise SystemExit(int(bool(changed) and not args.apply))
