"""US10 DEMO. One new 1440 × 3200 lab AVD, synthetic lunch and loopback TLS.

Run python tools/pilot_journey.py <new-private-folder> with the lab debug APK.
Login is outside all recordings. Synthetic results are never student pilot data.
"""
import argparse
from contextlib import closing, contextmanager, suppress
import gzip
import json
from pathlib import Path
import time

from client_lab import APK, CERT, find, launch, login, requests, sandbox, server, settled
from demo_catalog import MAIN, NOODLES, NOON_SCOPE as SCOPE, NOON, coverage
from device_record import Recording
from device_ui import UI
from feedback_journey import safe_view
from lab import PRIMARY, Blocked, adb, avd_name, devices, read_screen
from layout_journey import CTA, guard, measure, reach
from review import media_widths
from receipt_journey import A, B, QUICK, quick_center, see, tap, undone
from storage_ui import identity, installed
from supply_journey import check_apk
from verify import ROOT, isolated, save


SELECT = '/v2/selection'
HERO, SECOND, MISSING = '牛肉炒河粉','清汤抄手','三丝汤面'
HARD = dict(strict=True,light=True,exclude=['花生'])
BADGE = '隔离演示 · 2026-12-21 午餐 · 非实际在售'
LOCATION = MAIN+' · '+NOODLES
PRICES = [900,950,1000]


class Trace:
    """Observe the app's actual responses in memory. Never persist account or request bodies."""
    def __init__(self):
        self.results = []
        self.snapshots = []

    def __call__(self,app,env,start):
        response = app(env,start)
        path = env['PATH_INFO']
        if path not in (SELECT,'/v2/me'):
            return response
        raw = b''.join(response)
        data = json.loads(gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw)
        if path==SELECT:
            self.results.append(data)
        elif env['REQUEST_METHOD']=='GET':
            self.snapshots.append(data)
        return [raw]

    def latest(self,index):
        assert len(self.results)>index, 'a fresh server recommendation was required'
        return self.results[-1]


def menu(db):
    with closing(server.connect(db)) as c:
        result = coverage(c)
    assert result['day']==SCOPE['day'] and result['period']==SCOPE['period']
    assert (result['campusOffers'],result['serving'],result['servingWithImage'])==(36,30,16)
    assert result['offers']==256
    assert result['nearby']==dict(offers=220,places=80,pending=220,withImage=40,deliveryHints=17)
    assert result['guestYuehai']['eligible']==23 and result['guestYuehai']['eligibleWithImage']==13
    assert [r['priceCents'] for r in result['guestYuehai']['top']]==PRICES
    assert result['fieldStatus']=='FIELD_PENDING'
    return result


def checked(data):
    """Independent safety constraints on every row, including the two alternatives."""
    assert data['server_time']==NOON and all(data[k]==v for k,v in SCOPE.items())
    assert data['state'] in ('ok','filtered')
    effective = data['effective']
    items = data['items']
    assert (data['state']=='ok')==bool(items)
    assert len({r['id'] for r in items})==len(items)
    for row in items:
        assert row['status']=='供应' and row['supplyState']=='verified'
        assert row['checked']==SCOPE['day'] and row['period']==SCOPE['period'] and row['campus']==SCOPE['campus']
        assert row['verifiedAt']<=NOON<row['expiresAt']
        assert row['source']=='隔离演示 · 非实际在售' and row['place'].endswith('·演示')
        assert row['priceCents'] is not None and 0<=row['priceCents']<=effective['budget']*100
        assert row['id'] not in effective['skipped']
        if effective['place']:
            assert row['place']==effective['place']
        if effective['avoids'] or effective['light'] or effective['strict']:
            assert row['ingredientState']=='verified' and row['ingredientVerifiedAt']<=NOON<row['ingredientExpiresAt']
            assert set(effective['avoids'])<=set(row['knownFree'])
        if effective['strict']:
            assert '不辣' in row['tags'] and '香辣' not in row['tags']
        if effective['light']:
            assert '清淡' in row['tags']
        photo = row.get('media')
        if photo:
            assert photo['offerId']==row['id'] and photo['status']=='approved' and photo['kind']=='同款参考'
            assert photo['author'] and photo['license'] and photo['url'].startswith('/v2/media/'+row['id']+'/')
            assert photo['validUntil'] is None or photo['validUntil']>NOON
    return items


