"""P0 #12 / #45, two large-type displays only. Run with a new private output directory."""
import argparse
from dataclasses import asdict
from pathlib import Path
import struct
import time
import traceback

from client_lab import APK,CERT,PACKAGE,find,findtap,launch,login,requests,sandbox,settled
from compare_journey import PAIRS,USER,check_inspection,dish,identity
from device_record import Recording
from device_ui import UI,bounds
from feedback_journey import safe_view
from lab import PRIMARY,Blocked,adb,avd_name,devices,read_screen
import layout_journey as layout
import media_journey as media
from supply_journey import check_apk,installed_hashes
from verify import ROOT,environment,save


SCREENS=tuple(s for s in layout.SCREENS if s.width in (640,1200) and s.font_scale==2.0)
TABS=('选餐','发现','记录','我的')
EXIT='结束对比'
REVIEW='核对投稿'
TEXT='我确认无私人信息，同意将照片与署名交给食间审核，通过后公开展示一年，可撤回。'
END='复制菜名仅供自行搜索，不代表已购买或吃过。'


def tab_rects(rows):
    # Compose exposes the current Tab as selected rather than a second navigation action.
    boxes=[]
    selected=0
    for label in TABS:
        tab=layout.button(rows,label)
        if tab is None:
            candidates=[n for row in rows if row['text']==label
                        for n in layout.parents(rows,row) if n.get('selected')=='true'
                        and n.get('focusable')=='true' and n['enabled']=='true']
            if len(candidates)==1:
                tab=bounds(candidates[0])
                selected+=1
        boxes.append(tab)
    assert selected<=1
    return boxes


def geometry(rows):
    # Only retain UI geometry and flags for the allowlisted controls.
    return {key:[[dict(rect=bounds(n),**{k:n.get(k) for k in
                 ('enabled','clickable','focusable','selected','checked','scrollable','class')})
                 for n in layout.parents(rows,node)] for node in rows if node['text']==label]
            for key,label in enumerate((*TABS,EXIT,TEXT,REVIEW))}


def body(rows,screen,content):
    tabs=tab_rects(rows)
    assert all(layout.target_size(r,screen,content)['usable'] for r in tabs), 'navigation clipped'
    x,y,r,b=content
    if screen.width==1200:
        assert all(a[3]<=c[1] for a,c in zip(tabs,tabs[1:])), 'expected left rail'
        x=max(t[2] for t in tabs)
    else:
        assert all(a[2]<=c[0] for a,c in zip(tabs,tabs[1:])), 'expected bottom tabs'
        b=min(t[1] for t in tabs)
    return x,y,r,b


def exit_rect(rows,screen,content):
    rect=layout.button(rows,EXIT)
    assert layout.target_size(rect,screen,body(rows,screen,content))['usable'], 'exit clipped'
    return rect


def consent_rects(rows,screen,content,checked):
    viewport=body(rows,screen,content)
    result={}
    for name,label in (('toggle',TEXT),('review',REVIEW)):
        labels=[row for row in rows if row['text']==label]
        assert len(labels)==1, 'full consent and review must share one screen'
        chain=list(layout.parents(rows,labels[0]))
        hit=next((n for n in chain if n['clickable']=='true' or n.get('class')=='android.widget.Button'),None)
        assert hit and hit['enabled']==str(name=='toggle' or checked).lower(), 'unexpected action state'
        if name=='toggle':
            assert hit['checked']==str(checked).lower()
        rect=bounds(hit)
        assert layout.target_size(rect,screen,viewport)['usable'], 'covered or small control'
        assert layout.intersect(bounds(labels[0]),rect)==bounds(labels[0]), 'label outside action'
        scroll=next((n for n in chain if n.get('scrollable')=='true'),None)
        assert scroll and bounds(scroll)[1]<rect[1]<rect[3]<bounds(scroll)[3], 'cut by scroll edge'
        result[name]=rect
    assert result['toggle'][3]<=result['review'][1], 'overlapping controls'
    return result


def check_motion(before,after,first,last,still_at_top):
    assert after>before and not still_at_top, 'no scroll to second offer'
    assert first==last, 'exit moved with the content'


def read_only(events):
    for e in events:
        assert e['status']==200 and (e['method']=='GET' or (e['method']=='POST' and
               e['path'] in ('/v2/directory','/v2/selection/inspect','/v2/selection'))), 'unexpected write or failure'


