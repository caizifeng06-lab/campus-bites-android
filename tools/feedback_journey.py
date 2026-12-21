"""US04 isolated debug APK. Original RECORD-01..08 and opt-in feedback.

Each case gets a fresh install and database on a temporary lab AVD. No device
selector or URL is accepted. Login and account screens are never recorded.
"""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path

from client_lab import (APK, CERT, PACKAGE, PASSWORD, find, findtap, launch,
                        login, requests, sandbox, server)
from device_record import Recording
from device_ui import UI
from journal_ui import record
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import guard
from storage_ui import identity, installed
from supply_journey import check_apk
from test_ranking import SCOPE
from verify import ROOT, save
import ranking


A, B = "studenta", "studentb"
SESSIONS = {
    "RECORD": ("manual","restart","preview","revoke","date","report","dinner"),
    "SUGGEST": ("meals","decision","restored"),
}


def safe_view(ui):
    rows = ui.nodes()
    if not rows:
        raise Blocked("no visible page")
    for row in rows:
        text = " ".join(row.get(k,"") for k in ("text","content-desc","hint"))
        if row.get("password")=="true" or any(word in text for word in
                (A,B,"reviewer",PASSWORD,"登录食间","注册食间","退出登录")):
            raise Blocked("private screen cannot be recorded")


def writes(events,*areas):
    seen = []
    for e in events:
        assert e["path"]!="/v2/preview", "unexpected automatic preview"
        if e["method"]=="GET":
            continue
        assert e["method"]=="POST" and e["auth"] and e["status"]==200
        if e["path"]!="/v2/selection":
            seen.append(e["path"])
    assert seen==["/v2/me/"+area for area in areas], "unexpected ledger writes"


def ranked(db):
    with closing(server.connect(db)) as c:
        return ranking.select(c,identity(db,A),SCOPE)


def assert_meal(before,after,item,index):
    assert len(after["meals"])==index and len(before["meals"])==index-1
    assert len(before["history"])==index
    ids = {row["id"] for row in before["meals"]}
    added=[row for row in after["meals"] if row["id"] not in ids]
    assert len(added)==1
    meal=added[0]
    assert (meal["offer"],meal["source"],meal["priceCents"],meal["name"])==(
        item["id"],"推荐",item["priceCents"],item["name"])
    assert (meal["note"],meal["action"],meal["rating"],meal["comment"])==("太油","仅记录","","")
    assert [m for m in after["meals"] if m!=meal]==before["meals"]
    assert after==dict(before,revision=before["revision"]+1,meals=after["meals"])


def assert_pending(state,rank):
    rows=state["meals"]
    assert len(rows)==3 and all(r["note"]=="太油" and r["action"]=="仅记录" for r in rows)
    suggestion=rank["feedbackSuggestion"]
    assert suggestion and suggestion["action"]=="以后少油"
    assert len(suggestion["sources"])==3 and set(suggestion["sources"])=={r["id"] for r in rows}
    assert suggestion["campus"]==SCOPE["campus"] and suggestion["config_version"]==rank["config_version"]
    assert not rank["effective"]["lessOilSources"]
    assert not any("按反馈优先少油" in x["reasons"] for x in rank["items"])
    return next(r for r in rows if r["id"]==suggestion["mealId"])


def assert_applied(before,after,rank):
    sources=[r for r in after["meals"] if r["action"]=="以后少油"]
    assert len(sources)==1
    source=sources[0]
    wanted=[dict(r,action="以后少油") if r["id"]==source["id"] else r for r in before["meals"]]
    assert after==dict(before,meals=wanted,revision=before["revision"]+1)
    assert rank["feedbackSuggestion"] is None
    assert rank["effective"]["lessOilSources"]==[source["id"]]
    assert any("按反馈优先少油" in x["reasons"] for x in rank["items"])
    return source["id"]


