"""US30 scoped retest. Two idle views, one short-lived synthetic photo, isolated APK only."""
import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from client_lab import APK, CERT, findtap, requests, sandbox, settled
from device_ui import UI
from feedback_journey import safe_view
from idle_expiry import Hold, LEAD, advance
from lab import PRIMARY, Blocked, adb, devices
from layout_journey import guard
from meal_media_journey import LABEL, ME, MEALS, MISSING, STUDENT, card_present, no_stale, variant
import media_journey as m
from pilot_journey import HERO, LOCATION, SCOPE, SELECT, capture
from storage_ui import identity, installed
from supply_journey import check_apk, owners
from verify import ROOT, save

HOME='studentb'
EMPTY='面食 · 类别示意'


def bars():
    """Re-encode media_journey's synthetic bars without relying on a system picker."""
    with TemporaryDirectory() as tmp:
        src=Path(tmp)/'Bars.java'
        src.write_text('''import java.io.*;import javax.imageio.ImageIO;import java.awt.image.BufferedImage;
class Bars {public static void main(String[] args)throws Exception{
var input=ImageIO.read(System.in);
for(int w:new int[]{960,360}){
var img=new BufferedImage(w,w*2/3,BufferedImage.TYPE_INT_RGB);
var g=img.createGraphics();g.drawImage(input,0,0,w,w*2/3,null);g.dispose();
ImageIO.write(img,"jpeg",new File(w+".jpg"));}}}''',encoding='ascii')
        subprocess.run([Path(os.environ['JAVA_HOME'])/'bin/java','-Djava.awt.headless=true',src],
                       cwd=tmp,input=m.test_card(),check=True,timeout=30)
        images=[b64encode((Path(tmp)/f'{w}.jpg').read_bytes()).decode() for w in (960,360)]
        for image in images:
            m.check_jpeg(image)
        return images


def prepare(api):
    hero=api.req(SELECT,HOME,SCOPE)['items'][0]
    assert (hero['id'],hero['name'],hero['priceCents'])==(m.DISHES[0].uid,HERO,900)
    original,thumb=bars()
    key=str(uuid4())
    api.req(m.BASE,m.AUTHOR,dict(id=key,offer=hero['id'],operation='submit',revision=hero['revision'],
        reason='隔离色卡',base=api.req('/v2/bootstrap')['media_version'],
        photo=dict(jpeg=original,variants=[thumb],kind='本店实拍',author=m.ALIAS,license='作者授权',
                   consent=True,capturedAt=m.NOON-60,validUntil=m.NOON+90)))
    api.req(m.BASE+'/'+key+'/review',m.REVIEW,dict(ok=True,reason='隔离复核'))
    photo=api.offer(hero['id'])['media']
    assert photo['validUntil']==m.NOON+90 and {v['width'] for v in photo['variants']}=={960,360}
    meta=api.req('/v2/bootstrap')
    context=dict(SCOPE,revision=hero['revision'])
    context.update({k:meta[k] for k in ('media_version','catalog_version','config_version')})
    api.req(MEALS,STUDENT,dict(requestId=str(uuid4()),base=0,data=dict(offer=hero['id'],context=context)))
    return photo,identity(api.db,STUDENT)


def contract(api,photo,baseline,visible):
    hero=api.req(SELECT,HOME,SCOPE)['items'][0]
    assert (hero['id'],hero['name'],hero['priceCents'])==(photo['offerId'],HERO,900)
    expected=photo if visible else None
    assert hero['media']==api.offer(hero['id'])['media']==expected
    assert not api.req(ME,HOME)['meals'] and identity(api.db,STUDENT)==baseline
    meal,=baseline['meals']
    assert (meal['offer'],meal['name'],meal['location'],meal['priceCents'],meal['source'])==(
        hero['id'],HERO,LOCATION,900,'推荐')
    for path in (ME,MEALS):
        state=api.req(path,STUDENT)
        assert state['revision']==baseline['revision'] and state['meals']==[
            dict(meal,media=expected,media_version=state['media_version'],placeId=hero['placeId'])]
    for v in photo['variants']:
        api.req(v['url'],status=200 if visible else 404)


def broken_restore(api,photo):
    # R03: restored text expiry used to compare greater than every SQLite integer.
    assert api.db.name=='isolated.sqlite' and photo['author']==m.ALIAS and photo['validUntil']==m.NOON+90
    with closing(m.server.connect(api.db)) as conn,conn:
        changed=conn.execute("""UPDATE media_changes SET expires='unknown'
            WHERE operation='submit' AND state='approved' AND offer=? AND asset=? AND expires=?""",
            (photo['offerId'],photo['asset'],photo['validUntil']))
        assert changed.rowcount==1


def check(rows,journal,visible):
    labels=[n['text'] for n in rows]
    desc=[n['content-desc'] for n in rows]
    needed=('近 7 天 · 1 餐',SCOPE['day']+' · 午餐 · 推荐',LOCATION+' · 单份','¥9') if journal else (
        '午餐吃什么？',LOCATION.replace('·演示','（演示）'),'¥9','就吃这个')
    assert HERO in labels and all(term in labels for term in needed)
    if visible:
        assert desc.count(LABEL)==1 and '本店实拍' in labels
    else:
        assert (MISSING in desc if journal else EMPTY in labels)
        assert not any(m.ALIAS in t or '本店实拍' in t for t in labels+desc)


