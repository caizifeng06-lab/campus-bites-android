"""Black-box acceptance on newly created Android emulators and an isolated HTTPS service."""
from contextlib import ExitStack
import subprocess as sp,sys,os,time,traceback
from pathlib import Path
from client_lab import APK,CERT,OLD,sandbox,requests,PACKAGE, PASSWORD
from verify import save,ROOT,gate,Blocked
from lab import devices,adb,create_tls,avd_name
from device_ui import UI

def build():
    if not CERT.is_file() or not CERT.with_suffix('.key').is_file():
        create_tls(CERT.parent)
    sp.run([str(ROOT/'gradlew.bat'),'--offline','--console=plain','assembleDebug'],check=True,cwd=ROOT)

def check(key,out,ids,dev=False):
    import entry_ui,storage_ui
    mapping=dict(ENTRY=entry_ui.entry,GUEST=entry_ui.guest,UPGRADE=storage_ui.upgrade,NODISK=storage_ui.nodisk)
    out.mkdir(exist_ok=True,parents=True)
    print(key,'start',time.ctime(),flush=True)
    digest=gate.digest(APK)
    with sandbox(ids) as (db,url,proxy,clock), ExitStack() as stack:
        clients=[stack.enter_context(UI(i,out)) for i in ids]
        for serial in ids:
            if dev and adb(serial,'shell','pm','path',PACKAGE,check=False):
                assert 'Success' in adb(serial,'uninstall',PACKAGE)
            if key!='UPGRADE':
                assert 'Success' in adb(serial,'install',str(APK))
        try:
            if key in mapping:
                result=mapping[key](clients[0],db,APK,OLD)
            else:
                import journeys
                result=getattr(journeys,key.lower())(clients,db,proxy,clock)
            assert result and isinstance(result,dict)
            assert gate.digest(APK)==digest
            for ui in clients:
                assert storage_ui.installed(ui,APK)==digest
            screenshots=[p for p in out.glob("*.png") if p.stat().st_size>1000]
            if not dev:
                assert screenshots, 'Android journey had no screenshot'
            if key=="UI":
                assert len(screenshots)>=54 and result["matrix"]==9
            if key=="GUEST":
                assert len(result["restrictedLinks"])==21 and result["staleWrites"]==0
                assert len({row["target"] for row in result["restrictedLinks"]})==21
            if key=="RECORD":
                assert len(result["cases"])==8
        except Exception:
            for ui in clients:
                try:
                    tree=ui.nodes()
                    print([n['text'] for n in tree if n['editable']!='true' and n['password']!='true'
                           and n['text'] and PASSWORD not in n['text']][:28])
                    if tree and not any(n['password']=='true' or n['text'] in ('登录食间','注册食间') for n in tree) and key not in ('ENTRY','GUEST','NODISK'):
                        ui.shot('failure-'+ui.serial)
                except Exception:
                    pass
            print(requests[-10:])
            raise
        finally:
            save(out/'http.json',requests)
        save(out/'details.json',result)
        observed=f'{key} · API 35 · {len(requests)} 次 HTTPS 请求 · {len(screenshots)} 张实机截图 · '+', '.join(result)
        save(out/'result.json',dict(id=key,observed=observed,count=1,skipped=0,devices=ids,endpoint=url,apk=gate.digest(APK)))
        print(observed,flush=True)

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions must be enabled')
    out=Path(sys.argv[1])
    key=sys.argv[2]
    if len(sys.argv)>3:
        if ROOT in out.resolve().parents: raise ValueError('development runs must stay outside the repository')
        failures=0
        for case in key.split():
            try:
                check(case,out/case,sys.argv[3:],True)
            except Exception:
                traceback.print_exc()
                failures+=1
        sys.exit(failures)
    try:
        build()
        with devices(out/'emulator.log',2 if key in ('PAIR','FAULT') else 1) as serials:
            check(key,out,serials)
    except Blocked as error:
        print(error,file=sys.stderr)
        sys.exit(75)
