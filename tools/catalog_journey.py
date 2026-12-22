"""US01, US30. Fresh APK, disposable HTTPS and synthetic menu. No persistent credentials."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import time

from client_lab import APK, CERT, find, findtap, launch, requests, sandbox, settled
from device_record import Recording
from device_ui import UI
from lab import PRIMARY, adb, devices
from supply_journey import check_apk, installed_hashes
import demo_catalog
import server


def catalog(ids,out):
    serial=ids[0]
    digest=check_apk(APK,CERT)
    with sandbox(ids,catalog='demo') as (db,_,proxy,_), UI(serial,out) as ui:
        with closing(server.connect(db)) as conn:
            report=demo_catalog.coverage(conn)
        report['apk']=hashlib.sha256(APK.read_bytes()).hexdigest()
        assert 'Success' in adb(serial,'install',str(APK))
        report['installedSha256']=installed_hashes(digest,ui)
        with Recording(serial,out,'catalog',ui=ui) as rec:
            launch(ui)
            rec.shot('entry')
            ui.tap('游客访问',exact=True)
            ui.wait('牛肉炒河粉',timeout=20)
            ui.wait('同款参考',timeout=15)
            time.sleep(.5)
            rec.shot('first')
            assert any(row['path'].startswith('/v2/media/') and row['status']==200 for row in requests)
            findtap(ui,'详情')
            ui.wait('菜品详情',timeout=12,exact=True)
            find(ui,'价格与供应有效至',False)
            find(ui,'菜品详情')
            ui.wait('同款参考')
            rec.shot('offer')
            findtap(ui,'查看出处与授权')
            time.sleep(.3)
            ui.scroll()
            rec.shot('license')
            findtap(ui,'补充实拍或举报错图')
            ui.wait('登录后继续照片维护')
            rec.shot('guard')
            ui.back()
            ui.wait('补充实拍或举报错图',timeout=10)
            rec.shot('cancel-origin')
            find(ui,'菜品详情')
            ui.wait('牛肉炒河粉',exact=True)
            assert not any(row['path'].startswith('/v2/media-changes') for row in requests)
            ui.back()
            ui.wait('牛肉炒河粉',timeout=12)
            rec.shot('return')
        report['publicImages']=sum(row['path'].startswith('/v2/media/') and row['status']==200 for row in requests)
        report['privateWrites']=sum(row['auth'] and row['method']!='GET' for row in requests)
        assert report['privateWrites']==0
        installed_hashes(digest,ui)
        (out/'tests'/'catalog.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    import argparse
    from verify import ROOT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    out=parser.parse_args().out.resolve()
    if out==ROOT or ROOT in out.parents:
        parser.error('use an external evidence directory')
    out.mkdir(parents=True,exist_ok=False)
    with devices(out/'avd.log',1,screen=PRIMARY) as devices_under_test:
        catalog(devices_under_test,out)
