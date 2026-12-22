"""Run discovery on a fresh isolated device. Keep login outside recordings."""
from pathlib import Path
import argparse
import json
import hashlib

from client_lab import APK, CERT, findtap, launch, requests, sandbox
from supply_journey import check_apk, installed_hashes
from device_record import Recording
from device_ui import UI
from lab import PRIMARY, adb, devices
from verify import ROOT
from discover_ui import discover


def stores(ids, out):
    serial = ids[0]
    digest = check_apk(APK,CERT)
    with sandbox(ids, catalog='demo'), UI(serial, out) as ui:
        assert 'Success' in adb(serial, 'install', str(APK))
        installed_hashes(digest,ui)
        with Recording(serial, out, 'stores', ui=ui) as rec:
            launch(ui)
            ui.tap('游客访问', exact=True)
            ui.wait('牛肉炒河粉', 20)
            findtap(ui, '发现')
            ui.wait('进店', 20)
            rec.shot('directory')
            findtap(ui, '进店')
            ui.wait('返回发现', 15)
            rec.shot('inside')
            ui.back()
            ui.wait('周边商家', 15)
            ui.field(0, '牛肉炒河')
            ui.wait('牛肉炒河粉', 15, True)
            rec.shot('search')
            findtap(ui, '牛肉炒河粉')
            ui.wait('菜品详情', 15, True)
            rec.shot('detail')
            ui.back()
            ui.wait('周边商家', 15)
            assert any(n['editable']=='true' and n['text']=='牛肉炒河' for n in ui.nodes())
            rec.shot('return')
        assert any(row['path']=='/v2/directory' and row['status']==200 for row in requests)
        assert not any(row['auth'] for row in requests)
    with sandbox(ids) as (db, _, proxy, clock), UI(serial, out) as ui:
        installed_hashes(digest,ui)
        result = discover([ui], db, proxy, clock)
        result['installedSha256'] = installed_hashes(digest,ui)
        result['apk'] = hashlib.sha256(APK.read_bytes()).hexdigest()
        (out/'tests'/'stores.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    out = parser.parse_args().out.resolve()
    if out == ROOT or ROOT in out.parents:
        parser.error('use an external evidence directory')
    out.mkdir(parents=True, exist_ok=False)
    with devices(out/'avd.log', 1, screen=PRIMARY) as clients:
        stores(clients, out)
