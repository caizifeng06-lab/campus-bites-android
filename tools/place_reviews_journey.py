"""P0 US25 store reviews on disposable Android clients and local HTTPS.

Run python tools/place_reviews_journey.py <new-private-folder>. The first four
students and a same-name branch are isolated fixtures. The fifth review,
report, appeal, moderation, correction and withdrawal must be Android writes.
Never export HTTP bodies, user identifiers or login screens.
"""
import argparse
from contextlib import closing, contextmanager
from decimal import Decimal, ROUND_HALF_UP
from http.client import HTTPSConnection
from io import BytesIO
import json
from pathlib import Path
import ssl
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from client_lab import APK, CERT, PASSWORD, find, launch, login, requests, sandbox, server, settled
from device_record import Recording
from device_ui import UI
from feedback_journey import safe_view
from lab import PRIMARY, Blocked, adb, devices
from layout_journey import guard
from receipt_journey import A, B, see, tap
from storage_ui import identity, installed
from supply_journey import NAME, TARGET, check_apk, owners
from test_ranking import SCOPE
from verify import ROOT, isolated, save
import welcome_journey as welcome
import catalog_store as store
import policy
import reviews


REVIEWS = '/v2/reviews/'
QUEUE = REVIEWS+'queue?'+urlencode(dict(campus=SCOPE['campus']))
FIRST, SECOND, OUTSIDE = 'reviewer','otherjudge','offcampusjudge'
SEEDS = ('sampleone','sampletwo','samplethree','samplefour')
USERS = (A,B,FIRST,SECOND,OUTSIDE,*SEEDS)
BASE = (5,5,4,4)
LOW, HIGH = BASE+(2,), BASE+(5,)
STORE, BRANCH = '一食堂','隔离东门青菜饭'
COMMENT = '午间排队较久，建议分开取餐'
HIDE = '隔离演练，初查疑有不当表述'
APPEAL = '只描述等候时间，请再次核对原文'
RESTORE = '复核原文未见辱骂，恢复原评'
PENDING = '隔离合成待审样本笨蛋'
TREND_STARS = (3,)*11+(4,)*5+(2,)*5


def payload(revision,**fields):
    return dict(requestId=str(uuid4()),baseRevision=revision,**fields)


def action(key,op):
    return REVIEWS+key+'/'+op


def average(stars):
    if len(stars)>=5:
        return (Decimal(sum(stars))/len(stars)).quantize(Decimal('0.1'),rounding=ROUND_HALF_UP)


def caption(stars):
    if not stars:
        return '暂无评分'
    if len(stars)<5:
        return f'{len(stars)} 人 · 样本少'
    return f'{average(stars)} 分 · {len(stars)} 人'


def verify_summary(row,stars):
    assert row['count']==len(stars)
    assert row['sample']==('充足' if len(stars)>=5 else '样本少' if stars else '暂无评分')
    if len(stars)>=5:
        assert Decimal(str(row['average']))==average(stars)
        assert row['distribution']==[stars.count(s) for s in range(1,6)]
    else:
        assert row['average'] is None and row['distribution']==[]


def public_only(value):
    if isinstance(value,dict):
        assert not value.keys() & {'uid','owner','author','author_uid','authorUid','reviewer','user',
                                   'order','history','mealId','orders','meals','profile','password',
                                   'token','requestId','reporter','privateTags','proof','appeal'}
        for obj in value.values():
            public_only(obj)
    elif isinstance(value,list):
        for obj in value:
            public_only(obj)
    elif isinstance(value,str):
        assert not any(p in value for p in (*USERS,PASSWORD,HIDE,APPEAL,RESTORE,PENDING))


def only_write(events,method=None,path=None):
    writes = [e for e in events if e['method']!='GET' and
              e['path'] not in ('/v1/login','/v2/directory','/v2/selection','/v2/selection/inspect')]
    if method is None:
        assert not writes, 'unexpected write'
        return
    assert len(writes)==1, 'missing or repeated write'
    row = writes[0]
    assert row['auth'] and row['method']==method and row['status']==200 and row['path']==path


def ledgers(db):
    return [identity(db,u) for u in USERS]


def private_pending(api,path,withdrawn=False):
    """A synthetic moderation trigger is never a published star or comment."""
    mine=api.owner(path,'withdrawn' if withdrawn else 'pending')
    if not withdrawn:
        assert mine['comment']==PENDING and mine['stars']==2
    page=api.page(path,(1,))
    peer=api.call(B,path)
    assert peer['summary']==page['summary'] and peer['rating_version']==page['rating_version']
    assert len(peer['items'])==1 and peer['items'][0]['stars']==1
    assert PENDING not in str(peer)
    return page['rating_version']


