"""US29. Collect original Android screenshots/video, geometry and accessibility focus.

Use only with lab.devices and the sandbox debug APK. A successful capture always
requires a separate human review. No hierarchy, credentials or HTTP bodies are saved.
"""
import argparse
import a11y_choice
from contextlib import contextmanager
from dataclasses import asdict, replace
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
import time

from client_lab import APK, PACKAGE, find, launch, requests, sandbox, settled
from demo_catalog import MAIN
from device_record import Recording
from device_ui import UI, bounds
from lab import PRIMARY, Blocked, Screen, adb, avd_name, devices, read_screen
from verify import ROOT


SCREENS = tuple(replace(base,font_scale=scale)
                for base in (PRIMARY, Screen(1080,2400,480), Screen(640,1688,320), Screen(), Screen(1200,1688,320))
                for scale in (1.0,1.3,2.0))
CTA = '就吃这个'


def guard(serial, owner):
    if (serial not in ('emulator-5582','emulator-5584') or
            not re.fullmatch('CB050_'+serial[9:]+'_[0-9a-f]{8}',owner) or avd_name(serial)!=owner):
        raise Blocked('expected the original lab.devices temporary AVD')


def shell(serial,owner,*args):
    guard(serial,owner)
    return adb(serial,'shell',*args)


def set_screen(serial,owner,size,density,expected):
    shell(serial,owner,'am','force-stop',PACKAGE)
    shell(serial,owner,'wm','size',size)
    shell(serial,owner,'wm','density',density)
    shell(serial,owner,'settings','put','system','font_scale',str(expected.font_scale))
    for _ in range(10):
        time.sleep(.6)
        guard(serial,owner)
        if read_screen(serial)==expected:
            return
    raise Blocked('display configuration did not settle')


@contextmanager
def restore(serial,owner):
    guard(serial,owner)
    original=read_screen(serial)
    size=shell(serial,owner,'wm','size')
    density=shell(serial,owner,'wm','density')
    try:
        yield
    finally:
        set_screen(serial,owner,
                   f'{original.width}x{original.height}' if 'Override size:' in size else 'reset',
                   str(original.dpi) if 'Override density:' in density else 'reset',original)


def parents(nodes,node):
    by_id={n['index']:n for n in nodes}
    while node is not None:
        yield node
        node=by_id.pop(node['parent'],None)


def button(nodes,label):
    for n in nodes:
        if label in (n['text'],n['content-desc']):
            for target in parents(nodes,n):
                if target['clickable']=='true' and target['enabled']=='true':
                    return bounds(target)
    return None


def area(rect):
    x,y,right,bottom=rect
    return max(0,right-x)*max(0,bottom-y)


def intersect(a,b):
    return (max(a[0],b[0]),max(a[1],b[1]),min(a[2],b[2]),min(a[3],b[3]))


def measure(nodes,screen,content):
    """Flag suspicious text rectangles. These are not glyph or contrast measurements."""
    texts=[n for n in nodes if n['text'].strip()]
    overlaps=[]
    for a,b in combinations(texts,2):
        rect=intersect(bounds(a),bounds(b))
        if area(rect) and a not in parents(nodes,b) and b not in parents(nodes,a):
            overlaps.append(dict(labels=[a['text'][:24],b['text'][:24]],intersection=rect))
    photos=[bounds(n) for n in nodes if n['content-desc'].startswith(('同款参考 ·','本店实拍 ·'))]
    hero=max(photos,key=area,default=None)
    fraction=round((hero[3]-hero[1])/(content[3]-content[1]),4) if hero else None
    viewport=tuple(content)
    cta=button(nodes,CTA)
    if cta:
        for n in nodes:
            if n.get('scrollable')=='true' and area(intersect(cta,bounds(n))):
                viewport=intersect(viewport,bounds(n))
    density=screen.dpi/160
    width=round((cta[2]-cta[0])/density,2) if cta else None
    height=round((cta[3]-cta[1])/density,2) if cta else None
    visible=bool(cta and area(cta)>0 and intersect(viewport,cta)==cta and
                 min(width,height)>=48-1/density)
    return dict(contentPx=content,heroPx=hero,heroFraction=fraction,images=len(photos),
                categoryFallback=any('类别示意' in n['text'] for n in texts),
                actionPx=cta,actionVisible=visible,actionWidthDp=width,actionHeightDp=height,
                overlaps=overlaps,visibleText=[dict(label=n['text'][:48],rect=bounds(n)) for n in texts])


