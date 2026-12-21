"""Local smoke on a fresh, offline acceptance AVD. No production access."""
from pathlib import Path
from statistics import median
import sys
import time

from lab import devices, adb
from device_ui import UI, HELPER


def smoke(apk, out):
    out.mkdir(exist_ok=True,parents=True)
    with devices(out/'emulator.log',count=1) as (serial,):
        adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
        adb(serial,'shell','svc','wifi','disable')
        adb(serial,'shell','svc','data','disable')
        assert adb(serial,'shell','settings','get','global','airplane_mode_on') == '1'
        assert 'Success' in adb(serial,'install',str(apk))
        adb(serial,'shell','am','start','-W','-n','cn.campusbites/.MainActivity')
        with UI(serial,out) as ui:
            ui.wait('番茄滑蛋饭',timeout=25)
            duration=[]
            for _ in range(10):
                before=time.monotonic()
                nodes=ui.nodes()
                duration.append(time.monotonic()-before)
                assert nodes and all(n['package']=='cn.campusbites' for n in nodes)
            print('median tree read seconds',median(duration),flush=True)
            ui.tap('发现',exact=True)
            ui.wait('只看照片')
            ui.shot('discover')
            assert (out/'discover.png').read_bytes().startswith(b'\x89PNG')
            ui.field(0,'不存在的合成菜名')
            ui.wait('没有匹配项')
            ui.field(0,'咖喱鸡盖浇饭')
            ui.wait('¥15')
            ui.field(0,'')
            ui.wait('牛肉炒河粉')
            ui.tap('牛肉炒河粉')
            ui.wait('加入对比')
            ui.back()
            ui.wait('只看照片')
            ui.scroll()
            ui.shot('scrolled')
        assert not adb(serial,'shell','pm','path',HELPER,check=False)
    print('driver smoke OK',flush=True)


if __name__=='__main__':
    smoke(Path(sys.argv[1]),Path(sys.argv[2]))