def check_trend(data):
    s=data['summary']
    verify_summary(s,TREND_STARS)
    assert s['trend']==dict(days=30,recent=2.0,previous=4.0,recentCount=5,previousCount=5)
    assert {(t['kind'],t['name'],t['count'],t['total']) for t in s['tags']}=={
        ('优点','出品稳定',1,21),('不足','出餐慢',1,21)}
    assert len(data['items'])==20 and data['next']


def trend_fixture(db,api,path):
    """After the original lifecycle, use the historical namesake for two time windows.

    Keep today's one author, add 20 new fixture authors via the real review handler.
    Eleven older reviews fill the second page without entering either rolling window.
    """
    api.page(path,(1,))
    now=policy.now()
    with closing(server.connect(db)) as conn,conn:
        conn.execute('BEGIN IMMEDIATE')
        for i,stars in enumerate(TREND_STARS[:-1]):
            name=f'trendfixture{i:02}'
            server.create_user(conn,name,PASSWORD)
            user=conn.execute("SELECT * FROM users WHERE name=?",(name,)).fetchone()
            days={3:62,4:31,2:1}[stars]
            tags={11:['出品稳定'],16:['出餐慢']}.get(i,[])
            with patch.object(policy,'now',return_value=now-days*86400):
                reply=reviews.handle(conn,user,'PUT',path,payload(0,stars=stars,tags=tags),'')
            assert reply['status']=='visible'
    prior=api.call(SEEDS[0],path)['mine']
    assert prior['stars']==1
    api.call(SEEDS[0],path,'PUT',payload(prior['revision'],stars=2))
    page=api.page(path,TREND_STARS)
    check_trend(page)
    return page


def shrink(api,path,previous):
    own=api.call(SEEDS[0],path)['mine']
    assert own['stars']==2
    api.call(SEEDS[0],path,'DELETE',payload(own['revision']))
    api.call(None,path+'?'+urlencode({'cursor':previous['next']}),code=409)
    now=api.page(path,TREND_STARS[:-1])
    assert now['rating_version']>previous['rating_version']
    assert now['summary']['trend'] is None and not now['next'] and len(now['items'])==20
    return now


@contextmanager
def replay_once(proxy,api,path,method):
    """Repeat one synthetic review write over TLS. No credentials or bodies go into evidence."""
    assert path.startswith(REVIEWS+'place/') and method in ('PUT','DELETE') and proxy.inject is None
    bodies = []
    def observe(app,env,start):
        if env['REQUEST_METHOD']==method and env['PATH_INFO']==path:
            raw = env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
            env['wsgi.input'] = BytesIO(raw)
            bodies.append(json.loads(raw))
        return app(env,start)
    proxy.inject = observe
    try:
        yield
    finally:
        proxy.inject = None
    body, = bodies
    assert set(body)<={'requestId','baseRevision','stars','tags','comment'}
    saved = api.call(A,path)
    result = api.call(A,path,method,body)
    assert result['replay'] and result['rating_version']==saved['rating_version']
    assert result['revision']==saved['mine']['revision'] and result['id']==saved['mine']['id']
    assert api.call(A,path)==saved


def fixture(db):
    """Reproduce two real place keys with identical display names in this temporary database."""
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        for student in SEEDS:
            server.create_user(c,student,PASSWORD)
        for actor,campus in ((SECOND,'粤海'),(OUTSIDE,'丽湖')):
            server.create_user(c,actor,PASSWORD,'maintainer',campus)
        primary = next(store.select_items(c,**SCOPE,uid=TARGET))
        assert primary['place']==STORE
        clone = dict(id=str(uuid4()),kind='校内',name=BRANCH,place='隔离东门食堂',stall='19 号窗口',
                     campus=SCOPE['campus'],spec='份',category='饭类',source='隔离历史样本',
                     date=SCOPE['day'],url='',price=None,status='待核实')
        store.insert_offer(c,clone,store.bump(c))
        other = store.keys(clone)[0]
        assert primary['placeId']!=other
        c.execute('UPDATE menu_places SET name=? WHERE id=?',(STORE,other))
        branch = next(store.select_items(c,**SCOPE,uid=clone['id']))
        assert branch['place']==STORE and branch['placeId']==other
        return tuple(REVIEWS+'place/'+key for key in (primary['placeId'],other))


