"""D07 + US08. Verify withdrawal on a real receipt and in the private journal.

Use a new directory outside the checkout and the current isolated APK/TLS pair.
Supplement to media_journey.py, which still covers every moderation outcome.
Never use this synthetic colour card outside the disposable demo sandbox.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
import struct
import time

from client_lab import APK,CERT,find,findtap,requests,sandbox,settled
from demo_catalog import WEST,NOON_SCOPE
from device_record import Recording
from device_ui import UI
from lab import PRIMARY,Blocked,adb,devices
from layout_journey import guard,reach
import media_journey as m
from receipt_journey import QUICK,MEALS,quick_center
from storage_ui import identity,installed
from supply_journey import check_apk,owners
from verify import ROOT,save

STUDENT='studenta'
ME='/v2/me'
PLACE=WEST+' · 01 铁板'
DISH='宫保鸡丁'
LABEL='本店实拍 · '+m.ALIAS+' · 作者授权'
MISSING='暂无可用图片'
COLORS=tuple(bytes.fromhex(c) for c in ('F5BD32','91335B','273570','5584AF','E87A35','F1EFE7'))


def card_present(raw):
    """Require all six broad swatches on the actual screen, allowing JPEG rounding."""
    w,h,fmt=struct.unpack_from('<III',raw)
    assert fmt in (1,2) and len(raw)==16+4*w*h
    counts=[0]*len(COLORS)
    for y in range(4,h,8):
        for x in range(4,w,8):
            offset=16+4*(y*w+x)
            r,g,b=raw[offset:offset+3]
            for i,(rr,gg,bb) in enumerate(COLORS):
                if abs(r-rr)<=15 and abs(g-gg)<=15 and abs(b-bb)<=15:
                    counts[i]+=1
                    break
    return min(counts)>=25


def variant(events,url,uid):
    rows=[e for e in events if e['path'].startswith('/v2/media/'+uid+'/')]
    assert rows and all(e['path']==url and e['method']=='GET' and e['status']==200 and
                        not e['auth'] for e in rows), 'wrong media or missing retrieval'
    return len(rows)


def no_stale(events,uid):
    assert not any(e['path'].startswith('/v2/media/'+uid+'/') for e in events), \
        'Android attempted to fetch a withdrawn image'


def check_ledger(api,photo):
    state=identity(api.db,STUDENT)
    meal,=state['meals']
    assert (meal['name'],meal['offer'],meal['location'],meal['spec'],meal['priceCents'],
            meal['source'],meal['day'],meal['period'])==(
            DISH,api.uid,PLACE,'单份',1500,'推荐',NOON_SCOPE['day'],'午餐')
    assert not any(k in meal for k in ('media','media_version','placeId'))
    assert api.item['id']==api.uid and api.item['placeId']!=api.peer['placeId']
    for path in (ME,MEALS):
        result=api.req(path,STUDENT)
        row,=result['meals']
        assert row==dict(meal,media=photo,media_version=result['media_version'],placeId=api.item['placeId'])
        assert result['revision']==state['revision']
    assert not api.req(ME,'studentb')['meals']
    return state


class Watch:
    """Hold one in-memory synthetic /me response; refuse any cross-account replay."""
    def __init__(self,uid):
        self.uid=uid
        self.uploads=[]
        self.block=self.capture=self.replay=self.replayed=False
        self.saved=None
        self.fresh=0

    def __call__(self,app,env,start):
        path=env['PATH_INFO']
        if path==m.BASE and env['REQUEST_METHOD']=='POST':
            raw=env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
            env['wsgi.input']=BytesIO(raw)
            self.uploads.append(m.inspect_upload(json.loads(raw)))
        if self.block and path.startswith('/v2/media/'+self.uid+'/'):
            payload=b'{"error":"test_unavailable"}'
            start('503 Service Unavailable',[('Content-Type','application/json'),
                  ('Cache-Control','no-store'),('Content-Length',str(len(payload)))])
            return [payload]
        if not (path==ME and env['REQUEST_METHOD']=='GET' and
                (self.capture or self.replay or self.replayed)):
            return app(env,start)
        status=[]
        raw=b''.join(app(env,lambda code,headers:status.append((code,headers))))
        (code,headers),=status
        assert code.startswith('200 ')
        state=json.loads(raw)
        if state['user']==STUDENT:
            row,=[r for r in state['meals'] if r['offer']==self.uid]
            if self.capture:
                assert row['media']['offerId']==self.uid
                self.saved=raw
                self.capture=False
            elif self.replay:
                prior=json.loads(self.saved)
                assert (prior['uid'],prior['revision'])==(state['uid'],state['revision'])
                assert prior['meals'][0]['id']==row['id'] and row['media'] is None
                assert prior['media_version']<state['media_version']
                raw,self.saved=self.saved,None
                self.replayed=True
                self.replay=False
            elif self.replayed:
                assert row['media'] is None
                self.fresh+=1
        start(code,[(k,str(len(raw)) if k.lower()=='content-length' else v) for k,v in headers])
        return [raw]

def picture(ui,rec,tag,*,receipt,visible):
    if receipt:
        ui.wait('已记录',20,True)
        find(ui,PLACE)
        find(ui,'单份 · ¥15')
    else:
        ui.wait('近 7 天 · 1 餐',20,True)
        find(ui,PLACE+' · 单份')
        find(ui,'¥15')
    find(ui,DISH)
    ui.wait(LABEL if visible else MISSING,15,True)
    if not visible:
        assert all(m.ALIAS not in n[k] and '本店实拍' not in n[k]
                   for n in ui.nodes() for k in ('text','content-desc'))
    guard(ui.serial,ui.avd)
    rec.shot(tag)
    assert card_present(adb(ui.serial,'exec-out','screencap',raw=True))==visible, \
        'calibration image did not match current grant'


def record_meal(ui,api,watch,rec,photo,result):
    versions={v['width']:v['url'] for v in photo['variants']}
    assert versions[960]==photo['url'] and versions[360]!=versions[960]
    assert not identity(api.db,STUDENT)['meals']
    # Avoid a false positive from a cache hit on the detail screen. The exact
    # asset gets a transient error only here, then the real endpoint recovers.
    start=len(requests)
    watch.block=True
    try:
        m.detail(ui,api)
        find(ui,PLACE)
        ui.wait('暂无图片',15,True)
        rec.shot('detail-unavailable')
        findtap(ui,'就吃这个')
        ui.wait('本餐已选',20,True)
        find(ui,PLACE)
        reach(ui,QUICK,PRIMARY)
        x,y=quick_center(ui)
        rec.shot('selected')
        attempts=[e for e in requests[start:] if e['path'] in versions.values()]
        assert attempts and all(e['status']==503 for e in attempts)
        assert not identity(api.db,STUDENT)['meals']
        result['simulated503']=len(attempts)
    finally:
        watch.block=False
    watch.capture=True
    start=len(requests)
    ui.tap_xy(x,y)
    picture(ui,rec,'receipt',receipt=True,visible=True)
    events=requests[start:]
    index,=[i for i,e in enumerate(events) if e['path']==MEALS and e['method']=='POST']
    assert events[index]['status']==200 and events[index]['auth']
    assert watch.saved and not watch.capture
    assert not any(e['path'] in ('/v2/selection','/v2/preview') for e in events)
    result['receiptOriginal200']=variant(events[index+1:],versions[960],api.uid)
    start=len(requests)
    findtap(ui,'查看记录')
    picture(ui,rec,'thumbnail',receipt=False,visible=True)
    result['journalThumbnail200']=variant(requests[start:],versions[360],api.uid)
    return check_ledger(api,photo)


def refresh(ui,rec,tag):
    start=len(requests)
    ui.tap('刷新',True)
    deadline=time.monotonic()+20
    while not any(e['path']==ME and e['status']==200 for e in requests[start:]):
        if time.monotonic()>deadline:
            raise AssertionError('missing authenticated refresh')
        time.sleep(.1)
    settled(ui)
    picture(ui,rec,tag,receipt=False,visible=False)


def journey(a,b,api,proxy,out,result):
    def record(ui,label):
        print('US30',label,flush=True)
        return Recording(ui.serial,out,'meal-media-'+label,ui=ui)
    assert proxy.inject is None
    watch=Watch(api.uid)
    proxy.inject=watch
    try:
        m.login_as(a,m.AUTHOR)
        with record(a,'upload') as rec:
            path=m.submit(a,rec,api,watch.uploads)
        assert len(watch.uploads)==1 and watch.uploads[0]['clean']
        m.login_as(b,m.REVIEW)
        with record(b,'review') as rec:
            m.review(b,rec,'采纳')
        assert api.req(path,m.AUTHOR)['state']=='approved'
        photo=api.approved()
        result['finished'].append('approved')
        m.login_as(b,STUDENT)
        with record(b,'reader') as rec:
            baseline=record_meal(b,api,watch,rec,photo,result)
        result['finished'].append('receipt_and_journal')
        version=api.page()
        with record(a,'withdraw') as rec:
            m.review(a,rec,'撤回')
        assert api.req(path,m.AUTHOR)['state']=='withdrawn'
        # Deliberate 404 probes are server checks, before Android refresh begins.
        api.gone(photo,version)
        result['finished'].append('both_urls_404_and_page_409')
        start=len(requests)
        with record(b,'removed') as rec:
            watch.replay=True
            refresh(b,rec,'stale-then-current')
            assert watch.replayed and watch.saved is None and watch.fresh>=1
            result['retryReads']=watch.fresh
            no_stale(requests[start:],api.uid)
            refresh(b,rec,'journal-current')
            assert watch.fresh>result['retryReads']
            findtap(b,'选餐')
            picture(b,rec,'receipt-current',receipt=True,visible=False)
            no_stale(requests[start:],api.uid)
        result['finished'].append('refreshed_without_old_urls')
        m.login_as(b,STUDENT)
        with record(b,'restart') as rec:
            findtap(b,'记录')
            picture(b,rec,'journal',receipt=False,visible=False)
            findtap(b,DISH)
            find(b,'记录详情')
            find(b,PLACE+' · 单份 · ¥15')
            rec.shot('unchanged-bill')
        assert check_ledger(api,None)==baseline
        assert api.offer(api.peer['id'])['media']==api.peer['media']
        no_stale(requests[start:],api.uid)
        result.update(oldUrlRequestsAfterRefresh=0,priceCents=1500,mealCount=1)
        result['finished'].append('restart_and_original_bill')
    finally:
        proxy.inject=None
        watch.saved=None


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('assertions and new private folder required')
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    dest=out/'tests'/'meal-media.json'
    result=dict(status='INCOMPLETE',formalRound=False,visualReview='REQUIRED',
                apkSha256=digest,finished=[])
    save(dest,result)
    try:
        with devices(out/'avd.log',screen=PRIMARY) as ids:
            names=owners(ids)
            for serial in ids:
                guard(serial,names[serial])
                adb(serial,'shell','cmd','connectivity','airplane-mode','enable')
                adb(serial,'shell','svc','wifi','disable')
                adb(serial,'shell','svc','data','disable')
                guard(serial,names[serial])
                assert 'Success' in adb(serial,'install',str(APK))
            m.install_card(ids[0])
            with sandbox(ids,catalog='demo') as (db,url,proxy,clock), \
                    UI(ids[0],out/'screens') as a, UI(ids[1],out/'screens') as b:
                assert all(installed(ui,APK)==digest for ui in (a,b))
                api=m.Api(db,url,CERT)
                result['api']=api.calls
                journey(a,b,api,proxy,out,result)
                assert all(installed(ui,APK)==digest for ui in (a,b))
        result['status']='CAPTURED'
    except BaseException as failure:
        result['failureType']=type(failure).__name__
        raise
    finally:
        save(dest,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
