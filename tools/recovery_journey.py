"""US09 interrupted edits. Twelve independent lab HTTPS datasets on one temporary AVD.

Use python tools/recovery_journey.py <new-private-folder>. Login and all credential
entry happen between recording segments. Capture only empty synthetic sign-in
prompts and app screens. Never save an input dump, session or request ID.
"""
import argparse
from contextlib import closing
from pathlib import Path
import time
from uuid import uuid4

from client_lab import APK,CERT,find,findtap,launch,login,requests,sandbox,server,settled
from device_record import Recording
from device_ui import UI,bounds
from journal_ui import _fixture
from lab import PRIMARY,Blocked,adb,avd_name,devices,read_screen
from late_receipt_journey import invalidate
from layout_journey import guard,parents
from receipt_journey import A,B,MEALS,NAME,PASSWORD,PREVIEW,RECEIPTS,SCOPE,TARGET,choose,receipt_key,receipt_page
from storage_ui import identity,installed
from supply_journey import check_apk
from verify import ROOT,isolated,save

TRIAL='/v2/preview'
RESTORED='已恢复未保存的草稿，请核对后再提交'
INVALID='原草稿已失效，请重新核对'
LOGIN='会话已过期，请重新登录'
UNCERTAIN='未确认保存结果，请核对后再操作'
OLD_NAME='演练旧餐'
OTHER_NAME='另端已改的面'
FEEDBACK=dict(rating='喜欢',note='太油',action='以后少油',comment='隔离演练少油')
MANUAL=dict(FEEDBACK,name='演练清汤面',day='2026-12-20',period='晚餐',priceCents=875,
            location='合成面档',spec='小份',category='面食',offer='',source='手填',action='仅记录')
BOUND=dict(FEEDBACK,name=NAME,offer=TARGET,priceCents=1000,spec='份',category='饭类',
           location='一食堂 · 03 号窗口',source='推荐',day=SCOPE['day'],period=SCOPE['period'])
INPUTS=(('菜名',MANUAL['name']),('日期 · 不确定可留空',MANUAL['day']),('金额（元，可选）','8.75'),
        ('用餐地点（可选）',MANUAL['location']),('规格（可选）',MANUAL['spec']))
EDIT=('edit','changed','deleted')
HAND=('manual','cancel',*EDIT)
SIMULATE=('trial','edit','switch','expired')
RESTORE=('manual','edit','trial','save')
AFTER=('snapshot401','receipt401')
CASES=RESTORE+('cancel','switch','changed','deleted','sold','expired')+AFTER


def expire(db):
    if Path(db).name!='isolated.sqlite' or not Path(db).is_file():
        raise Blocked('only the temporary ledger is allowed')
    with closing(server.connect(db)) as c,c:
        changed=c.execute('UPDATE sessions SET expires=0 WHERE owner=? AND expires>0',(A,))
        assert changed.rowcount==1


def seed_manual(db):
    _fixture(db,A,'meals',name=OLD_NAME,source='手填',day=SCOPE['day'],period='午餐',priceCents=650)


def other_edit(db,mode):
    assert mode in ('changed','deleted')
    before=identity(db,A)
    row,=before['meals']
    data=dict(id=row['id'])
    if mode=='changed':
        data.update(name=OTHER_NAME,priceCents=920)
    else:
        data.update(delete=True)
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        other='Bearer '+server.login(c,A,PASSWORD)['token']
        payload=dict(requestId=uuid4().hex,base=before['revision'],data=data)
        server.route(c,'POST',MEALS,other,payload)
        server.route(c,'POST','/v1/logout',other,{})
    after=identity(db,A)
    meals=[] if mode=='deleted' else [dict(row,**data)]
    assert after==dict(before,revision=before['revision']+1,meals=meals)
    return after


def no_replay(events):
    for e in events:
        assert e['path']!=TRIAL, 'preview without consent'
        assert not e['path'].startswith('/v2/me/requests/'), 'replaying expired operation'
        if e['method']!='GET':
            assert e['method']=='POST' and e['path'] in (
                '/v1/login','/v1/logout','/v2/selection','/v2/directory','/v2/selection/inspect'
            ), 'unexpected automatic write'


def denied(events,path):
    assert path in (TRIAL,MEALS)
    attempted=[e for e in events if e['path']==TRIAL or e['path'].startswith('/v2/me/')]
    assert attempted==[dict(method='POST',path=path,status=401,auth=True)]