def hard(data,budget):
    effective = data['effective']
    assert effective['strict'] and effective['light'] and effective['avoids']==['花生']
    assert effective['budget']==budget and effective['budgetSource']=='meal'
    return checked(data)


def filtered(data):
    assert not hard(data,8) and data['state']=='filtered' and data['total']==0
    trial = data['suggestion']
    assert (trial['budget'],trial['addedCount'],trial['name'],trial['priceCents'])==(10,1,SECOND,950)
    assert trial['added'][0]['stall']==NOODLES and trial['added'][0]['place']==MAIN


def credit(row):
    photo = row['media']
    return ' · '.join(photo[k] for k in ('kind','author','license'))


def photo_status(rows,events):
    results = []
    for row in rows:
        photo = row.get('media')
        if not photo:
            results.append(None)
            continue
        urls = {photo['url']} | {variant['url'] for variant in photo['variants']}
        seen = [e for e in events if e['path'] in urls]
        assert seen and all(e['method']=='GET' and not e['auth'] and e['status']==200 for e in seen)
        results.append(200)
    return results


def expect_write(events,resource=None):
    writes = [e for e in events if e['method']!='GET' and
              e['path'] not in (SELECT,'/v2/selection/inspect','/v2/directory','/v1/login')]
    if resource is None:
        assert not writes, 'unexpected state change'
    else:
        assert len(writes)==1
        row = writes[0]
        assert row['path']=='/v2/me/'+resource and row['method']=='POST' and row['auth'] and row['status']==200


def receipt(before,after,hero):
    meal, = after['meals']
    assert not before['meals'] and after==dict(before,revision=before['revision']+1,meals=[meal])
    assert (meal['offer'],meal['name'],meal['priceCents'],meal['location'],meal['spec'])==(
        hero['id'],HERO,900,LOCATION,'单份')
    assert meal['day']==SCOPE['day'] and meal['period']==SCOPE['period'] and meal['source']=='推荐'
    assert not any(meal[k] for k in ('rating','note','comment','action'))
    return meal


def readback(data,meal,hero):
    assert len(data['meals'])==1
    row = data['meals'][0]
    assert all(row[k]==meal[k] for k in meal)
    assert row['media']['offerId']==hero['id'] and row['media']['sha256']==hero['media']['sha256']
    assert row['placeId']==hero['placeId']


def after_meal(data,hero):
    first = checked(data)[0]
    assert first['id']!=hero['id'] and first['name']==SECOND
    assert first['comparison']['key']=='recent' and '近期' in first['shortReason']
    return first


def shot(ui,rec,label):
    safe_view(ui)
    rec.shot(label)


@contextmanager
def capture(ui,out,name):
    with Recording(ui.serial,out,name,ui=ui) as rec:
        try:
            yield rec
        except Exception:
            # Login is never inside a recording. Also check the current page
            # before acquiring an interrupted-run PNG and preserve the original error.
            with suppress(Exception):
                shot(ui,rec,'interrupted')
            raise


def one_tap(ui,label):
    count = ui.actions.get('tap',0)
    tap(ui,label)
    assert ui.actions.get('tap',0)==count+1
    return 1


def new_rank(ui,trace,label):
    index = len(trace.results)
    tap(ui,label)
    find(ui,'本餐条件')
    return trace.latest(index)


