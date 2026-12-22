"""Publish a manually reviewed P0 round. Pass the external rounds/P0/Rxx directory.

Default: offline dry run. Only --apply writes the public index and appends course
observations. No copying of private artifacts, signing, scoring, or promotion.
"""
import argparse
from collections import Counter
import csv
from io import StringIO
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import unicodedata

import course_progress as cp
import delivery_matrix as dm
from delivery_matrix import require

ROOT = Path(__file__).resolve().parents[1]
FORMS = ("逐项验收", "分级迭代", "迭代评审", "修订记录", "缺陷复测")
ISSUE_FIELDS = "条件编号 IssueURL 复现 预期 实际 证据路径 影响 根因 修复 复测条件 状态".split()
STATES = ("PASS", "FAIL", "BLOCKED", "NOT_RUN", "FIELD_PENDING")
# Keep the private metadata, raw logs, summaries and checkpoint commands out of the projection.
SENSITIVE = re.compile(
    r"@|\\|[a-z]:/|://|(?:^|[^a-z0-9_.-])(?:~|\.{1,2})/|(?:^|[\s(\[，。:])/(?!v[12](?:/|\b))[a-z._~]"
    r"|(?:/|^)(?:users|home|private|tmp|mnt|storage|sdcard|data/data)/"
    r"|\b(?:\d{1,3}\.){3}\d{1,3}\b|(?<![a-z0-9])(?:\d[ -]?){8,}(?![a-z0-9])"
    r"|(?<![a-z0-9])1[3-9](?:[ -]?\d){9}(?!\d)|学号|身份证|手机号|邮箱|姓名"
    r"|(?:账号|帐号|用户名|密码|口令|令牌|密钥|私钥|登录名|password|passwd|token|secret|api[ _-]?key|cookie|authorization)\s*[:=]"
    r"|(?:密钥|私钥|密码|口令|token|secret|api[ _-]?key|password|passwd|ssh-rsa|ssh-ed25519)\s+[a-z0-9+/]{5}"
    r"|bearer\s+|basic\s+[a-z0-9+/]{8}|github_pat_|gh[pousr]_|sk-[a-z0-9_-]{12}|private key"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}|eyJ[a-z0-9_-]{8,}\.|[a-z0-9+]{36,}={0,2}", re.I)
ROLE = re.compile("学生|维护|审核|账号|访客|更新|试验|匿名|角色|作者|合成|虚拟|游客|旧版|模拟|迁移|设备|"
                  "检查|工具|脚本|测试|校区|隔离|管理|用户|开发|代理|固定|服务|回归|自动|会话|注册|读者|"
                  "探针|新号|新生|初次|重登|首访|老号|旧号|新客|新建|回访|双端|两端|校内|兼容|复核|客户端")


def safe(value):
    require(isinstance(value, str), "非文本字段")
    text = unicodedata.normalize("NFKC", value)
    require(not any(unicodedata.category(c) in {"Cf", "Cc", "Zl", "Zp"} for c in text)
            and not text.lstrip().startswith(("=", "+", "-", "@"))
            and "〔" not in text and "〕" not in text and " | " not in text,
            "含公式、换行、控制符或保留标记")
    text = re.sub(dm.ISSUE + r"(?!\w)", "issue", text)
    text = re.sub(r"(?<!\d)20\d\d-(?:0[1-9]|1[012])-(?:0[1-9]|[12]\d|3[01])(?!\d)", "date", text)
    text = re.sub(r"(?<![a-zA-Z0-9])(?:[a-f0-9]{40}|[a-f0-9]{64})(?![a-zA-Z0-9])", "digest", text)
    require(not SENSITIVE.search(text), "疑似私人路径、身份或凭据")


def local_file(path, anchor, *, new=False):
    require(path.is_relative_to(anchor) and path.resolve() == path
            and (path.is_file() or (new and not path.exists() and not path.is_symlink())),
            "越界、链接或缺少本地文件")
    return path


def refs(folder, text):
    if not text:
        return
    for ref in text.split("|"):
        parts = ref.split("/")
        require(parts[0] in {"tests", "screens", "video"} and len(parts)>1
                and all(re.fullmatch(r"[\w-][\w.-]*", x) and not x.endswith(".") for x in parts)
                and Path(ref).suffix.lower() in {".png",".mp4",".json",".log",".csv",".md",".txt",".xml"},
                "证据须为本轮目录中的相对路径")
        path = local_file(folder/ref, folder)
        require(path.stat().st_size, "证据为空")