class AfterCommit:
    """The ledger commits once, then the token expires before the next read."""
    def __init__(self,db,mode):
        assert mode in AFTER
        self.db,self.mode,self.committed=db,mode,False

    def __call__(self,app,env,start):
        if env['PATH_INFO']!=MEALS or env['REQUEST_METHOD']!='POST':
            return app(env,start)
        assert not self.committed
        status=[]
        raw=b''.join(app(env,lambda code,headers:status.append((code,headers))))
        (code,headers),=status
        assert code.startswith('200 ') and len(identity(self.db,A)['meals'])==1
        self.committed=True
        expire(self.db)
        if self.mode=='receipt401':
            raw=b'{'
        start(code,[(k,str(len(raw)) if k.lower()=='content-length' else v) for k,v in headers])
        return [raw]


def after_denied(events,key,mode):
    assert mode in AFTER
    denied_path=RECEIPTS+key if mode=='receipt401' else '/v2/me'
    assert events==[dict(method='POST',path=MEALS,auth=True,status=200),
                    dict(method='GET',path=denied_path,auth=True,status=401)]


def only_lookup(events,key):
    rows=[e for e in events if e['path']!='/v2/bootstrap']
    assert rows==[dict(method='GET',path=RECEIPTS+key,auth=True,status=200),
                  dict(method='GET',path='/v2/me',auth=True,status=200)]


def saved(before,after,mode):
    assert mode in RESTORE
    expected=MANUAL if mode in HAND else BOUND
    meal,=after['meals']
    assert after==dict(before,meals=[meal],revision=before['revision']+1)
    assert {k:meal.get(k) for k in expected}==expected, 'recovered values differ'
    if mode=='edit':
        old,=before['meals']
        assert meal==dict(old,**expected)
    else:
        assert not before['meals'] and meal['id']


def selected(nodes,label):
    # Android exposes selection on either the label or its option container.
    # Some Compose roles report the active option as checked instead of selected.
    return any(target['selected']=='true' or target.get('checked')=='true'
               for n in nodes if n['text']==label for target in parents(nodes,n))

def tap(ui,*labels):
    for label in labels:
        node=find(ui,label)
        deadline=time.monotonic()+8
        while True:
            time.sleep(.1)
            next_node=find(ui,label)
            if node['bounds']==next_node['bounds']:
                break
            if time.monotonic()>deadline:
                raise AssertionError('control still moving')
            node=next_node
        findtap(ui,label)


def field(ui,label,value):
    node=find(ui,label)
    fields=[n for n in ui.nodes() if n['editable']=='true']
    assert fields
    index=min(range(len(fields)),key=lambda i:abs(bounds(fields[i])[1]-bounds(node)[1]))
    ui.field(index,value)
    editable(ui,value)


def editable(ui,value):
    find(ui,value)
    assert any(n['editable']=='true' and n['text']==value for n in ui.nodes()), 'missing draft field'


def option(ui,label,enter):
    if enter:
        tap(ui,label)
    find(ui,label)
    assert selected(ui.nodes(),label), 'missing or unselected choice: '+label


def form(ui,mode,rec,*,enter):
    manual=mode in HAND
    expected=MANUAL if manual else BOUND
    heading='编辑记录' if mode in EDIT else '手填记餐' if manual else '确认吃过'
    find(ui,heading)
    if manual:
        for label,value in INPUTS:
            if enter:
                field(ui,label,value)
            else:
                editable(ui,value)
        option(ui,MANUAL['period'],enter)
        rec.shot('manual')
        option(ui,MANUAL['category'],enter)
    else:
        find(ui,NAME)
        find(ui,'一食堂 · 03 号窗口 · 份 · ¥10')
    option(ui,expected['rating'],enter)
    option(ui,expected['note'],enter)
    if enter:
        field(ui,'补充备注（可选）',expected['comment'])
    else:
        editable(ui,expected['comment'])
    option(ui,expected['action'],enter)
    rec.shot('feedback')


def open_form(ui,db,mode):
    if mode in EDIT:
        tap(ui,'记录',OLD_NAME,'编辑记录')
    elif mode in HAND:
        tap(ui,'记录','手填记餐')
    else:
        choose(ui,db,A)
        tap(ui,PREVIEW)


