"""P0 US08, supplemental empty-ledger and same-name controls. No formal verdict.

Run python tools/history_boundary.py NEW_PRIVATE_OUTPUT after building the lab debug APK.
Only the app's own synthetic food name is copied using its visible copy/paste controls.
Neither the login form nor the account page is inside any recording.
"""
import argparse
from datetime import date,timedelta
from pathlib import Path

from client_lab import APK,CERT,launch,login,requests,sandbox,settled
from device_ui import UI,bounds
from feedback_journey import safe_view
from lab import PRIMARY,Blocked,adb,avd_name,devices,read_screen
from layout_journey import guard
from pilot_journey import Trace,capture,shot
from receipt_journey import A,B,NAME,PASTE,SCOPE,STAMP,choose,see,tap,uid
from storage_ui import identity,installed
from supply_journey import check_apk
from verify import ROOT,isolated,save,source

YESTERDAY=(date.fromisoformat(SCOPE['day'])-timedelta(days=1)).isoformat()
DINNER=YESTERDAY+' · 晚餐 · 粘贴'
ROWS=[(NAME,'当时选定'),(PASTE,'当时备选'),('菌菇汤面','当时备选')]


def visible_rows(nodes):
    """Check each label directly below its dish, not just the global set of words."""
    expected=[text for pair in ROWS for text in pair]
    cells=sorted((bounds(n)[1],bounds(n)[3],n['text']) for n in nodes if n['text'] in expected)
    assert [text for _,_,text in cells]==expected
    assert all(0<=top<bottom<=PRIMARY.height for top,bottom,_ in cells)
    assert all(prev[1]<=following[0]+1 for prev,following in zip(cells,cells[1:]))
    return [(title[2],label[2]) for title,label in zip(cells[::2],cells[1::2])]


def only_history(before,after):
    assert not before['meals'] and not before['history']
    entry,=after['history']
    assert (entry['chosen'],entry['ids'])==(uid(1),[uid(i) for i in (1,3,4)])
    assert (entry['day'],entry['period'])==(SCOPE['day'],SCOPE['period'])
    assert after==dict(before,history=[entry],revision=before['revision']+1)


def wire(events,*areas):
    """Authenticated read-like selections are allowed, implicit preview or mutations are not."""
    seen=[]
    for row in events:
        if row['method']=='GET':
            if row['path']=='/v2/me' or row['path'].startswith('/v2/me/'):
                assert row['auth'] and row['status']==200, 'private snapshot unavailable'
            continue
        assert row['method']=='POST' and row['auth'] and row['status']==200
        if row['path'] not in ('/v2/selection','/v2/selection/inspect'):
            seen.append(row['path'])
    assert seen==['/v2/me/'+area for area in areas], 'unexpected ledger or preview traffic'


def form(nodes,pasted):
    values=[n['text'] for n in nodes if n['editable']=='true']
    assert values and (values[0]==PASTE if pasted else values[0] in ('','菜名'))
    assert len(values)>=2 and values[1]==SCOPE['day']


def transition(before,after,action):
    """Account for every record and revision, even when the names collide."""
    prev={m['id']:m for m in before['meals']}
    rows={m['id']:m for m in after['meals']}
    assert len(rows)==len(after['meals']) and len(prev)==len(before['meals'])
    assert after==dict(before,revision=before['revision']+1,meals=after['meals'])
    if action in ('paste','type'):
        key,=rows.keys()-prev.keys()
        new=rows[key]
        assert key and not new['offer'] and new['name']==PASTE and new['priceCents'] is None
        assert not any(new[k] for k in ('note','action','rating','comment'))
        assert (new['day'],new['period'])==(SCOPE['day'],'午餐')
        assert new['source']==('粘贴' if action=='paste' else '手填')
        assert len(prev)==(0 if action=='paste' else 1)
        prev[key]=new
    else:
        key,=[k for k,m in prev.items() if m['source']=='粘贴']
        if action=='edit':
            prev[key]=dict(prev[key],day=YESTERDAY,period='晚餐',priceCents=1250)
        else:
            assert action=='delete' and len(prev)==2
            del prev[key]
    assert rows==prev


def readback(snapshot,state):
    assert snapshot['user']==A
    for k in ('revision','history','favorites','blocked'):
        assert snapshot[k]==state[k]
    assert len(snapshot['meals'])==len(state['meals'])
    for live,row in zip(snapshot['meals'],state['meals']):
        assert not live.get('media') and not live.get('placeId')
        assert all(live[k]==v for k,v in row.items())


