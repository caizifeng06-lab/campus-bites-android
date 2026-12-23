"""US04-02 / RECORD-03,08. Extra two-screen check only; no offline or lost-response runs."""
import argparse
from dataclasses import asdict
from pathlib import Path
import traceback

from client_lab import APK,CERT,find,findtap,launch,login,requests,sandbox,settled
from device_record import Recording
from device_ui import UI,bounds
from feedback_journey import safe_view,writes
from journal_ui import _check_preview
from lab import PRIMARY,Blocked,Screen,adb,avd_name,devices,read_screen
import layout_journey as layout
import receipt_journey as receipt
from supply_journey import check_apk,installed_hashes
from target_adapt import TABS,tab_rects
from verify import ROOT,environment,save
from welcome_journey import option_active


NARROW=Screen(640,1688,320,2.0)
EDIT,SAVE='继续修改','确认保存'
KEPT,RELEASED='香菇滑鸡饭','菌菇汤面'
LAST='按当前供应和常用条件试算，实际结果会随时段和供应变化。'


class TrialUI(UI):
    def scroll(self,reverse=False):
        rows=self.nodes()
        frames=[bounds(n) for n in rows if n.get('scrollable')=='true']
        if not frames:
            return super().scroll(reverse)
        # The pinned actions may have their own small scrollable viewport.
        l,t,r,b=max(frames,key=layout.area)
        x=(l+r)//2
        low,high=t+(b-t)*2//3,t+(b-t)//3
        self.swipe(x,high if reverse else low,x,low if reverse else high)


def controls(rows,content,bottom):
    tabs=tab_rects(rows)
    assert all(layout.target_size(t,NARROW,content)['usable'] for t in tabs)
    assert all(l[2]<=r[0] for l,r in zip(tabs,tabs[1:]))
    viewport=(*content[:3],min(t[1] for t in tabs))
    boxes={}
    for name,label in (('edit',EDIT),('save',SAVE)):
        rect=layout.button(rows,label)
        assert layout.target_size(rect,NARROW,viewport)['usable'], 'missing or clipped action'
        labels=[n for n in rows if n['text']==label]
        assert len(labels)==1 and layout.intersect(bounds(labels[0]),rect)==bounds(labels[0])
        for parent in layout.parents(rows,labels[0]):
            if parent.get('scrollable')=='true':
                assert bounds(parent)[1]<rect[1]<rect[3]<bounds(parent)[3], 'cropped action row'
        boxes[name]=rect
    assert boxes['save'][0]-boxes['edit'][2]>=8*NARROW.dpi/160-1
    if bottom:
        last,=[bounds(n) for n in rows if n['text']==LAST]
        assert layout.intersect(viewport,last)==last and last[3]<=min(b[1] for b in boxes.values())
    return boxes


def quick_wire(events):
    writes(events,'history','meals')


def saved_once(before,after,events,key,taps):
    assert taps==2
    receipt.wire(events,key,'double')
    assert not before['meals'] and len(after['meals'])==1
    assert after==dict(before,revision=before['revision']+1,meals=after['meals'])
    meal=after['meals'][0]
    assert (meal['offer'],meal['name'],meal['priceCents'],meal['spec'],meal['source'])==(
        receipt.TARGET,receipt.NAME,1000,'份','推荐')
    assert (meal['period'],meal['day'])==(receipt.SCOPE['period'],receipt.SCOPE['day'])
    assert (meal['rating'],meal['note'],meal['action'],meal['comment'])==('喜欢','太油','以后少油','')


def center(box):
    x,y,r,b=box
    return (x+r)//2,(y+b)//2