class Probe:
    def __init__(self,url,cert):
        isolated(url)
        self.port = urlsplit(url).port
        self.tls = ssl.create_default_context(cafile=str(cert))
        self.tokens = {}

    def call(self,who,path,method='GET',body=None,code=200):
        headers = {'Content-Type':'application/json'}
        if who:
            if who not in self.tokens:
                assert who in USERS
                self.tokens[who] = self.call(None,'/v1/login','POST',dict(user=who,password=PASSWORD))['token']
            headers['Authorization'] = 'Bearer '+self.tokens[who]
        data = None if body is None else json.dumps(body).encode()
        with closing(HTTPSConnection('127.0.0.1',self.port,context=self.tls,timeout=15)) as c:
            c.request(method,path,data,headers)
            res = c.getresponse()
            assert res.status==code, (method,code,res.status)
            assert res.getheader('Cache-Control')=='no-store'
            return json.loads(res.read())

    def page(self,path,stars,query=''):
        data = self.call(None,path+query)
        public_only(data)
        assert data.get('mine') is None
        target = data['target']
        assert target['kind']=='place' and target['name']==STORE and target['campus']==SCOPE['campus']
        assert target['id']==path.rsplit('/',1)[1]
        code = data['summary']['branchCode']
        assert len(code)>=6 and target['id'].replace('-','').upper().endswith(code)
        assert target['branchHint'].endswith('分店编号 '+code)
        verify_summary(data['summary'],stars)
        assert all(r['status']=='visible' and not r['mine'] and not r['selfReported'] for r in data['items'])
        return data

    def owner(self,path,status):
        own = self.call(A,path)['mine']
        assert own and own['status']==status
        if status=='withdrawn':
            assert own['stars'] is None
        return own

    def seed(self,path,other):
        initial = self.page(path,())
        self.page(other,())
        self.tag = initial['tags'][0]
        for idx,student in enumerate(SEEDS):
            body = payload(0,stars=BASE[idx],tags=[self.tag] if idx==0 else [])
            reply = self.call(student,path,'PUT',body)
            assert reply['status']=='visible' and not reply['replay']
            assert self.call(student,path,'PUT',body)['replay']
            self.page(path,BASE[:idx+1])
        self.call(SEEDS[0],other,'PUT',payload(0,stars=1))
        queued = self.call(SEEDS[1],other,'PUT',payload(0,stars=5,comment=PENDING))
        assert queued['status']=='pending'
        self.page(other,(1,))
        self.call(SEEDS[1],other,'DELETE',payload(queued['revision']))
        self.branch = self.page(other,(1,))['summary']

    def verify(self,path,other,stars):
        data = self.page(path,stars)
        assert self.page(other,(1,))['summary']==self.branch
        directory = self.call(None,'/v2/directory','POST',dict(SCOPE,placeName=STORE,kind='校内'))
        cards = {REVIEWS+'place/'+row['placeId']:row for row in directory['items']}
        assert cards[path]['ratingSummary']==data['summary']
        assert cards[other]['ratingSummary']==self.branch and cards[other]['available']==0
        assert directory['rating_version']==data['rating_version']
        rows = data['items']
        assert len({r['id'] for r in rows})==len(stars)
        assert sorted(r['stars'] for r in rows)==sorted(stars)
        assert [r['comment'] for r in rows if r['comment']]==([COMMENT] if len(stars)==5 else [])
        if len(stars)==5:
            marker, = [tag for tag in data['summary']['tags'] if tag['name']==self.tag]
            assert (marker['count'],marker['total'])==(1,5)
        return data['rating_version']

    def queue(self,actor,key,choice):
        row, = self.call(actor,QUEUE)['items']
        assert row['id']==key and row['comment']==COMMENT and choice in row['actions']
        assert row['target']['name']==STORE and row['target']['kind']=='place'
        if choice=='restore':
            assert row['appeal']==APPEAL
        return row

    def protected(self,path,key,revision):
        self.call(None,path,'PUT',payload(0,stars=2),401)
        self.call(B,QUEUE,code=403)
        self.call(OUTSIDE,QUEUE,code=403)
        self.call(B,action(key,'decide'),'POST',payload(revision,action='hide',reason=HIDE),403)
        self.call(B,path,'PUT',payload(revision,stars=1),409)
        self.call(B,path,'DELETE',payload(revision),409)
        self.call(B,action(key,'report'),'POST',payload(revision,reason='低分'),400)
        self.call(A,action(key,'report'),'POST',payload(revision,reason='隐私'),403)
        other = self.call(B,path)
        assert other.get('mine') is None
        peer, = [r for r in other['items'] if r['id']==key]
        assert not peer['mine'] and peer['canReport']
        self.call(A,path,'PUT',payload(0,stars=1),409)
        pages = []
        cursor = ''
        for _ in range(3):
            query = dict(sort='low',limit=2)
            if cursor:
                query['cursor'] = cursor
            data = self.page(path,LOW,'?'+urlencode(query))
            pages.extend(data['items'])
            cursor = data['next']
            if not cursor:
                break
        assert not cursor and len({r['id'] for r in pages})==5
        assert pages[0]['id']==key and [r['stars'] for r in pages]==sorted(LOW)


