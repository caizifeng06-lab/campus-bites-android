"""本地试用统计。无网络、无旁路写入，只有 --init 会复制空表。"""
import argparse
import csv
from io import StringIO
from math import isfinite
from pathlib import Path
from statistics import median

BASE = Path(__file__).resolve().parent
LOCAL = BASE / "local"
HEADERS = {
    "tasks": "participant,round,method,menu,outcome,seconds,actions,violations,same_stall,failure",
    "followup": "participant,choices,confirmed,reused",
    "menus": "session,checked,minutes",
}
# 每四人轮转一次，交替首轮方法，并交叉菜单和方法。
PLAN = (
    (("LIST", "A"), ("APP", "B")),
    (("APP", "A"), ("LIST", "B")),
    (("LIST", "B"), ("APP", "A")),
    (("APP", "B"), ("LIST", "A")),
)
PEOPLE = [f"P{i:02}" for i in range(1, 11)]
LIMIT = 120


def require(test, message):
    if not test:
        raise ValueError(message)


def number(value, label, integer=False, minimum=0):
    try:
        n = int(value) if integer else float(value)
    except (ValueError, OverflowError):
        raise ValueError(label + " 须填数字") from None
    require(len(value) <= 12 and isfinite(n) and n >= minimum, label + " 数值越界")
    return n


def read_rows(stream, table):
    expected = HEADERS[table].split(",")
    reader = csv.reader(stream, strict=True)
    require(next(reader, []) == expected, table + ".csv 表头与模板不同")
    for row in reader:
        if not row or not any(x.strip() for x in row):
            continue
        require(len(row) == len(expected), f"{table}.csv 第 {reader.line_num} 行列数不符")
        yield reader.line_num, [x.strip() for x in row]


def parse(streams):
    tasks, followup, menus = {}, {}, {}
    for table, stream in streams.items():
        for line, row in read_rows(stream, table):
            try:
                key = row[0]
                if table == "menus":
                    require(key in {f"M{i:02}" for i in range(1, 100)}, "餐次编号用 M01 至 M99")
                    require(key not in menus, "餐次重复")
                    count = number(row[1], "核对条数", True, 1)
                    minutes = number(row[2], "核对分钟")
                    require(minutes > 0, "核对时间应大于零")
                    menus[key] = (count, minutes)
                    continue
                require(key in PEOPLE, "匿名编号用 P01 至 P10")
                if table == "followup":
                    require(key not in followup, "回访编号重复")
                    _, choices, confirmed, reused = row
                    require(reused in ("", "0", "1"), "主动复用填 0、1 或留空")
                    require(bool(choices) == bool(confirmed), "选择和确认数须同时填写或同时留空")
                    require(choices or reused, "未回访不用填行")
                    if choices:
                        choices = number(choices, "实际选择数", True)
                        confirmed = number(confirmed, "实际确认数", True)
                        require(confirmed <= choices, "确认数超过选择数")
                    else:
                        choices = confirmed = None
                    followup[key] = (choices, confirmed, int(reused) if reused else None)
                    continue
                _, turn, method, menu, outcome, seconds, actions, violations, same, failure = row
                require(turn in ("1", "2"), "轮次填 1 或 2")
                require((key, turn) not in tasks, "同一人同一轮重复")
                pair = PLAN[PEOPLE.index(key) % len(PLAN)][int(turn)-1]
                require((method, menu) == pair, "顺序与分组表不一致，请核对原始记录")
                require(outcome in ("PICK", "TIMEOUT", "STOP"), "结果填 PICK、TIMEOUT 或 STOP")
                seconds = number(seconds, "耗时秒数")
                require(0 < seconds <= LIMIT, "耗时须在 0 到 120 秒内且大于零")
                require(outcome != "TIMEOUT" or seconds == LIMIT, "超时统一记 120 秒")
                actions = number(actions, "操作次数", True)
                violations = number(violations, "违规次数", True)
                require(same in ("0", "1") if outcome == "PICK" else same == "",
                        "选定时同窗口填 0 或 1，未选时留空")
                success = outcome == "PICK" and violations == 0
                require(failure == "" if success else failure in ("RULE","NAV","DATA","NONE","QUIT","OTHER"),
                        "成功时原因留空，失败须填原因代码")
                tasks[key, turn] = dict(method=method, failure=failure, outcome=outcome, seconds=seconds,
                                        actions=actions, violations=violations, same=same,
                                        success=success)
            except ValueError as exc:
                raise ValueError(f"{table}.csv 第 {line} 行{exc}") from None
    attendees = {key for key, _ in tasks}
    require(set(followup) <= attendees, "回访表有未参加任务的编号")
    return tasks, followup, menus


def ratio(part, total):
    return f"{part}/{total}（{part / total:.1%}）" if total else "无分母"


def mid(values, unit):
    return f"{median(values):g} {unit}" if values else "无数据"


