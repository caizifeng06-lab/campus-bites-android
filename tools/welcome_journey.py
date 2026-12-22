"""US27, US06, #49. Isolated demo sign-up on a clean 1440x3200 lab AVD.

Run python tools/round_capture.py <private-root>/P0/R01 welcome in the pinned
checkout. Direct invocation takes a new private output folder. Never capture
the account tab, forms, keyboard or transitions in or out of them.
"""
import argparse
from contextlib import contextmanager
from pathlib import Path
import secrets
import time

from client_lab import APK, CERT, PACKAGE, PASSWORD, find, launch, login, requests, sandbox, settled
from device_record import Recording
from device_ui import UI, bounds
from entry_ui import _guard, _submit, _wait_call, _welcome
from frame_check import visible_pair
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import CTA, button, guard, measure, parents
from pilot_journey import (BADGE, HERO, LOCATION, NOON, SCOPE, SECOND, SELECT, Trace, checked,
                           credit, menu, photo_status)
from receipt_journey import QUICK, quick_center, tap
from storage_ui import identity, installed
from supply_journey import check_apk
from verify import ROOT, isolated, save


TITLE = '先认识一下你的口味'
SAVE = '按我的口味选餐'
SKIP = '跳过'
CHOSEN = ('12 元','清淡','完全不吃辣')
INTRO = (TITLE,SKIP,'平时在哪吃','每餐最多花多少','偏爱的口味','可多选，未选的口味保持未知。',
         '吃辣习惯','一定要避开的食材','选择忌口',SAVE,*CHOSEN)
PUBLIC_READ = {SELECT,SELECT+'/inspect','/v2/directory'}


def new_name():
    return 'welcome_'+secrets.token_hex(5)


def public_page(nodes):
    """Reject both identity screens and anonymous credential forms. Never log the UI tree."""
    if not nodes:
        raise Blocked('missing foreground')
    for node in nodes:
        text = ' '.join(node.get(k,'') for k in ('text','content-desc','hint')).lower()
        if (node.get('editable')=='true' or node.get('password')=='true'
                or any(s in text for s in ('welcome_','studenta','studentb','reviewer',PASSWORD,
                                           '登录食间','注册食间','退出登录','账号','密码'))):
            raise Blocked('private page cannot be captured')


def check_guest(events):
    assert any(e['path']==SELECT and e['method']=='POST' for e in events)
    for e in events:
        assert e['status']==200 and not e['auth']
        if e['method']=='POST':
            assert e['path'] in PUBLIC_READ
        else:
            assert e['method']=='GET' and (e['path'] in ('/v2/bootstrap','/v1/menus')
                                            or e['path'].startswith('/v2/media/'))


def check_save(events):
    changes = [e for e in events if e['method']!='GET' and e['path'] not in PUBLIC_READ]
    assert len(changes)==1
    event = changes[0]
    assert event['path']=='/v2/me/profile' and event['method']=='POST' and event['auth'] and event['status']==200
    assert any(e['path']==SELECT and e['method']=='POST' and e['auth'] and e['status']==200 for e in events)


def account(data,user,state):
    """Server projection includes default flags, raw ledger may omit those fields."""
    assert data['user']==user and data['role']=='student' and data['uid']
    assert data['revision']==int(bool(state))
    assert all(data[k]==[] for k in ('favorites','blocked','meals','history'))
    expected = dict(onboardingState=state,campus='',place='',budget=None,likes=[],avoids=[],
                    spice='',strictNoSpice=False)
    if state=='completed':
        expected.update(budget=12,likes=['清淡'],strictNoSpice=True)
    assert data['profile']==expected