def prepare_submit(ui,mode):
    if mode in SIMULATE:
        return '试算推荐变化',TRIAL
    if mode in HAND:
        tap(ui,'预览就餐记录')
        ui.wait('核对这餐',12,True)
        find(ui,MANUAL['name'])
        return '确认保存',MEALS
    return '保存这餐',MEALS


def interrupt(ui,db,mode,rec):
    open_form(ui,db,mode)
    before=identity(db,A)
    start=len(requests)
    form(ui,mode,rec,enter=True)
    action,path=prepare_submit(ui,mode)
    no_replay(requests[start:])
    expire(db)
    start=len(requests)
    tap(ui,action)
    ui.wait('登录食间',22,True)
    ui.wait(LOGIN,12,True)
    settled(ui)
    # Film only the empty expired-session prompt, stopping before credential entry.
    assert all(n['text'] not in (A,B,PASSWORD) for n in ui.nodes())
    rec.shot('expired')
    denied(requests[start:],path)
    assert identity(db,A)==before
    if mode=='cancel':
        tap(ui,'返回')
        ui.wait('游客访问',15,True)
        rec.shot('cancelled')
    return before


def reauthenticate(ui,mode):
    if mode=='cancel':
        ui.tap('登录',True)
    ui.wait('登录食间',12,True)
    ui.field(0,B if mode=='switch' else A)
    ui.field(1,PASSWORD)
    ui.tap('登录',True)
    expect=UNCERTAIN if mode in AFTER else RESTORED if mode in RESTORE else (
        '本餐条件' if mode in ('cancel','switch') else INVALID)
    ui.wait(expect,25,True)
    settled(ui)
    assert all(n['text']!='登录食间' for n in ui.nodes())


def restore(ui,db,mode,rec,before,start):
    find(ui,RESTORED)
    assert all(n['text'] not in ('核对这餐','云端试算 · 尚未保存','已记录') for n in ui.nodes())
    rec.shot('resume')
    form(ui,mode,rec,enter=False)
    no_replay(requests[start:])
    assert identity(db,A)==before
    start=len(requests)
    action,path=prepare_submit(ui,mode)
    if path==TRIAL:
        tap(ui,action)
        ui.wait('云端试算 · 尚未保存',18,True)
        assert identity(db,A)==before
        trial,=[e for e in requests[start:] if e['path']==TRIAL]
        assert trial==dict(path=TRIAL,method='POST',status=200,auth=True)
        rec.shot('explicit-preview')
        action='确认保存'
    assert identity(db,A)==before
    assert not any(e['path']==MEALS for e in requests[start:])
    start=len(requests)
    tap(ui,action)
    ui.wait('已更新记录' if mode=='edit' else '已记入就餐记录',20,True)
    if mode not in HAND:
        ui.wait('已记录',12,True)
    settled(ui)
    posted=[e for e in requests[start:] if e['path'].startswith('/v2/me/') and e['method']=='POST']
    assert posted==[dict(method='POST',path=MEALS,status=200,auth=True)]
    saved(before,identity(db,A),mode)
    rec.shot('saved')


def check_absent(ui):
    forbidden={RESTORED,MANUAL['name'],FEEDBACK['comment'],'保存这餐','试算推荐变化',
               '确认保存','预览就餐记录','记餐并反馈','本餐已选','云端试算 · 尚未保存'}
    assert not any(n['text'] in forbidden for n in ui.nodes()), 'draft survived cancellation or invalidation'


def discarded(ui,db,mode,rec):
    check_absent(ui)
    if mode in ('cancel','switch'):
        find(ui,'本餐条件')
        rec.shot('home')
    else:
        find(ui,INVALID)
        rec.shot('invalid')
    tap(ui,'记录')
    find(ui,'用餐记录')
    if mode=='changed':
        find(ui,OTHER_NAME)
        find(ui,'¥9.2')
    else:
        find(ui,'近 7 天 · 0 餐')
    check_absent(ui)
    rec.shot('ledger')
    if mode in ('cancel','switch'):
        tap(ui,'手填记餐')
        find(ui,'粘贴菜名')
        assert all(n['text'] not in (MANUAL['name'],MANUAL['location'],MANUAL['spec'],'8.75')
                   for n in ui.nodes() if n['editable']=='true')
        find(ui,'补充备注（可选）')
        assert all(n['text']!=FEEDBACK['comment'] for n in ui.nodes())
        assert not selected(ui.nodes(),MANUAL['note'])
        rec.shot('empty-form')