def guest(ui,out,trace,result):
    start = len(requests)
    with capture(ui,out,'pilot-cold') as rec:
        begin = time.monotonic()
        launch(ui)
        ui.wait('隔离演示 · 非实际在售',20,True)
        result['coldWelcomeMs'] = round(1000*(time.monotonic()-begin))
        shot(ui,rec,'welcome')
        begin = time.monotonic()
        ui.tap('游客访问',True)
        ui.wait(HERO,22,True)
        settled(ui)
        first = trace.latest(0)
        top = checked(first)
        assert [r['priceCents'] for r in top]==PRICES and first['total']==23
        hero,second,_ = top
        assert hero['name']==HERO and hero['stall']==NOODLES and hero['spec']=='单份'
        assert second['name']==SECOND and second['windowId']==hero['windowId']
        ui.wait(credit(hero),18,True)
        result['guestToHeroMs'] = round(1000*(time.monotonic()-begin))
        shot(ui,rec,'first')
        nodes = ui.nodes()
        geometry = measure(nodes,PRIMARY,rec.info['screens'][-1]['content_px'])
        result['first'] = {k:geometry[k] for k in ('heroPx','heroFraction','images','actionVisible',
                                                  'actionWidthDp','actionHeightDp','actionPx')}
        visible = {n['text'] for n in nodes}
        assert {HERO,'¥9',LOCATION,'同款参考',BADGE,hero['shortReason'],'单份 · 午餐 · 12:00 核实'}<=visible
        assert geometry['heroPx'] and geometry['actionVisible'], 'missing hero or clipped primary action'
        assert ui.actions.get('swipe',0)==0 and ui.focus(CTA)
        result['guestSelectTaps'] = one_tap(ui,CTA)
        see(ui,'这餐选好了','本餐已选',HERO,'尚未记餐，吃过后再确认。',QUICK)
        shot(ui,rec,'selected')
        tap(ui,'取消选定')
        see(ui,'本餐条件',CTA,hero['shortReason'])
        assert not any(n['text'] in ('本餐已选',QUICK) for n in ui.nodes())
        shot(ui,rec,'cancelled')
        tap(ui,'为什么')
        see(ui,'为什么选这道',HERO+' · ¥9','默认预算 15 元 · 午餐','共 23 道符合条件 · 当前第 1')
        shot(ui,rec,'why')
        tap(ui,'收起依据')
        for i,row in enumerate(top[1:],2):
            see(ui,row['name'],credit(row))
            shot(ui,rec,'alternative-'+str(i))
        result['imageHttp'] = photo_status(top,requests[start:])
        sizes=media_widths(top)
        result['servedWidthsByRank']=sizes
        assert sizes[0]==[1920] and all(v and max(v)<=500 for v in sizes[1:]), 'unexpected photo variant'
        result['top'] = [dict(dish=row['name'],shop=row['place'],window=row['stall'],
                              priceCents=row['priceCents'],reason=row['shortReason'],
                              verifiedAt=row['verifiedAt'],expiresAt=row['expiresAt'],
                              mediaRevision=row['media']['revision'],visibleCredit=credit(row)) for row in top]
        result['pins'] = {k:first[k] for k in ('server_time','catalog_version','media_version',
                                               'config_version','rating_version')}
    expect_write(requests[start:])
    assert not any(e['auth'] for e in requests[start:])
    return hero


def controls(ui,out,trace,hero):
    start = len(requests)
    with capture(ui,out,'pilot-conditions') as rec:
        switched = checked(new_rank(ui,trace,'换一道'))[0]
        assert switched['name']==SECOND and switched['id']!=hero['id']
        see(ui,SECOND,switched['shortReason'],credit(switched))
        shot(ui,rec,'switched')
        next_page = new_rank(ui,trace,'卖完了，换一道')
        replacement = checked(next_page)[0]
        assert switched['id'] in next_page['effective']['skipped']
        assert replacement['windowId']==switched['windowId'] and '同窗口替换' in replacement['reasons']
        see(ui,'已跳过 1 道','同窗口替换',replacement['name'])
        shot(ui,rec,'same-window')
        original = new_rank(ui,trace,'撤销跳过')
        assert checked(original)[0]['id']==hero['id'] and not original['effective']['skipped']
        see(ui,hero['shortReason'],CTA)
        shot(ui,rec,'skip-undone')
        index = len(trace.results)
        tap(ui,'调整条件','12 元','取消')
        see(ui,'15 元 · 默认预算',HERO)
        assert len(trace.results)==index
        tap(ui,'调整条件','自定预算')
        find(ui,'本餐金额')
        ui.field(0,'8')
        tap(ui,'清淡','只看已确认不辣','花生')
        shot(ui,rec,'strict-draft')
        empty = new_rank(ui,trace,'应用条件')
        filtered(empty)
        see(ui,'8 元 · 仅本餐',empty['message'],'预算加 2 元 · 新增 1 道',SECOND+' · ¥9.5','调到 10 元')
        assert not any(n['text'] in (CTA,QUICK,'换一道') for n in ui.nodes())
        shot(ui,rec,'empty')
        trial = new_rank(ui,trace,'调到 10 元')
        row, = hard(trial,10)
        assert row['id']==empty['suggestion']['id']
        see(ui,SECOND,'10 元 · 仅本餐','撤销本次调整',credit(row))
        shot(ui,rec,'adjusted')
        filtered(new_rank(ui,trace,'撤销本次调整'))
        see(ui,'8 元 · 仅本餐',empty['message'])
        shot(ui,rec,'trial-undone')
        tap(ui,'调整条件','12 元')
        safe = new_rank(ui,trace,'应用条件')
        pictured,missing = hard(safe,12)
        assert pictured['name']==SECOND and missing['name']==MISSING and not missing['media']
        tap(ui,'为什么')
        see(ui,'已排除含有 花生 或配料不明的菜','只看已核实不辣的菜','只看清淡的菜')
        shot(ui,rec,'why-strict')
        tap(ui,'收起依据')
        see(ui,MISSING,'面食 · 类别示意')
        shot(ui,rec,'mixed')
    expect_write(requests[start:])
    assert not any(e['auth'] for e in requests[start:])