def scroll_body(ui,boxes):
    # Do not start a swipe inside the separately scrollable action row.
    x=NARROW.width//2
    low=min(rect[1] for rect in boxes.values())-round(28*NARROW.dpi/160)
    ui.swipe(x,low,x,low//2)


def repeat_tap(ui,proxy,rect):
    hook=receipt.Delivery('double')
    assert proxy.inject is None
    proxy.inject=hook
    try:
        ui.tap_xy(*center(rect))
        assert hook.committed.wait(5), 'first save not committed'
        # The response is withheld only while touching the same physical target again.
        rows=ui.nodes()
        for label in (SAVE,EDIT):
            assert any(n['text']==label for n in rows) and layout.button(rows,label) is None
        ui.tap_xy(*center(rect))
    finally:
        hook.release.set()
        proxy.inject=None
    assert not hook.timeout


def shot(ui,rec,name):
    safe_view(ui)
    rec.shot(name)
    return rec.info['screens'][-1]['content_px']


def direct(ui,db,proxy,rec,case):
    start=len(requests)
    receipt.choose(ui,db,receipt.B)
    result=receipt.direct(ui,db,receipt.B,proxy,rec,'normal')
    quick_wire(requests[start:])
    assert result['taps']==1 and result['previousCount']==0 and result['mealCount']==1
    case.update(result,previews=0)


def assert_conditions(rows):
    labels=[n['text'] for n in rows]
    expected=['本餐条件','12 元','仅本餐','调整条件','清淡 · 本餐避花生']
    assert all(labels.count(label)==1 for label in expected)
    assert [s for s in labels if s in expected]==expected


def trial(ui,db,proxy,rec,case):
    user=receipt.A
    start=len(requests)
    receipt.tap(ui,'调整条件','12 元','清淡','花生','应用条件')
    ui.wait('清淡 · 本餐避花生',15,True)
    assert_conditions(ui.nodes())
    shot(ui,rec,'budget')
    receipt.choose(ui,db,user)
    receipt.tap(ui,receipt.PREVIEW)
    assert not any(e['path']=='/v2/preview' for e in requests[start:])
    before=receipt.identity(db,user)
    start=len(requests)
    receipt.tap(ui,'喜欢','太油','以后少油')
    _check_preview(requests[start:],before,receipt.identity(db,user),cloud=False)
    case['trials']=[]
    for name,action,expected in (
            ('edit','试算推荐变化',KEPT),('keep','试算推荐变化',KEPT),
            ('release','仅本餐避开',RELEASED),('keep-again','继续避开',KEPT),
            ('release-again','仅本餐避开',RELEASED)):
        start=len(requests)
        findtap(ui,action)
        if action=='试算推荐变化':
            find(ui,'核对这餐')
        settled(ui)
        area=shot(ui,rec,name+'-first')
        initial=controls(ui.nodes(),area,False)
        scroll=ui.actions.get('swipe',0)
        if action=='试算推荐变化':
            scroll_body(ui,initial)
        findtap(ui,'查看三步对照')
        receipt.see(ui,'云端试算 · 尚未保存','当前首选 · '+receipt.NAME,
                    '同样条件下 · '+receipt.NAME,'结束本餐后 · '+expected,LAST)
        scroll_body(ui,initial)
        ui.wait(LAST,8,True)
        area=shot(ui,rec,name+'-bottom')
        current=controls(ui.nodes(),area,True)
        assert current==initial and ui.actions.get('swipe',0)>scroll
        _check_preview(requests[start:],before,receipt.identity(db,user),cloud=True)
        case['trials'].append(dict(id=name,forecast=expected,buttons=current))
        if name=='edit':
            idx=len(requests)
            ui.tap_xy(*center(current['edit']))
            find(ui,'确认吃过')
            for label in ('喜欢','太油','以后少油'):
                find(ui,label)
                assert option_active(ui.nodes(),label)
            shot(ui,rec,'kept-draft')
            _check_preview(requests[idx:],before,receipt.identity(db,user),cloud=False)
    start=len(requests)
    taps=ui.actions.get('tap',0)
    repeat_tap(ui,proxy,current['save'])
    ui.wait('已记录',22,True)
    settled(ui)
    receipt.see(ui,receipt.NAME,'份 · ¥10','撤销记餐')
    count=ui.actions.get('tap',0)-taps
    after=receipt.identity(db,user)
    key=receipt.receipt_key(db,user,after['revision'])
    saved_once(before,after,requests[start:],key,count)
    shot(ui,rec,'saved-once')
    start=len(requests)
    findtap(ui,'撤销记餐')
    receipt.see(ui,'已撤销记餐','本餐条件',receipt.NAME)
    writes(requests[start:],'undo')
    receipt.undone(before,receipt.identity(db,user))
    shot(ui,rec,'undone')
    case.update(previews=len(case['trials']),saveTaps=count,mealWrites=1,mealsAfterUndo=0)


def run(out,trial_only=False):
    out=out.absolute()
    if not __debug__ or out.exists() or out.resolve()!=out or ROOT in out.parents:
        raise Blocked('use a new external private directory with assertions enabled')
    environment()
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report=dict(status='INCOMPLETE',apkSha256=digest,visualReview='REQUIRED',cases=[])
    path=out/'tests'/'target-receipt.json'
    save(path,report)
    try:
        with devices(out/'avd.log',count=1,screen=PRIMARY) as ids,sandbox(ids,catalog='fixed') as (db,_,proxy,_):
            serial,=ids
            assert serial=='emulator-5582'
            owner=avd_name(serial)
            layout.guard(serial,owner)
            assert 'Success' in adb(serial,'install',str(APK),timeout=120)
            with layout.restore(serial,owner):
                tasks=((PRIMARY,direct,receipt.B,receipt.A),(NARROW,trial,receipt.A,receipt.B))
                if trial_only:
                    tasks=tasks[1:]
                for size,task,user,other in tasks:
                    key='target-'+task.__name__
                    case=dict(id=key,status='INCOMPLETE',display=asdict(size))
                    report['cases'].append(case)
                    print(key,flush=True)
                    save(path,report)
                    if size!=PRIMARY:
                        layout.set_screen(serial,owner,f'{size.width}x{size.height}',str(size.dpi),size)
                    with (TrialUI if task==trial else UI)(serial,out) as ui:
                        layout.guard(serial,owner)
                        report['installedSha256']=installed_hashes(digest,ui)
                        untouched=receipt.identity(db,other)
                        try:
                            launch(ui)
                            login(ui,user)
                            settled(ui)
                            safe_view(ui)
                            with Recording(serial,out,key,ui=ui) as rec:
                                assert all(rec.info['display'][k]==v for k,v in asdict(size).items())
                                try:
                                    task(ui,db,proxy,rec,case)
                                except (AssertionError,TimeoutError):
                                    try:
                                        shot(ui,rec,'interrupted')
                                    except Blocked:
                                        case['lastFrame']='BLOCKED'
                                    raise
                            assert receipt.identity(db,other)==untouched
                            case.update(status='CAPTURED',actions=rec.info['actions'])
                        except (AssertionError,TimeoutError) as exc:
                            lines=[f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__]
                            case.update(status='FAILED',failure=type(exc).__name__,line=lines)
                            print(key,'FAILED',lines,flush=True)
                        finally:
                            save(path,report)
                        installed_hashes(digest,ui)
            layout.guard(serial,owner)
            assert read_screen(serial)==PRIMARY
        if len(report['cases'])!=len(tasks) or any(c['status']!='CAPTURED' for c in report['cases']):
            report['status']='FAILED'
            raise AssertionError('inspect target-receipt.json and original artifacts')
        report['status']='CAPTURED'
    finally:
        save(path,report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--trial-only',action='store_true')
    args=parser.parse_args()
    run(args.out,args.trial_only)
