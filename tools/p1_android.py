"""Run P1 on a fresh 5584 only, with private screenshots and rolling video outside the worktree."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import time
import traceback
from uuid import uuid4
import client_lab as c
from device_ui import UI
from device_record import Recording
import lab
from supply_journey import check_apk
from verify import ROOT,environment,save,cmd
import public_api


def journey(ui,db,out,key,proxy):
    def wait(s,exact=True):
        return ui.wait(s,9,exact)
    def tap(s,exact=True):
        c.findtap(ui,s,exact,6)
        time.sleep(.27)
        c.settled(ui)
    def shot(s):
        time.sleep(.58)
        rec.shot(s)
        print(key,s,ui.actions,flush=True)
    def home():
        c.login(ui)
        wait("换口味")
    def second(path,body):
        with closing(c.server.connect(db)) as conn,conn:
            conn.execute("BEGIN IMMEDIATE")
            return c.server.route(conn,"POST","/v2/"+path,token,body)
    def activate():
        with closing(c.server.connect(db)) as conn,conn:
            return "Bearer "+c.server.login(conn,"studentb",c.PASSWORD)["token"]
    def field(i,s):
        ui.field(i,s)
        time.sleep(.28)
    with Recording(ui.serial,out,key,ui=ui) as rec:
        try:
            c.launch(ui)
            if key in ("fen","low","high","manual"):
                tap("游客访问")
                wait("牛肉炒河粉")
                wait("清汤抄手")
                wait("¥9.5",False)
                shot("first")
                if key=="manual":
                    tap("调整条件")
                    tap("自定预算")
                    field(0,"9.50")
                    tap("清淡")
                    tap("应用条件")
                else:
                    tap("一句话选餐")
                    text={"fen":"九块五以内，清淡","low":"9.49元以内，清淡","high":"9.51元以内，清淡"}[key]
                    field(0,text)
                    tap("识别条件")
                    wait("按这些条件找")
                    shot("parsed")
                    tap("按这些条件找")
                if key=="low":
                    wait("预算加 0.01 元",False)
                    wait("9.49 元",False)
                    shot("offer")
                    tap("调到 9.50 元")
                wait("9.51 元" if key=="high" else "9.50 元",False)
                wait("清汤抄手")
                shot("result")
                if key=="fen":
                    tap("为什么")
                    wait("查看参考信息")
                    tap("查看参考信息")
                    shot("why")
            elif key=="continuation":
                token=activate()
                from datetime import date,timedelta
                second("me/meals",dict(requestId=str(uuid4()),base=0,data=dict(name="清汤抄手",source="手填",
                    day=str(date(2026,12,21)-timedelta(days=1)),period="午餐",priceCents=950,category="面食")))
                tap("游客访问")
                tap("一句话选餐")
                field(0,"今天想吃清淡一点，预算20元，不要昨天吃过的。")
                tap("识别条件")
                wait("登录并继续")
                wait("这次不排除昨天")
                shot("choice")
                tap("登录并继续")
                wait("登录食间")
                tap("返回")
                wait("登录并继续")
                wait("20 元",False)
                shot("restored")
                tap("登录并继续")
                wait("登录食间")
                field(0,"studentb")
                field(1,c.PASSWORD)
                tap("登录")
                wait("排除昨天已吃",False)
                wait("20 元",False)
                wait("清淡",False)
                assert not any(row["text"]=="清汤抄手" for row in ui.nodes())
                shot("resumed")
            elif key=="intelligence":
                from unittest.mock import patch
                import meal_assistant as ai
                with patch.object(ai,"engine",ai.Assistant("mock-only")),patch.object(ai,"complete",return_value=(
                    dict(softLikes=["少油"],avoid=[],excludeYesterday=False),dict(total_tokens=111))) as model:
                    home()
                    tap("一句话选餐")
                    field(0,"十五元以内，不吃花生，清淡点")
                    tap("用 AI 辅助理解")
                    wait("同意并发送")
                    shot("consent")
                    tap("取消")
                    assert model.call_count==0
                    tap("用 AI 辅助理解")
                    tap("同意并发送")
                    wait("已结合 DeepSeek",False)
                    assert model.call_count==1
                    shot("draft")
                    tap("按这些条件找")
                    wait("本餐避花生",False)
                    wait("优先少油",False)
                    shot("applied")
            elif key=="explore":
                tap("游客访问")
                wait("换口味")
                shot("home")
                tap("换口味")
                wait("试试新口味")
                shot("panel")
                tap("清淡")
                tap("试试新口味")
                wait("尝鲜中")
                wait("保留清淡",False)
                shot("locked")
                tap("暂不感兴趣")
                wait("撤销跳过")
                shot("skip")
                tap("撤销跳过")
                tap("回到熟悉模式")
                wait("换口味")
                shot("back")
            elif key=="spoken":
                tap("游客访问")
                tap("一句话选餐")
                wait("本餐要求")
                field(0,"十五以内，清淡点，不要花生")
                tap("识别条件")
                wait("按这些条件找")
                shot("parse")
                tap("按这些条件找")
                wait("本餐避花生",False)
                shot("filtered")
                tap("撤销本次调整")
                wait("换口味")
                shot("undo")
            elif key=="retry":
                tap("游客访问")
                tap("一句话选餐")
                field(0,"十二元以内，不吃花生")
                tap("识别条件")
                wait("按这些条件找")
                def offline(app,env,start):
                    if env["PATH_INFO"]=="/v2/selection":
                        start("503 Service Unavailable",[("Content-Type","application/json"),("Cache-Control","no-store")])
                        return [b'{"error":"temporary"}']
                    return app(env,start)
                proxy.inject=offline
                tap("按这些条件找")
                c.find(ui,"本餐条件未更新",False)
                shot("recoverable")
                proxy.inject=None
                tap("改用手选")
                wait("调整条件")
                wait("已带入识别条件，核对后再应用。")
                shot("manual")
                tap("应用条件")
                wait("本餐避花生",False)
                wait("12 元",False)
                shot("recovered")
            elif key=="demo":
                tap("游客访问")
                wait("牛肉炒河粉")
                shot("home")
                tap("换口味")
                wait("试试新口味")
                shot("panel")
                tap("试试新口味")
                wait("尝鲜中")
                wait("鱼片粥")
                shot("fresh")
                tap("发现")
                tap("周边商家")
                wait("进店")
                shot("nearby")
            elif key=="register":
                tap("注册")
                wait("注册食间")
                field(0,"freshdemo")
                field(1,c.PASSWORD)
                tap("注册")
                wait("先认识一下你的口味")
                shot("onboarding")
                tap("跳过")
                wait("换口味")
                shot("home")
                tap("换口味")
                tap("试试新口味")
                tap("就吃这个")
                wait("本餐已选")
                shot("chosen")
                tap("我的")
                tap("推荐历史")
                c.find(ui,"尝鲜选定",False)
                shot("history")
                tap("我的")
                tap("退出登录")
                wait("登录")
                c.login(ui,"freshdemo")
                tap("我的")
                tap("推荐历史")
                c.find(ui,"尝鲜选定",False)
                shot("return")
            elif key=="report":
                home()
                tap("就吃这个")
                tap("吃过了，记一餐")
                tap("记录")
                tap("口味报表")
                wait("吃过 1 餐")
                shot("meal")
                tap("手录订单")
                wait("菜名")
                field(0,"鲜虾面")
                tap("保存订单")
                wait("手录下单 1 笔")
                wait("吃过 1 餐")
                shot("order")
                assert sum(n["text"] in ("撤销上次修改","撤销修改") for n in ui.nodes())==1
                tap("查看订单")
                tap("鲜虾面",False)
                tap("删除订单")
                tap("确认删除订单")
                wait("手录下单 0 笔")
                shot("deleted")
            elif key=="lists":
                home()
                tap("详情")
                tap("加入清单")
                tap("新建清单")
                shot("create")
                tap("保存爱吃清单")
                tap("选择分享内容")
                tap("番茄滑蛋饭")
                tap("预览公开内容")
                wait("确认生成分享链接")
                shot("preview")
                tap("确认生成分享链接")
                node=wait("分享码 ",False)
                code=re.search("[A-F0-9]{16}",node["text"])[0]
                shot("shared")
                token=activate()
                scope=dict(day="2026-12-21",period="午餐",campus="粤海")
                copied=second("lists/copy",dict(code=code,scope=scope,requestId=str(uuid4())))
                assert copied["id"]
                tap("撤回分享")
                tap("确认")
                time.sleep(.5)
                try:
                    second("lists/open",dict(code=code,scope=scope))
                except c.server.Problem as problem:
                    assert problem.status in (404,410)
                else:
                    raise AssertionError("share still accessible")
                shot("revoked")
            elif key=="plans":
                home()
                tap("我的")
                tap("饮食计划")
                tap("新建每日菜单")
                initial_swipes=ui.actions.get("swipe",0)
                tap("生成每日菜单")
                wait("已生成草稿",False)
                wait("已安排 ",False)
                wait("已安排部分合计",False)
                shot("draft")
                tap("保存每日菜单")
                c.find(ui,"私密原件",False)
                shot("saved")
                tap("开餐复核")
                c.find(ui,"已按当前价格",False)
                shot("checked")
                assert ui.actions.get("swipe",0)-initial_swipes<=4,"plan editing requires excessive scrolling"
            elif key in ("rooms","revisit"):
                home()
                tap("我的")
                tap("一起吃")
                tap("一食堂")
                tap("创建房间")
                code=re.search("[A-HJ-NP-Z2-9]{8}",wait("房间码 ",False)["text"])[0]
                shot("waiting")
                token=activate()
                with closing(c.server.connect(db)) as conn:
                    _,meta=public_api.context(conn,"粤海")
                scope=dict(day="2026-12-21",period="午餐",campus="粤海")|{k:meta[k] for k in public_api.PINS}
                preview=second("rooms/preview",dict(context=scope))
                second("rooms/join",dict(code=code,ticket=preview["ticket"],placeIds=[preview["places"][0]["placeId"]]))
                tap("刷新房间")
                tap("提议去这里")
                shot("proposed")
                tap("确认这个地点")
                room=second("rooms/poll",dict(code=code))
                second("rooms/confirm",dict(code=code,version=room["version"]))
                tap("刷新房间")
                wait("全员已确认")
                shot("agreed")
                if key=="revisit":
                    ui.back()
                    time.sleep(.55)
                    tap("选餐")
                    tap("调整条件")
                    tap("自定预算")
                    field(0,"9.49")
                    tap("应用条件")
                    wait("9.49 元",False)
                    tap("我的")
                    tap("一起吃")
                    wait("按新条件核对地点")
                    assert not any(row["text"].startswith(("我选","确认这个地点","全员已确认","提议去这里")) for row in ui.nodes())
                    shot("changed")
                    tap("按新条件核对地点")
                    wait("这餐暂无合规菜",False)
                    shot("new")
            elif key=="cross":
                import subprocess,threading
                home()
                wait("番茄滑蛋饭")
                tap("就吃这个")
                tap("吃过了，记一餐")
                wait("已记录")
                shot("ten")
                tap("继续选餐")
                # Reopen the original dish from a stable id after recomputation.
                from test_ranking import uid
                lab.adb(ui.serial,"shell","am","start","-W","-a","android.intent.action.VIEW",
                        "-d","campusbites://open/detail/"+uid(1),c.PACKAGE)
                wait("番茄滑蛋饭")
                tap("纠错")
                wait("证据或来源")
                field(0,"11")
                field(1,"隔离演练价签")
                shot("proposal")
                tap("提交审核")
                wait("重查进度")
                shot("queue")
                with closing(c.server.connect(db)) as conn:
                    before=c.server.catalog_store.current(conn)
                with c.server.service(db,18765) as service:
                    thread=threading.Thread(target=service.serve_forever,daemon=True)
                    thread.start()
                    try:
                        subprocess.run(["node",ROOT/"tools/p1_web.mjs",ROOT/"console",out/"screens",str(before+1)],
                                       input=c.PASSWORD.encode(),check=True,timeout=90)
                    finally:
                        service.shutdown()
                        thread.join(5)
                tap("重查进度")
                c.find(ui,"已采纳",False)
                shot("approved")
                tap("选餐")
                tap("刷新")
                lab.adb(ui.serial,"shell","am","start","-W","-a","android.intent.action.VIEW",
                        "-d","campusbites://open/detail/"+uid(1),c.PACKAGE)
                wait("¥11",False)
                shot("eleven")
                tap("记录")
                tap("番茄滑蛋饭")
                wait("记录详情")
                wait("¥10",False)
                shot("frozen")
                with closing(c.server.connect(db)) as conn:
                    assert c.server.catalog_store.current(conn)==before+1
                    assert conn.execute("SELECT price_cents FROM meals").fetchall()[0][0]==1000
                    audit=c.server.route(conn,"GET","/v2/admin/audit","Bearer "+c.server.login(conn,"reviewer",c.PASSWORD)["token"],{},"campus=粤海")
                    assert any(e["reason"]=="窗口价签已核实" and e["result"]=="已采纳" for e in audit["items"])
            elif key in ("heat","heatRetry"):
                home()
                tap("我的")
                tap("食堂热度")
                tap("允许浏览统计")
                wait("撤回浏览统计")
                shot("views")
                tap("允许吃过统计")
                wait("撤回吃过统计")
                shot("both")
                tap("撤回浏览统计")
                wait("允许浏览统计")
                wait("撤回吃过统计")
                if key=="heatRetry":
                    def lost_ack(app,env,start):
                        if env["PATH_INFO"]=="/v2/heat/read":
                            start("503 Service Unavailable",[("Content-Type","application/json"),("Cache-Control","no-store")])
                            return [b'{"error":"temporary"}']
                        return app(env,start)
                    proxy.inject=lost_ack
                tap("撤回吃过统计")
                if key=="heatRetry":
                    wait("重新读取")
                    shot("check")
                    proxy.inject=None
                    tap("重新读取")
                wait("允许吃过统计")
                wait("允许浏览统计")
                shot("off")
                calls=[e for e in c.requests if e["path"]=="/v2/heat/consent"]
                assert len(calls)==4 and all(r["auth"] and r["status"]==200 for r in calls)
                with closing(c.server.connect(db)) as conn:
                    rows=conn.execute("SELECT views,meals,version FROM heat_consent").fetchall()
                    assert [tuple(row) for row in rows]==[(0,0,4)],"consent was replayed or not withdrawn"
            else:
                raise ValueError(key)
        except Exception:
            shot("failure")
            raise


def main():
    p=argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    p.add_argument("keys",nargs="*",default=["explore","spoken","report","lists","plans","rooms","heat","cross","demo","register","retry"])
    args=p.parse_args()
    out=args.out.resolve()
    lab.guard(os.environ)
    assert ROOT not in out.parents and not out.exists()
    out.mkdir(parents=True)
    sdk=Path(os.environ["ANDROID_HOME"])
    sha=check_apk(c.APK,c.CERT)
    summary=dict(apk=sha,head=cmd("git","rev-parse","HEAD"),cases={})
    environment()
    save(out/"result.json",summary)
    with lab._private_home(sdk.parent) as home,(out/"avd.log").open("wb") as log,lab.device(sdk,home,5584,log,False,lab.PRIMARY) as serial:
        owner=lab.avd_name(serial)
        assert serial=="emulator-5584" and owner.startswith("CB050_5584_")
        assert "Success" in lab.adb(serial,"install",str(c.APK),timeout=120)
        with UI(serial,out/"probe") as ui:
            assert ui.avd==owner
            for key in args.keys:
                print("START",key,flush=True)
                with c.sandbox([serial],catalog="demo" if key in {"demo","fen","manual","low","high","continuation"} else "fixed") as (db,url,proxy,clock):
                    try:
                        if key=="share":
                            import audit_share
                            audit_share.journey(ui,out)
                        else:
                            journey(ui,db,out,key,proxy)
                        status="PASS"
                    except Exception:
                        traceback.print_exc()
                        status="FAIL"
                    lab.adb(serial,"shell","am","force-stop",c.PACKAGE)
                    errors=[r.get("status") for r in c.requests if r.get("status")!=200]
                    if errors!=([503] if key in ("retry","heatRetry") else [410] if key=="share" else []):
                        status="FAIL"
                    summary["cases"][key]=dict(status=status,calls=len(c.requests),
                        errors=[r.get("status") for r in c.requests if r.get("status")!=200])
                    if key in ("heat","heatRetry"):
                        summary["cases"][key]["heatOperations"]=[
                            [r["path"].split("/")[-1],r["status"]] for r in c.requests
                            if r["path"] in ("/v2/heat/read","/v2/heat/consent")]
                    save(out/"result.json",summary)
    return int(any(v["status"]!="PASS" for v in summary["cases"].values()))


if __name__=="__main__":
    raise SystemExit(main())
