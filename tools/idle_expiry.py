"""US30: two views of one expiring synthetic grant. Only called from media_journey.

Business time advances in the disposable HTTPS sandbox. A bounded barrier holds
automatic account reads until the local expiry is visible on both devices.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic,sleep
from uuid import uuid4

from client_lab import find,findtap,requests,settled
from demo_catalog import NOON_SCOPE,WEST
from device_ui import bounds
from lab import adb
from layout_journey import guard
from meal_media_journey import card_present
from recall_journey import texture
from verify import save

STUDENT='studenta'
LEAD=25
HOLD_LIMIT=7.5  # Below CloudApi's 10 second read timeout. No delay on media requests.


class Hold:
    def __init__(self,observe):
        self.observe=observe
        self.pause=self.timed_out=False
        self.waiting=Event()
        self.release=Event()
        self.waits=[]

    def __call__(self,app,env,start):
        if self.pause and not self.release.is_set() and env['PATH_INFO']=='/v2/me' and env['REQUEST_METHOD']=='GET':
            begin=monotonic()
            self.waiting.set()
            if not self.release.wait(HOLD_LIMIT):
                self.timed_out=True
            self.waits.append(round(monotonic()-begin,3))
        return self.observe(app,env,start) if self.observe else app(env,start)


def history(api):
    state=api.req('/v2/me',STUDENT)
    assert not state['meals'] and not state['history']
    snapshot=api.req('/v2/bootstrap')
    context=dict(NOON_SCOPE,revision=api.item['revision'])
    context.update({key:snapshot[key] for key in ('catalog_version','media_version','config_version')})
    ids=[api.uid,api.peer['id']]
    data=dict(ids=ids,chosen=api.uid,day=context['day'],period=context['period'],context=context)
    api.req('/v2/me/history',STUDENT,dict(requestId=str(uuid4()),base=state['revision'],data=data))
    rows=api.req('/v2/me',STUDENT)['history']
    assert len(rows)==1 and rows[0]['ids']==ids and rows[0]['chosen']==api.uid
    return rows


def advance(clock,end):
    assert clock.side_effect is None and end-clock.return_value>LEAD
    start=monotonic()
    clock.side_effect=lambda:end-LEAD+int(monotonic()-start)
    return start+LEAD


def counts(before,after,photo,peer):
    def matching(events,grant):
        prefix='/v2/media/'+grant['offerId']+'/'
        return [r for r in events if r['path'].startswith(prefix)]
    def ok(rows,grant):
        allowed={v['url'] for v in grant['variants']}
        assert rows and all(row['method']=='GET' and not row['auth'] and row['status']==200 and
                            row['path'] in allowed for row in rows)
    stale=matching(after,photo)
    assert not stale,'expired original or thumbnail requested by Android'
    variants=matching(before,photo)
    other=matching(before,peer)
    ok(variants,photo)
    ok(other,peer)
    original,thumb=[sum(r['path']==v['url'] for r in variants) for v in photo['variants']]
    assert original and thumb,'both the original and thumbnail must be fetched'
    return dict(original200=original,thumbnail200=thumb,reference200=len(other),expiredGets=len(stale))


def verify_view(rows,live,ref,is_history,visible):
    labels=[r['text'] for r in rows]
    desc=[r['content-desc'] for r in rows]
    assert labels.count('宫保鸡丁')==(2 if is_history else 1)
    if is_history:
        assert all(tag in labels for tag in ('推荐历史','当时选定','当时备选','同款参考'))
        assert desc.count(ref)==1 and desc.count('暂无可用图片')==int(not visible)
    else:
        assert '菜品详情' in labels and WEST.replace('·演示','（演示）')+' · 01 铁板' in labels
        assert labels.count('饭类 · 暂无可用图片')==int(not visible)
    if visible:
        assert '本店实拍' in labels and desc.count(live)==1
    else:
        assert not any(key in label for label in labels+desc
                       for key in ('本店实拍',live.split(' · ')[1],'用户自摄','图片版本','举报错图','查看出处与授权'))


def history_cover(rows,desc,title):
    rect=next(bounds(r) for r in rows if r['content-desc']==desc)
    label=next(bounds(r) for r in rows if r['text']==title)
    assert rect[2]<=label[0] and rect[1]<label[3] and rect[3]>label[1], 'wrong row'
    return rect


def inspect(ui,record,tag,live,ref,is_history,visible):
    """Read only. No find(), scrolling, taps or navigation during the idle interval."""
    start=monotonic()
    rows=ui.nodes()
    png=record.shot(tag)
    guard(ui.serial,ui.avd)
    raw=adb(ui.serial,'exec-out','screencap',raw=True)
    verify_view(rows,live,ref,is_history,visible)
    assert card_present(raw)==visible,'unexpected synthetic colour card on screen'
    result=dict(png=png.name,card=visible,elapsed=round(monotonic()-start,3))
    if is_history:
        history_cover(rows,live if visible else '暂无可用图片','当时选定')
        result['referenceBins']=texture(raw,history_cover(rows,ref,'当时备选'))
    return result


def observe_expiry(a,b,detail_rec,history_rec,clock,proxy,photo,peer,report):
    """Both devices are signed in and display the corresponding detail / history."""
    def credit(grant):
        return ' · '.join(grant[k] for k in ('kind','author','license'))
    live,ref=credit(photo),credit(peer)
    assert peer['kind']=='同款参考' and peer['validUntil'] is None and photo['kind']=='本店实拍'
    assert photo['offerId']!=peer['offerId']
    end=photo['validUntil']
    # Read the original terms before advancing time. Refresh restores the detail to the top.
    findtap(a,'查看出处与授权')
    find(a,'用户自摄 · 仅授权食间展示')
    find(a,'关联此窗口与规格 · 图片版本 '+str(photo['revision'])+' · 授权至 ',False)
    detail_rec.shot('source')
    hold=Hold(proxy.inject)
    first=len(requests)
    deadline=advance(clock,end)
    proxy.inject=hold
    cut=None
    def elapsed():
        return round(monotonic()-deadline+LEAD,3)
    try:
        # Each bootstrap starts a new Android elapsedRealtime anchor.
        for ui in (a,b):
            index=len(requests)
            ui.tap('刷新',True)
            limit=monotonic()+10
            while not any(r['path']=='/v2/bootstrap' and r['status']==200 for r in requests[index:]):
                if monotonic()>limit:
                    raise AssertionError('manual snapshot bootstrap did not complete')
                sleep(.1)
            settled(ui)
            ui.wait(live,12,True)
        b.wait(ref,10,True)
        hold.pause=True
        cut=len(requests)
        actions=(a.actions.copy(),b.actions.copy())
        report.update(leadSeconds=LEAD,readyAt=elapsed(),holdLimit=HOLD_LIMIT)
        def inspect_both(tag,visible):
            with ThreadPoolExecutor(2) as pool:
                left=pool.submit(inspect,a,detail_rec,tag,live,ref,False,visible)
                right=pool.submit(inspect,b,history_rec,tag,live,ref,True,visible)
                return dict(detail=left.result(),history=right.result(),at=elapsed())
        report['before']=inspect_both('idle-before',True)
        assert elapsed()<LEAD-3,'devices did not settle with time to observe expiry'
        sleep(max(0,deadline-2-monotonic()))
        verify_view(a.nodes(),live,ref,False,True)
        verify_view(b.nodes(),live,ref,True,True)
        report['lastLiveAt']=elapsed()
        assert elapsed()<LEAD
        # The server provides whole seconds. Bootstrap anchors can differ by
        # nearly a second even on a fast connection.
        sleep(max(0,deadline+1.25-monotonic()))
        assert hold.waiting.wait(2),'automatic snapshot read not intercepted'
        report['after']=inspect_both('idle-expired',False)
        # Both captures precede the first response. A fresh snapshot cannot mask stale UI.
        assert not hold.timed_out and not hold.release.is_set()
        held=requests[cut:]
        assert held and all(r['path']=='/v2/me' and r['method']=='GET' and r['auth'] and r['status']==0
                            for r in held),'snapshot returned during the idle interval'
        assert (a.actions,b.actions)==actions
        report.update(idleActions=0,releasedAt=elapsed(),blockedReads=len(held))
        hold.release.set()
        for ui in (a,b):
            settled(ui)
        a.wait('菜品详情',12,True)
        b.wait(ref,12,True)
        # Detail can be reopened after the root timer was armed. In that case
        # only history has a menu-wide alarm. Neither view received new data.
        assert 1<=len(hold.waits)<=2 and not hold.timed_out
        report['recovered']=inspect_both('idle-recovered',False)
        find(a,'补充实拍')
        detail_rec.shot('idle-upload-only')
        assert all(term not in n['text'] for n in a.nodes()
                   for term in ('举报错图','查看出处与授权','用户自摄','图片版本'))
        report['uploadOnly']=True
        report.update(counts(requests[first:cut],requests[cut:],photo,peer))
        assert all(r['status']==200 for r in requests[first:])
        assert not any(r['path'].startswith('/v2/me/') for r in requests[first:])
    finally:
        hold.release.set()
        proxy.inject=hold.observe
        clock.side_effect=None
        clock.return_value=end
        if cut is not None:
            events=requests[cut:]
            report.update(expiredGetAttempts=sum(r['path'].startswith('/v2/media/'+photo['offerId']+'/')
                                                 for r in events),
                          recoveredSnapshots=sum(r['path']=='/v2/bootstrap' and r['status']==200 for r in events))
        report.update(heldSeconds=hold.waits,timedOut=hold.timed_out,totalSeconds=elapsed())


def idle_expiry(a,b,api,clock,proxy,photo,out,detail_rec,record,login_as):
    report=dict(completed=False)
    try:
        expected=history(api)
        login_as(b,STUDENT)
        b.tap('我的',True)
        findtap(b,'推荐历史')
        b.wait('当时选定',12,True)
        with record(b,'expiry-history') as history_rec:
            observe_expiry(a,b,detail_rec,history_rec,clock,proxy,photo,api.peer['media'],report)
        state=api.req('/v2/me',STUDENT)
        assert state['history']==expected and not state['meals']
        assert api.offer(api.peer['id'])['media']==api.peer['media']
        report.update(historyUnchanged=True,mealCount=0,referenceStillApproved=True,completed=True)
    finally:
        save(out/'tests/expiry-idle.json',report)
