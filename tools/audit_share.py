"""Audit US14 using the APK, an independent temporary AVD and alternating HTTPS sessions.

Keep the raw folder private. Re-enter the exact three-line message with the UI
helper. Never read the host clipboard, even if emulator clipboard sync is enabled.
"""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import time

import client_lab as c
from device_record import Recording
from device_ui import UI
import lab
from supply_journey import check_apk
from verify import ROOT, cmd, environment, save


def envelope(code):
    if not re.fullmatch("[A-F0-9]{16}",code):
        raise ValueError("invalid share code")
    return f"食间 · 爱吃清单\ncampusbites://open/lists/{code}\n分享码 {code}"


def journey(ui,out):
    """Use only visible APK controls. No direct personal or collection API writes."""
    if ui.serial != "emulator-5584" or not ui.avd.startswith("CB050_5584_"):
        raise lab.Blocked("private 5584 required")

    def tap(label):
        c.findtap(ui,label,True,7)
        time.sleep(.35)
        c.settled(ui)

    def wait(label,exact=True):
        return ui.wait(label,12,exact)

    def shot(name):
        time.sleep(.45)
        rec.shot(name)
        print(name,ui.actions,flush=True)

    def sign_in(account):
        c.launch(ui)
        c.login(ui,account)
        wait("换口味")

    def library():
        tap("我的")
        tap("我的清单")
        wait("分享码或链接")

    def sign_out():
        tap("我的")
        tap("退出登录")
        wait("已安全退出")
        wait("登录")
        assert any(r["path"]=="/v1/logout" and r["status"]==200 for r in c.requests)

    def fill(message):
        ui.field(0,message)
        time.sleep(.45)
        if not any(message in row["text"] for row in ui.nodes() if row.get("editable")=="true"):
            raise AssertionError("editable field did not retain the full message")

    with Recording(ui.serial,out,"share",ui=ui) as rec:
        try:
            sign_in("studenta")
            tap("收藏")
            tap("确认收藏")
            wait("加入清单")
            shot("favorite")
            tap("加入清单")
            tap("新建清单")
            wait("清单名称")
            fill("课间午餐")
            tap("保存爱吃清单")
            tap("选择分享内容")
            tap("番茄滑蛋饭")
            tap("预览公开内容")
            wait("确认生成分享链接")
            shot("preview")
            tap("确认生成分享链接")
            code=re.search("[A-F0-9]{16}",wait("分享码 ",False)["text"])[0]
            full=envelope(code)
            tap("复制全文")
            wait("已复制分享内容")
            shot("sent")
            sign_out()

            sign_in("studentb")
            library()
            wait("还没有保存的爱吃清单")
            bad=("0" if code[0]!="0" else "1")+code[1:]
            fill(full+"\n分享码 "+bad)
            n=len(c.requests)
            tap("打开分享")
            wait("内容不完整或包含冲突的目标",False)
            assert not any(r["path"]=="/v2/lists/open" for r in c.requests[n:])
            shot("conflict")
            fill(full)
            shot("pasted")
            tap("打开分享")
            wait("课间午餐")
            wait("按你的条件，有 1 道可选")
            shot("received")
            tap("重新核对")
            wait("复制为我的副本")
            tap("复制为我的副本")
            tap("确认")
            wait("清单名称")
            fill("明天再吃")
            tap("保存爱吃清单")
            wait("已保存 · 仅自己可见")
            wait("私密原件",False)
            shot("edited")
            sign_out()

            sign_in("studenta")
            library()
            wait("课间午餐")
            assert not any("明天再吃" in x["text"] for x in ui.nodes())
            tap("查看与编辑")
            wait("清单名称")
            shot("original")
            tap("撤回分享")
            tap("确认")
            wait("清单名称")
            assert not any("撤回分享" in x["text"] for x in ui.nodes())
            shot("revoked")
            sign_out()

            sign_in("studentb")
            library()
            wait("明天再吃")
            fill(full)
            tap("打开分享")
            wait("分享已过期或撤回")
            wait("请朋友重新分享。已复制的副本仍可在这里查看。")
            wait("换一条分享")
            assert not any(x["text"] in ("重新读取","重试保存","复制为我的副本") for x in ui.nodes())
            shot("rejected")
            tap("换一条分享")
            wait("分享码或链接")
            wait("明天再吃")
            assert not any(code in x["text"] for x in ui.nodes())
            tap("查看与编辑")
            wait("清单名称")
            wait("明天再吃",False)
            wait("番茄滑蛋饭",False)
            shot("retained")
            sign_out()
        except Exception:
            shot("failure")
            raise

    other=[(r["path"],r["status"]) for r in c.requests if r["status"]!=200]
    assert other==[("/v2/lists/open",410)],"unexpected response"
    calls=Counter(r["path"] for r in c.requests)
    for path,count in [("/v1/login",4),("/v1/logout",4),("/v2/lists/save",2),
                       ("/v2/lists/open",3),("/v2/lists/share",1),
                       ("/v2/lists/copy",1),("/v2/lists/revoke",1)]:
        assert calls[path]==count,"unexpected "+path+" count"
    assert all(r["auth"] for r in c.requests if r["path"].startswith("/v2/lists"))
    return dict(calls=len(c.requests),signedIn=4,distinctAccounts=2,expectedGone=1,
                entry="full multiline UI field",devices=1,actions=ui.actions)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    out=parser.parse_args().out.resolve()
    lab.guard(os.environ)
    if out==ROOT or ROOT in out.parents or out.exists():
        raise lab.Blocked("use a new private output folder outside the worktree")
    out.mkdir(parents=True)
    environment()
    report=dict(status="INTERRUPTED",apk=check_apk(c.APK,c.CERT),head=cmd("git","rev-parse","HEAD"))
    save(out/"result.json",report)
    sdk=Path(os.environ["ANDROID_HOME"])
    with lab._private_home(sdk.parent) as home,(out/"avd.log").open("wb") as log, \
            lab.device(sdk,home,5584,log,False,lab.PRIMARY) as serial:
        owner=lab.avd_name(serial)
        if serial!="emulator-5584" or not owner.startswith("CB050_5584_"):
            raise lab.Blocked("unexpected lab AVD")
        if "Success" not in lab.adb(serial,"install",str(c.APK),timeout=120):
            raise lab.Blocked("APK install failed")
        with UI(serial,out/"probe") as ui,c.sandbox([serial]):
            if ui.avd!=owner:
                raise lab.Blocked("lost device identity")
            try:
                report.update(journey(ui,out))
            except Exception:
                report.update(status="FAIL",calls=len(c.requests))
                save(out/"result.json",report)
                raise
    report.update(status="PASS")
    save(out/"result.json",report)
    print("US14 PASS",report["calls"],flush=True)


if __name__=="__main__":
    main()
