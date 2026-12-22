"""S4 Android acceptance on the same cloud API as the S5 candidate."""
from contextlib import closing
from http import HTTPStatus
import json,time
from client_lab import launch,login,find,findtap,requests,PACKAGE,PASSWORD,server,policy,NOON
from device_ui import bounds
from lab import adb
from test_ranking import uid, SCOPE
import catalog_store as store
from storage_ui import offline, identity
from entry_ui import open_tomato
from verify import save

def pref(*args):
    from choices_ui import pref
    return pref(*args)

def swap(*args):
    from choices_ui import swap
    return swap(*args)

def record(*args):
    from journal_ui import record
    return record(*args)

def visible(u):
    return [n['text'] for n in u.nodes() if n['text'] and n['editable']=='false']

def emit(start,status,body):
    raw=json.dumps(body,ensure_ascii=False).encode()
    start(str(status)+' '+HTTPStatus(status).phrase,[('Content-Type','application/json'),('Content-Length',str(len(raw)))])
    return [raw]

def inject(path,status,body):
    def run(app,env,start):
        if env['PATH_INFO']==path:return emit(start,status,body)
        return app(env,start)
    return run

def empty(clients,db,proxy,clock):
    u=clients[0]
    with closing(server.connect(db)) as c:
        config=policy.get(c)
        messages=config['empty']
    result={}
    for code,body,label in [(401,dict(error='invalid_auth'),'公开服务异常'),
                             (200,dict(config,schema_version=90),'需要更新应用')]:
        proxy.inject=inject('/v2/bootstrap',code,body)
        launch(u)
        index=len(requests)
        u.tap('游客访问',True)
        u.wait(label)
        assert len(requests[index:])==1 and '登录食间' not in visible(u)
        result[label]=requests[index]['status']
        u.shot('empty-'+str(code))
    proxy.inject=None
    launch(u)
    with offline(u):
        u.tap('游客访问',True)
        u.wait('无法连接',25)
        assert '本餐条件' not in visible(u)
        u.shot('empty-network')
    clock.return_value=NOON+3600*5
    findtap(u,'重试')
    find(u,messages['pending'],False)
    u.shot('empty-pending')
    assert '番茄滑蛋饭' not in visible(u)
    result['pending']=messages['pending']
    clock.return_value=NOON
    launch(u)
    u.tap('游客访问',True)
    u.wait('本餐条件')
    for label in ['调整条件','12 元','清淡','花生','应用条件','卖完了，换一道']:
        findtap(u,label)
    find(u,messages['filtered'],False)
    u.shot('empty-filtered')
    find(u,'调到 14 元')
    find(u,'12 元 · 仅本餐',False)
    assert not any(r['auth'] for r in requests)
    result['filtered']=dict(message=messages['filtered'],budget=12,suggestion=14,automaticRelaxation=False)
    launch(u)
    u.tap('游客访问',True)
    u.wait('本餐条件')
    for name in ['香菇滑鸡饭',messages['exhausted']]:
        findtap(u,'换一批')
        find(u,name,False)
    u.shot('empty-exhausted')
    result['exhausted']=messages['exhausted']
    launch(u)
    login(u)
    u.tap('我的',True)
    u.wait('studenta')
    with closing(server.connect(db)) as c,c:
        c.execute('UPDATE sessions SET expires=0')
    findtap(u,'刷新')
    u.wait('会话已过期')
    assert 'studenta' not in visible(u)
    u.shot('empty-expired')
    u.back()
    u.wait('游客访问')
    login(u,'studentb')
    u.tap('我的',True)
    u.wait('studentb')
    assert 'studenta' not in visible(u)
    result['expired']='401, visible identity replaced after sign in'
    return result

def screen(u,key):
    time.sleep(.15)
    return u.shot(key).name

def labels(u):
    rows=u.nodes()
    return [dict(text=n['text'],alt=n['content-desc'],bounds=bounds(n),focusable=n['focusable'])
            for n in rows if n['editable']=='false' and n['password']=='false' and (n['text'] or n['content-desc'])]

def matrix_only(clients,db,proxy,clock):
    return {'matrix':matrix(clients[0],db)}

def discovery_only(clients,db,proxy,clock):
    from discover_ui import discover
    return discover(clients,db,proxy,clock)

def auth_target(nodes,mode,viewport):
    # The Text node alone understates the clickable region. Reject a clipped parent too.
    from layout_journey import button
    target=button(nodes,mode)
    assert target,mode+' submission missing'
    left,top,right,bottom=target
    assert viewport[0]<=left<right<=viewport[2] and viewport[1]<=top<bottom<viewport[3],(mode,target,viewport)
    assert min(right-left,bottom-top)>=96,(mode,'target below 48dp',target)
    return target

