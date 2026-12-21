"""Only on disposable AVDs and synthetic identities. No device or host network settings changed."""
from contextlib import closing
import io,json,time
from threading import Event
from urllib.parse import parse_qs

from client_lab import launch,login,find,findtap,requests,server,PASSWORD
from journeys import inject,emit,visible,screen
from storage_ui import offline,identity
from test_ranking import uid
from journal_ui import _fixture

def altered(app,env,start,change):
    env['HTTP_ACCEPT_ENCODING']='identity'
    status=[]
    raw=b''.join(app(env,lambda code,headers:status.append(int(code[:3]))))
    assert status==[200]
    payload=json.loads(raw)
    change(payload)
    return emit(start,200,payload)

def empty_directory(app,env,start):
    """A genuinely empty directory requires both projections to be empty."""
    path=env['PATH_INFO']
    if path not in ('/v1/menus','/v2/directory'):
        return app(env,start)
    def clear(data):
        data.update(items=[],total=0)
        if path=='/v2/directory':
            data.update(state='empty',nextCursor='')
    return altered(app,env,start,clear)


def fault(clients,db,proxy,clock):
    a,b=clients
    report={}
    def count(path,start=0):
        return sum(r['path']==path for r in requests[start:])
    def failure(code):
        assert any(r['status']==code for r in requests),code
    def check(u,label):
        u.wait(label,timeout=22)
        return label
    launch(a)
    launch(b)
    # WSGI executes the real login but its result is held until the user has cancelled and changed identity.
    reached=Event()
    release=Event()
    def hold(app,env,start):
        data=app(env,start)
        if env['PATH_INFO']=='/v1/login' and not reached.is_set():
            reached.set()
            release.wait(timeout=14)
        return data
    proxy.inject=hold
    a.tap('登录',True)
    a.field(0,'studenta');a.field(1,PASSWORD)
    at=len(requests)
    a.tap('登录',True)
    assert reached.wait(6)
    a.tap('返回',True)
    check(a,'游客访问')
    login(a,'studentb')
    a.tap('我的',True)
    check(a,'studentb')
    release.set()
    time.sleep(.8)
    assert count('/v1/login',at)==2
    assert 'studenta' not in visible(a)
    check(a,'studentb')
    screen(a,'fault-late-response')
    report['lateResponse']='cancelled student A login cannot replace later B'
    proxy.inject=inject('/v1/logout',503,dict(error='unavailable'))
    findtap(a,'退出登录')
    check(a,'服务端暂未确认撤销')
    assert 'studentb' not in visible(a)
    screen(a,'fault-logout')
    report['FAULT-01']='503 on logout, memory cleared without claiming revocation'
    proxy.inject=None
    a.tap('游客访问',True)
    check(a,'本餐条件')
    # Public failure never opens the login screen.
    statuses={}
    for code,label in [(400,'请检查输入内容'),(401,'公开服务异常'),(403,'无权执行此操作'),
                       (404,'目标已移除'),(409,'内容已变更'),(413,'内容过大'),(429,'操作过于频繁'),(503,'服务暂不可用')]:
        proxy.inject=inject('/v2/bootstrap',code,dict(error='synthetic_fault'))
        start=len(requests)
        findtap(a,'刷新' if code==400 else '重试')
        statuses[str(code)]=check(a,label)
        assert len(requests[start:])==1 and requests[-1]['status']==code
        assert '登录食间' not in visible(a) and '番茄滑蛋饭' not in visible(a)
        screen(a,'fault-'+str(code))
    report['statuses']=statuses
    calls=[]
    def transient(app,env,start):
        if env['PATH_INFO']=='/v2/bootstrap':
            calls.append(1)
            if len(calls)<3:
                start('200 OK',[('Content-Type','application/json'),('Content-Length','777')])
                return [b'{']
        return app(env,start)
    proxy.inject=transient
    findtap(a,'重试')
    check(a,'本餐条件')
    assert len(calls)==3
    report['FAULT-04']=dict(interruptedReads=2,successAt=3)
    # Mix the second page with another snapshot, then force bad rows and legal empty pages.
    def mixed(data):
        data['version']='other'
    def invalid(data):
        data['items'][0]['name']=''
    def empty(data):
        data.update(items=[],total=0)
    def bad_rank(data):
        data['items'][0]['campus']='other'
    def visible_fault(path,mutation,offset='0'):
        def run(app,env,start):
            if env['PATH_INFO']==path and parse_qs(env.get('QUERY_STRING','')).get('offset',['0'])==[offset]:
                return altered(app,env,start,mutation)
            return app(env,start)
        return run
    for i,(mut,offset) in enumerate([(mixed,'100'),(invalid,'0'),(empty,'0')]):
        proxy.inject=visible_fault('/v1/menus',mut,offset)
        findtap(a,'发现')
        if i<2:
            check(a,'服务返回的数据有误')
            assert '番茄滑蛋饭' not in visible(a)
            screen(a,'fault-page-'+str(i))
            proxy.inject=None
            findtap(a,'重试')
            check(a,'本餐条件')
        else:
            # Empty menus alongside nonempty cards are a version/ownership error.
            check(a,'菜单已变更，请刷新核对')
            assert '没有符合条件的菜品' not in visible(a)
            screen(a,'fault-inconsistent-directory')
            begin=len(requests)
            proxy.inject=empty_directory
            findtap(a,'重试')
            check(a,'没有符合条件的菜品')
            assert all(count(path,begin)>0 for path in ('/v1/menus','/v2/directory'))
            screen(a,'fault-empty-directory')
            assert '番茄滑蛋饭' not in visible(a)
    proxy.inject=None
    findtap(a,'刷新')
    a.field(0,'豉汁排骨')
    check(a,'豉汁排骨饭')
    report['FAULT-02']='mixed second page rejected, fresh snapshot restored'
    report['FAULT-03']='invalid offer rejected, legal empty list distinguished'
    proxy.inject=visible_fault('/v2/selection',bad_rank)
    findtap(a,'选餐')
    findtap(a,'刷新')
    check(a,'服务返回的数据有误')
    assert '番茄滑蛋饭' not in visible(a)
    report['FAULT-05']='wrong-campus active result rejected'
    proxy.inject=None
    launch(a)
    login(a)
    # Write confirmed in SQLite, response truncated. Android must request the receipt before indicating success.
    path='/v2/me/marks'
    def lost(app,env,start):
        data=app(env,start)
        return [b'{'] if env['PATH_INFO']==path else data
    proxy.inject=lost
    findtap(a,'收藏')
    start=len(requests)
    findtap(a,'确认收藏')
    check(a,'已收藏')
    writes=requests[start:]
    assert count(path,start)==1 and writes[0]['path']==path and writes[0]['status']==200
    assert writes[1]['path'].startswith('/v2/me/requests/') and writes[1]['status']==200
    assert identity(db,'studenta')['favorites']==[uid(1)]
    screen(a,'fault-receipt')
    report['postCommitLoss']=dict(writes=1,receipt=writes[1]['status'])
    # Real disconnection, followed by a retry on the original request ID.
    proxy.inject=None
    findtap(a,'番茄滑蛋饭 · 已收藏')
    check(a,'确认取消收藏')
    start=len(requests)
    with offline(a):
        findtap(a,'确认取消收藏')
        check(a,'未确认保存结果')
        assert '已取消收藏' not in visible(a)
        assert identity(db,'studenta')['favorites']==[uid(1)] and not requests[start:]
        screen(a,'fault-offline-write')
    findtap(a,'核对并重试')
    check(a,'已取消收藏')
    retry=requests[start:]
    assert retry[0]['path'].startswith('/v2/me/requests/') and retry[0]['status']==404
    assert count(path,start)==1 and retry[1]['path']==path and retry[1]['status']==200
    assert identity(db,'studenta')['favorites']==[]
    with closing(server.connect(db)) as c:
        assert c.execute('SELECT COUNT(*) FROM ledger_requests WHERE request_id=?',(retry[0]['path'].split('/')[-1],)).fetchone()[0]==1
    report['offline']=dict(beforeRetry='unconfirmed',lookup=404,reusesRequestId=True)
    # Real timeout after commit, with one visible result even on a second tap.
    delayed=Event()
    def delay(app,env,start):
        data=app(env,start)
        if env['PATH_INFO']==path:
            delayed.set()
            time.sleep(11.5)
        return data
    proxy.inject=delay
    findtap(a,'收藏')
    start=len(requests)
    now=time.monotonic()
    a.tap('确认收藏',True)
    assert delayed.wait(5)
    a.tap('确认收藏',True)
    check(a,'已收藏')
    elapsed=time.monotonic()-now
    assert elapsed>=9.5 and count(path,start)==1
    assert requests[start+1]['path'].startswith('/v2/me/requests/') and requests[start+1]['status']==200
    report['timeout']=dict(seconds=round(elapsed,1),writes=1,lookup=200)
    proxy.inject=None
    # Both clients read the same row. B edits at its old version after A has deleted it.
    _fixture(db,'studenta','meals',name='同一餐',source='手填',day='2026-12-21',period='午餐')
    findtap(a,'刷新')
    login(b)
    for u in (a,b):
        findtap(u,'记录');findtap(u,'同一餐')
    findtap(b,'编辑记录')
    b.field(0,'修改后的餐')
    findtap(b,'预览就餐记录')
    check(b,'核对这餐')
    findtap(a,'删除记录')
    findtap(a,'确认删除')
    check(a,'已删除记录')
    assert not identity(db,'studenta')['meals']
    start=len(requests)
    findtap(b,'确认保存')
    check(b,'内容已变更')
    assert any(r['path']=='/v2/me/meals' and r['status']==409 for r in requests[start:])
    assert any(r['path']=='/v2/me' and r['status']==200 for r in requests[start:])
    assert not identity(db,'studenta')['meals']
    assert '修改后的餐' not in visible(b) and '同一餐' not in visible(b)
    screen(b,'fault-stale-edit')
    report['concurrent']=dict(staleStatus=409,visibleAfterDelete=0,reloaded=True)
    # Real expiry, not a scripted response.
    with closing(server.connect(db)) as c,c:
        c.execute('UPDATE sessions SET expires=0')
    findtap(b,'刷新')
    check(b,'会话已过期')
    b.field(0,'studentb');b.field(1,PASSWORD)
    findtap(b,'登录')
    check(b,'本餐条件')
    findtap(b,'我的')
    check(b,'studentb')
    assert '已收藏' not in visible(b)
    b.back()
    check(b,'本餐条件')
    assert 'studenta' not in visible(b) and '同一餐' not in visible(b)
    report['expired']=dict(nextIdentity='studentb',oldIdentityVisible=False)
    for status in (400,401,403,404,409,413,429,503):failure(status)
    return report