def frame(ui,rec,name):
    safe_view(ui)
    rec.shot(name)
    return rec.info['screens'][-1]['content_px']


def press(ui,rect):
    x,y,r,b=rect
    ui.tap_xy((x+r)//2,(y+b)//2)
    settled(ui)


def scroll_compare(ui,exit_box,content):
    l,top,r,_=content
    x=(exit_box[0]+exit_box[2])//2
    span=exit_box[1]-top
    assert l<x<r and span>=320
    ui.swipe(x,top+span*2//3,x,top+span//3)


def compare(ui,rec,screen,row,api):
    left,right,_,price,location=PAIRS[0]
    findtap(ui,'发现')
    for name,action in ((left,'加入对比'),(right,'查看对比')):
        ui.wait('周边商家',20,True)
        at=len(requests)
        # Avoid unrelated search/pagination. Both details are resolved by the running APK.
        layout.shell(ui.serial,ui.avd,'am','start','-W','-a','android.intent.action.VIEW',
                     '-d','campusbites://open/detail/'+dish(name).uid,'-p',PACKAGE)
        ui.wait('菜品详情',15,True)
        check_inspection(at)
        find(ui,name)
        findtap(ui,action)
    ui.wait('菜品对比',20,True)
    assert any(e['path']=='/v2/compare' and e['status']==200 for e in requests[at:])
    ui.wait(price,10,True)
    ui.wait(location,10,True)
    content=frame(ui,rec,'price')
    row['geometry']=geometry(ui.nodes())
    row['top']=exit_rect(ui.nodes(),screen,content)
    before=ui.actions.get('swipe',0)
    for label in (left,right,END):
        for _ in range(14):
            rows=ui.nodes()
            assert exit_rect(rows,screen,content)==row['top']
            if any(n['text']==label and bounds(n)[3]-bounds(n)[1]>=24 for n in rows):
                break
            scroll_compare(ui,row['top'],content)
        else:
            raise AssertionError('missing comparison text in scrollable body')
    # Reach the bottom even if only one line of the disclaimer is visible.
    scroll_compare(ui,row['top'],content)
    ui.wait(END,10,True)
    content=frame(ui,rec,'bottom')
    rows=ui.nodes()
    row['bottom']=exit_rect(rows,screen,content)
    check_motion(before,ui.actions.get('swipe',0),row['top'],row['bottom'],
                 any(n['text']=='菜品对比' for n in rows))
    assert bounds(next(n for n in rows if n['text']==END))[3]<=row['bottom'][1]
    press(ui,row['bottom'])
    ui.wait('周边商家',15,True)
    assert not any(n['text'] in (EXIT,'菜品对比') for n in ui.nodes())
    frame(ui,rec,'returned')


def extra_picker(focus,raw):
    """Scan narrow cells of a tablet grid. Keep the picker package and 16 colour checks."""
    if len(raw)<16:
        return None
    width,height,fmt,space=struct.unpack_from('<IIII',raw)
    if width not in (640,1200) or not 0<height<=1688 or len(raw)!=16+width*height*4:
        return None
    for columns in (5,6,7,8):
        cell=width//columns
        head=struct.pack('<IIII',cell,height,fmt,space)
        for offset in range(0,width-cell+1,cell):
            strip=b''.join(raw[i:i+4*cell] for i in range(16+4*offset,len(raw),4*width))
            hit=media.picker_target(focus,head+strip)
            if hit:
                return hit[0]+offset,hit[1]
    return None


def pick(ui,rec):
    try:
        media.pick(ui,rec)
    except RuntimeError as exc:
        if str(exc)!='test pattern unavailable on system photo picker':
            raise
        focus=layout.shell(ui.serial,ui.avd,'dumpsys','window','displays')
        point=extra_picker(focus,adb(ui.serial,'exec-out','screencap',raw=True))
        if not point:
            raise
        layout.shell(ui.serial,ui.avd,'input','tap',*map(str,point))
        ui.actions['tap']=ui.actions.get('tap',0)+1
        time.sleep(.8)


def consent(ui,rec,screen,row,api):
    media.detail(ui,api)
    findtap(ui,'补充实拍')
    findtap(ui,'选择照片')
    pick(ui,rec)
    preview=bounds(find(ui,'重新选图'))
    frame(ui,rec,'preview')
    before=ui.actions.get('swipe',0)
    media.fill(ui,'公开署名',media.ALIAS)
    media.fill(ui,'拍摄日期','2026-12-20')
    media.fill(ui,'来源说明','隔离演练 · 自制色卡')
    find(ui,'取消并返回')
    ui.scroll()
    assert ui.actions.get('swipe',0)>before
    for label,checked in (('initial',False),('checked',True),('revoked',False),('restored',True)):
        ui.wait(TEXT,10,True)
        content=frame(ui,rec,label)
        rows=ui.nodes()
        assert all(n['text']!='提交实拍审核？' for n in rows)
        assert all(bounds(n)[1]<preview[1] for n in rows if n['text']=='重新选图'), 'form did not scroll'
        row['geometry']=geometry(rows)
        boxes=consent_rects(rows,screen,content,checked)
        row[label]=boxes
        if not checked:
            press(ui,boxes['review'])
            assert all(n['text']!='提交实拍审核？' for n in ui.nodes())
            assert consent_rects(ui.nodes(),screen,content,False)==boxes
        press(ui,boxes['review' if label=='restored' else 'toggle'])
    ui.wait('提交实拍审核？',10,True)
    frame(ui,rec,'confirm')
    findtap(ui,'暂不上传')
    findtap(ui,'取消并返回')
    find(ui,'菜品详情')
    find(ui,'宫保鸡丁')
    frame(ui,rec,'returned')


def run(out,narrow_compare=False):
    out=out.absolute()
    if not __debug__ or out.exists() or out.resolve()!=out or ROOT in out.parents:
        raise Blocked('enable assertions and use a new external private directory')
    environment()
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report=dict(status='INCOMPLETE',apkSha256=digest,visualReview='REQUIRED',cases=[])
    path=out/'tests'/'target-adapt.json'
    save(path,report)
    try:
        with devices(out/'avd.log',count=1,screen=PRIMARY) as ids,sandbox(ids,catalog='demo') as (db,url,proxy,clock):
            serial,=ids
            owner=avd_name(serial)
            assert serial=='emulator-5582'
            api=media.Api(db,url,CERT)
            assert api.item['media'] is None
            layout.guard(serial,owner)
            assert 'Success' in adb(serial,'install',str(APK),timeout=120)
            layout.guard(serial,owner)
            media.install_card(serial)
            with layout.restore(serial,owner):
                for screen in (SCREENS[:1] if narrow_compare else SCREENS):
                    layout.set_screen(serial,owner,f'{screen.width}x{screen.height}',str(screen.dpi),screen)
                    with UI(serial,out) as ui:
                        layout.guard(serial,owner)
                        report['installedSha256']=installed_hashes(digest,ui)
                        for task in ((compare,) if narrow_compare else (compare,consent)):
                            key=f'{task.__name__}-{screen.width//2}-20'
                            row=dict(id=key,screen=asdict(screen),status='INCOMPLETE')
                            report['cases'].append(row)
                            print(key,flush=True)
                            save(path,report)
                            try:
                                layout.guard(serial,owner)
                                launch(ui)
                                login(ui,USER)
                                settled(ui)
                                safe_view(ui)
                                start=len(requests)
                                before=identity(db,USER)
                                with Recording(serial,out,key,ui=ui) as rec:
                                    assert all(rec.info['display'][k]==v for k,v in asdict(screen).items())
                                    try:
                                        task(ui,rec,screen,row,api)
                                    except (AssertionError,TimeoutError):
                                        try:
                                            frame(ui,rec,'interrupted')
                                        except Blocked:
                                            # Do not capture credentials or an unidentified foreground.
                                            row['lastFrame']='BLOCKED'
                                        raise
                                read_only(requests[start:])
                                assert identity(db,USER)==before
                                row.update(status='CAPTURED',actions=rec.info['actions'],writes=0)
                            except (AssertionError,TimeoutError) as exc:
                                lines=[f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__]
                                row.update(status='FAILED',failure=type(exc).__name__,line=lines)
                                print(key,'FAILED',row['line'],flush=True)
                            finally:
                                save(path,report)
                        installed_hashes(digest,ui)
            layout.guard(serial,owner)
            assert read_screen(serial)==PRIMARY
        if len(report['cases'])!=(1 if narrow_compare else 4) or any(r['status']!='CAPTURED' for r in report['cases']):
            report['status']='FAILED'
            raise AssertionError('inspect target-adapt.json and original artifacts')
        report['status']='CAPTURED'
    finally:
        save(path,report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--narrow-compare',action='store_true')
    args=parser.parse_args()
    run(args.out,args.narrow_compare)