def exercise(ui,out,db,trace,report):
    path=out/'tests'/'history-boundary.json'
    peer=identity(db,B)
    def stage(name):
        report['stage']=name
        save(path,report)
    def checkpoint(name,target,*areas):
        nonlocal start
        settled(ui)
        wire(requests[start:],*areas)
        assert identity(db,A)==target and identity(db,B)==peer
        summary=[{key:m[key] for key in ('day','period','source','priceCents')} for m in target['meals']]
        report['steps'][name]=dict(revision=target['revision'],count=len(target['meals']),
                                   meals=summary,writes=areas,actions=dict(ui.actions))
        save(path,report)
        start=len(requests)
    def signed_in(expected):
        nonlocal start
        guard(ui.serial,ui.avd)
        index=len(trace.snapshots)
        begin=len(requests)
        launch(ui)
        login(ui,A)
        settled(ui)
        assert len(trace.snapshots)>index
        readback(trace.snapshots[-1],expected)
        assert identity(db,A)==expected and identity(db,B)==peer
        wire([r for r in requests[begin:] if r['path'].startswith('/v2/me')])
        safe_view(ui)
        start=len(requests)
    def paste_preview(rec):
        tap(ui,'手填记餐')
        see(ui,'粘贴菜名')
        form(ui.nodes(),False)
        shot(ui,rec,'blank')
        tap(ui,'粘贴菜名')
        ui.wait(PASTE,10,True)
        form(ui.nodes(),True)
        shot(ui,rec,'pasted')
        tap(ui,'预览就餐记录')
        see(ui,'核对这餐',STAMP+'粘贴',PASTE)
        shot(ui,rec,'preview')
    def submit(label,action,prior):
        checkpoint('before-'+action,prior)
        tap(ui,'确认保存')
        ui.wait(label,20)
        after=identity(db,A)
        transition(prior,after,action)
        checkpoint(action,after,'meals')
        readback(trace.snapshots[-1],after)
        return after

    start=0
    stage('select-and-cancel')
    empty=identity(db,A)
    assert empty['revision']==0
    signed_in(empty)
    with capture(ui,out,'boundary-select') as rec:
        choose(ui,db,A)
        history=identity(db,A)
        only_history(empty,history)
        checkpoint('selected',history,'history')
        shot(ui,rec,'selected')
        tap(ui,'取消选定')
        see(ui,'本餐条件','就吃这个')
        shot(ui,rec,'cancelled')
        tap(ui,'记录')
        see(ui,'近 7 天 · 0 餐','还没有符合条件的就餐记录。')
        checkpoint('cancelled',history)
        shot(ui,rec,'zero')
    stage('browse-copy-discard')
    tap(ui,'我的','推荐历史')
    see(ui,SCOPE['day']+' · 午餐',NAME,PASTE,'菌菇汤面')
    safe_view(ui)
    with capture(ui,out,'boundary-history') as rec:
        report['rows']=visible_rows(ui.nodes())
        shot(ui,rec,'roles')
        tap(ui,PASTE)
        see(ui,'菜品详情',PASTE)
        tap(ui,'复制菜名')
        ui.wait('已复制菜名',10)
        checkpoint('copied',history)
        shot(ui,rec,'copied')
        tap(ui,'记录')
        see(ui,'近 7 天 · 0 餐')
        paste_preview(rec)
        checkpoint('preview-discard',history)
        ui.back()
        ui.wait('手填记餐',10,True)
        ui.back()
        see(ui,'用餐记录','近 7 天 · 0 餐')
        checkpoint('discarded',history)
        shot(ui,rec,'still-empty')
    stage('paste-edit-and-type')
    with capture(ui,out,'boundary-same-name') as rec:
        paste_preview(rec)
        pasted=submit('已记入就餐记录','paste',history)
        tap(ui,PASTE)
        see(ui,'记录详情',STAMP+'粘贴')
        shot(ui,rec,'saved')
        tap(ui,'编辑记录')
        see(ui,'编辑记录')
        ui.field(1,YESTERDAY)
        ui.field(2,'12.50')
        tap(ui,'晚餐','预览就餐记录')
        see(ui,'核对这餐',DINNER,'¥12.5')
        shot(ui,rec,'edited-preview')
        edited=submit('已更新记录','edit',pasted)
        see(ui,'记录详情',DINNER,'¥12.5')
        shot(ui,rec,'edited')
        tap(ui,'返回列表','手填记餐')
        see(ui,'粘贴菜名')
        form(ui.nodes(),False)
        ui.field(0,PASTE)
        tap(ui,'预览就餐记录')
        see(ui,'核对这餐',PASTE,STAMP+'手填')
        shot(ui,rec,'typed-preview')
        both=submit('已记入就餐记录','type',edited)
        see(ui,'近 7 天 · 2 餐',STAMP+'手填',DINNER)
        shot(ui,rec,'distinct')
    stage('relogin-and-delete-one')
    signed_in(both)
    with capture(ui,out,'boundary-delete') as rec:
        tap(ui,'记录')
        see(ui,'近 7 天 · 2 餐',STAMP+'手填',DINNER)
        shot(ui,rec,'after-relogin')
        tap(ui,'近 7 天 · 2 餐',YESTERDAY+'，1 餐')
        see(ui,'查看全部日期',DINNER)
        assert not any(n['text']==STAMP+'手填' for n in ui.nodes())
        tap(ui,PASTE)
        see(ui,'记录详情',DINNER,'¥12.5')
        tap(ui,'删除记录')
        see(ui,'确认删除')
        shot(ui,rec,'confirm')
        tap(ui,'取消')
        see(ui,'删除记录',DINNER)
        checkpoint('cancel-delete',both)
        shot(ui,rec,'cancelled')
        tap(ui,'删除记录','确认删除')
        ui.wait('已删除记录',20)
        deleted=identity(db,A)
        transition(both,deleted,'delete')
        checkpoint('delete',deleted,'meals')
        see(ui,'近 7 天 · 1 餐')
        shot(ui,rec,'one-left')
    stage('relogin-after-delete')
    signed_in(deleted)
    with capture(ui,out,'boundary-restart') as rec:
        tap(ui,'记录')
        tap(ui,'近 7 天 · 1 餐')
        see(ui,'近 7 天 · 1 餐',PASTE,STAMP+'手填',YESTERDAY+'，0 餐')
        assert not any(n['text']==DINNER for n in ui.nodes())
        shot(ui,rec,'typed-only')
        tap(ui,PASTE)
        see(ui,'记录详情',STAMP+'手填')
        shot(ui,rec,'detail')
        checkpoint('relogin',deleted)
    report['actions']=dict(ui.actions)
    stage('complete')