def sign_in(ui,who):
    launch(ui)
    login(ui,who)
    settled(ui)


def shot(rec,ui,label):
    safe_view(ui)
    rec.shot(label)


def enter(ui,rec,path,dish,stars):
    tap(ui,'发现')
    ui.wait('周边商家',20,True)
    ui.field(0,dish[:-1])
    ui.wait(dish,20,True)
    see(ui,STORE,'查看店铺口碑，'+caption(stars))
    find(ui,'分店编号 ',exact=False)
    shot(rec,ui,'directory')
    tap(ui,'进店')
    see(ui,'返回发现','查看店铺口碑，'+caption(stars))
    if stars in (LOW,HIGH):
        see(ui,'匿名同学',COMMENT)
    elif not stars:
        find(ui,'还没有人评价')
    else:
        find(ui,'其他人暂时只评了星级')
    shot(rec,ui,'store')
    start = len(requests)
    tap(ui,f'看店评 · 全部 {len(stars)} 条')
    see(ui,'店铺口碑',SCOPE['campus']+' · '+STORE,caption(stars))
    find(ui,'分店编号 ',exact=False)
    find(ui,'窗口 ' if dish==NAME else '目录菜品 ',exact=False)
    assert any(e['path']==path and e['method']=='GET' and e['status']==200 for e in requests[start:])
    shot(rec,ui,'summary')


def refresh(ui,path,stars):
    start = len(requests)
    tap(ui,'刷新评价')
    find(ui,caption(stars))
    assert any(e['path']==path and e['auth'] and e['status']==200 and e['method']=='GET'
               for e in requests[start:]), 'refresh must read the same target from the server'
    only_write(requests[start:])


def distribution(ui,rec,stars,tag):
    find(ui,caption(stars))
    for s in range(5,0,-1):
        find(ui,f'{s} 星 · {stars.count(s)} 人')
    find(ui,tag+' · 1/5')
    shot(rec,ui,'distribution')


def sort_read(ui,path,order,stars,*,member):
    start=len(requests)
    tap(ui,order)
    see(ui,caption(stars),order)
    assert welcome.option_active(ui.nodes(),order), 'review order did not change'
    events=requests[start:]
    only_write(events)
    reads=[e for e in events if e['path'].startswith(REVIEWS)]
    assert reads and all(e['method']=='GET' and e['status']==200 and
                         e['path']==path and e['auth']==member for e in reads), 'wrong review readback'


def text_filter(ui,rec,path,stars,comment=None):
    """Keep sort and text independent, with the unfiltered public denominator."""
    start=len(requests)
    tap(ui,'有文字')
    see(ui,caption(stars),'只看文字，评分统计包含全部公开评价。','有文字')
    assert welcome.option_active(ui.nodes(),'有文字')
    if comment:
        find(ui,comment)
        assert not any(n['text']=='只评了星级' for n in ui.nodes())
        shot(rec,ui,'text-only')
        sort_read(ui,path,'相关',stars,member=True)
        assert welcome.option_active(ui.nodes(),'有文字')
        find(ui,comment)
        assert not any(n['text']=='只评了星级' for n in ui.nodes())
        shot(rec,ui,'related-text')
        tap(ui,'有文字')
        see(ui,'只评了星级',caption(stars),'相关')
        assert welcome.option_active(ui.nodes(),'相关')
    else:
        see(ui,'没有其他人写下短评','清除筛选')
        shot(rec,ui,'text-empty')
        tap(ui,'清除筛选')
        see(ui,'只评了星级',caption(stars),'有文字')
    assert not welcome.option_active(ui.nodes(),'有文字')
    only_write(requests[start:])
    reads=[e for e in requests[start:] if e['path'].startswith(REVIEWS)]
    assert len(reads)==(3 if comment else 2)
    assert all(e['path']==path and e['method']=='GET' and e['auth'] and e['status']==200 for e in reads)