def rank(page,completed):
    rows = checked(page)
    assert len(rows)==3
    effective = page['effective']
    source = 'profile' if completed else 'default'
    assert effective['budgetSource']==source and effective['budget']==(12 if completed else 15)
    assert effective['strictSource']==source and effective['strict'] is completed
    assert effective['profileLikes']==(['清淡'] if completed else [])
    assert effective['profileSpice']=='' and not effective['light']
    assert not effective['place'] and not effective['avoids'] and not effective['profileAvoids']
    first = rows[0]
    # The original demo had no ratings (version 1). In the populated demo every
    # lunch option carries exactly the same public adjustment. Removing it must
    # preserve each rank, and the original personal signals must match exactly.
    rating = []
    if page['rating_version'] > 1:
        for pos,row in enumerate(rows,1):
            factor = dict(key='offerRating',source='reviews',points=-0.01,
                          label='菜品口碑低于同校平均',withoutRank=pos,promoted=False)
            assert [x for x in row['factors'] if x['key']=='offerRating']==[factor]
            if pos==1:
                rating.append(factor)
    assert first['media'] and first['rank']==1
    assert first['place']+' · '+first['stall']==LOCATION and first['spec']=='单份'
    if completed:
        assert page['total']==5 and first['name']==SECOND and first['priceCents']==950
        assert first['shortReason']=='偏好清淡，因此排到前面 · 比预算少 2.5 元'
        assert first['factors']==[dict(key='like:清淡',label='偏好清淡',source='profile',
                                       points=3,withoutRank=2,promoted=True)]+rating
    else:
        assert page['total']==23 and first['name']==HERO and first['priceCents']==900
        assert first['factors']==rating and first['shortReason']=='23 道中价格最低 · 比预算少 6 元'
    return first


def summary(page,completed):
    first = rank(page,completed)
    scope = page['effective']
    return dict(dish=first['name'],priceCents=first['priceCents'],reason=first['shortReason'],
                credit=credit(first),eligible=page['total'],budget=scope['budget'],
                budgetSource=scope['budgetSource'],strictSource=scope['strictSource'],
                factors=first['factors'],versions={k:page[k] for k in
                ('catalog_version','media_version','config_version','rating_version')})


def view(ui,*labels):
    rows = ui.nodes()
    public_page(rows)
    texts = {n['text'] for n in rows}
    assert set(labels)<=texts, 'expected labels not on one screen: '+str(sorted(set(labels)-texts))
    return rows


def regions(ui,labels):
    rows = view(ui,*labels)
    return [bounds(next(n for n in rows if n['text']==label)) for label in labels]


def frame(ui):
    guard(ui.serial,ui.avd)
    public_page(ui.nodes())
    return adb(ui.serial,'exec-out','screencap','-p',raw=True)


def require_motion(info):
    """Every clip needs encoded movement and two different views separated by a tap."""
    video=info['video']
    if info['status']!='CAPTURED' or not video or any(v['frames']<2 for v in video):
        raise Blocked('missing, interrupted or single-frame welcome video')
    shots=info['screens']
    taps=info['actions']['tap']
    if not any(0<=a['actions']['tap']<b['actions']['tap']<=taps and a['sha256']!=b['sha256']
               for a,b in zip(shots,shots[1:])):
        raise Blocked('missing visible welcome interaction and result')


@contextmanager
def clip(ui,out,key,*labels):
    # Wait out the transition. Before starting the recorder require matching
    # static public labels on two rendered, in-memory frames.
    settled(ui)
    time.sleep(.5)
    before = regions(ui,labels)
    first = frame(ui)
    time.sleep(.25)
    second = frame(ui)
    if regions(ui,labels)!=before or not visible_pair(first,second,before):
        raise Blocked('public screen not stable before recording')
    public_page(ui.nodes())
    with Recording(ui.serial,out,'welcome-'+key,ui=ui) as rec:
        yield rec
    # Recording finalizes MP4 metadata and action counts in __exit__.
    require_motion(rec.info)


def shot(ui,rec,name,*labels):
    settled(ui)
    before = regions(ui,labels)
    first = frame(ui)
    time.sleep(.25)
    assert regions(ui,labels)==before
    png = rec.shot(name).read_bytes()
    assert regions(ui,labels)==before and visible_pair(first,png,before), 'unrendered evidence: '+name


def controls(rows,labels):
    rects = {}
    for label in labels:
        rect = button(rows,label)
        assert rect, 'unreachable control: '+label
        left,top,right,bottom = rect
        assert min(right-left,bottom-top)>=48*PRIMARY.dpi/160-1, 'clipped control: '+label
        rects[label] = rect
    return rects


def no_reminder(rows):
    assert all(word not in row.get(key,'') for row in rows for key in ('text','content-desc','hint')
               for word in ('不再提醒','常用口味还没填')), 'dismissed reminder returned'