def read(path, expected=None):
    columns, rows = cp.read(path)
    require(len(columns)==len(set(columns)) and (expected is None or columns==expected),
            "列名重复或表头不一致")
    return columns, rows


# These fixed labels contain PRIVATE or end in 'sk-' as part of the word 'nodisk'.
# They remain subject to file containment, existence and extension checks.
LEGACY_LABELS = frozenset("tests/legacy/artifacts/"+name for name in (
    "PRIVATE/result.json", "PRIVATE/tests.log", "PRIVATE/https.json",
    "NODISK/nodisk-after-process-death.png", "NODISK/nodisk-cloud-return.png",
    "NODISK/nodisk-first-account.png", "NODISK/nodisk-second-account.png",
))


def validate_values(rows, folder):
    for n,row in enumerate(rows,2):
        for col,value in row.items():
            try:
                if col=="证据路径":
                    refs(folder,value)
                    for ref in value.split("|"):
                        if ref not in LEGACY_LABELS:
                            safe(ref)
                else:
                    safe(value)
                if col=="身份" and value:
                    require(ROLE.search(value), "仅使用合成角色")
                if col=="IssueURL" and value:
                    require(all(re.fullmatch(dm.ISSUE,x) for x in value.split("|")), "Issue 地址不符")
            except ValueError as exc:
                raise ValueError(f"第 {n} 行 {col} 未通过脱敏或引用检查") from exc


def inspect(folder, root, plan):
    folder = Path(folder).absolute()
    iteration = folder.name
    require(".." not in folder.parts and folder.parts[-3:-1]==("rounds","P0")
            and re.fullmatch(r"R(?:0[1-9]|[1-9][0-9]+)",iteration)
            and folder.is_dir() and folder.resolve()==folder and not folder.is_relative_to(root)
            and not root.is_relative_to(folder), "需要工作树外的 rounds/P0/Rxx")
    for base,dirs,files in os.walk(folder):
        for name in dirs + files:
            p = Path(base)/name
            require(not p.is_symlink() and not getattr(p,"is_junction",lambda:False)(),
                    "原始目录不可含符号链接或目录联接")
    for name in ("checkpoint.json","summary.md","template.csv","cases.csv","issues.csv"):
        local_file(folder/name,folder)
    checkpoint = json.loads((folder/"checkpoint.json").read_text(encoding="utf-8-sig"))
    sha = checkpoint["HEAD"]
    require(re.fullmatch(dm.SHA,sha) and checkpoint["级别"]=="P0" and checkpoint["轮次"]==iteration
            and dm.filled(checkpoint["分支"]), "断点元数据不匹配")
    fields = list(dm.cases(plan,"P0",iteration,sha)[0])
    read(folder/"template.csv",fields)
    cases = read(folder/"cases.csv",fields)[1]
    issues = read(folder/"issues.csv",ISSUE_FIELDS)[1]
    validate_values(cases,folder)
    validate_values(issues,folder)
    by_id = {r["条件编号"]:r for r in cases}
    unpassed = {k for k,v in by_id.items() if v["状态"] in ("NOT_RUN","FAIL","BLOCKED")}
    urls = {x for row in cases+issues for x in row["IssueURL"].split("|") if x}
    for key,expected in (("未过项",unpassed),("Issue链接",urls)):
        data = checkpoint[key]
        require(isinstance(data,list) and len(data)==len(expected) and set(data)==expected,
                f"断点 {key} 与本轮不符")
    for issue in issues:
        row = by_id.get(issue["条件编号"])
        require(row and all(dm.filled(issue[k]) for k in ("复现","预期","实际","证据路径","影响","根因","复测条件","状态"))
                and ((issue["状态"]=="待发" and not issue["IssueURL"])
                     or (issue["IssueURL"] and issue["IssueURL"] in row["IssueURL"].split("|"))),
                "缺陷证据、编号或链接未与原条件对应")
    # inspect_round returns False for legitimate failed or incomplete rounds. Preserve those.
    _, checked_sha = dm.inspect_round(plan,folder.parents[1],"P0",iteration)
    require(checked_sha==sha and cases==dm.read_csv(folder/"cases.csv")
            and issues==dm.issues(folder), "读取过程中原件变化")
    return iteration,sha,cases,issues,urls,checkpoint