def post_commit(ui,out,db,proxy,mode):
    with Recording(ui.serial,out,'recovery-'+mode+'-before',ui=ui) as rec:
        open_form(ui,db,mode)
        before=identity(db,A)
        form(ui,mode,rec,enter=True)
        assert proxy.inject is None
        hook=AfterCommit(db,mode)
        proxy.inject=hook
        try:
            start=len(requests)
            tap(ui,'保存这餐')
            ui.wait('登录食间',22,True)
            ui.wait(LOGIN,12,True)
            settled(ui)
            assert hook.committed
            assert all(n['text'] not in (A,B,PASSWORD) for n in ui.nodes())
            rec.shot('expired')
            actual=identity(db,A)
            saved(before,actual,'save')
            key=receipt_key(db,A,actual['revision'])
            after_denied(requests[start:],key,mode)
        finally:
            proxy.inject=None
    start=len(requests)
    reauthenticate(ui,mode)
    with Recording(ui.serial,out,'recovery-'+mode+'-after',ui=ui) as rec:
        find(ui,'核对并重试')
        assert all(n['text'] not in (RESTORED,'保存这餐','已记录','撤销记餐') for n in ui.nodes())
        rec.shot('uncertain')
        no_replay(requests[start:])
        assert identity(db,A)==actual
        start=len(requests)
        tap(ui,'核对并重试')
        receipt_page(ui)
        only_lookup(requests[start:],key)
        assert identity(db,A)==actual
        rec.shot('verified')
    return dict(expiredRequest='receipt' if mode=='receipt401' else 'snapshot',status=401,
                restored=False,automaticWrites=0,explicitWrites=1,actorMeals=1,
                originalIdLookup=True,otherUnchanged=True)


def scenario(ui,out,mode):
    assert mode in CASES
    guard(ui.serial,ui.avd)
    with sandbox([ui.serial]) as (db,url,proxy,clock):
        isolated(url)
        if mode in EDIT:
            seed_manual(db)
        other=identity(db,B)
        launch(ui)
        login(ui,A)
        if mode in AFTER:
            result=post_commit(ui,out,db,proxy,mode)
            assert identity(db,B)==other
            return result
        with Recording(ui.serial,out,'recovery-'+mode+'-before',ui=ui) as rec:
            before=interrupt(ui,db,mode,rec)
        if mode in ('changed','deleted'):
            before=other_edit(db,mode)
        if mode in ('sold','expired'):
            invalidate(db,clock,mode)
        start=len(requests)
        reauthenticate(ui,mode)
        no_replay(requests[start:])
        assert identity(db,A)==before and identity(db,B)==other
        with Recording(ui.serial,out,'recovery-'+mode+'-after',ui=ui) as rec:
            if mode in RESTORE:
                restore(ui,db,mode,rec,before,start)
            else:
                discarded(ui,db,mode,rec)
                no_replay(requests[start:])
                assert identity(db,A)==before
        assert identity(db,B)==other
        return dict(expiredRequest='preview' if mode in SIMULATE else 'save',status=401,
                    restored=mode in RESTORE,automaticWrites=0,explicitWrites=int(mode in RESTORE),
                    actorMeals=len(identity(db,A)['meals']),otherUnchanged=True)


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('assertions and new private evidence directory required')
    digest=check_apk(APK,CERT)
    out.mkdir(exist_ok=False,parents=True)
    report=dict(status='INCOMPLETE',formalRound=False,visualReview='REQUIRED',
                stage='setup',apkSha256=digest,cases={})
    dest=out/'tests'/'recovery.json'
    save(dest,report)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as (serial,):
            owner=avd_name(serial)
            guard(serial,owner)
            assert read_screen(serial)==PRIMARY
            adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
            adb(serial,'shell','svc','wifi','disable')
            adb(serial,'shell','svc','data','disable')
            guard(serial,owner)
            assert 'Success' in adb(serial,'install',str(APK))
            with UI(serial,out) as ui:
                assert ui.avd==owner and installed(ui,APK)==digest
                for mode in CASES:
                    print('US09',mode,flush=True)
                    report['stage']=mode
                    save(dest,report)
                    report['cases'][mode]=scenario(ui,out,mode)
                    save(dest,report)
                assert installed(ui,APK)==digest
        report.update(status='CAPTURED',stage='capture-complete')
    except BaseException as failure:
        report['failureType']=type(failure).__name__
        raise
    finally:
        save(dest,report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