def blocked(events):
    assert len(events)==2 and all(r['path']==ME and r['method']=='GET' and r['auth'] and
                                  r['status']==0 for r in events),'two pending, unanswered reads required'


def shot(ui,rec,journal,tag,visible):
    safe_view(ui)
    check(ui.nodes(),journal,visible)
    png=rec.shot(tag)
    guard(ui.serial,ui.avd)
    assert card_present(adb(ui.serial,'exec-out','screencap',raw=True))==visible,'unexpected colour card'
    return png.name


def refresh(ui):
    index=len(requests)
    # Home keeps Refresh below the alternatives. The journal has a toolbar action.
    findtap(ui,'刷新')
    limit=monotonic()+10
    while not any(r['path']=='/v2/bootstrap' and r['status']==200 for r in requests[index:]):
        assert monotonic()<limit,'bootstrap did not complete'
        sleep(.1)
    settled(ui)
    return index


def observe(a,b,home,journal,api,photo,baseline,proxy,clock,report):
    hold=Hold(proxy.inject)
    proxy.inject=hold
    end=photo['validUntil']
    deadline=advance(clock,end)
    def both(tag,visible=False):
        with ThreadPoolExecutor(2) as pool:
            left=pool.submit(shot,a,home,False,tag,visible)
            right=pool.submit(shot,b,journal,True,tag,visible)
            report[tag]=dict(home=left.result(),journal=right.result(),elapsed=round(monotonic()-deadline+LEAD,3))
    try:
        for ui,w in ((a,960),(b,360)):
            start=refresh(ui)
            ui.wait(LABEL,12,True)
            url=next(v['url'] for v in photo['variants'] if v['width']==w)
            report[f'gets{w}']=variant(requests[start:],url,photo['offerId'])
        hold.pause=True
        cut=len(requests)
        actions=(a.actions.copy(),b.actions.copy())
        both('before',True)
        assert monotonic()<deadline-3
        sleep(max(0,deadline-2-monotonic()))
        check(a.nodes(),False,True)
        check(b.nodes(),True,True)
        assert monotonic()<deadline
        sleep(max(0,deadline+1.25-monotonic()))
        assert hold.waiting.wait(2)
        both('expired')
        blocked(requests[cut:])
        assert not hold.timed_out and not hold.release.is_set()
        hold.release.set()
        for ui in (a,b):
            settled(ui)
        both('recovered')
        assert len(hold.waits)==2 and not hold.timed_out
        assert (a.actions,b.actions)==actions
        assert sum(r['path']=='/v2/bootstrap' and r['status']==200 for r in requests[cut:])==2
        no_stale(requests[cut:],photo['offerId'])
        assert all(r['status']==200 and (r['method']=='GET' or r['path']==SELECT) for r in requests[cut:])
        report.update(idleActions=0,automaticSnapshots=2,expiredAndroidGets=0)
    finally:
        hold.release.set()
        proxy.inject=hold.observe
        clock.side_effect=None
        clock.return_value=end
        report.update(leadSeconds=LEAD,heldSeconds=hold.waits,timedOut=hold.timed_out)
    contract(api,photo,baseline,False)
    broken_restore(api,photo)
    start=refresh(a)
    refresh(b)
    both('invalid-restore')
    no_stale(requests[start:],photo['offerId'])
    assert all(r['status']==200 for r in requests[start:])
    contract(api,photo,baseline,False)
    report.update(unchangedMealCount=1,priceCents=900,expired404=2,invalidRestore404=2,invalidRestoreAndroidGets=0)


def run(out):
    out=out.resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('assertions and new private folder required')
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    dest=out/'tests'/'home-journal-expiry.json'
    report=dict(status='INCOMPLETE',formalRound=False,visualReview='REQUIRED',apkSha256=digest)
    save(dest,report)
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
            with sandbox(ids,catalog='demo') as (db,url,proxy,clock), \
                    UI(ids[0],out/'screens') as a, UI(ids[1],out/'screens') as b:
                assert all(installed(ui,APK)==digest for ui in (a,b))
                api=m.Api(db,url,CERT)
                photo,baseline=prepare(api)
                contract(api,photo,baseline,True)
                m.login_as(a,HOME)
                m.login_as(b,STUDENT)
                findtap(b,'记录')
                for ui in (a,b):
                    ui.wait(LABEL,12,True)
                    safe_view(ui)
                with capture(a,out,'expiry-home') as home,capture(b,out,'expiry-journal') as journal:
                    observe(a,b,home,journal,api,photo,baseline,proxy,clock,report)
                assert all(installed(ui,APK)==digest for ui in (a,b))
        report['status']='CAPTURED'
    except BaseException as failure:
        report['failureType']=type(failure).__name__
        raise
    finally:
        save(dest,report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