def sign_in(ui,trace):
    start = len(requests)
    count = len(trace.snapshots)
    rank = len(trace.results)
    launch(ui)
    login(ui,A)
    settled(ui)
    assert any(e['path']=='/v2/me' and e['auth'] and e['status']==200 and e['method']=='GET'
               for e in requests[start:])
    assert len(trace.snapshots)>count
    expect_write(requests[start:])
    return trace.snapshots[-1],trace.latest(rank)


def choose_and_save(ui,rec,db,hero,result):
    before = identity(db,A)
    see(ui,'本餐条件',HERO,credit(hero))
    start = len(requests)
    taps = one_tap(ui,CTA)
    see(ui,'本餐已选',HERO,'尚未记餐，吃过后再确认。',QUICK)
    expect_write(requests[start:],'history')
    selected = identity(db,A)
    assert not selected['meals'] and len(selected['history'])==len(before['history'])+1
    assert selected['history'][0]['chosen']==hero['id']
    reach(ui,QUICK,PRIMARY)
    xy = quick_center(ui)
    shot(ui,rec,'selected')
    start = len(requests)
    prior = ui.actions.get('tap',0)
    ui.tap_xy(*xy)
    ui.wait('已记录',22,True)
    see(ui,'2026-12-21 · 午餐',HERO,LOCATION,'单份 · ¥9',credit(hero))
    shot(ui,rec,'receipt')
    see(ui,'撤销记餐','继续选餐')
    expect_write(requests[start:],'meals')
    assert ui.actions.get('tap',0)==prior+1
    assert not any(e['path'] in (SELECT,'/v2/preview') for e in requests[start:])
    assert not any(n['text'] in (CTA,QUICK,'本餐条件') for n in ui.nodes())
    meal = receipt(selected,identity(db,A),hero)
    result['mealTaps'].append(dict(select=taps,confirm=ui.actions['tap']-prior))
    return selected,meal


def save_and_return(ui,out,db,trace,hero,result):
    with capture(ui,out,'pilot-receipt-undo') as rec:
        before,_ = choose_and_save(ui,rec,db,hero,result)
        start = len(requests)
        tap(ui,'撤销记餐')
        see(ui,'已撤销记餐','本餐条件',HERO,CTA)
        expect_write(requests[start:],'undo')
        undone(before,identity(db,A))
        shot(ui,rec,'undone')
        tap(ui,'记录')
        see(ui,'近 7 天 · 0 餐','还没有符合条件的就餐记录。')
        shot(ui,rec,'empty-ledger')
        tap(ui,'选餐')
    with capture(ui,out,'pilot-receipt') as rec:
        _,meal = choose_and_save(ui,rec,db,hero,result)
        saved = identity(db,A)
        start = len(requests)
        again = new_rank(ui,trace,'继续选餐')
        following = after_meal(again,hero)
        see(ui,SECOND,following['shortReason'],credit(following))
        shot(ui,rec,'reranked')
        tap(ui,'为什么')
        find(ui,'近期吃过的菜会少推荐',False)
        shot(ui,rec,'recent')
        tap(ui,'收起依据')
        result['afterMeal'] = dict(dish=following['name'],reason=following['shortReason'])
        expect_write(requests[start:])
        assert identity(db,A)==saved
    return meal,saved