def auth_keyboard(u,shell,prefix,width,mode):
    from device_record import content_rect
    start=len(requests)
    u.tap(mode,True)
    u.wait(mode+'食间')
    u.wait('显示密码')
    seen=dict(auth=labels(u))
    screen(u,prefix+('login' if mode=='登录' else 'register'))
    field=next(n for n in u.nodes() if n['editable']=='true')
    x,y,r,b=bounds(field)
    u.tap_xy((x+r)//2,(y+b)//2)
    time.sleep(.65)
    assert 'mInputShown=true' in shell('dumpsys','input_method')
    assert any(n['editable']=='true' and n['focused']=='true' for n in u.nodes())
    shell('input','keyevent','KEYCODE_TAB')
    time.sleep(.75)
    assert any(n['password']=='true' and n['focused']=='true' for n in u.nodes())
    screen(u,prefix+'keyboard')
    seen['keyboard']=True
    nodes=u.nodes()
    password=seen['focusedPasswordBounds']=bounds(next(n for n in nodes if n['password']=='true' and n['focused']=='true'))
    assert seen['focusedPasswordBounds'][3]<1688-96
    assert 'mInputShown=true' in shell('dumpsys','input_method')
    viewport=seen['imeViewport']=content_rect(shell('dumpsys','window','displays'),width*2,1688)
    assert viewport[1]<=password[1]<password[3]<=viewport[3]<1688-96, (password,viewport)
    # First frame must already expose the entire button, before any manual swipe.
    submit=seen['submitBounds']=auth_target(nodes,mode,viewport)
    assert password[3]<=submit[1]
    # Drag within the form, never across the keyboard or a system bar.
    switch='没有账号，去注册' if mode=='登录' else '已有账号，去登录'
    y=(password[3]+submit[1])//2
    u.swipe(width,y,width,viewport[1]+(y-viewport[1])//3)
    time.sleep(.65)
    screen(u,prefix+'keyboard-scroll')
    assert 'mInputShown=true' in shell('dumpsys','input_method')
    nodes=u.nodes()
    assert any(n['password']=='true' and n['focused']=='true' for n in nodes)
    seen['switchBounds']=auth_target(nodes,switch,viewport)
    seen['scrolledSubmitBounds']=auth_target(nodes,mode,viewport)
    assert seen['scrolledSubmitBounds'][3]<=seen['switchBounds'][1]
    shell('input','keyevent','KEYCODE_BACK')
    time.sleep(.6)
    assert 'mInputShown=true' not in shell('dumpsys','input_method')
    u.wait(mode+'食间')
    full=seen['restoredSubmitBounds']=auth_target(u.nodes(),mode,[0,0,width*2,1688-96])
    for rect in (submit,seen['scrolledSubmitBounds']):
        assert (rect[2]-rect[0],rect[3]-rect[1])==(full[2]-full[0],full[3]-full[1]),(mode,rect,full)
    screen(u,prefix+'keyboard-closed')
    u.back()
    u.wait('游客访问',exact=True)
    assert not any(r['path'] in ('/v1/login','/v1/register') for r in requests[start:])
    seen['returnedToWelcome']=True
    return seen

def matrix(u,db):
    serial=u.serial
    def shell(*args):
        return adb(serial,'shell',*args)
    rows=[]
    long='番茄滑蛋饭配新鲜时蔬和菌菇汤（小份，含独立酱汁）'
    def rename(value):
        with closing(server.connect(db)) as c,c:
            c.execute('UPDATE menu_dishes SET name=? WHERE id=(SELECT dish_id FROM menu_offers WHERE id=?)',(value,uid(1)))
            c.execute('UPDATE menu_offers SET revision=? WHERE id=?',(store.bump(c),uid(1)))
    rename(long)
    shell('settings','put','secure','show_ime_with_hard_keyboard','1')
    try:
        for width in (390,320,600):
            shell('wm','size',str(width*2)+'x1688')
            for scale in ('1.0','1.3','2.0'):
                shell('settings','put','system','font_scale',scale)
                shell('am','force-stop',PACKAGE)
                time.sleep(.6)
                assert shell('settings','get','system','font_scale')==scale
                assert str(width*2)+'x1688' in shell('wm','size')
                assert '320' in shell('wm','density')
                prefix='ui-'+str(width)+'-'+scale+'-'
                print(prefix,flush=True)
                launch(u)
                buttons=[u.wait(x,exact=True) for x in ['登录','注册','游客访问']]
                rects=[bounds(x) for x in buttons]
                assert rects[0][1]>0 and rects[0][3]<rects[1][1]<rects[1][3]<rects[2][1]<rects[2][3]<1688
                focus=u.focus('登录')
                assert focus
                seen=dict(width=width,scale=scale,entry=labels(u),focus=focus)
                screen(u,prefix+'welcome')
                seen.update(auth_keyboard(u,shell,prefix,width,'登录'))
                seen['registration']=auth_keyboard(u,shell,prefix+'signup-',width,'注册')
                findtap(u,'游客访问')
                u.wait('本餐条件')
                find(u,long,False)
                seen['home']=labels(u)
                rects=[bounds(u.wait(x,exact=True)) for x in ['选餐','发现','记录','我的']]
                # The navigation label is the last occurrence when the page also has a title.
                rects=[bounds([n for n in u.nodes() if n['text']==x][-1]) for x in ['选餐','发现','记录','我的']]
                if width==600:assert rects[2][1]<rects[3][1] and rects[3][2]<width
                else:assert rects[2][0]<rects[3][0] and rects[3][1]>1200
                seen['navigation']=rects
                screen(u,prefix+'home')
                before=len(requests)
                u.tap('记录',True)
                u.wait('登录后继续记录')
                screen(u,prefix+'restricted')
                u.back()
                find(u,long,False)
                assert len(requests)==before
                screen(u,prefix+'return')
                rows.append(seen)
                save(u.out/'matrix.json',rows)
    finally:
        shell('settings','put','secure','show_ime_with_hard_keyboard','0')
        shell('settings','put','system','font_scale','1.0')
        shell('wm','size','reset')
        rename('番茄滑蛋饭')
    return len(rows)

def ui(clients,db,proxy,clock):
    from discover_ui import discover
    u=clients[0]
    count=matrix(u,db)
    assert count==9
    result=discover(clients,db,proxy,clock)
    return dict(matrix=count,keyboardFocus='account to password',guestCancel=9,discovery=result,
                confirmed=dashboard(clients,db,proxy,clock))

def _check_dashboard(tab, lines):
    # Plan A puts the isolation badge in the shared brand header.
    notice="演示 · 非在售"
    assert tab in ('选餐','发现','我的','记录') and lines.count(notice)==1
    assert lines.count('导入订单')==int(tab=='记录')
    other=' '.join(line for line in lines if line not in (notice,'导入订单'))
    assert all(word not in other for word in ('备份','本机模式','演示','示例菜单','订单'))

def dashboard(clients,db,proxy,clock):
    u=clients[0]
    from journal_ui import _fixture
    for dish,day,score,feedback in [('清蒸鱼','2026-12-20','喜欢',''),('时蔬拌面','2026-12-21','一般','太油'),('紫菜汤','2026-12-19','','')]:
        _fixture(db,'studenta','meals',name=dish,source='手填',period='午餐',day=day,rating=score,note=feedback)
    assert len(identity(db,'studenta')['meals'])==3
    launch(u)
    login(u)
    for tab in ['选餐','记录','我的','发现']:
        if tab!='选餐':u.tap(tab,True)
        u.wait({'选餐':'午餐吃什么？','记录':'近 7 天 · 3 餐','我的':'studenta','发现':'周边商家'}[tab],15)
        screen(u,'student-'+tab)
        _check_dashboard(tab,visible(u))
        if tab=='记录':
            for entry in ['时蔬拌面','清蒸鱼','紫菜汤']:find(u,entry)
            findtap(u,'口味报表')
            u.wait('吃过 3 餐')
            find(u,'明确喜欢 1 餐')
            find(u,'有反馈 1 餐')
            screen(u,'counting')
        if tab=='我的': assert '审核' not in visible(u)
    # Explicit user copy and paste are separate from adding a meal.
    open_tomato(u)
    findtap(u,'复制菜名')
    u.wait('已复制菜名')
    findtap(u,'记录')
    findtap(u,'手填记餐')
    findtap(u,'粘贴菜名')
    assert any(n['text']=='番茄滑蛋饭' and n['editable']=='true' for n in u.nodes())
    findtap(u,'预览就餐记录')
    u.wait('核对这餐')
    find(u,'番茄滑蛋饭')
    screen(u,'explicit-paste')
    assert len(identity(db,'studenta')['meals'])==3
    launch(u)
    login(u,'reviewer')
    u.tap('我的',True)
    find(u,'审核')
    screen(u,'reviewer')
    return dict(meals=3,likes=1,feedback=1,afterCopyPaste=3)

def fault(*args):
    from fault_ui import fault
    return fault(*args)

def pair(*args):
    from pair_ui import pair
    return pair(*args)
