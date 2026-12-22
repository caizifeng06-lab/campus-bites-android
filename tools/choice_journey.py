"""P0 US02/US07. Real PREF and SWAP regressions on a new temporary AVD.

Build the isolated debug APK first. Supply only a new evidence directory outside
the repository. A single selected case is diagnostic, not a full regression.
"""
import argparse
import json
from pathlib import Path

from choices_ui import pref, swap
from client_lab import APK, CERT, PACKAGE, sandbox
from device_record import Recording
from device_ui import UI
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import guard
from storage_ui import installed
from supply_journey import check_apk
from verify import ROOT, save


CASES = {'PREF':pref, 'SWAP':swap}


def run_case(serial,owner,out,case,digest):
    guard(serial,owner)
    if read_screen(serial)!=PRIMARY or check_apk(APK,CERT)!=digest:
        raise Blocked('wrong display or APK changed')
    if adb(serial,'shell','pm','path',PACKAGE,check=False):
        raise Blocked('expected a fresh isolated install')
    guard(serial,owner)
    if 'Success' not in adb(serial,'install',str(APK)):
        raise Blocked('install failed')
    manifests = []
    try:
        with sandbox([serial]) as (db,_,proxy,clock), UI(serial,out) as ui:
            guard(serial,owner)
            assert ui.avd==owner and installed(ui,APK)==digest
            def capture(session):
                guard(serial,owner)
                name = case.lower()+'-'+str(session)
                rec = Recording(serial,out,name,ui=ui)
                manifests.append(rec.manifest)
                return rec
            result = CASES[case]([ui],db,proxy,clock,capture=capture)
            guard(serial,owner)
            assert installed(ui,APK)==digest
            assert len(manifests)==(2 if case=='SWAP' else 1)
            counts = dict(tap=0,swipe=0,back=0)
            for path in manifests:
                info = json.loads(path.read_text(encoding='utf8'))
                assert info['status']=='CAPTURED' and info['video'] and info['screens']
                for k in counts:
                    counts[k] += info['actions'][k]
            assert counts['tap'] and result['views'] and result['selections']
            save(out/'tests'/(case+'.json'),result)
            return dict(actionsExcludingLogin=counts,manifests=[m.name for m in manifests],
                        views=len(result['views']), selections=len(result['selections']))
    finally:
        guard(serial,owner)
        if 'Success' not in adb(serial,'uninstall',PACKAGE):
            raise Blocked('could not reset disposable APK')


def run(out,case=None):
    if not __debug__:
        raise Blocked('assertions must be enabled')
    out = out.resolve()
    if out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('use a new private folder outside the repository')
    if case is not None and case not in CASES:
        raise ValueError('unknown regression')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    result = dict(status='INCOMPLETE',requested=[case] if case else list(CASES),
                  formalRound=False,apkSha256=digest,cases={},visualReview='REQUIRED',
                  fixture='temporary fixed lunch, isolated HTTPS, new DB and APK per case')
    report = out/'tests'/'choices.json'
    save(report,result)
    failures = []
    with devices(out/'avd.log',1,screen=PRIMARY) as (serial,):
        owner = avd_name(serial)
        guard(serial,owner)
        adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
        adb(serial,'shell','svc','wifi','disable')
        adb(serial,'shell','svc','data','disable')
        for key in result['requested']:
            print(key,'starting',flush=True)
            result['cases'][key] = dict(status='RUNNING')
            save(report,result)
            try:
                observed = run_case(serial,owner,out,key,digest)
                result['cases'][key] = dict(status='CAPTURED',**observed)
            except Exception as exc:
                result['cases'][key] = dict(status='INTERRUPTED',failureType=type(exc).__name__)
                failures.append(exc)
                print(key,type(exc).__name__,flush=True)
            finally:
                save(report,result)
    if failures:
        raise ExceptionGroup('incomplete choice regressions',failures)
    result['status'] = 'CAPTURED' if case is None else 'DIAGNOSTIC_ONLY'
    save(report,result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--case',choices=CASES)
    args = parser.parse_args()
    run(args.out,args.case)