def batch_for(root,plan,bid,sha,review,urls):
    records = local_file(root/"docs/delivery/batches.json",root)
    cp.batches(root,{r["条件编号"][:4] for r in plan.index})
    matches = [b for b in json.loads(records.read_text(encoding="utf-8-sig")) if b["id"]==bid]
    require(len(matches)==1, "缺少正式批次")
    b = matches[0]
    require(sha.startswith(b["head"]) and b["evidence"]==review.relative_to(root).as_posix()
            and set(b["stories"]) <= {r["条件编号"][:4] for r in plan.index if r["优先级"]=="P0"}
            and urls <= {cp.ISSUES+str(n) for n in b["issues"]}, "正式批次与本轮不符")
    text = review.read_text(encoding="utf-8-sig")
    require(text.strip() and re.search(re.escape(bid)+r"(?!\d)",text.splitlines()[0])
            and not re.search("进行中|草稿|待结轮",text.splitlines()[0])
            and re.search(r"(?<![a-f0-9])"+sha+r"(?![a-f0-9])",text), "缺结轮记录或冻结提交")
    for key in ("title","changes","tests","observed","pending"):
        for line in b[key].splitlines():
            safe(line)
    return b


def render(columns,rows,original):
    out = StringIO(newline="")
    writer = csv.DictWriter(out,fieldnames=columns,lineterminator="\r\n" if b"\r\n" in original else "\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf8")


def append(table,key,values):
    fields,rows = table
    require(set(values)<=set(fields), "课程表列已变化")
    found = [r for r in rows if r[key]==values[key]]
    require(not found or (len(found)==1 and all(found[0][k]==v for k,v in values.items())),
            "已有不同的同轮记录，拒绝覆盖")
    if not found:
        rows.append(dict.fromkeys(fields,"")|values)


def project(tables,cases,issues,sha,b,link):
    bid = b["id"]
    marker = "〔"+bid+"〕"
    def note(row,col,value):
        if not value:
            return
        target = marker+value
        existing = row[col].split(" ｜ ") if row[col] else []
        if marker in row[col]:
            require(existing.count(target)==1 and row[col].count(marker)==1,"既有同轮内容不同")
        else:
            row[col] = " ｜ ".join(existing+[target])

    counts = Counter(row["状态"] for row in cases)
    tally = "，".join(f"{state} {counts[state]}" for state in STATES)
    by_id = {r["条件编号"]:r for r in cases}
    conditions = tables["逐项验收"][1]
    active = [row["条件编号"] for row in conditions if row["优先级"]=="P0"]
    require(active==[k for k in by_id if k.startswith("US")], "P0 条件次序变化")
    for row in conditions:
        key = row["条件编号"]
        if key not in active:
            continue
        r = by_id[key]
        observation = " ".join(filter(None,[r["状态"],r["实际"],r["偏差"],r["复测结果"]]))
        if "FIELD-"+key in by_id:
            observation += "。现场另列 FIELD_PENDING"
        note(row,"实际结果",observation)
        note(row,"版本或提交",sha)
        note(row,"设备或环境",r["设备"])
        note(row,"证据或缺陷链接"," ".join(filter(None,[link,key,r["IssueURL"]])))

    level,it = bid.split("/")
    fields,schedule = tables["分级迭代"]
    selected = [r for r in schedule if (r["级别"],r["轮次"])==(level,it)]
    if not selected and int(it[1:])>6:
        selected = [dict.fromkeys(fields,"")|dict(级别=level,轮次=it,侧重="继续修复与累计复验",累计验收范围=level)]
        schedule.extend(selected)
    require(len(selected)==1 and selected[0]["累计验收范围"]==level, "分级表行缺失、重复或越级")
    slot = selected[0]
    for col,value in (("实现基准",sha),("回归证据",tally+"。"+link),
                      ("失败与根因","。".join(x["条件编号"]+" "+x["根因"] for x in issues)),
                      ("Issue URL"," ".join(dict.fromkeys(x["IssueURL"] for x in issues if x["IssueURL"]))),
                      ("改进或新增测试"," ".join(b["changes"].splitlines())),
                      ("截图或录像",link+" 见证据路径列，原件仅存隔离目录")):
        note(slot,col,value)
    append(tables["迭代评审"],"轮次",dict(轮次=marker,日期=b["date"],软件版本=sha,本轮目标=b["title"],
           关联故事="、".join(b["stories"]),完成与证据=tally+"。"+b["tests"]+" "+link,
           未完成与原因=b["pending"],改动决定=b["changes"]))
    append(tables["修订记录"],"文档版本",dict(文档="课程附表 "+marker,日期=b["date"],文档版本=bid,
           修订说明=marker+b["title"]+"。"+tally+"。"+link,对应软件版本或提交=sha))
    for i,x in enumerate(issues,1):
        key = x["条件编号"]
        row = by_id[key]
        url = x["IssueURL"]
        number = "#"+url.split("/")[-1] if url else "待发"
        append(tables["缺陷复测"],"缺陷号",dict(缺陷号=f"{marker}{number}-{key}-{i:02}",
               故事和条件=key,发现版本=sha,环境=row["设备"],前置条件=row["前置"],步骤=x["复现"],
               预期=x["预期"],实际=x["实际"],影响=x["影响"],修复提交=row["修复提交"],
               复测结果=marker+" ".join(filter(None,(row["状态"],x["状态"],row["复测结果"],"复测条件 "+x["复测条件"]))),
               证据链接=(link+" "+url).strip()))


