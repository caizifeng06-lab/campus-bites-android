"""US26. Real Android review UI, isolated HTTPS, synthetic food and accounts.

Run python tools/offer_reviews_journey.py <new-private-folder> after building
the loopback APK. No device, credential or endpoint arguments are accepted.
"""
import argparse
from contextlib import closing, contextmanager
from io import BytesIO
import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from client_lab import APK, CERT, PASSWORD, find, launch, requests, sandbox, server
from device_record import Recording
from device_ui import UI
from lab import PRIMARY, Blocked, adb, devices
from layout_journey import button,guard
import place_reviews_journey as places
from place_reviews_journey import (A, B, BASE, LOW, HIGH, REVIEWS, QUEUE, SEEDS, FIRST,
                                  action, caption, only_write, payload, public_only,
                                  refresh, shot, sign_in, verify_summary)
from receipt_journey import see, tap
from storage_ui import identity, installed
from supply_journey import NAME, TARGET, check_apk, owners
from test_ranking import SCOPE
from verify import ROOT, save
import catalog_store as store


PATH = REVIEWS+'offer/'+TARGET
PRIVATE = '隔离个人备注只在餐单'
COMMENT = '番茄略酸，鸡蛋很嫩'
LINK = '关联这餐，仅标注自报吃过'
LABEL = '一食堂 · 03 号窗口 · 份'
ALIASES = ('三窗标准滑蛋','九窗标准滑蛋','三窗小份滑蛋','东门标准滑蛋')
LOCATIONS = (('一食堂','03 号窗口','份'),('一食堂','09 号窗口','份'),
             ('一食堂','03 号窗口','小份'),('隔离东门食堂','03 号窗口','份'))
STORE_STARS = (1,2,3,4,5)
OTHERS = ((1,1,1,1,1),(5,),(3,4))
ACTORS = (*SEEDS,B)


def no_private(value):
    public_only(value)
    encoded = json.dumps(value,ensure_ascii=False)
    assert PRIVATE not in encoded and '仅记录' not in encoded
    def walk(obj):
        if isinstance(obj,dict):
            assert not obj.keys() & {'note','feedback','rating','action','privateFeedback'}
            for v in obj.values():
                walk(v)
        if isinstance(obj,list):
            for v in obj:
                walk(v)
    walk(value)


def ledgers(db):
    return [identity(db,name) for name in (*ACTORS,A,FIRST)]


def private_meal(db):
    row, = identity(db,A)['meals']
    assert (row['name'],row['offer'],row['spec'],row['priceCents'])==(NAME,TARGET,'份',1000)
    assert (row['comment'],row['note'],row['action'])==(PRIVATE,'太油','仅记录')
    return row


def conflict(events):
    writes = [e for e in events if e['method']!='GET']
    assert len(writes)==1
    row = writes[0]
    assert row['method']=='PUT' and row['auth'] and row['path']==PATH and row['status']==409


def reread(events):
    conflict(events)
    assert len(events)==2 and events[0]['method']=='PUT'
    e=events[1]
    assert e['path']==PATH and e['method']=='GET' and e['auth'] and e['status']==200


def rank_oracle(api,stars):
    data=api.read(api.rows[0],stars)
    version=data['rating_version']
    row,order,bonus=api.rank(version)
    assert order[0][0]==TARGET and row['ratingSummary']==data['summary']
    assert row['placeRatingSummary']==api.direct and row['priceCents']==1100
    if len(stars)<5:
        assert not bonus and order==api.order
        reason='这道菜没有额外加减分。同分时先选低价，再按供给编号排序。'
        points=0
    else:
        factor,=bonus
        points=factor['points']
        assert 0<points<=1 and not factor['promoted'] and factor['withoutRank']==1
        reason='公开评价 · '+factor['label']+' +'+format(Decimal(str(points)).normalize(),'f')+' 分'
    return dict(version=version,points=points,reason=reason)