def skipped_entry(rows):
    no_reminder(rows)
    return controls(rows,('补充口味',))['补充口味']


def revisit_empty_profile(ui,rec,db,name):
    before = identity(db,name)
    assert before['profile']['onboardingState']=='skipped'
    start = len(requests)
    taps = ui.actions['tap']
    rect = skipped_entry(view(ui,HERO,'补充口味'))
    ui.tap('补充口味',True)
    ui.wait('常去校区',15,True)
    rows = view(ui,'口味档案','常去校区','常用预算','未指定时使用云端默认预算 15 元。','清淡','12 元')
    for label in ('清淡','12 元'):
        assert not option_active(rows,label), 'unsaved option persisted: '+label
    shot(ui,rec,'profile','口味档案','常去校区')
    ui.tap('返回',True)
    ui.wait('补充口味',10,True)
    skipped_entry(view(ui,HERO,'本餐条件','15 元 · 默认预算'))
    shot(ui,rec,'return','补充口味',HERO)
    # The legacy reminder lives below the alternatives. Inspect that area too.
    for _ in range(8):
        rows = view(ui)
        no_reminder(rows)
        if {'排除昨天','最近记录','刷新'}<={r['text'] for r in rows}:
            break
        ui.scroll()
    else:
        raise AssertionError('could not reach reminder area')
    shot(ui,rec,'footer','排除昨天','最近记录')
    assert identity(db,name)==before and ui.actions['tap']==taps+2
    assert not any(e['path'].startswith('/v2/me') and e['method']!='GET' for e in requests[start:])
    return dict(entryPx=rect,roundTripTaps=2,reminderVisible=False,profileWrites=0)


def option_active(rows,label):
    # A Compose button can expose checked instead of selected. The containing
    # group or a sibling cannot establish the state of this particular choice.
    names = [n for n in rows if n['text']==label]
    assert len(names)==1, 'missing or ambiguous choice: '+label
    for target in parents(rows,names[0]):
        if target['clickable']=='true':
            assert target['enabled']=='true', 'disabled choice: '+label
            assert target.get('selected') in ('false','true')
            assert target.get('checked','false') in ('false','true')
            return target['selected']=='true' or target.get('checked')=='true'
    raise AssertionError('missing clickable choice: '+label)


def intro(ui,selected):
    rows = view(ui,*INTRO)
    for label in CHOSEN:
        assert option_active(rows,label)==selected, 'unexpected onboarding selection: '+label
    return controls(rows,(SKIP,SAVE,*CHOSEN))


def home(ui,rec,page,completed,start):
    item = rank(page,completed)
    ui.wait(credit(item),20,True)
    budget = '12 元 · 常用预算' if completed else '15 元 · 默认预算'
    price = '¥9.5' if completed else '¥9'
    rows = view(ui,'本餐条件',BADGE,item['name'],price,LOCATION,budget,item['shortReason'],'同款参考',CTA)
    assert any(r['text']=='档案 · 完全不吃辣' for r in rows)==completed
    shot(ui,rec,'home',item['name'],'本餐条件')
    assert photo_status([item],requests[start:])==[200]
    geometry = measure(rows,PRIMARY,rec.info['screens'][-1]['content_px'])
    assert geometry['actionVisible'] and geometry['heroPx']
    return dict(summary(page,completed),heroPx=geometry['heroPx'],actionPx=geometry['actionPx'])