def guest_stars(ui,labels,order):
    # Plan A removes the global exit control from the reading surface. The
    # write action announces the guest gate, which we also exercise below.
    rows=welcome.view(ui,*labels,'写评价')
    values={n.get(k,'') for n in rows for k in ('text','content-desc')}
    assert '游客，登录后写评价' in values or '退出' in values, 'missing guest indicator'
    assert caption(BASE) in values, 'changed public rating count'
    assert welcome.option_active(rows,order)
    possible={f'{s} 星' for s in range(1,6)}
    stars=sorted(n['text'] for n in rows if n['text'] in possible)
    assert stars==sorted(f'{s} 星' for s in BASE), 'changed guest star list'


def cancel_login(ui,out,key,path,start,*labels):
    """Keep both transitions off camera. Verify the same guest and four public rows."""
    guest_stars(ui,labels,'近期')
    tap(ui,'写评价')
    ui.wait('登录食间',15)
    tap(ui,'返回')
    see(ui,*labels,caption(BASE),'写评价')
    guest_stars(ui,labels,'近期')
    only_write(requests[start:])
    assert not any(e['auth'] or e['path']=='/v1/login' for e in requests[start:])
    # The same guest gate and same-name branch/specification must remain visible.
    regions=welcome.regions(ui,labels)
    first,second=welcome.frame(ui),welcome.frame(ui)
    if welcome.regions(ui,labels)!=regions or not welcome.visible_pair(first,second,regions):
        raise Blocked('unstable public review after login cancellation')
    guest_stars(ui,labels,'近期')
    with Recording(ui.serial,out,key,ui=ui) as rec:
        shot(rec,ui,'returned')
        for order,label in (('低分','low'),('近期','recent')):
            sort_read(ui,path,order,BASE,member=False)
            guest_stars(ui,labels,order)
            shot(rec,ui,label)
    only_write(requests[start:])
    assert not any(e['auth'] or e['path']=='/v1/login' for e in requests[start:])


def guest(ui,out,path,other):
    launch(ui)
    tap(ui,'游客访问')
    ui.wait('本餐条件',20)
    start = len(requests)
    with Recording(ui.serial,out,'store-guest-twin',ui=ui) as rec:
        enter(ui,rec,other,BRANCH,(1,))
    # Start fresh so the second search cannot accidentally stay in the first branch.
    launch(ui)
    tap(ui,'游客访问')
    ui.wait('本餐条件',20)
    with Recording(ui.serial,out,'store-guest',ui=ui) as rec:
        enter(ui,rec,path,NAME,BASE)
        find(ui,'写评价')
    cancel_login(ui,out,'store-cancel-login',path,start,'店铺口碑',SCOPE['campus']+' · '+STORE)
    assert not any(e['auth'] for e in requests[start:])
    tap(ui,'写评价')
    ui.wait('登录食间',15)
    ui.field(0,A)
    ui.field(1,PASSWORD)
    tap(ui,'登录')
    ui.wait('写评价',22,True)
    see(ui,SCOPE['campus']+' · '+STORE,'预览评价','2 星')
    assert any(e['method']=='GET' and e['path']==path and e['auth'] and e['status']==200
               for e in requests[start:])
    tap(ui,'取消')
    see(ui,'店铺口碑',SCOPE['campus']+' · '+STORE,caption(BASE),'写评价')
    only_write(requests[start:])


def publish(ui,out,path,edit=False):
    operation = '预览修改' if edit else '预览评价'
    stars = HIGH if edit else LOW
    start = len(requests)
    with Recording(ui.serial,out,'store-edit' if edit else 'store-publish',ui=ui) as rec:
        tap(ui,'修改评价' if edit else '写评价')
        see(ui,'匿名公开星级及你选择的内容。个人笔记、口味档案不会公开。','5 星')
        tap(ui,'5 星' if edit else '2 星')
        if not edit:
            find(ui,'短评（选填）')
            ui.field(0,COMMENT)
        find(ui,COMMENT)
        tap(ui,operation)
        see(ui,f'确认匿名公开 {stars[-1]} 星评价？','确认发布',COMMENT)
        assert not any(n['editable']=='true' for n in ui.nodes())
        shot(rec,ui,'preview')
        tap(ui,'取消')
        find(ui,operation)
        only_write(requests[start:])
        shot(rec,ui,'cancelled')
        tap(ui,operation,'确认发布')
        see(ui,'我的评价 · 已公开',caption(stars),'修改评价','撤回评价')
        only_write(requests[start:],'PUT',path)
        shot(rec,ui,'public')


