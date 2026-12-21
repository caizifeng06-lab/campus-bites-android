"""Black-box acceptance on newly created Android emulators and an isolated HTTPS service."""
import argparse
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
import re
import subprocess as sp,sys,os,time,traceback
from pathlib import Path
from unittest.mock import patch
from client_lab import APK,CERT,OLD,sandbox,requests,PACKAGE, PASSWORD
from verify import save,ROOT,gate,Blocked,PROGRAM,guard
import lab
from lab import adb,create_tls,avd_name
from device_ui import UI

PORTS=('emulator-5582','emulator-5584')
CASES={key for key,program in PROGRAM.items() if program==('verify_android',)}
DIAGNOSTICS={'MATRIX_ONLY','DISCOVERY_ONLY','DASHBOARD'}
_active=ContextVar('temporary_acceptance_devices',default=None)


def expected(key,dev):
    if key not in CASES and not (dev and key in DIAGNOSTICS):
        raise Blocked('unknown Android regression')
    return PORTS if key in ('PAIR','FAULT') else PORTS[:1]


def local_only():
    guard(os.environ)
    if any(os.getenv(k) for k in ('ADB_SERVER_SOCKET','ANDROID_ADB_SERVER_ADDRESS',
                                   'ANDROID_ADB_SERVER_PORT','ADB_SERVER_PORT')):
        raise Blocked('custom ADB server not allowed')
    if not __debug__ or os.getenv('PYTHONOPTIMIZE'):
        raise Blocked('assertions must be enabled')


class _BoundCommands:
    """Keep even legacy subprocess calls on the transports created for this run."""
    def __init__(self,ids):
        listing=sp.check_output(['adb','devices','-l'],timeout=10).decode('utf8','replace')
        self.owners={}
        for serial in ids:
            rows=[line.split() for line in listing.splitlines() if line.split()[:1]==[serial]]
            if len(rows)!=1 or rows[0][1:2]!=['device']:
                raise Blocked('missing or ambiguous test transport')
            matches=[field.split(':')[1] for field in rows[0] if re.fullmatch('transport_id:[1-9][0-9]*',field)]
            name=avd_name(serial)
            if len(matches)!=1 or not re.fullmatch('CB050_'+serial[9:]+'_[0-9a-f]{8}',name):
                raise Blocked('unknown test AVD or transport')
            self.owners[serial]=(name,matches[0])
        if len(set(t for _,t in self.owners.values()))!=len(ids):
            raise Blocked('duplicate test transport')

    def verify(self,serial):
        if serial not in self.owners or avd_name(serial)!=self.owners[serial][0]:
            raise Blocked('temporary AVD unavailable or replaced')

    def bound(self,args):
        if Path(args[0]).name.lower() not in ('adb','adb.exe'):
            return args
        if len(args)<4 or args[1]!='-s' or args[2] not in self.owners:
            raise Blocked('unmanaged ADB command')
        # avd_name itself issues precisely this read-only query via lab.adb.
        if list(args[3:])==['emu','avd','name']:
            return args
        self.verify(args[2])
        # If the port is reused after verification, the old transport cannot
        # address its replacement. This also covers reverse/forward cleanup.
        return [args[0],'-t',self.owners[args[2]][1],*args[3:]]

    def run(self,args,**kwargs):
        return sp.run(self.bound(args),**kwargs)

    def Popen(self,args,**kwargs):
        return sp.Popen(self.bound(args),**kwargs)

    def __getattr__(self,name):
        return getattr(sp,name)


@contextmanager
def devices(logfile,count):
    """Only lab.devices may originate an active session. Never adopt a running AVD."""
    local_only()
    if count not in (1,2) or _active.get() is not None:
        raise Blocked('expected one isolated Android run')
    import device_ui, storage_ui
    with lab.devices(logfile,count) as ids:
        ids=tuple(ids)
        if ids!=PORTS[:count]:
            raise Blocked('unexpected lab ports')
        session=_BoundCommands(ids)
        # Scoped to this runner's three subprocess entry points. Do not patch
        # subprocess globally or alter lab.devices startup/shutdown.
        with patch.object(lab,'sp',session),patch.object(device_ui,'sp',session),patch.object(storage_ui,'sp',session):
            token=_active.set(session)
            try:
                yield ids
            finally:
                session.owners.clear()
                _active.reset(token)


def build():
    if not CERT.is_file() or not CERT.with_suffix('.key').is_file():
        create_tls(CERT.parent)
    sp.run([str(ROOT/'gradlew.bat'),'--offline','--console=plain','assembleDebug'],check=True,cwd=ROOT)

def check(key,out,ids,dev=False):
    local_only()
    session=_active.get()
    if session is None or tuple(ids)!=expected(key,dev) or tuple(session.owners)!=expected(key,dev):
        raise Blocked('use this runner’s fresh devices context')
    ids=tuple(session.owners)
    for serial in ids:
        session.verify(serial)
    if dev and ROOT in (out.resolve(),*out.resolve().parents):
        raise Blocked('development runs must stay outside the repository')
    from supply_journey import check_apk
    from baseline import APK_SHA
    import entry_ui,storage_ui
    mapping=dict(ENTRY=entry_ui.entry,GUEST=entry_ui.guest,UPGRADE=storage_ui.upgrade,NODISK=storage_ui.nodisk)
    out.mkdir(exist_ok=True,parents=True)
    print(key,'start',time.ctime(),flush=True)
    digest=check_apk(APK,CERT)
    if key=='UPGRADE' and gate.digest(OLD)!=APK_SHA:
        raise Blocked('unexpected baseline APK')
    for serial in ids:
        session.verify(serial)
        if adb(serial,'shell','pm','path',PACKAGE,check=False):
            raise Blocked('expected fresh device, refusing to uninstall an existing app')
    with sandbox(ids) as (db,url,proxy,clock), ExitStack() as stack:
        clients=[stack.enter_context(UI(i,out)) for i in ids]
        for serial,ui in zip(ids,clients):
            session.verify(serial)
            if ui.serial!=serial or ui.avd!=session.owners[serial][0]:
                raise Blocked('wrong UI probe')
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
                assert len(result["restrictedLinks"])==28 and result["staleWrites"]==0
                assert len({row["target"] for row in result["restrictedLinks"]})==28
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

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('out',type=Path)
    parser.add_argument('key')
    parser.add_argument('ids',nargs='*',help='legacy port selection, never attach to an existing AVD')
    parser.add_argument('--serial',nargs='+',action='extend',help='ports for fresh temporary AVDs only')
    args=parser.parse_args(argv)
    local_only()
    dev=bool(args.ids or args.serial)
    out=args.out.resolve()
    keys=args.key.split() if dev else [args.key]
    if not keys or len(set(keys))!=len(keys) or (args.ids and args.serial):
        raise Blocked('ambiguous invocation')
    for key in keys:
        ports=expected(key,dev)
        if dev and (tuple(args.serial or args.ids)!=ports or ROOT in (out,*out.parents)):
            raise Blocked('expected dedicated ports and private external output')
    if not dev:
        build()
    failures=0
    for key in keys:
        target=out/key if dev else out
        target.mkdir(parents=True,exist_ok=True)
        try:
            with devices(target/'emulator.log',len(expected(key,dev))) as serials:
                check(key,target,serials,dev)
        except Blocked:
            raise
        except Exception:
            if not dev:
                raise
            traceback.print_exc()
            failures+=1
    return failures


if __name__=='__main__':
    try:
        sys.exit(main())
    except Blocked as error:
        print(error,file=sys.stderr)
        sys.exit(75)