def owner_of(serial):
    if serial not in ('emulator-5582','emulator-5584'):
        raise Blocked('unmanaged serial')
    owner=avd_name(serial)
    guard(serial,owner)
    if read_screen(serial)!=PRIMARY:
        raise Blocked('requires primary lab display')
    return owner


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and select a new private output folder outside the repository')
    digest=check_apk(APK,CERT)
    head,tree=source()
    out.mkdir(parents=True,exist_ok=False)
    path=out/'tests'/'history-boundary.json'
    report=dict(status='INCOMPLETE',stage='setup',formalRound=False,visualReview='REQUIRED',
                field='FIELD_PENDING',scope=SCOPE,catalog='fixed',head=head,treeSha256=tree,
                apkSha256=digest,steps={})
    save(path,report)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as ids:
            serial,=ids
            owner=owner_of(serial)
            adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
            adb(serial,'shell','svc','wifi','disable')
            adb(serial,'shell','svc','data','disable')
            guard(serial,owner)
            if 'Success' not in adb(serial,'install',str(APK)):
                raise Blocked('installation failed')
            with sandbox(ids,catalog='fixed') as (db,url,proxy,_), UI(serial,out) as ui:
                isolated(url)
                guard(serial,owner)
                assert ui.avd==owner
                actual=installed(ui,APK)
                assert actual==digest
                report['installedSha256']={serial.removeprefix('emulator-'):actual}
                proxy.inject=Trace()
                try:
                    exercise(ui,out,db,proxy.inject,report)
                finally:
                    proxy.inject=None
                guard(serial,owner)
                assert installed(ui,APK)==digest and source()==(head,tree)
        report['status']='CAPTURED'
    except BaseException as exc:
        report['failureType']=type(exc).__name__
        raise
    finally:
        save(path,report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
