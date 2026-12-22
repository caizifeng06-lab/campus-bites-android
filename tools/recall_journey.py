"""#52. Recall a liked dish from last week on the primary disposable AVD.

Run python tools/recall_journey.py <new-private-folder> with the lab debug APK.
The fixture and image withdrawal are HTTPS writes to a fresh demo sandbox.
Account navigation, login and logout stay outside recordings.
"""
import argparse
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
import struct
import time
from urllib.parse import urlencode
from uuid import uuid4

from client_lab import APK, CERT, find, launch, login, requests, sandbox, settled
from device_ui import UI, bounds
from feedback_journey import safe_view
from frame_check import visible_pair
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import guard
from pilot_journey import (HERO, LOCATION, NOON, SCOPE, SELECT, Trace, capture as raw_capture, credit,
                           expect_write, menu, photo_status, shot)
from place_reviews_journey import Probe
from receipt_journey import A, B, see, tap
from storage_ui import identity, installed
from supply_journey import check_apk
from verify import ROOT, isolated, save
from welcome_journey import frame, regions


YESTERDAY = '2026-12-20'
LAST = dict(SCOPE,day=YESTERDAY)
MANUAL = '手填豆腐汤'
REASON = '河粉有锅气，牛肉很嫩'
MEDIA = '/v2/media-changes'
HOME = ('本餐条件','15 元 · 默认预算')


def require_motion(info):
    """Check the closed recorder without rewriting the raw manifest."""
    if (info['status']!='CAPTURED' or not info['video']
            or any(v['frames']<2 for v in info['video'])):
        raise Blocked('missing or single-frame recall video')
    screens = info['screens']
    if not any(0<=a['actions']['tap']<b['actions']['tap']<=info['actions']['tap']
               and a['sha256']!=b['sha256'] for a,b in zip(screens,screens[1:])):
        raise Blocked('no visible before/after evidence for a recall tap')


def ready(ui,labels):
    # In particular, do not start on a frame left over from Mine or login.
    # Only the destination's two static labels are compared, in memory.
    settled(ui)
    before = regions(ui,labels)
    first = frame(ui)
    time.sleep(.25)
    second = frame(ui)
    if regions(ui,labels)!=before or not visible_pair(first,second,before):
        raise Blocked('recall destination not stable before recording')


@contextmanager
def capture(ui,out,name,title,marker):
    ready(ui,(title,marker))
    safe_view(ui)
    with raw_capture(ui,out,name) as rec:
        yield rec
    require_motion(rec.info)


def detail(api,item):
    return api.call(None,'/v2/offers/'+item['id']+'?'+urlencode(SCOPE))


def prepare(api,clock):
    """Use the demo's audited Sunday lunch then advance to Monday. Never backdate a row."""
    today = date.fromisoformat(SCOPE['day'])
    assert today.weekday()==0 and date.fromisoformat(YESTERDAY)==today-timedelta(days=1)
    assert clock.return_value==NOON
    def submit(area,**data):
        revision = api.call(A,'/v2/me')['revision']
        body = dict(requestId=str(uuid4()),base=revision,data=data)
        return api.call(A,'/v2/me/'+area,'POST',body)['result']
    try:
        clock.return_value = NOON-86400
        result = api.call(A,SELECT,'POST',LAST)
        assert result['server_time']==clock.return_value and result['state']=='ok'
        item = result['items'][0]
        assert item['name']==HERO and item['priceCents']==850 and item['checked']==YESTERDAY
        assert item['media']['offerId']==item['id'] and item['media']['kind']=='同款参考'
        assert item['media']['status']=='approved' and len(result['items'])>=2
        pins = {k:result[k] for k in ('catalog_version','media_version','config_version')}
        context = dict(LAST,revision=item['revision'],**pins)
        chosen = item['id']
        submit('history',ids=[row['id'] for row in result['items']],chosen=chosen,
               day=YESTERDAY,period=LAST['period'],context=context)
        meal = submit('meals',offer=chosen,context=context)
        submit('feedback',mealId=meal['id'],rating='喜欢',comment=REASON)
        submit('marks',offer=chosen,context=context,kind='favorite',enabled=True)
    finally:
        clock.return_value = NOON
    submit('meals',day=SCOPE['day'],period=SCOPE['period'],source='手填',name=MANUAL,priceCents=600)
    live = detail(api,item)['item']
    assert live['priceCents']==900 and live['id']==chosen and live['name']==item['name']
    assert live['media']['sha256']==item['media']['sha256']
    check_snapshot(api.call(A,'/v2/me'),item,True)
    check_empty(api.call(B,'/v2/me'))
    return item