def star_only(api,stars):
    review=api.call(B,PATH)['mine']
    assert review['status']=='visible' and review['stars']==stars[-1]
    assert not review['comment'] and not review['tags'] and not review['selfReported']
    return rank_oracle(api,stars)


def fixture(db):
    """Keep the seven verified offers, add three unverified namesakes with unique search aliases."""
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        for name in SEEDS:
            server.create_user(c,name,PASSWORD)
        rows = []
        version = store.bump(c)
        for index,(place,stall,spec) in enumerate(LOCATIONS):
            key = str(uuid4()) if index else TARGET
            if index:
                item = dict(id=key,kind='校内',name=NAME,category='饭类',place=place,stall=stall,
                            campus=SCOPE['campus'],spec=spec,date=SCOPE['day'],source='隔离历史样本',
                            price=None,status='待核实',url='')
                store.insert_offer(c,item,version)
            c.execute("INSERT INTO venue_details VALUES(?,'','',?)",(key,json.dumps([ALIASES[index]])))
            row = next(store.select_items(c,**SCOPE,uid=key))
            assert row['supplyState']==('pending' if index else 'verified')
            assert (row['place'],row['stall'],row['spec'])==LOCATIONS[index]
            rows.append(row)
        return rows


def route(row):
    return REVIEWS+'offer/'+row['id']


@contextmanager
def replay(proxy,api,method,meal=None):
    """Inspect only one public mutation in memory and exercise real idempotency."""
    assert method in ('PUT','DELETE') and proxy.inject is None
    bodies = []
    def observe(app,env,start):
        if env['REQUEST_METHOD']==method and env['PATH_INFO']==PATH:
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
    assert set(body)<={'requestId','baseRevision','stars','tags','comment','mealId'}
    assert ('mealId' in body)==bool(meal) and body.get('mealId')==meal
    assert PRIVATE not in json.dumps(body,ensure_ascii=False)
    before = api.call(A,PATH)
    result = api.call(A,PATH,method,body)
    assert result['replay'] and result['rating_version']==before['rating_version']
    assert result['id']==before['mine']['id'] and result['revision']==before['mine']['revision']
    assert before==api.call(A,PATH)