def report(ui,out,path,key,tag):
    with Recording(ui.serial,out,'store-report',ui=ui) as rec:
        refresh(ui,path,LOW)
        distribution(ui,rec,LOW,tag)
        text_filter(ui,rec,path,LOW,COMMENT)
        tap(ui,'低分')
        see(ui,'2 星',COMMENT)
        assert not any(n['text'] in ('修改评价','撤回评价') for n in ui.nodes())
        shot(rec,ui,'low')
        start = len(requests)
        tap(ui,'举报','辱骂')
        find(ui,'确认举报')
        only_write(requests[start:])
        shot(rec,ui,'preview')
        tap(ui,'确认举报')
        find(ui,'已提交举报')
        only_write(requests[start:],'POST',action(key,'report'))
        find(ui,caption(LOW))
        shot(rec,ui,'still-visible')
        tap(ui,'近期')


def moderate(ui,out,key,restore=False):
    sign_in(ui,SECOND if restore else FIRST)
    tap(ui,'我的','评价审核')
    find(ui,COMMENT)
    with Recording(ui.serial,out,'store-restore' if restore else 'store-hide',ui=ui) as rec:
        if restore:
            find(ui,APPEAL,False)
        shot(rec,ui,'queue')
        start = len(requests)
        tap(ui,'恢复' if restore else '隐藏')
        find(ui,'处理理由')
        ui.field(0,RESTORE if restore else HIDE)
        find(ui,'确认处理')
        only_write(requests[start:])
        shot(rec,ui,'decision')
        tap(ui,'确认处理')
        find(ui,'暂无待处理评价')
        only_write(requests[start:],'POST',action(key,'decide'))
        shot(rec,ui,'processed')


def appeal(ui,out,path,key):
    with Recording(ui.serial,out,'store-appeal',ui=ui) as rec:
        refresh(ui,path,BASE)
        see(ui,'我的评价 · 已隐藏','提交申诉')
        shot(rec,ui,'hidden')
        start = len(requests)
        tap(ui,'提交申诉')
        find(ui,'申诉理由')
        ui.field(0,APPEAL)
        find(ui,'确认申诉')
        only_write(requests[start:])
        shot(rec,ui,'preview')
        tap(ui,'确认申诉')
        see(ui,'我的评价 · 申诉中',caption(BASE))
        only_write(requests[start:],'POST',action(key,'appeal'))
        shot(rec,ui,'appealed')


def absent(ui):
    """Check the list below its heading as well as the summary after a removal."""
    find(ui,'近期')
    for _ in range(5):
        nodes = ui.nodes()
        assert not any(COMMENT in n[k] for n in nodes for k in ('text','content-desc'))
        assert not any(n['text'] in (caption(LOW),caption(HIGH),'修改评价','撤回评价') for n in nodes)
        ui.scroll()


def withdraw(ui,out,path):
    with Recording(ui.serial,out,'store-withdraw',ui=ui) as rec:
        start = len(requests)
        tap(ui,'撤回评价')
        find(ui,'确认撤回')
        shot(rec,ui,'preview')
        tap(ui,'取消')
        find(ui,'撤回评价')
        only_write(requests[start:])
        tap(ui,'撤回评价','确认撤回')
        see(ui,'我的评价 · 已撤回',caption(BASE))
        only_write(requests[start:],'DELETE',path)
        shot(rec,ui,'withdrawn')


def guest_snapshot(ui,out,path,stars,tag=None):
    launch(ui)
    tap(ui,'游客访问')
    ui.wait('本餐条件',20)
    start = len(requests)
    with Recording(ui.serial,out,'store-guest-full' if stars else 'store-guest-empty',ui=ui) as rec:
        enter(ui,rec,path,NAME,stars)
        if stars:
            distribution(ui,rec,stars,tag)
            find(ui,COMMENT)
            shot(rec,ui,'public-comment')
    assert not any(e['auth'] for e in requests[start:])
    only_write(requests[start:])


