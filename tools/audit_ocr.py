"""Actual Android picker -> local OCR -> batch confirmation. Fresh 5584 only, fictional JPEG."""
import argparse
from contextlib import closing, ExitStack
import os
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET

import client_lab as c
from device_ui import UI
from device_record import Recording
import lab
from supply_journey import check_apk
from verify import ROOT,environment,save,cmd

SERIAL="emulator-5584"
SAMPLE="/sdcard/Download/demo.jpg"


def owned(serial,owner):
    if serial!=SERIAL or not re.fullmatch("CB050_5584_[a-f0-9]{8}",owner) or lab.avd_name(serial)!=owner:
        raise RuntimeError("not a fresh OCR sandbox")


def choose(serial,owner,actions):
    # The CampusBites probe never reads another package. Detach it while
    # interacting with the one generated document on the brand new AVD.
    owned(serial,owner)
    for _ in range(3):
        time.sleep(.55)
        owned(serial,owner)
        lab.adb(serial,"shell","uiautomator","dump","/data/local/tmp/ocr-picker.xml")
        tree=ET.fromstring(lab.adb(serial,"shell","cat","/data/local/tmp/ocr-picker.xml"))
        docs=[n for n in tree.iter("node") if n.get("package") in
              ("com.android.documentsui","com.google.android.documentsui","com.android.providers.media.module")]
        matches=[n for n in docs if "demo.jpg" in (n.get("text","")+" "+n.get("content-desc","")).lower()]
        if not matches:
            # Thumbnail-only grids may hide the name. Require a unique document tile.
            matches=[n for n in docs if n.get("resource-id","").rsplit("/",1)[-1] in ("icon_thumb","icon_mime","icon_thumbnail")]
            matches=[n for n in matches if n.get("bounds")!="[0,0][0,0]"]
        if len(matches)!=1:
            continue
        l,t,r,b=map(int,re.findall(r"\d+",matches[0].get("bounds")))
        owned(serial,owner)
        lab.adb(serial,"shell","input","tap",str((l+r)//2),str((t+b)//2))
        actions["tap"]=actions.get("tap",0)+1
        time.sleep(.6)
        return
    raise AssertionError("picker must expose exactly one synthetic document")


def journey(serial,owner,out,db):
    with ExitStack() as scope:
        def attach():
            owned(serial,owner)
            return scope.enter_context(UI(serial,out/"probe"))
        ui=attach()
        rec=scope.enter_context(Recording(serial,out,"orders",ui=ui))
        def shot(label):
            time.sleep(.55)
            rec.shot(label)
            print("captured",label,flush=True)
        def tap(label,exact=True):
            c.findtap(ui,label,exact)
            time.sleep(.4)
        def pick(index):
            nonlocal ui
            tap("识别美团订单")
            actions=ui.actions
            ui.close()
            shot("picker"+index)
            choose(serial,owner,actions)
            ui=attach()
            ui.actions=actions
            ui.wait("裁剪美团订单",12)
            shot("crop"+index)
        def scans():
            return sum(e["path"]=="/v2/order-import" for e in c.requests)
        def orders():
            with closing(c.server.connect(db)) as conn:
                uid=conn.execute("SELECT uid FROM users WHERE name='studenta'").fetchone()[0]
                assert not c.server.ledger.state(conn,uid)["meals"]
                return c.server.ledger.orders(conn,uid)
        try:
            c.launch(ui)
            c.login(ui)
            tap("记录")
            tap("口味报表")
            ui.wait("识别美团订单")
            shot("before")
            pick("cancel")
            tap("取消")
            assert scans()==0 and not orders()
            pick("first")
            tap("同意识别")
            ui.wait("确认导入 3 笔",30)
            shot("review")
            assert scans()==1 and not orders()
            tap("移除这笔")
            ui.wait("确认导入 2 笔")
            tap("恢复这笔")
            ui.wait("确认导入 3 笔")
            tap("确认导入 3 笔")
            ui.wait("美团下单 3 笔",16)
            ui.wait("吃过 0 餐")
            shot("saved")
            saved=orders()
            assert sorted(o["priceCents"] for o in saved)==[800,950,1230]
            assert {o["period"] for o in saved}=={"早餐","午餐","晚餐"}
            assert {o["day"] for o in saved}=={"2026-01-02","2026-01-03","2026-01-04"}
            assert all(o["source"]=="美团订单" for o in saved)
            pick("repeat")
            tap("同意识别")
            ui.wait("没有新增订单",30)
            shot("duplicate")
            tap("放弃草稿")
            assert scans()==2 and orders()==saved
            tap("查看订单")
            c.find(ui,"鸡蛋汤面",False)
            shot("details")
            tap("鸡蛋汤面",False)
            tap("删除订单")
            tap("确认删除订单")
            ui.wait("美团下单 2 笔",16)
            shot("deleted")
            assert len(orders())==2 and all(r["priceCents"]!=950 for r in orders())
            assert all(e["status"]==200 for e in c.requests)
            return dict(scans=scans(),calls=len(c.requests),meals=0,imported=3,remaining=2,actions=ui.actions)
        except Exception:
            shot("failed")
            raise


def main():
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    out=p.parse_args().output.resolve()
    if ROOT==out or ROOT in out.parents or out.exists():
        raise ValueError("new private directory outside the checkout required")
    lab.guard(os.environ)
    environment()
    out.mkdir(parents=True)
    sample=out/"demo.jpg"
    subprocess.run([os.environ["CB_ORDER_PYTHON"],"-I","-B",str(ROOT/"tools/ocr_sample.py"),str(sample)],
                   check=True,timeout=20)
    result=dict(head=cmd("git","rev-parse","HEAD"),apk=check_apk(c.APK,c.CERT),status="START")
    save(out/"result.json",result)
    sdk=Path(os.environ["ANDROID_HOME"])
    with lab._private_home(sdk.parent) as home,(out/"avd.log").open("wb") as log,lab.device(
            sdk,home,5584,log,False,lab.PRIMARY) as serial:
        owner=lab.avd_name(serial)
        owned(serial,owner)
        if "Success" not in lab.adb(serial,"install",str(c.APK),timeout=120):
            raise RuntimeError("install")
        lab.adb(serial,"push",str(sample),SAMPLE)
        lab.adb(serial,"shell","am","broadcast","-a","android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                "-d","file://"+SAMPLE)
        with c.sandbox([serial],catalog="fixed") as (db,_,_,_):
            try:
                observed=journey(serial,owner,out,db)
            except Exception:
                save(out/"result.json",dict(result,status="FAIL"))
                raise
            save(out/"result.json",dict(result,status="PASS",**observed))
            print(observed)


if __name__=="__main__":
    main()