class Probe(places.Probe):
    def read(self,row,stars):
        data = self.call(None,route(row))
        no_private(data)
        target = data['target']
        assert target['kind']=='offer'
        assert all(target[k]==row[k] for k in (
            'id','name','campus','place','placeId','stall','windowId','spec'))
        assert data['mine'] is None and not any(r['mine'] for r in data['items'])
        verify_summary(data['summary'],stars)
        assert sorted(r['stars'] for r in data['items'])==sorted(stars)
        assert len({r['id'] for r in data['items']})==len(stars)
        return data

    def rank(self,version=None):
        data = self.call(None,'/v2/selection','POST',SCOPE)
        if version is not None:
            assert data['rating_version']==version
        choices = data['items']
        row, = [r for r in choices if r['id']==TARGET]
        assert not any(r['id'] in {x['id'] for x in self.rows[1:]} for r in choices)
        order = [(r['id'],r['score']) for r in choices]
        contribution = [f for f in row['factors'] if f['key']=='offerRating']
        assert all(f['source']=='reviews' and 0<f['points']<=1 for f in contribution)
        return row,order,contribution

    def seed(self,rows):
        self.rows = rows
        self.store = REVIEWS+'place/'+rows[0]['placeId']
        for index,actor in enumerate(ACTORS):
            self.call(actor,self.store,'PUT',payload(0,stars=STORE_STARS[index]))
        self.direct = self.call(None,self.store)['summary']
        verify_summary(self.direct,STORE_STARS)
        for row,stars in zip(rows[1:],OTHERS):
            for actor,star in zip(ACTORS,stars):
                self.call(actor,route(row),'PUT',payload(0,stars=star))
            self.read(row,stars)
        self.price = 1000
        self.tag = self.read(rows[0],())['tags'][0]
        _,self.order,flags = self.rank()
        assert not flags and self.order[0][0]==TARGET
        for i,(actor,star) in enumerate(zip(SEEDS,BASE)):
            self.call(actor,PATH,'PUT',payload(0,stars=star,tags=[self.tag] if not i else []))
            self.read(rows[0],BASE[:i+1])
            _,current,flags = self.rank()
            assert current==self.order and not flags

    def verify(self,stars,linked=False):
        data = self.read(self.rows[0],stars)
        current = [r for r in data['items'] if r['comment']]
        if len(stars)==5:
            row, = current
            assert row['comment']==COMMENT and row['stars']==stars[-1] and row['selfReported'] is linked
            tag, = [t for t in data['summary']['tags'] if t['name']==self.tag]
            assert (tag['total'],tag['count'])==(5,1)
        else:
            assert not current and not any(r['selfReported'] for r in data['items'])
        assert self.call(None,self.store)['summary']==self.direct
        for sibling,expected in zip(self.rows[1:],OTHERS):
            self.read(sibling,expected)
        response = self.call(None,'/v2/directory','POST',dict(SCOPE,q=NAME))
        assert response['rating_version']==data['rating_version']
        assert {r['placeId'] for r in response['items']}=={r['placeId'] for r in self.rows}
        branch = self.call(None,'/v2/directory','POST',dict(SCOPE,q=NAME,placeId=self.rows[0]['placeId']))
        assert branch['store']['ratingSummary']==self.direct
        offers = {r['id']:r for r in branch['items']}
        assert set(offers)=={r['id'] for r in self.rows[:3]}
        for original,expected in zip(self.rows,(stars,*OTHERS)):
            if original['id'] not in offers:
                continue
            r = offers[original['id']]
            verify_summary(r['ratingSummary'],expected)
            assert r['placeRatingSummary']==self.direct and r['supplyState']==original['supplyState']
        row,order,bonus = self.rank(data['rating_version'])
        assert row['ratingSummary']==data['summary'] and row['placeRatingSummary']==self.direct
        assert row['priceCents']==self.price
        if len(stars)<5:
            assert not bonus and order==self.order
        else:
            assert len(bonus)==1
        return data['rating_version']

    def forbidden(self,meal):
        self.call(None,PATH,'PUT',payload(0,stars=1),401)
        self.call(B,PATH,'PUT',payload(0,stars=1,mealId=meal['id']),404)
        for row in self.rows[1:]:
            self.call(A,route(row),'PUT',payload(0,stars=2,mealId=meal['id']),404)
        assert not self.call(A,PATH)['mine'] and not self.call(B,PATH)['mine']

    def dismiss(self,key):
        queued, = self.call(FIRST,QUEUE)['items']
        assert queued['id']==key and queued['comment']==COMMENT and queued['target']['kind']=='offer'
        assert queued['target']['id']==TARGET and 'dismiss' in queued['actions']
        assert PRIVATE not in json.dumps(queued,ensure_ascii=False)
        body = payload(queued['revision'],action='dismiss',reason='复核正常口味意见')
        self.call(B,action(key,'decide'),'POST',body,403)
        self.call(FIRST,action(key,'decide'),'POST',body)
        assert not self.call(FIRST,QUEUE)['items']

    def reprice(self,db):
        original = self.rows[0]
        item = {k:original[k] for k in ('id','name','place','stall','campus','spec','revision','checked','period')}
        item.update(price=11,ingredientMode='omit')
        body = dict(id=str(uuid4()),operation='价格变更',item=item,proof='隔离午餐核价')
        old = self.call(None,PATH)
        pending = self.call(B,'/v1/changes','POST',body)
        assert pending['result']=='待审核'
        accepted = self.call(FIRST,'/v1/changes/'+body['id']+'/review','POST',dict(ok=True,reason='隔离复核'))
        assert accepted['result']=='已采纳'
        with closing(server.connect(db)) as c:
            fresh = next(store.select_items(c,**SCOPE,uid=TARGET))
        assert fresh['priceCents']==1100 and fresh['revision']>original['revision']
        assert all(fresh[k]==original[k] for k in ('id','placeId','windowId','spec','name'))
        self.price = fresh['priceCents']
        now = self.call(None,PATH)
        assert all(now[k]==old[k] for k in ('rating_version','summary','items'))