def suggest(ui,db,capture):
    other=identity(db,B)
    launch(ui)
    login(ui,A)
    with capture("meals") as rec:
        for index in range(1,4):
            item=ranked(db)["items"][0]
            find(ui,item["name"])
            start=len(requests)
            findtap(ui,"就吃这个")
            find(ui,"本餐已选")
            find(ui,item["name"])
            findtap(ui,"记餐并反馈")
            find(ui,"确认吃过")
            writes(requests[start:],"history")
            before=identity(db,A)
            start=len(requests)
            findtap(ui,"太油")
            findtap(ui,"仅记录")
            assert not requests[start:] and before==identity(db,A)
            findtap(ui,"保存这餐")
            find(ui,"已记录")
            find(ui,item["name"])
            writes(requests[start:],"meals")
            assert_meal(before,identity(db,A),item,index)
            assert not ranked(db)["effective"]["lessOilSources"]
            rec.shot("recorded-"+str(index))
            if index<3:
                findtap(ui,"继续选餐")
                find(ui,"本餐条件")

    def open_pending():
        # No video on the account screen. On meal three, do not refresh the
        # recommendation first. The feedback page must load its own data.
        findtap(ui,"我的")
        findtap(ui,"反馈来源")
        find(ui,"待确认 · 以后少油")
        find(ui,"有 3 餐标了太油。确认后优先推荐少油菜，忌口保持不变。")
        find(ui,"应用少油建议")

    before=identity(db,A)
    source=assert_pending(before,ranked(db))
    start=len(requests)
    open_pending()
    assert any(e["path"]=="/v2/selection" and e["auth"] and e["status"]==200 for e in requests[start:])
    writes(requests[start:])
    with capture("decision") as rec:
        rec.shot("pending")
        start=len(requests)
        findtap(ui,"应用少油建议")
        find(ui,"将调整关联到「"+source["name"]+"」。可从这餐撤回。")
        find(ui,"确认应用")
        rec.shot("confirm")
        findtap(ui,"取消")
        find(ui,"应用少油建议")
        assert not requests[start:] and identity(db,A)==before
        rec.shot("cancelled")
        findtap(ui,"应用少油建议")
        findtap(ui,"确认应用")
        find(ui,"已应用少油建议")
        find(ui,"反馈来源")
        writes(requests[start:],"feedback")
        assert assert_applied(before,identity(db,A),ranked(db))==source["id"]
        rec.shot("applied")
        start=len(requests)
        findtap(ui,"撤销修改")
        find(ui,"已撤销")
        find(ui,"已记录")
        assert not any(n["text"]=="就吃这个" for n in ui.nodes())
        rec.shot("undone-receipt")
        findtap(ui,"继续选餐")
        find(ui,"本餐条件")
        writes(requests[start:],"undo")
        assert identity(db,A)==dict(before,revision=before["revision"]+2)
        rec.shot("undone")
    open_pending()
    with capture("restored") as rec:
        find(ui,"太油 · 仅记录")
        assert_pending(identity(db,A),ranked(db))
        rec.shot("pending-again")
        findtap(ui,"选餐")
        find(ui,"本餐条件")
    assert identity(db,B)==other
    return dict(meals=3,cancelWrites=0,feedbackWrites=1,undoWrites=1,restored=True,otherUnchanged=True)


def check_evidence(case,manifests):
    assert tuple(manifests)==SESSIONS[case]
    counts=dict(tap=0,swipe=0,back=0)
    for path in manifests.values():
        info=json.loads(path.read_text(encoding="utf8"))
        assert info["status"]=="CAPTURED" and info["video"] and info["screens"]
        for display in [info["display"],*info["screens"]]:
            assert all(display[k]==v for k,v in asdict(PRIMARY).items())
        for k in counts:
            counts[k]+=info["actions"][k]
    assert counts["tap"]
    return dict(recordedActions=counts,manifests=[m.name for m in manifests.values()])


def run_case(serial,owner,out,case,digest):
    guard(serial,owner)
    if case not in SESSIONS or read_screen(serial)!=PRIMARY or check_apk(APK,CERT)!=digest:
        raise Blocked("unexpected case, display or APK")
    if adb(serial,"shell","pm","path",PACKAGE,check=False):
        raise Blocked("fresh AVD required")
    guard(serial,owner)
    if "Success" not in adb(serial,"install",str(APK)):
        raise Blocked("install failed")
    manifests={}
    try:
        guard(serial,owner)
        with sandbox([serial]) as (db,_,proxy,clock), UI(serial,out) as ui:
            guard(serial,owner)
            assert ui.avd==owner and installed(ui,APK)==digest
            def capture(label):
                guard(serial,owner)
                assert label not in manifests and label in SESSIONS[case]
                safe_view(ui)
                print(case,label,flush=True)
                rec=Recording(serial,out,case.lower()+"-"+label,ui=ui)
                manifests[label]=rec.manifest
                return rec
            if case=="RECORD":
                result=record([ui],db,proxy,clock,capture=capture)
                assert set(result["cases"])=={"RECORD-%02d"%i for i in range(1,9)}
            else:
                result=suggest(ui,db,capture)
            guard(serial,owner)
            assert installed(ui,APK)==digest and check_apk(APK,CERT)==digest
            return dict(result=result,**check_evidence(case,manifests))
    finally:
        guard(serial,owner)
        if "Success" not in adb(serial,"uninstall",PACKAGE):
            raise Blocked("failed to reset temporary APK")


def run(out,case=None):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked("assertions and new evidence directory outside repository required")
    if case is not None and case not in SESSIONS:
        raise ValueError("unknown case")
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report=out/"tests"/"feedback.json"
    result=dict(status="INCOMPLETE",formalRound=False,visualReview="REQUIRED",
                apkSha256=digest,fixture="isolated fixed menu, two synthetic accounts",
                omitted="login and account navigation excluded from recordings and counts",
                requested=[case] if case else list(SESSIONS),cases={})
    save(report,result)
    try:
        with devices(out/"avd.log",1,screen=PRIMARY) as (serial,):
            owner=avd_name(serial)
            guard(serial,owner)
            adb(serial,"shell","cmd","connectivity","airplane-mode","enable")
            adb(serial,"shell","svc","wifi","disable")
            adb(serial,"shell","svc","data","disable")
            for key in result["requested"]:
                result["stage"]=key
                save(report,result)
                result["cases"][key]=run_case(serial,owner,out,key,digest)
                save(report,result)
        result["status"]="DIAGNOSTIC_ONLY" if case else "CAPTURED"
    except BaseException as exc:
        result["failureType"]=type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--case",choices=SESSIONS)
    args=parser.parse_args()
    run(args.out,args.case)