def discover(ui,out,trace):
    start = len(requests)
    with capture(ui,out,'pilot-store') as rec:
        tap(ui,'发现')
        ui.wait('周边商家',20,True)
        ui.field(0,SECOND[:-1])
        ui.wait(SECOND,20,True)
        see(ui,MAIN,'进店')
        shot(ui,rec,'search')
        tap(ui,'进店')
        see(ui,'返回发现',MAIN,NOODLES)
        shot(ui,rec,'inside')
        for name,label in ((SECOND,'photo'),(MISSING,'missing')):
            ui.field(0,name[:-1])
            find(ui,name)
            tap(ui,name)
            see(ui,'菜品详情',name,LOCATION,'午餐 12:00 核实 · 2026-12-21','价格与供应有效至 12-21 15:00')
            if name==SECOND:
                ref = next(row for p in trace.results for row in p['items'] if row['name']==SECOND)
                find(ui,credit(ref))
            else:
                find(ui,'面食 · 暂无可用图片')
                assert not any(n['content-desc'].startswith('同款参考 ·') for n in ui.nodes())
            shot(ui,rec,label)
            ui.back()
            find(ui,'返回发现')
        tap(ui,'返回发现')
        find(ui,'周边商家')
        assert any(n['editable']=='true' and n['text']==SECOND[:-1] for n in ui.nodes())
        shot(ui,rec,'back')
    expect_write(requests[start:])
    assert any(e['path']=='/v2/directory' and e['status']==200 for e in requests[start:])


def exercise(ui,out,db,trace,result):
    def stage(name):
        result['stage'] = name
        save(out/'tests'/'pilot.json',result)

    baseline = identity(db,A)
    other = identity(db,B)
    stage('cold-start')
    hero = guest(ui,out,trace,result)
    stage('change-empty-recover')
    controls(ui,out,trace,hero)
    assert identity(db,A)==baseline
    stage('student-login-outside-capture')
    initial,page = sign_in(ui,trace)
    assert not initial['meals'] and checked(page)[0]['id']==hero['id']
    assert page['effective']['budget']==15 and not page['effective']['avoids']
    stage('meal-undo-and-rerecommend')
    meal,saved = save_and_return(ui,out,db,trace,hero,result)
    stage('store-photos')
    discover(ui,out,trace)
    stage('restart-login-outside-capture')
    start = len(requests)
    cloud,page = sign_in(ui,trace)
    readback(cloud,meal,hero)
    following = after_meal(page,hero)
    with capture(ui,out,'pilot-return') as rec:
        see(ui,SECOND,following['shortReason'])
        shot(ui,rec,'rerank')
        tap(ui,'记录')
        see(ui,'近 7 天 · 1 餐',HERO,credit(hero))
        photo_status([hero],requests[start:])
        shot(ui,rec,'cloud')
        tap(ui,HERO)
        see(ui,'记录详情','2026-12-21 · 午餐 · 推荐',LOCATION+' · 单份 · ¥9')
        shot(ui,rec,'same-meal')
    expect_write(requests[start:])
    assert identity(db,A)==saved and identity(db,B)==other
    media = [e for e in requests if e['path'].startswith('/v2/media/')]
    assert all(e['status']==200 and not e['auth'] and e['method']=='GET' for e in media)
    result.update(mediaRequests=len(media),verifiedCloudMeals=1,guestWrites=0,undoCount=1,
                  unresolvedVisuals='Review raw PNGs and video for image matching, clipping and legibility')
    stage('capture-complete')


def run(out):
    out = out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private directory outside the repository')
    digest = check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report = out/'tests'/'pilot.json'
    result = dict(status='INCOMPLETE',stage='setup',apkSha256=digest,scope=SCOPE,mealTaps=[],
                  catalog='demo',formalRound=False,field='FIELD_PENDING',visualReview='REQUIRED',
                  fixture='synthetic local HTTPS. Timings and taps describe the automated journey only.')
    save(report,result)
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
                assert installed(ui,APK)==digest and clock.return_value==NOON
                result['data'] = menu(db)
                proxy.inject = Trace()
                try:
                    exercise(ui,out,db,proxy.inject,result)
                finally:
                    proxy.inject = None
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