def reject_private(ui):
    for node in ui.nodes():
        for key in ('text','content-desc','hint'):
            assert PRIVATE not in node.get(key,''), 'private meal text in public review UI'


def detail_identity(nodes, index):
    """Plan A separates the serving size from the location on the dish card."""
    place, stall, size = LOCATIONS[index]
    labels = {n['text'] for n in nodes}
    assert {'菜品详情', NAME} <= labels, 'unexpected detail target'
    locations = {' · '.join(row[:2]) for row in LOCATIONS}
    sizes = {row[2] for row in LOCATIONS}
    assert labels & locations == {place+' · '+stall}, 'wrong branch or window'
    assert labels & sizes == {size}, 'wrong serving size'


def check_detail(ui, index=0):
    find(ui, '菜品详情')
    detail_identity(ui.nodes(), index)


def open_offer(ui,rec,index,rows,stars,price=1000,*,owner=False):
    tap(ui,'发现')
    ui.wait('周边商家',20,True)
    ui.field(0,ALIASES[index])
    ui.wait(NAME,20,True)
    see(ui,'查看菜品口碑，'+caption(stars))
    shot(rec,ui,'search')
    tap(ui,NAME)
    check_detail(ui,index)
    see(ui,'查看菜品口碑，'+caption(stars),
        '查看店铺口碑，'+caption(STORE_STARS if index!=3 else ()))
    if not index:
        find(ui,f'¥{price//100}')
    else:
        find(ui,'尚未核实为本餐供应')
    if not index and stars in (LOW,HIGH) and not owner:
        see(ui,'匿名同学',COMMENT)
    else:
        find(ui,'其他人暂时只评了星级')
        assert all(COMMENT not in n['text'] for n in ui.nodes())
    reject_private(ui)
    shot(rec,ui,'detail')
    start = len(requests)
    tap(ui,f'全部 {len(stars)} 条')
    see(ui,'菜品口碑','粤海 · '+NAME,' · '.join(LOCATIONS[index]),caption(stars))
    assert any(e['path']==route(rows[index]) and e['method']=='GET' and e['status']==200
               for e in requests[start:])
    reject_private(ui)
    shot(rec,ui,'offer')


def guest(ui,out,rows,index):
    launch(ui)
    tap(ui,'游客访问')
    ui.wait('本餐条件',20)
    start = len(requests)
    with Recording(ui.serial,out,'offer-guest-'+str(index),ui=ui) as rec:
        open_offer(ui,rec,index,rows,OTHERS[index-1] if index else LOW,1100)
        if not index:
            see(ui,'2 星','自报吃过',COMMENT)
            reject_private(ui)
            shot(rec,ui,'linked')
            ui.back()
            find(ui,'菜品详情')
            tap(ui,'评店铺')
            see(ui,'店铺口碑','粤海 · 一食堂',caption(STORE_STARS))
            for star in range(5,0,-1):
                find(ui,f'{star} 星 · 1 人')
            reject_private(ui)
            shot(rec,ui,'independent-place')
    only_write(requests[start:])
    assert not any(e['auth'] for e in requests[start:])


def check_home_ratings(ui,stars):
    """Check the selected offer, then the separate branch rating on its detail."""
    see(ui,NAME,'查看菜品口碑，'+caption(stars))
    tap(ui,NAME+' · 详情')
    check_detail(ui)
    see(ui,'查看菜品口碑，'+caption(stars),'查看店铺口碑，'+caption(STORE_STARS))
    ui.back()
    see(ui,NAME,'查看菜品口碑，'+caption(stars),'就吃这个')