def guest(ui,out,trace,report):
    start = len(requests)
    launch(ui)
    _welcome(ui)
    with clip(ui,out,'guest','食间','游客访问') as rec:
        assert len(requests)==start, 'unexpected cold-start request'
        rows = view(ui,'登录','注册','游客访问','隔离演示 · 非实际在售')
        report['entryPx'] = controls(rows,('登录','注册','游客访问'))
        shot(ui,rec,'entry','食间','游客访问')
        ui.tap('游客访问',True)
        ui.wait('本餐条件',20,True)
        settled(ui)
        page = trace.latest(0)
        report['guest'] = home(ui,rec,page,False,start)
        index = len(trace.results)
        ui.tap(CTA,True)
        ui.wait(QUICK,20,True)
        settled(ui)
        confirmed, = checked(trace.latest(index))
        assert confirmed['id']==page['items'][0]['id']
        view(ui,'这餐选好了',HERO,QUICK,'尚未记餐，吃过后再确认。')
        shot(ui,rec,'selected',HERO,'本餐已选')
    # Enter the private gate only after the MP4 has closed.
    count = len(requests)
    ui.tap_xy(*quick_center(ui))
    _guard(ui,'确认吃过',count,cancel_to=QUICK)
    ui.wait(credit(confirmed),15,True)
    with clip(ui,out,'returned',HERO,'本餐已选') as rec:
        view(ui,'这餐选好了',HERO,QUICK,'尚未记餐，吃过后再确认。')
        shot(ui,rec,'restored',HERO,'本餐已选')
        ui.tap('取消选定',True)
        ui.wait('本餐条件',15,True)
        view(ui,HERO,CTA,page['items'][0]['shortReason'])
        shot(ui,rec,'cancelled',HERO,'本餐条件')
    tap(ui,'退出')
    _welcome(ui)
    check_guest(requests[start:])
    assert not trace.snapshots
    report['guest'].update(writes=0,restoredSelection=True,guardRequests=0)


def sign_out(ui):
    start = len(requests)
    tap(ui,'我的','退出登录')
    _welcome(ui)
    ui.wait('已安全退出',15,True)
    assert _wait_call(start,'/v1/logout',200)['auth']


def profile(ui,out,db,trace,completed,report):
    name = new_name()
    state = 'completed' if completed else 'skipped'
    index = len(trace.snapshots)
    start = len(requests)
    ui.tap('注册',True)
    _submit(ui,name,register=True)
    ui.wait(TITLE,25,True)
    assert not _wait_call(start,'/v1/register',200)['auth']
    assert len(trace.snapshots)>index
    before = trace.snapshots[-1]
    account(before,name,'')
    initial = identity(db,name)
    assert initial['revision']==0
    assert not any(e['path'].startswith('/v2/me') and e['method']!='GET' for e in requests[start:])
    # No account tab, registration form or keyboard is allowed in this segment.
    with clip(ui,out,state,TITLE,'平时在哪吃') as rec:
        original = ui.actions.copy()
        rects = intro(ui,False)
        shot(ui,rec,'unknown',TITLE,'平时在哪吃','吃辣习惯')
        change = len(requests)
        for choice in CHOSEN:
            ui.tap(choice,True)
        ui.wait('只推荐明确标注不辣的菜。',10,True)
        intro(ui,True)
        shot(ui,rec,'selected',TITLE,'吃辣习惯')
        assert identity(db,name)==initial and len(requests)==change, 'unsaved choices reached server'
        index,rank_index = len(trace.snapshots),len(trace.results)
        ui.tap(SAVE if completed else SKIP,True)
        ui.wait('本餐条件',20,True)
        settled(ui)
        assert len(trace.snapshots)>index
        after = trace.snapshots[-1]
        account(after,name,state)
        assert after['uid']==before['uid']
        page = trace.latest(rank_index)
        data = home(ui,rec,page,completed,change)
        data.update(introControlPx=rects,revision=after['revision'],profileWrites=1,
                    tapsToHome=ui.actions.get('tap',0)-original.get('tap',0))
        assert data['tapsToHome']==4 and ui.actions.get('swipe',0)==original.get('swipe',0)
        if completed:
            assert not any(n['text']=='补充口味' for n in view(ui))
        else:
            skipped_entry(view(ui))
        ui.tap('为什么',True)
        ui.wait('为什么选这道',15,True)
        if completed:
            view(ui,'档案预算 12 元 · 午餐','只看已核实不辣的菜','口味档案 · 偏好清淡 +3 分',
                 '去掉这项会排第 2','清汤抄手 · ¥9.5')
        else:
            view(ui,'默认预算 15 元 · 午餐','牛肉炒河粉 · ¥9',
                 '这道菜没有额外加减分。同分时先选低价，再按供给编号排序。')
        shot(ui,rec,'source','为什么选这道','收起依据')
        ui.tap('收起依据',True)
        ui.wait('本餐条件',10,True)
        if not completed:
            data['revisit'] = revisit_empty_profile(ui,rec,db,name)
        check_save(requests[change:])
        report[state] = data
    sign_out(ui)
    return name