def pending_ui(a,b,out,api,other):
    """Author A and already-open peer B are on the same historical namesake."""
    sign_in(a,A)
    with Recording(a.serial,out,'store-pending-author',ui=a) as rec:
        enter(a,rec,other,BRANCH,(1,))
        start=len(requests)
        tap(a,'写评价','2 星')
        find(a,'短评（选填）')
        a.field(0,PENDING)
        tap(a,'预览评价')
        see(a,'确认匿名公开 2 星评价？',PENDING)
        only_write(requests[start:])
        tap(a,'确认发布')
        see(a,'我的评价 · 待审核',PENDING,caption((1,)),'撤回评价')
        only_write(requests[start:],'PUT',other)
        shot(rec,a,'held')
    pending=private_pending(api,other)
    with Recording(b.serial,out,'store-pending-peer',ui=b) as rec:
        refresh(b,other,(1,))
        find(b,'1 星')
        assert all(PENDING not in n['text'] and '待审核' not in n['text'] for n in b.nodes())
        shot(rec,b,'unchanged')
        # A held review deliberately leaves the peer's rendered page unchanged.
        for order in ('低分','近期'):
            sort_read(b,other,order,(1,),member=True)
            find(b,'1 星')
            assert all(PENDING not in n['text'] and '待审核' not in n['text'] for n in b.nodes())
    with Recording(a.serial,out,'store-pending-remove',ui=a) as rec:
        start=len(requests)
        tap(a,'撤回评价','确认撤回')
        see(a,'我的评价 · 已撤回',caption((1,)))
        only_write(requests[start:],'DELETE',other)
        shot(rec,a,'withdrawn')
    removed=private_pending(api,other,withdrawn=True)
    assert removed>pending
    return dict(versions=[pending,removed],visibleCount=1)


def trend_ui(b,out,db,api,other):
    data=trend_fixture(db,api,other)
    title='近 30 天 2.0 分 · 上期 4.0 分'
    with Recording(b.serial,out,'store-trend',ui=b) as rec:
        refresh(b,other,TREND_STARS)
        see(b,title,'优点','出品稳定 · 1/21','不足','出餐慢 · 1/21')
        shot(rec,b,'two-periods')
        find(b,'加载更多评价',scrolls=24)
        shot(rec,b,'first-page-end')
    current=shrink(api,other,data)
    with Recording(b.serial,out,'store-trend-shrunk',ui=b) as rec:
        start=len(requests)
        tap(b,'加载更多评价')
        find(b,'评价有更新，请刷新后再看')
        only_write(requests[start:])
        reads=[e for e in requests[start:] if e['path']==other]
        assert len(reads)==1 and reads[0]['auth'] and reads[0]['status']==409
        shot(rec,b,'stale-page')
        # The fresh page must drop the stale trend as well as the old continuation.
        find(b,'刷新评价',scrolls=24)
        refresh(b,other,TREND_STARS[:-1])
        see(b,'两期样本不足，暂不展示趋势','出品稳定 · 1/20','出餐慢 · 1/20')
        assert not any(n['text']==title for n in b.nodes())
        shot(rec,b,'below-threshold')
    return dict(versions=[data['rating_version'],current['rating_version']],
                trend=data['summary']['trend'],recentAfter=4,staleCursor=409)