def record_private(ui,out,db):
    start = len(requests)
    with Recording(ui.serial,out,'offer-meal',ui=ui) as rec:
        check_home_ratings(ui,BASE)
        shot(rec,ui,'home')
        tap(ui,'就吃这个','记餐并反馈')
        see(ui,'确认吃过',NAME)
        tap(ui,'太油','仅记录')
        find(ui,'补充备注（可选）')
        ui.field(0,PRIVATE)
        find(ui,PRIVATE)
        shot(rec,ui,'synthetic-feedback')
        tap(ui,'保存这餐')
        see(ui,'已记录',NAME,'评这道菜')
        shot(rec,ui,'receipt')
        assert not any(e['method']!='GET' and e['path'].startswith(REVIEWS) for e in requests[start:])
        meal = private_meal(db)
        start = len(requests)
        tap(ui,'评这道菜')
        see(ui,'菜品口碑','粤海 · '+NAME,LABEL,caption(BASE),'写评价')
        reject_private(ui)
        only_write(requests[start:])
        shot(rec,ui,'no-post')
        return meal


def preview(ui,rec,stars,existing):
    tap(ui,'修改评价' if existing else '写评价')
    see(ui,'匿名公开星级及你选择的内容。个人笔记、口味档案不会公开。',f'{stars} 星')
    tap(ui,f'{stars} 星')
    find(ui,'短评（选填）')
    reject_private(ui)
    if not existing:
        assert not any(n['editable']=='true' and n['text'] not in ('','短评（选填）') for n in ui.nodes())
        ui.field(0,COMMENT)
        tap(ui,LINK)
    find(ui,COMMENT)
    tap(ui,'预览修改' if existing else '预览评价')
    see(ui,f'确认匿名公开 {stars} 星评价？',COMMENT,'确认发布')
    if not existing:
        find(ui,'自报吃过')
    else:
        assert not any('自报吃过' in n['text'] for n in ui.nodes())
    reject_private(ui)
    shot(rec,ui,'preview')


def publish(ui,out,api,proxy,meal=None):
    editing = meal is None
    stars = HIGH if editing else LOW
    start = len(requests)
    with Recording(ui.serial,out,'offer-edit' if editing else 'offer-first',ui=ui) as rec:
        preview(ui,rec,stars[-1],editing)
        tap(ui,'取消')
        submit = '预览修改' if editing else '预览评价'
        see(ui,LINK,submit)
        only_write(requests[start:])
        tap(ui,submit)
        see(ui,COMMENT,'确认发布')
        with replay(proxy,api,'PUT',meal):
            tap(ui,'确认发布')
            see(ui,'我的评价 · 已公开',caption(stars),COMMENT,'修改评价')
            only_write(requests[start:],'PUT',PATH)
        find(ui,'5 星' if editing else '2 星 · 自报吃过')
        reject_private(ui)
        shot(rec,ui,'visible')
        refresh(ui,PATH,stars)
        shot(rec,ui,'replay')


def peer_report(ui,out,api,key):
    with Recording(ui.serial,out,'offer-peer-report',ui=ui) as rec:
        refresh(ui,PATH,LOW)
        places.distribution(ui,rec,LOW,api.tag)
        places.text_filter(ui,rec,PATH,LOW,COMMENT)
        tap(ui,'低分')
        see(ui,'2 星','自报吃过',COMMENT)
        reject_private(ui)
        assert not any(n['text'] in ('修改评价','撤回评价') for n in ui.nodes())
        shot(rec,ui,'linked')
        start = len(requests)
        tap(ui,'举报','隐私')
        find(ui,'确认举报')
        only_write(requests[start:])
        shot(rec,ui,'pending')
        tap(ui,'确认举报')
        see(ui,'已提交举报',caption(LOW))
        only_write(requests[start:],'POST',action(key,'report'))
        shot(rec,ui,'reported')
        api.dismiss(key)
        refresh(ui,PATH,LOW)
        find(ui,COMMENT)
        shot(rec,ui,'dismissed')