def check_empty(data):
    assert all(data[key]==[] for key in ('meals','history','favorites','blocked'))


def check_snapshot(data,item,shown):
    assert len(data['meals'])==2 and len(data['history'])==1
    manual,liked = data['meals']
    assert manual['day']==SCOPE['day'] and manual['source']=='手填' and manual['name']==MANUAL
    assert not manual['offer'] and manual.get('media') is None
    assert liked['day']==YESTERDAY and liked['source']=='推荐' and liked['period']==LAST['period']
    assert liked['rating']=='喜欢' and liked['comment']==REASON and liked['name']==HERO
    assert liked['spec']=='单份' and liked['priceCents']==850 and liked['location']==LOCATION
    assert liked['offer']==item['id'] and liked['placeId']==item['placeId']
    assert data['favorites']==[item['id']] and not data['blocked']
    history = data['history'][0]
    assert history['day']==YESTERDAY and history['period']==LAST['period']
    assert history['chosen']==item['id'] and history['ids'][0]==item['id'] and len(history['ids'])>=2
    assert liked['media_version']==data['media_version']
    if shown:
        photo = liked['media']
        assert photo and photo['offerId']==item['id'] and photo['sha256']==item['media']['sha256']
        assert photo['kind']=='同款参考' and photo['status']=='approved'
    else:
        assert liked['media'] is None


def remove_photo(api,item):
    current = detail(api,item)
    body = dict(id=str(uuid4()),operation='report',offer=item['id'],base=current['media_version'],
                revision=current['item']['revision'],reason='隔离演示 · 验证撤图后的回忆页')
    pending = api.call(A,MEDIA,'POST',body)
    assert pending['state']=='pending' and detail(api,item)['item']['media']
    decision = api.call('reviewer',MEDIA+'/'+body['id']+'/review','POST',
                        dict(ok=True,reason='隔离演示 · 采纳举报并下架'))
    assert decision['state']=='approved'
    after = detail(api,item)
    assert after['media_version']>current['media_version'] and after['item']['media'] is None


def read_only(events,forbidden=None):
    expect_write(events)
    if forbidden:
        urls = {forbidden['url']} | {v['url'] for v in forbidden['variants']}
        assert all(row['path'] not in urls for row in events), 'withdrawn image requested'