def reach(ui,label,screen,reverse=False):
    # A visible label can belong to a partially clipped target. Do not tap through a bar.
    settled(ui)
    direction=reverse
    for _ in range(14):
        nodes=ui.nodes()
        rect=button(nodes,label)
        if rect:
            x,y,r,b=rect
            if min(r-x,b-y)>=48*screen.dpi/160-1:
                return ((x+r)//2,(y+b)//2)
            direction=y<screen.height/2
        ui.scroll(direction)
    raise AssertionError(label+' not reachable with 48 dp target')


def wide_store(screen,mode):
    return mode=='demo' and screen.width*160==600*screen.dpi


def target_size(rect,screen,content):
    if not rect:
        return dict(rect=None,usable=False)
    density=screen.dpi/160
    width,height=rect[2]-rect[0],rect[3]-rect[1]
    return dict(rect=rect,widthDp=round(width/density,2),heightDp=round(height/density,2),
                usable=intersect(rect,content)==rect and min(width,height)>=48*density-1)


def split_view(nodes,screen,content):
    fields=sorted(bounds(n) for n in nodes if n.get('editable')=='true')
    findings=[]
    report=dict(fields=fields,findings=findings,targets={})
    if len(fields)!=2 or fields[0][2]>=fields[1][0]:
        findings.append('missing side-by-side directory and store search fields')
        return report
    left,right=fields
    report.update(left=left,right=right)
    divider=(left[2]+right[0])//2
    for label,rect,on_left in (
            ('门店搜索',left,True),('店内搜索',right,False),
            ('校内食堂',button(nodes,'校内食堂'),True),('周边商家',button(nodes,'周边商家'),True),
            ('返回发现',button(nodes,'返回发现'),False),('评店铺',button(nodes,'评店铺'),False)):
        size=target_size(rect,screen,content)
        report['targets'][label]=size
        if not size['usable'] or not (rect[2]<=divider if on_left else rect[0]>=divider):
            findings.append('wrong pane, clipped or undersized target: '+label)
    if not any(n['text']==MAIN and bounds(n)[0]>=divider for n in nodes):
        findings.append('store title missing from right pane')
    report['overlaps']=measure(nodes,screen,content)['overlaps']
    return report


def pane_text(nodes,field,bottom):
    # Compare only visible text below each search field, excluding static headers and rail.
    left,_,right,top=field
    return sorted((n['text'],bounds(n)) for n in nodes if n['text'].strip()
                  and left<=(bounds(n)[0]+bounds(n)[2])//2<right and top<bounds(n)[3]
                  and bounds(n)[1]<bottom)


def store_walk(ui,rec,screen,row):
    store=dict(targets={},scroll={},returned=False)
    row['store']=store
    content=rec.info['screens'][-1]['content_px']

    def tap(label):
        size=target_size(button(ui.nodes(),label),screen,content)
        store['targets'][label]=size
        if not size['usable']:
            row['findings'].append('missing, clipped or undersized action: '+label)
            raise AssertionError('unsafe store target')
        x,y,r,b=size['rect']
        ui.tap_xy((x+r)//2,(y+b)//2)

    row['step']='directory'
    tap('发现')
    ui.wait('进店',20,True)
    ui.wait(MAIN,10,True)
    settled(ui)
    rec.shot('directory')
    row['step']='store-entry'
    tap('进店')
    ui.wait('返回发现',15,True)
    ui.wait('评店铺',15,True)
    settled(ui)
    time.sleep(.5)
    rec.shot('split')
    nodes=ui.nodes()
    view=split_view(nodes,screen,content)
    store['split']=view
    row['findings'].extend(view['findings'])
    if view.get('overlaps'):
        row['review'].append('inspect intersecting text in store panes')
    if 'left' not in view:
        raise AssertionError('cannot exercise collapsed store panes')
    bottom=content[3]
    for side,other in [('right','left'),('left','right')]:
        row['step']='store-scroll-'+side
        field=view[side]
        x=(field[0]+field[2])//2
        low=field[3]+(bottom-field[3])*3//4
        high=field[3]+(bottom-field[3])//3
        before=ui.nodes()
        ui.swipe(x,low,x,high)
        time.sleep(.8)
        rec.shot('split-'+side)
        after=ui.nodes()
        def moved(key):
            return pane_text(before,view[key],bottom)!=pane_text(after,view[key],bottom)
        result=dict(moved=moved(side),otherStable=not moved(other),gesturePx=[x,low,x,high])
        store['scroll'][side]=result
        if not result['moved'] or not result['otherStable']:
            row['findings'].append('pane did not scroll independently: '+side)
        if side=='left':
            # Restore the parent list, leaving the dish list scrolled for the back action.
            for _ in range(3):
                ui.swipe(x,high,x,low)
                time.sleep(.8)
                restored=ui.nodes()
                result['restored']=pane_text(restored,field,bottom)==pane_text(before,field,bottom)
                if result['restored']:
                    break
            result['rightStableOnRestore']=(pane_text(restored,view['right'],bottom)==
                                            pane_text(after,view['right'],bottom))
            if not result['restored'] or not result['rightStableOnRestore']:
                row['findings'].append('restoring the store list moved the menu or lost the starting position')
            rec.shot('split-restore')
    row['step']='store-return'
    tap('返回发现')
    ui.wait('周边商家',15,True)
    ui.wait('进店',15,True)
    settled(ui)
    rec.shot('directory-return')
    nodes=ui.nodes()
    store['returned']=(sum(n.get('editable')=='true' for n in nodes)==1
                       and button(nodes,'返回发现') is None and any(n['text']==MAIN for n in nodes))
    if not store['returned']:
        row['findings'].append('back did not restore the original store list')


def selected_header(ui,screen):
    dp=screen.width*160/screen.dpi
    # The 600dp layout dedicates 96dp plus a divider to the navigation rail.
    usable=dp-97 if dp>=600 else dp
    expected='已选' if usable/screen.font_scale<265 else '这餐选好了'
    ui.wait(expected,timeout=10,exact=True)
    return expected


def failure_location(exc):
    """Keep only trusted source coordinates. Never persist the message, locals or file paths."""
    trace=exc.__traceback__
    result=[]
    while trace is not None:
        source=Path(trace.tb_frame.f_code.co_filename)
        if source.stem in {'layout_journey','a11y_choice','device_ui','client_lab','device_record'}:
            result.append(dict(module=source.stem,line=trace.tb_lineno))
        trace=trace.tb_next
    return result


def restore_heading(ui):
    # The filter button can reappear before the meal banner above it.
    for attempt in range(4):
        if any(n['text']==a11y_choice.BADGE for n in ui.nodes()):
            return
        if attempt<3:
            ui.scroll(True)
    raise AssertionError('home banner still missing after scrolling to top')


def home(ui,rec,screen,mode,row):
    start=len(requests)
    row['step']='entry'
    launch(ui)
    ui.wait('游客访问',timeout=15,exact=True)
    rec.shot('entry')
    ui.tap('游客访问',exact=True)
    row['step']='first'
    ui.wait('本餐条件',timeout=20)
    settled(ui)
    try:
        ui.wait('同款参考' if mode=='demo' else '类别示意',timeout=10)
    except TimeoutError:
        row['findings'].append('missing image or category label')
    time.sleep(.4)
    rec.shot('first')
    frame=rec.info['screens'][-1]
    nodes=ui.nodes()
    metrics=measure(nodes,screen,frame['content_px'])
    row['first']=metrics
    first_images=[r for r in requests[start:] if r['path'].startswith('/v2/media/')]
    row['imageResponses']=[r['status'] for r in first_images]
    if mode=='demo' and (not metrics['heroPx'] or 200 not in row['imageResponses']):
        row['findings'].append('missing decoded image evidence')
    if mode=='fixed' and (metrics['images'] or first_images or not metrics['categoryFallback']):
        row['findings'].append('unbound meal image or missing fallback')
    if screen.font_scale==1.0 and not metrics['actionVisible']:
        row['findings'].append('default selection needs scrolling or is clipped')
    if metrics['overlaps']:
        row['review'].append('inspect intersecting text rectangles')
    if screen==PRIMARY and mode=='demo':
        row['review'].append('compare measured hero fraction with approximately one quarter of usable screen')
    row['step']='accessibility'
    swipes=ui.actions.get('swipe',0)
    reach(ui,CTA,screen)
    row['focus']=ui.focus(CTA)
    if not row['focus']:
        row['findings'].append('ACTION_ACCESSIBILITY_FOCUS did not reach the selection action')
    x,y=reach(ui,CTA,screen)
    row['swipesBeforeChoice']=ui.actions.get('swipe',0)-swipes
    rec.shot('action')
    row['actionFrame']=measure(ui.nodes(),screen,rec.info['screens'][-1]['content_px'])
    if not row['actionFrame']['actionVisible']:
        row['findings'].append('selection target still clipped after focus and scrolling')
    row['step']='selection'
    before=ui.actions.get('tap',0)
    ui.tap_xy(x,y)
    settled(ui)
    reach(ui,'取消选定',screen,reverse=True)
    row['chosenHeading']=selected_header(ui,screen)
    row['selectionTaps']=ui.actions.get('tap',0)-before
    if row['selectionTaps']!=1:
        row['findings'].append('selection took more than one tap')
    rec.shot('chosen')
    row['step']='not-recorded'
    find(ui,'本餐已选')
    find(ui,'尚未记餐，吃过后再确认。')
    reach(ui,'吃过了，记一餐',screen)
    rec.shot('not-recorded')
    row['step']='cancel'
    ui.tap_xy(*reach(ui,'取消选定',screen,reverse=True))
    ui.wait('本餐条件',timeout=10)
    row['step']='scroll'
    before=ui.actions.get('swipe',0)
    reach(ui,'刷新',screen)
    row['scrollToBottom']=ui.actions.get('swipe',0)-before
    rec.shot('bottom')
    reach(ui,'调整条件',screen,reverse=True)
    if screen==PRIMARY:
        restore_heading(ui)
    rec.shot('return')
    try:
        if screen==PRIMARY:
            row['step']='accessibility-activation'
            row['a11yChoice']=a11y_choice.check(ui,rec,screen,mode)
        if wide_store(screen,mode):
            store_walk(ui,rec,screen,row)
    finally:
        row['guestPrivateWrites']=sum(r['method']!='GET' and r['auth'] for r in requests[start:])
        if row['guestPrivateWrites']:
            row['findings'].append('unexpected authenticated mutation')
    row['step']='complete'


def layout(ids,out,expected_avd,*,install=True,screens=SCREENS,include_fixed=True):
    """Pass one live lab.devices serial and its exact name captured on creation."""
    if len(ids)!=1:
        raise Blocked('expected one lab device')
    serial=ids[0]
    guard(serial,expected_avd)
    screens=tuple(screens)
    if not screens or len(set(screens))!=len(screens) or not set(screens)<=set(SCREENS):
        raise ValueError('select unique presets from SCREENS')
    out=Path(out).resolve()
    folder=out/'tests'
    if out==ROOT or ROOT in out.parents or folder.resolve()!=folder:
        raise Blocked('use an external evidence directory')
    folder.mkdir(parents=True,exist_ok=True)
    manifest=folder/'layout.json'
    digest=hashlib.sha256(APK.read_bytes()).hexdigest()
    jobs=[('demo',s) for s in screens]
    if include_fixed:
        jobs.append(('fixed',PRIMARY))
    report=dict(status='INCOMPLETE',apkSha256=digest,planned=len(jobs),cases=[],
                fullMatrix=(set(screens)==set(SCREENS) and include_fixed),
                manual='PENDING: inspect PNGs and video, glyph clipping, contrast, visual hierarchy, '
                       'hero crop, long labels, the 600 dp store split and spoken output. '
                       'Focus is not a speech recording.')
    with manifest.open('x',encoding='utf8') as f:
        json.dump(report,f,ensure_ascii=False,indent=2)

    def checkpoint():
        tmp=manifest.with_suffix('.partial')
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        tmp.replace(manifest)

    if install:
        guard(serial,expected_avd)
        if 'Success' not in adb(serial,'install','-r',str(APK),timeout=120):
            raise Blocked('debug APK installation failed')
    package=shell(serial,expected_avd,'pm','path',PACKAGE)
    if not re.fullmatch(r'package:/data/app/[\w./=~+-]+/base\.apk',package):
        raise Blocked('expected a single debug APK')
    actual=shell(serial,expected_avd,'sha256sum',package.removeprefix('package:')).split()
    if not actual or actual[0]!=digest:
        raise Blocked('installed APK differs from local debug APK')

    with restore(serial,expected_avd):
        for mode in dict.fromkeys(which for which,_ in jobs):
            guard(serial,expected_avd)
            with sandbox(ids,catalog=mode):
                for which,screen in jobs:
                    if which!=mode:
                        continue
                    name=f'layout-{mode}-{screen.width}-{round(screen.font_scale*10)}'
                    print(name,flush=True)
                    row=dict(id=name,catalog=mode,expected=asdict(screen),findings=[],review=[],
                             recording=f'tests/{name}-device.json',step='display')
                    report['cases'].append(row)
                    checkpoint()
                    set_screen(serial,expected_avd,f'{screen.width}x{screen.height}',str(screen.dpi),screen)
                    guard(serial,expected_avd)
                    with UI(serial,out) as ui:
                        guard(serial,expected_avd)
                        with Recording(serial,out,name,ui=ui) as rec:
                            actual=rec.info['display']
                            if any(actual[k]!=v for k,v in row['expected'].items()):
                                raise Blocked('recording display differs from preset')
                            row['actual']=actual
                            try:
                                home(ui,rec,screen,mode,row)
                            except (TimeoutError,AssertionError) as exc:
                                row['findings'].append(type(exc).__name__+' at '+row['step'])
                                row['failureLocation']=failure_location(exc)
                                rec.shot('failure')
                            finally:
                                checkpoint()
                        row['actions']=rec.info['actions']
                        row['files']=[x['file'] for x in rec.info['screens']]
                        checkpoint()
    report['restored']=asdict(read_screen(serial))
    report['status']='FAIL' if any(row['findings'] for row in report['cases']) else 'CAPTURED'
    checkpoint()
    if report['status']=='FAIL':
        raise AssertionError('layout findings: see tests/layout.json')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    target=parser.parse_args().out.resolve()
    if target==ROOT or ROOT in target.parents:
        parser.error('external output directory only')
    target.mkdir(parents=True,exist_ok=False)
    with devices(target/'avd.log',count=1,screen=PRIMARY) as ids:
        layout(ids,target,avd_name(ids[0]))