def stale(ui,out):
    with Recording(ui.serial,out,'offer-stale',ui=ui) as rec:
        start = len(requests)
        tap(ui,'确认发布')
        find(ui,'评价已变化，请刷新评价并核对后再提交')
        conflict(requests[start:])
        shot(rec,ui,'conflict')
        # Touch the disabled label, not an enabled-only selector. A stale PUT
        # cannot be replayed until the latest full page is read and checked.
        find(ui,'旧稿已暂停，请先刷新评价。')
        find(ui,'确认发布')
        assert button(ui.nodes(),'确认发布') is None
        ui.tap('确认发布',True)
        find(ui,'旧稿已暂停，请先刷新评价。')
        conflict(requests[start:])
        shot(rec,ui,'retry-blocked')
        refresh(ui,PATH,HIGH)
        reread(requests[start:])
        see(ui,'我的评价 · 已公开',COMMENT,'修改评价')
        assert all(n['text'] not in ('确认发布','旧稿已暂停，请先刷新评价。') for n in ui.nodes())
        reject_private(ui)
        shot(rec,ui,'reread')


def detail_reads(events,opens=1):
    # Opening details can check consent once. Never permit recording a visit.
    checks=[e for e in events if e['path']=='/v2/heat/settings']
    assert len(checks)<=opens and all(e['auth'] and e['status']==200 and e['method']=='POST' for e in checks)
    return [e for e in events if e['path']!='/v2/heat/settings']


def home_rating(ui,rec,stars,oracle):
    start=len(requests)
    ui.back()
    find(ui,'菜品详情')
    ui.back()
    tap(ui,'选餐')
    check_home_ratings(ui,stars)
    find(ui,'¥11')
    shot(rec,ui,'home')
    tap(ui,'为什么推荐'+NAME)
    see(ui,'为什么选这道',NAME+' · ¥11',oracle['reason'])
    assert all('因此排到前面' not in n['text'] and '去掉这项会排第' not in n['text']
               for n in ui.nodes())
    shot(rec,ui,'why')
    tap(ui,'收起依据')
    only_write(detail_reads(requests[start:],opens=2))
    assert any(x['path']=='/v2/selection' and x['auth'] and x['status']==200 for x in requests[start:])