def exercise(a,b,out,db,proxy,api,targets,result):
    path,other = targets
    before = ledgers(db)
    def stage(name):
        result['stage'] = name
        save(out/'tests'/'place-reviews.json',result)
    def checkpoint(label,stars):
        version = api.verify(path,other,stars)
        assert before==ledgers(db), 'reviews must not write meals, history or preferences'
        result['observed'].append(dict(stage=label,version=version,summary=caption(stars),
                                      distribution=[stars.count(n) for n in range(1,6)] if len(stars)>=5 else []))
        return version

    stage('empty-store')
    guest_snapshot(b,out,path,())
    stage('seed')
    api.seed(path,other)
    initial = checkpoint('four-authors',BASE)
    start = len(requests)
    stage('guest')
    guest(a,out,path,other)
    assert not api.call(A,path).get('mine')
    stage('peer-read')
    sign_in(b,B)
    with Recording(b.serial,out,'store-peer',ui=b) as rec:
        enter(b,rec,path,NAME,BASE)
        text_filter(b,rec,path,BASE)
    stage('two-stars')
    with replay_once(proxy,api,path,'PUT'):
        publish(a,out,path)
    created = api.owner(path,'visible')
    key = created['id']
    assert created['stars']==2 and created['comment']==COMMENT
    version = checkpoint('published',LOW)
    assert version>initial
    api.protected(path,key,created['revision'])
    stage('peer-report')
    report(b,out,path,key,api.tag)
    checkpoint('reported-still-public',LOW)
    guest_snapshot(b,out,path,LOW,api.tag)
    api.queue(FIRST,key,'hide')
    api.call(OUTSIDE,action(key,'decide'),'POST',payload(created['revision'],action='hide',reason=HIDE),403)
    api.call(FIRST,action(key,'decide'),'POST',payload(created['revision'],action='hide',reason='评分低'),400)
    stage('hide')
    moderate(b,out,key)
    hidden = api.owner(path,'hidden')
    assert hidden['canAppeal']
    version_hidden = checkpoint('hidden',BASE)
    assert version_hidden>version
    api.call(B,action(key,'appeal'),'POST',payload(hidden['revision'],reason=APPEAL),403)
    sign_in(b,B)
    with Recording(b.serial,out,'store-peer-hidden',ui=b) as rec:
        enter(b,rec,path,NAME,BASE)
        absent(b)
        shot(rec,b,'not-visible')
    stage('appeal')
    appeal(a,out,path,key)
    appealed = api.owner(path,'appealed')
    checkpoint('appealed',BASE)
    api.call(FIRST,action(key,'decide'),'POST',payload(appealed['revision'],action='restore',reason=RESTORE),403)
    assert not api.call(FIRST,QUEUE)['items']
    api.queue(SECOND,key,'restore')
    stage('restore')
    moderate(b,out,key,restore=True)
    restored = api.owner(path,'visible')
    assert restored['id']==key and restored['stars']==2
    restored_version = checkpoint('restored-once',LOW)
    assert restored_version>version_hidden
    with Recording(a.serial,out,'store-author-restored',ui=a) as rec:
        refresh(a,path,LOW)
        see(a,'我的评价 · 已公开','修改评价')
        shot(rec,a,'restored')
    sign_in(b,B)
    with Recording(b.serial,out,'store-peer-restored',ui=b) as rec:
        enter(b,rec,path,NAME,LOW)
        distribution(b,rec,LOW,api.tag)
        find(b,COMMENT)
        shot(rec,b,'comment')
    stage('edit')
    with replay_once(proxy,api,path,'PUT'):
        publish(a,out,path,edit=True)
    updated = api.owner(path,'visible')
    assert updated['id']==key and updated['revision']>restored['revision'] and updated['stars']==5
    changed = checkpoint('edited',HIGH)
    assert changed>restored_version
    with Recording(b.serial,out,'store-peer-edited',ui=b) as rec:
        refresh(b,path,HIGH)
        distribution(b,rec,HIGH,api.tag)
        find(b,COMMENT)
        shot(rec,b,'edited')
    stage('withdraw')
    with replay_once(proxy,api,path,'DELETE'):
        withdraw(a,out,path)
    assert api.owner(path,'withdrawn')['id']==key
    assert checkpoint('withdrawn',BASE)>changed
    with Recording(b.serial,out,'store-peer-withdrawn',ui=b) as rec:
        refresh(b,path,BASE)
        shot(rec,b,'small')
        absent(b)
        shot(rec,b,'removed')
    stage('same-name-branch')
    sign_in(b,B)
    with Recording(b.serial,out,'store-peer-twin',ui=b) as rec:
        enter(b,rec,other,BRANCH,(1,))
    checkpoint('same-name-isolated',BASE)
    assert not any(e['method']!='GET' and e['path'].startswith('/v2/me') for e in requests[start:])
    result.update(ledgerUnchanged=True,guestCancelled=True,independentModerators=True,
                  sameNameBranchCount=1,pendingNotCounted=True,idempotentReplays=3)
    stage('historical-pending')
    result['held']=pending_ui(a,b,out,api,other)
    stage('historical-trend')
    result['trendBoundary']=trend_ui(b,out,db,api,other)
    api.page(path,BASE)
    assert before==ledgers(db)
    stage('capture-complete')


def run(out):
    out = out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private directory outside the repository')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    result = dict(stage='setup',status='INCOMPLETE',apkSha256=digest,scope=SCOPE,
                  fixture='local synthetic lunch, four fixture ratings and a historical namesake',
                  observed=[],visualReview='REQUIRED',clients='Android × 2',formalRound=False)
    report = out/'tests'/'place-reviews.json'
    save(report,result)
    try:
        with devices(out/'avd.log',2,screen=PRIMARY) as ids:
            names = owners(ids)
            for serial,name in names.items():
                guard(serial,name)
                adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
                adb(serial,'shell','svc','wifi','disable')
                adb(serial,'shell','svc','data','disable')
                guard(serial,name)
                if 'Success' not in adb(serial,'install',str(APK)):
                    raise Blocked('installation failed')
            with sandbox(ids) as (db,url,proxy,clock), UI(ids[0],out) as a, UI(ids[1],out) as b:
                for ui in (a,b):
                    guard(ui.serial,names[ui.serial])
                    assert installed(ui,APK)==digest
                exercise(a,b,out,db,proxy,Probe(url,CERT),fixture(db),result)
        result['status'] = 'CAPTURED'
    except BaseException as exc:
        result['failureType'] = type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