def replace(path,data):
    with NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
        except Exception:
            tmp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def write_changes(updates,inputs):
    written = []
    try:
        for path,(before,after) in updates.items():
            require(all(p.read_bytes()==old for p,old in inputs.items()),"原件或人工记录变化")
            require((path.read_bytes() if path.exists() else None)==before, "待更新文件已变化")
            replace(path,after)
            written.append(path)
    except Exception:
        for path in reversed(written):
            before,after = updates[path]
            if path.is_file() and path.read_bytes()==after:
                if before is None:
                    path.unlink()
                else:
                    replace(path,before)
        raise


def sync(folder, *, root=ROOT,apply=False):
    root = Path(root).resolve()
    folder = Path(folder).absolute()
    plan = dm.compile_plan()
    it,sha,cases,issues,urls,checkpoint = inspect(folder,root,plan)
    bid = "P0/"+it
    review = local_file(root/f"docs/reviews/P0-{it}.md",root)
    index = local_file(review.with_suffix(".csv"),root,new=True)
    inputs = {p:p.read_bytes() for p in [review,root/"docs/delivery/batches.json",
              *(folder/name for name in ("cases.csv","issues.csv","template.csv","checkpoint.json","summary.md"))]}
    require(cases==dm.read_csv(folder/"cases.csv") and issues==dm.issues(folder)
            and checkpoint==json.loads(inputs[folder/"checkpoint.json"].decode("utf-8-sig"))
            and dm.read_csv(folder/"template.csv")==dm.cases(plan,"P0",it,sha),
            "轮次或原始清单发生变化")
    b = batch_for(root,plan,bid,sha,review,urls)
    paths = {name:local_file(root/f"docs/course/forms/{name}.csv",root) for name in FORMS}
    old = {p:p.read_bytes() for p in paths.values()}
    tables = {name:read(path) for name,path in paths.items()}
    project(tables,cases,issues,sha,b,"../../reviews/"+index.name)
    updates = {}
    raw = dm.csv_text(cases).encode("utf-8-sig")
    if index.exists():
        require(read(index)==(list(cases[0]),cases), "已公开同轮索引不同，拒绝替换")
    else:
        updates[index] = (None,raw)
    for name,path in paths.items():
        if tables[name]!=read(path):
            updates[path] = (old[path],render(*tables[name],old[path]))
    require(all(p.read_bytes()==old for p,old in inputs.items()),"审核过程中原件变化")
    if apply:
        write_changes(updates,inputs)
    return [p.name for p in updates]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--apply",action="store_true",help="人工复核后写入公开索引与课程附表")
    args = parser.parse_args()
    try:
        changed = sync(args.folder,apply=args.apply)
    except (ValueError,KeyError,TypeError,IndexError,OSError,csv.Error):
        parser.exit(2,"拒绝同步。核对轮次、脱敏、证据引用、正式批次及人工字段。原始数据不输出。\n")
    if changed:
        print("已更新" if args.apply else "待更新","、".join(changed))
    else:
        print("索引及课程附表与本轮一致。")
    raise SystemExit(int(bool(changed) and not args.apply))