def guest_star(a,b,out,api,rows,db):
    """A fresh guest becomes B, who has never recorded a meal for this offer."""
    assert not identity(db,B)['meals'] and api.call(B,PATH)['mine'] is None
    initial=rank_oracle(api,BASE)
    sign_in(a,A)
    with Recording(a.serial,out,'offer-star-observer',ui=a) as rec:
        open_offer(a,rec,0,rows,BASE,1100)
    launch(b)
    tap(b,'游客访问')
    b.wait('本餐条件',20)
    start=len(requests)
    with Recording(b.serial,out,'offer-star-guest',ui=b) as rec:
        open_offer(b,rec,0,rows,BASE,1100)
    places.cancel_login(b,out,'offer-star-cancel',PATH,start,'菜品口碑','粤海 · '+NAME,LABEL)
    only_write(requests[start:])
    assert not any(e['auth'] for e in requests[start:])
    # Neither login screen nor any credentials are recorded.
    start=len(requests)
    tap(b,'写评价')
    b.wait('登录食间',15)
    b.field(0,B)
    b.field(1,PASSWORD)
    tap(b,'登录')
    b.wait('写评价',22,True)
    see(b,'粤海 · '+NAME,LABEL,'预览评价','5 星')
    tap(b,'取消')
    see(b,'菜品口碑','粤海 · '+NAME,LABEL,caption(BASE),'写评价')
    only_write(requests[start:])
    assert any(e['method']=='GET' and e['path']==PATH and e['auth'] and e['status']==200
               for e in requests[start:])
    with Recording(b.serial,out,'offer-star-only',ui=b) as rec:
        shot(rec,b,'returned')
        start=len(requests)
        tap(b,'写评价','5 星','预览评价')
        see(b,'确认匿名公开 5 星评价？','确认发布')
        assert not any('自报吃过' in n['text'] for n in b.nodes())
        only_write(requests[start:])
        shot(rec,b,'preview')
        tap(b,'确认发布')
        see(b,'我的评价 · 已公开',caption(HIGH),'撤回评价')
        only_write(requests[start:],'PUT',PATH)
        shot(rec,b,'public')
        changed=star_only(api,HIGH)
        home_rating(b,rec,HIGH,changed)
    with Recording(a.serial,out,'offer-star-observed',ui=a) as rec:
        refresh(a,PATH,HIGH)
        shot(rec,a,'published')
    with Recording(b.serial,out,'offer-star-remove',ui=b) as rec:
        start=len(requests)
        tap(b,NAME+' · 详情',f'全部 {len(HIGH)} 条')
        see(b,'菜品口碑',LABEL,caption(HIGH),'撤回评价')
        tap(b,'撤回评价','确认撤回')
        see(b,'我的评价 · 已撤回',caption(BASE))
        only_write(detail_reads(requests[start:]),'DELETE',PATH)
        removed=rank_oracle(api,BASE)
        home_rating(b,rec,BASE,removed)
    with Recording(a.serial,out,'offer-star-removed',ui=a) as rec:
        refresh(a,PATH,BASE)
        shot(rec,a,'withdrawn')
    assert initial['version']<changed['version']<removed['version']
    return dict(before=initial,starOnly=changed,after=removed,guestCancelled=True)