def summary(tasks, followup, menus):
    participants = {key for key, _ in tasks}
    ready = [key for key in participants if all((key, t) in tasks for t in ("1","2"))]
    lines = [f"已录入 {len(participants)} 人，完成两轮记录 {len(ready)} 人，共 {len(tasks)} 项任务"]
    if len(ready) < 5:
        lines.append("两轮记录不足 5 人，暂不作方法优劣判断。")
    if any(t["violations"] for t in tasks.values()):
        lines.append("发现硬条件违规，请暂停并复核原因。")
    for method in ("LIST", "APP"):
        rows = [x for x in tasks.values() if x["method"] == method]
        ok = [x for x in rows if x["success"]]
        times = [x["seconds"] for x in ok]
        actions = [x["actions"] for x in ok]
        reasons = sorted({x["failure"] for x in rows if x["failure"]})
        lines += [
            f"{method} 选中率 {ratio(sum(x['outcome']=='PICK' for x in rows), len(rows))}",
            "  失败原因 " + ("、".join(f"{k} {sum(x['failure']==k for x in rows)}" for k in reasons) or "无记录"),
            f"{method} 任务 {len(rows)}，合规完成 {ratio(len(ok), len(rows))}，"
            f"超时 {sum(x['outcome']=='TIMEOUT' for x in rows)}，中止 {sum(x['outcome']=='STOP' for x in rows)}",
            f"  违规 {sum(x['violations'] for x in rows)} 次，"
            f"涉及 {sum(x['violations']>0 for x in rows)} 项任务",
            f"  合规完成的耗时中位数 {mid(times, '秒')}，操作次数中位数 {mid(actions, '次')}，"
            f"同窗口 {ratio(sum(x['same']=='1' for x in ok), len(ok))}",
        ]
    deltas = []
    for key in ready:
        both = [tasks[key, t] for t in ("1", "2")]
        if all(x["success"] for x in both):
            times = {x["method"]: x["seconds"] for x in both}
            deltas.append(times["LIST"] - times["APP"])
    lines.append(f"两轮均合规 {len(deltas)} 人，个人耗时差中位数（列表减 APP）{mid(deltas,'秒')}")
    meals = [(n,c) for n,c,_ in followup.values() if n is not None]
    reuse = [r for _,_,r in followup.values() if r is not None]
    lines += [
        f"回访有记录 {len(followup)}/{len(participants)} 人，餐次数已知 {len(meals)} 人",
        f"确认就餐率 {ratio(sum(c for _,c in meals), sum(n for n,_ in meals))}，"
        f"主动复用率 {ratio(sum(reuse), len(reuse))}，复用未知 {len(participants)-len(reuse)} 人",
    ]
    costs = [m for _,m in menus.values()]
    lines.append(f"目录核对 {len(costs)} 餐，共 {sum(n for n,_ in menus.values())} 条，"
                 f"每餐人分钟中位数 {mid(costs, '分钟')}")
    if costs:
        lines.append(f"总计 {sum(costs):g} 人分钟，每餐平均 {sum(costs)/len(costs):.2f} 人分钟")
    return "\n".join(lines)


def self_test():
    # 仅在内存中构造边界输入，不读取或写入任何调研记录。
    def case(tasks="", followup="", menus=""):
        bodies = dict(tasks=tasks, followup=followup, menus=menus)
        streams = {k: StringIO(header + "\n" + bodies[k]) for k, header in HEADERS.items()}
        return summary(*parse(streams))

    choice = "P01,1,LIST,A,PICK,30,3,0,1,\n"
    paired = choice + "P01,2,APP,B,PICK,20,1,0,0,\n"
    data = paired + "P02,1,APP,A,TIMEOUT,120,4,0,,NAV\nP02,2,LIST,B,PICK,12,3,1,0,RULE"
    report = case(data, "P01,2,1,1\nP02,,,0", "M01,25,8\nM02,20,10")
    for token in ("1/2（50.0%）", "违规 1 次", "超时 1", "减 APP）10 秒",
                  "确认就餐率 1/2", "主动复用率 1/2", "中位数 9 分钟", "NAV 1"):
        require(token in report, "统计自测未通过")
    require("无分母" in case(), "空表自测未通过")
    for bad in ((choice + choice,), (choice.replace("LIST","APP"),),
                (choice.replace("30","nan"),), (choice,"P01,1,2,1"),
                (choice,"P02,1,1,0"), (choice,"","M01,12,-1")):
        try:
            case(*bad)
        except ValueError:
            continue
        raise ValueError("非法输入未被拒绝")
    print("统计脚本自测通过。仅使用内存测试数据。")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true", help="在 local 下创建缺少的空表")
    mode.add_argument("--self-test", action="store_true", help="仅做内存自测")
    flags = cli.parse_args()
    if flags.self_test:
        self_test()
        return
    if flags.init:
        LOCAL.mkdir(exist_ok=True)
        for table, header in HEADERS.items():
            target = LOCAL / (table + ".csv")
            if not target.exists():
                with target.open("x", encoding="utf-8-sig", newline="") as out:
                    out.write(header + "\n")
        print("study/local 空表已就绪。已有文件保持不变。")
        return
    streams = {}
    for table in HEADERS:
        file = LOCAL / (table + ".csv")
        require(file.is_file(), "请先执行 --init 创建本地空表")
        streams[table] = StringIO(file.read_text(encoding="utf-8-sig"))
    print(summary(*parse(streams)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, csv.Error) as error:
        raise SystemExit(f"请检查输入表。{error}") from None