def cycle_check(initial,projection,page,revision):
    """Compare against pre-edit data, keeping all identity fields in memory."""
    assert initial['revision']==1 and revision in (2,3,4)
    for key in ('user','uid','role','meals','favorites','blocked','history'):
        assert projection[key]==initial[key], 'account or unrelated user data changed'
    assert projection['revision']==revision
    cleared = revision==3
    expected = dict(initial['profile'],budget=18)
    if cleared:
        expected.update(budget=None,likes=[],strictNoSpice=False,onboardingState='skipped')
    assert projection['profile']==expected, 'profile differs from saved edit, clear or undo'
    eff = page['effective']
    source = 'default' if cleared else 'profile'
    assert eff['budgetSource']==eff['strictSource']==source
    assert eff['budget']==(15 if cleared else 18)
    assert eff['strict'] is expected['strictNoSpice']
    assert eff['profileLikes']==expected['likes'] and not eff['profileAvoids']
    return dict(revision=revision,source=source,budget=eff['budget'],strict=eff['strict'])


def revisit_reason(ui,rec,budget):
    """Confirm the saved profile is actually used after a fresh sign-in."""
    start=len(requests)
    ui.tap('为什么',True)
    ui.wait('为什么选这道',15,True)
    view(ui,f'档案预算 {budget} 元 · 午餐','只看已核实不辣的菜','清汤抄手 · ¥9.5',
         '口味档案 · 偏好清淡 +3 分','去掉这项会排第 2')
    shot(ui,rec,'reason','为什么选这道','收起依据')
    ui.tap('收起依据',True)
    ui.wait('本餐条件',15,True)
    view(ui,SECOND,f'{budget} 元 · 常用预算','档案 · 完全不吃辣',CTA)
    shot(ui,rec,'return',SECOND,'本餐条件')
    assert not any(e['path'].startswith('/v2/me') and e['method']!='GET' for e in requests[start:])


def edit_cycle(ui,out,db,trace,name):
    initial = trace.snapshots[-1]
    account(initial,name,'completed')
    results = {}
    def verify(label,revision,action,path):
        count,index,start = len(trace.snapshots),len(trace.results),len(requests)
        action()
        ui.wait('本餐条件',25,True)
        settled(ui)
        assert len(trace.snapshots)>count
        page = trace.latest(index)
        info = cycle_check(initial,trace.snapshots[-1],page,revision)
        assert identity(db,name)['revision']==revision
        changes = [e for e in requests[start:] if e['path'].startswith('/v2/me') and e['method']!='GET']
        assert len(changes)==int(bool(path))
        if path:
            assert changes[0]['path']==path and changes[0]['status']==200 and changes[0]['auth']
        else:
            assert not _wait_call(start,'/v1/login',200)['auth']
        results[label] = info

    edited,default='18 元 · 常用预算','15 元 · 默认预算'
    def result_screen(rec,cleared=False):
        budget=default if cleared else edited
        rows=view(ui,budget,'本餐条件')
        assert any(r['text']=='档案 · 完全不吃辣' for r in rows)==(not cleared)
        if cleared:
            skipped_entry(rows)
        shot(ui,rec,'home','本餐条件',budget)

    # Only the synthetic preset pills are used. No custom field or account tab.
    def edit(rec):
        old=identity(db,name)
        tap(ui,'口味档案')
        ui.wait('常去校区',15,True)
        rows=view(ui,'常用预算','12 元','18 元')
        assert option_active(rows,'12 元') and not option_active(rows,'18 元')
        ui.tap('18 元',True)
        rows=view(ui,'常用预算','12 元','18 元')
        assert option_active(rows,'18 元') and not option_active(rows,'12 元')
        shot(ui,rec,'draft','常用预算','18 元')
        assert identity(db,name)==old
        tap(ui,'保存档案')

    with clip(ui,out,'profile-edit','本餐条件','12 元 · 常用预算') as rec:
        shot(ui,rec,'before','本餐条件','12 元 · 常用预算')
        verify('edit',2,lambda:edit(rec),'/v2/me/profile')
        result_screen(rec)
    with clip(ui,out,'profile-clear','本餐条件',edited) as rec:
        old = identity(db,name)
        before = len(requests)
        shot(ui,rec,'before','本餐条件',edited)
        tap(ui,'口味档案','清除自填档案')
        find(ui,'取消')
        view(ui,'确认清除','取消')
        shot(ui,rec,'prompt','仅清除自填偏好和忌口，保留就餐记录及已确认的反馈。','取消')
        tap(ui,'取消')
        find(ui,'清除自填档案')
        assert not any(r['text']=='确认清除' for r in view(ui,'清除自填档案'))
        shot(ui,rec,'cancelled','长期忌口','清除自填档案')
        assert not any(e['path'].startswith('/v2/me') and e['method']!='GET' for e in requests[before:])
        assert old==identity(db,name)
        verify('clear',3,lambda:tap(ui,'清除自填档案','确认清除'),'/v2/me/profile')
        result_screen(rec,cleared=True)
    with clip(ui,out,'profile-undo','本餐条件',default) as rec:
        shot(ui,rec,'before','本餐条件',default)
        verify('undo',4,lambda:tap(ui,'撤销修改'),'/v2/me/undo')
        result_screen(rec)
    restored=identity(db,name)
    # Login, credential prompts, account tab and logout always stay off tape.
    sign_out(ui)
    verify('login',4,lambda:login(ui,name),None)
    assert results['undo']==results['login']
    with clip(ui,out,'profile-login','本餐条件',edited) as rec:
        result_screen(rec)
        revisit_reason(ui,rec,18)
    assert identity(db,name)==restored
    return dict(states=results,cancelWrites=0)