def exercise(a,b,out,db,proxy,api,rows,result):
    def stage(name):
        result['stage'] = name
        save(out/'tests'/'offer-reviews.json',result)
    def checkpoint(label,stars,linked=False):
        version = api.verify(stars,linked)
        assert ledgers(db)==saved
        result['observed'].append(dict(stage=label,ratingVersion=version,dish=caption(stars),linked=linked,
                                      store=caption(STORE_STARS),publicCents=api.price))
        return version

    stage('isolated-branches')
    api.seed(rows)
    stage('guest-matrix')
    for i in (1,2,3):
        guest(b,out,rows,i)
    stage('peer-open')
    sign_in(b,B)
    with Recording(b.serial,out,'offer-peer-baseline',ui=b) as rec:
        open_offer(b,rec,0,rows,BASE)
        places.text_filter(b,rec,PATH,BASE)
    stage('private-feedback')
    sign_in(a,A)
    meal = record_private(a,out,db)
    saved = ledgers(db)
    first = checkpoint('private-only',BASE)
    api.forbidden(meal)
    stage('linked-post')
    publish(a,out,api,proxy,meal['id'])
    published = checkpoint('published',LOW,True)
    assert published>first
    created = api.owner(PATH,'visible')
    key = created['id']
    api.call(B,PATH,'DELETE',payload(created['revision']),409)
    stage('peer-report')
    peer_report(b,out,api,key)
    checkpoint('report-dismissed',LOW,True)
    stage('approved-reprice')
    api.reprice(db)
    checkpoint('repriced',LOW,True)
    assert private_meal(db)==meal
    guest(b,out,rows,0)
    stage('same-author-earlier-draft')
    sign_in(b,A)
    with Recording(b.serial,out,'offer-draft',ui=b) as rec:
        open_offer(b,rec,0,rows,LOW,1100,owner=True)
        start = len(requests)
        preview(b,rec,3,True)
        only_write(requests[start:])
    stage('unlinked-edit')
    # Dismissing an unfounded report is itself a revision, even though the public text is unchanged.
    with Recording(a.serial,out,'offer-author-after-review',ui=a) as rec:
        refresh(a,PATH,LOW)
        see(a,'我的评价 · 已公开','2 星 · 自报吃过',COMMENT)
        shot(rec,a,'current')
        for order in ('低分','近期'):
            places.sort_read(a,PATH,order,LOW,member=True)
            see(a,'我的评价 · 已公开','2 星 · 自报吃过',COMMENT)
    fresh = api.owner(PATH,'visible')
    assert fresh['revision']>created['revision']
    publish(a,out,api,proxy)
    changed = checkpoint('edited',HIGH)
    updated = api.owner(PATH,'visible')
    assert updated['id']==key and updated['revision']>fresh['revision']
    stage('stale-and-reread')
    stale(b,out)
    assert checkpoint('stale-rejected',HIGH)==changed
    stage('switch-account')
    sign_in(b,B)
    with Recording(b.serial,out,'offer-peer-updated',ui=b) as rec:
        open_offer(b,rec,0,rows,HIGH,1100)
        refresh(b,PATH,HIGH)
        places.distribution(b,rec,HIGH,api.tag)
        tap(b,'低分')
        find(b,COMMENT)
        reject_private(b)
        assert not any(n['text'] in ('修改评价','撤回评价') or '自报吃过' in n['text'] for n in b.nodes())
        shot(rec,b,'unlinked')
    stage('my-reviews')
    with Recording(a.serial,out,'offer-mine',ui=a) as rec:
        a.back()
        tap(a,'我的','我的评价')
        see(a,NAME,LABEL,COMMENT,'已公开')
        shot(rec,a,'list')
        tap(a,'店铺')
        find(a,'暂无评价')
        shot(rec,a,'empty')
        tap(a,'菜品','管理评价')
        see(a,'菜品口碑','我的评价 · 已公开',caption(HIGH))
        shot(rec,a,'target')
    stage('withdraw')
    with replay(proxy,api,'DELETE'):
        places.withdraw(a,out,PATH)
    assert api.owner(PATH,'withdrawn')['id']==key
    assert checkpoint('withdrawn',BASE)>changed
    with Recording(b.serial,out,'offer-peer-final',ui=b) as rec:
        refresh(b,PATH,BASE)
        shot(rec,b,'small')
        find(b,'近期')
        for _ in range(5):
            assert not any(COMMENT in n['text'] or '自报吃过' in n['text'] for n in b.nodes())
            b.scroll()
        shot(rec,b,'removed')
        b.back()
        check_detail(b)
        see(b,'查看菜品口碑，'+caption(BASE),'查看店铺口碑，'+caption(STORE_STARS),'¥11')
        shot(rec,b,'detail-return')
    with Recording(a.serial,out,'offer-mine-final',ui=a) as rec:
        a.back()
        see(a,'我的评价','暂无评价')
        shot(rec,a,'withdrawn')
    stage('ledger-unchanged')
    with Recording(a.serial,out,'offer-history',ui=a) as rec:
        tap(a,'记录',NAME)
        see(a,'记录详情','一食堂 · 03 号窗口 · 份 · ¥10')
        find(a,PRIVATE,False)
        shot(rec,a,'original')
    assert ledgers(db)==saved and private_meal(db)==meal
    result.update(historicalCents=1000,sameNameTargets=4,conflictStatus=409,
                  replayCount=3,ledgerUnchanged=True,smallSampleBonus=0,reportDecision='dismiss')
    stage('guest-star-only')
    result['starOnlyJourney']=guest_star(a,b,out,api,rows,db)
    assert ledgers(db)==saved and private_meal(db)==meal
    result['staleRetryWrites']=0
    stage('capture-complete')


def run(out):
    out = out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private directory outside the repository')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    result = dict(stage='setup',status='INCOMPLETE',apkSha256=digest,scope=SCOPE,
                  fixture='synthetic meal, namesakes, four dish ratings, five direct place ratings',
                  observed=[],visualReview='REQUIRED',clients='Android × 2',formalRound=False)
    report = out/'tests'/'offer-reviews.json'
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