def texture(raw,rect):
    """A coarse non-blank check inside the decoded image, excluding rounded corners and badge.

    Matching the food itself still requires review of the original PNGs.
    """
    w,h,fmt = struct.unpack_from('<III',raw)
    assert fmt in (1,2) and len(raw)==16+4*w*h
    x,y,right,bottom = rect
    assert 0<=x<right<=w and 0<=y<bottom<=h and min(right-x,bottom-y)>=100
    colors = set()
    for row in range(y+(bottom-y)//6,y+(bottom-y)*2//3,3):
        for col in range(x+(right-x)//6,x+(right-x)*5//6,3):
            start = 16+4*(row*w+col)
            colors.add(tuple(c>>4 for c in raw[start:start+3]))
    assert len(colors)>=32, 'blank or flat image region'
    return len(colors)


def absent(ui,*words):
    nodes = ui.nodes()
    assert nodes and not any(word in row[key] for row in nodes for key in ('text','content-desc')
                             for word in words), 'unexpected private or stale content'


def thumbnail(ui,item,shown,report,page):
    label = credit(item)
    if shown:
        image = ui.wait(label,15,True)
        ui.wait('同款参考',10,True)
        safe_view(ui)
        guard(ui.serial,ui.avd)
        count = texture(adb(ui.serial,'exec-out','screencap',raw=True),bounds(image))
        report['imageColorBins'][page] = count
    else:
        ui.wait('暂无可用图片',10,True)
        absent(ui,label)
        # In history the third dish was already missing. Require a separate
        # fallback for the selected dish, not just that unrelated icon.
        if page=='history':
            nodes = ui.nodes()
            assert sum(row['content-desc']=='暂无可用图片' for row in nodes)==2
        else:
            absent(ui,'同款参考')


def receipt_screen(ui,rec,item,shown,report,detail_page):
    page = 'detail' if detail_page else 'list'
    see(ui,'记录详情' if detail_page else '用餐记录',HERO,YESTERDAY+' · 午餐 · 推荐',
        *((LOCATION+' · 单份 · ¥8.5',) if detail_page else (LOCATION+' · 单份','¥8.50')),'喜欢 · '+REASON)
    if detail_page:
        find(ui,'菜名、规格和金额保留确认当时的快照。')
    absent(ui,MANUAL,'单份 · ¥9')
    thumbnail(ui,item,shown,report,page)
    shot(ui,rec,page)


def journal(ui,out,item,shown,report):
    labels = HOME if shown else ('推荐历史','当时选定')
    with capture(ui,out,'recall-journal' if shown else 'recall-after',*labels) as rec:
        initial = ui.actions.get('tap',0)
        tap(ui,'记录')
        see(ui,'近 7 天 · 2 餐',MANUAL,HERO)
        shot(ui,rec,'timeline')
        tap(ui,'近 7 天 · 2 餐',YESTERDAY+'，1 餐')
        see(ui,'查看全部日期')
        receipt_screen(ui,rec,item,shown,report,False)
        tap(ui,HERO)
        receipt_screen(ui,rec,item,shown,report,True)
        report['detailTaps'].append(ui.actions['tap']-initial)
        tap(ui,'返回列表')
        see(ui,'查看全部日期',HERO)
        absent(ui,MANUAL)
        tap(ui,'查看全部日期',MANUAL)
        see(ui,'记录详情',SCOPE['day']+' · 午餐 · 手填',MANUAL,'¥6')
        absent(ui,'同款参考','本店实拍','暂无可用图片','暂无图片',REASON)
        shot(ui,rec,'manual')
        tap(ui,'返回列表')
        see(ui,'用餐记录',MANUAL,HERO)


def collection(ui,out,item,shown,report,history):
    page = 'history' if history else 'favorite'
    title = '推荐历史' if history else '收藏与避雷'
    def listed(record):
        see(ui,title,HERO)
        if history:
            see(ui,YESTERDAY+' · 午餐','当时选定','当时备选','清汤抄手','三丝汤面')
            ui.wait('同款参考 · ZhengZhou · CC BY-SA 4.0',15,True)
        else:
            see(ui,'收藏 · 1','取消收藏',LOCATION)
        thumbnail(ui,item,shown,record,page)

    tap(ui,'我的',title)
    settled(ui)
    ui.wait(HERO,15,True)
    safe_view(ui)
    with capture(ui,out,'recall-'+page+('-before' if shown else '-after'),title,HERO) as rec:
        listed(report)
        shot(ui,rec,page)
        # Check the offer served today, not the receipt's frozen Sunday price.
        start = len(requests)
        tap(ui,HERO)
        see(ui,'菜品详情',HERO,'¥9','单份',LOCATION.replace('·演示','（演示）'))
        if shown:
            ui.wait(credit(item),15,True)
            ui.wait('同款参考',10,True)
        else:
            find(ui,'暂无可用图片',False)
            absent(ui,credit(item),'同款参考')
        detail_reads(requests[start:],item,shown)
        shot(ui,rec,'current')
        tap(ui,'返回')
        listed(dict(imageColorBins={}))
        shot(ui,rec,'returned')
        read_only(requests[start:],None if shown else item['media'])


def detail_reads(events,item,shown):
    read_only(events,None if shown else item['media'])
    reads = [(e['method'],e['path'],e['auth'],e['status']) for e in events
             if e['path'].startswith('/v2/offers/') or e['path']=='/v2/selection/inspect']
    assert reads==[('GET','/v2/offers/'+item['id'],False,200),
                   ('POST','/v2/selection/inspect',True,200)], 'wrong or missing offer inspection'


def other_account(ui,out,trace,item):
    def empty_view(title,empty):
        see(ui,title,empty)
        absent(ui,HERO,MANUAL,REASON,'同款参考','取消收藏','当时选定')
        safe_view(ui)

    def empty_journal(rec,key):
        tap(ui,'记录')
        empty_view('用餐记录','还没有符合条件的就餐记录。')
        see(ui,'近 7 天 · 0 餐')
        shot(ui,rec,key)

    tap(ui,'我的','退出登录')
    ui.wait('已安全退出',15)
    index = len(trace.snapshots)
    start = len(requests)
    login(ui,B)
    settled(ui)
    assert len(trace.snapshots)>index and trace.snapshots[-1]['user']==B
    check_empty(trace.snapshots[-1])
    safe_view(ui)
    with capture(ui,out,'recall-other-journal',*HOME) as rec:
        shot(ui,rec,'home')
        empty_journal(rec,'empty')
    for page,title,empty in (
            ('favorite','收藏与避雷','收藏 · 0'),
            ('history','推荐历史','选定一道菜后，可以在这里回看。')):
        tap(ui,'我的',title)
        empty_view(title,empty)
        with capture(ui,out,'recall-other-'+page,title,empty) as rec:
            shot(ui,rec,'empty')
            # Use the direct tab. Back would expose the account screen.
            empty_journal(rec,'journal')
    read_only(requests[start:],item['media'])


def exercise(ui,out,db,api,trace,item,report):
    def stage(value):
        report['stage'] = value
        save(out/'tests'/'recall.json',report)
    baseline,other = identity(db,A),identity(db,B)
    stage('login-outside-capture')
    start = len(requests)
    launch(ui)
    login(ui,A)
    settled(ui)
    assert trace.snapshots[-1]['user']==A
    check_snapshot(trace.snapshots[-1],item,True)
    safe_view(ui)
    stage('sunday-lookup')
    journal(ui,out,item,True,report)
    assert photo_status([item],requests[start:])==[200]
    stage('favorites-and-recommendations')
    collection(ui,out,item,True,report,False)
    collection(ui,out,item,True,report,True)
    read_only(requests[start:])
    stage('approved-image-removal')
    remove_photo(api,item)
    start = len(requests)
    stage('refresh-without-relogin')
    index = len(trace.snapshots)
    with capture(ui,out,'recall-refresh','推荐历史',HERO) as rec:
        ui.wait(credit(item),10,True)
        shot(ui,rec,'before')
        begin = time.monotonic()
        tap(ui,'刷新')
        assert len(trace.snapshots)>index
        fresh = trace.snapshots[-1]
        assert fresh['user']==A and fresh['revision']==baseline['revision']
        assert fresh['media_version']>trace.snapshots[index-1]['media_version']
        check_snapshot(fresh,item,False)
        see(ui,'推荐历史',HERO,'当时选定')
        ui.wait('同款参考 · ZhengZhou · CC BY-SA 4.0',15,True)
        thumbnail(ui,item,False,report,'history')
        report['refreshMs'] = round((time.monotonic()-begin)*1000)
        shot(ui,rec,'after')
    stage('receipt-and-saved-after-refresh')
    journal(ui,out,item,False,report)
    collection(ui,out,item,False,report,False)
    collection(ui,out,item,False,report,True)
    read_only(requests[start:],item['media'])
    stage('second-account')
    other_account(ui,out,trace,item)
    assert identity(db,A)==baseline and identity(db,B)==other
    stage('capture-complete')


def run(out):
    out = out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private directory outside the repository')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    path = out/'tests'/'recall.json'
    report = dict(status='INCOMPLETE',stage='setup',apkSha256=digest,scope=SCOPE,
                  catalog='demo',formalRound=False,field='FIELD_PENDING',visualReview='REQUIRED',
                  fixture='Synthetic Sunday lunch on loopback TLS. Clock restored to Monday before login.',
                  detailTaps=[],imageColorBins={})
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
            if 'Success' not in adb(serial,'install',str(APK)):
                raise Blocked('installation failed')
            with sandbox(ids,catalog='demo') as (db,url,proxy,clock), UI(serial,out) as ui:
                guard(serial,owner)
                isolated(url)
                assert installed(ui,APK)==digest
                menu(db)
                api = Probe(url,CERT)
                item = prepare(api,clock)
                report.update(previousDay=YESTERDAY,originalCents=item['priceCents'],
                              currentCents=detail(api,item)['item']['priceCents'],photo=credit(item))
                proxy.inject = Trace()
                try:
                    exercise(ui,out,db,api,proxy.inject,item,report)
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