def exercise(ui,out,db,trace,report):
    def stage(value):
        report['stage'] = value
        save(out/'tests'/'welcome.json',report)
    stage('guest')
    guest(ui,out,trace,report)
    stage('save')
    first = profile(ui,out,db,trace,True,report)
    saved = identity(db,first)
    stage('skip')
    second = profile(ui,out,db,trace,False,report)
    assert second!=first and identity(db,first)==saved
    assert report['guest']['versions']==report['completed']['versions']==report['skipped']['versions']
    stage('returning')
    count,index = len(trace.snapshots),len(trace.results)
    start = len(requests)
    login(ui,first)
    settled(ui)
    assert len(trace.snapshots)>count
    account(trace.snapshots[-1],first,'completed')
    page = trace.latest(index)
    with clip(ui,out,'returning',SECOND,'本餐条件') as rec:
        report['returning'] = home(ui,rec,page,True,start)
        revisit_reason(ui,rec,12)
    assert not any(e['path'].startswith('/v2/me') and e['method']!='GET' for e in requests[start:])
    assert identity(db,first)==saved
    other = identity(db,second)
    stage('edit-clear-undo')
    report['profileCycle'] = edit_cycle(ui,out,db,trace,first)
    assert identity(db,second)==other
    sign_out(ui)
    report['actions'] = dict(ui.actions)
    stage('capture-complete')


def run(out):
    out = out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private folder outside the repository')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    path = out/'tests'/'welcome.json'
    report = dict(status='INCOMPLETE',stage='setup',apkSha256=digest,catalog='demo',
                  visualReview='REQUIRED',field='FIELD_PENDING',scope=SCOPE)
    save(path,report)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as ids:
            serial, = ids
            owner = avd_name(serial)
            guard(serial,owner)
            if serial!='emulator-5582' or read_screen(serial)!=PRIMARY:
                raise Blocked('primary temporary device required')
            adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
            adb(serial,'shell','svc','wifi','disable')
            adb(serial,'shell','svc','data','disable')
            guard(serial,owner)
            if adb(serial,'shell','pm','path',PACKAGE,check=False) or 'Success' not in adb(serial,'install',str(APK)):
                raise Blocked('fresh installation required')
            with sandbox(ids,catalog='demo') as (db,url,proxy,clock), UI(serial,out) as ui:
                guard(serial,owner)
                isolated(url)
                actual = installed(ui,APK)
                assert actual==digest and clock.return_value==NOON
                report['installedSha256'] = {'5582':actual}
                menu(db)
                proxy.inject = Trace()
                try:
                    exercise(ui,out,db,proxy.inject,report)
                finally:
                    proxy.inject = None
        report['status'] = 'CAPTURED'
    except BaseException as exc:
        report['failureType'] = type(exc).__name__
        raise
    finally:
        save(path,report)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
