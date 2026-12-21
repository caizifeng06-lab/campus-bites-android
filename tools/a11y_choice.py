"""P0 US29-04. Android accessibility focus and ACTION_CLICK on a guest home.

Invoke check from the isolated layout journey before its ordinary tap test.
This tests app-provided accessibility nodes, not TalkBack speech, inferred
swipe navigation, or a user's ability to complete the task unaided.
"""
from dataclasses import asdict
import re

from client_lab import requests, settled
from device_ui import bounds
from lab import PRIMARY


MEALS = {
    'demo': ('牛肉炒河粉','¥9','南区二楼餐厅·演示 · 03 面档','23 道中价格最低 · 比预算少 6 元'),
    'fixed': ('番茄滑蛋饭','¥10','一食堂 · 03 号窗口','5 道中价格最低 · 比预算少 5 元'),
}
CHOOSE, CANCEL = '就吃这个','取消选定'
BADGE = '隔离演示 · 2026-12-21 午餐 · 非实际在售'
SELECT = '/v2/selection'


def primary_location(nodes,labels):
    # A different meal can come from the same stall. Only accept that duplicate
    # after the alternatives heading and verify which exact node gets focus.
    matches=[n for n in nodes if labels[2] in (n['text'],n['content-desc'])]
    if len(matches)>1:
        headings=[n for n in nodes if n['text']=='其他选择']
        choices=[n for n in nodes if CHOOSE in (n['text'],n['content-desc'])]
        assert len(headings)==len(choices)==1 and choices[0]['index']<headings[0]['index']
        boundary=headings[0]['index']
        assert all(bounds(n)[1]>=bounds(headings[0])[3] for n in matches if n['index']>boundary)
        matches=[n for n in matches if n['index']<boundary]
    assert len(matches)==1, 'ambiguous or missing primary location'
    return matches[0]


def home(nodes,labels):
    visible = {n['text'] for n in nodes}
    assert {BADGE,'本餐条件','15 元 · 默认预算'} <= visible, 'not the isolated default lunch'
    assert not visible.intersection((CANCEL,'本餐已选','已记录','吃过了，记一餐'))
    assert not any(n.get('password')=='true' or n.get('editable')=='true' for n in nodes)
    order = []
    for label in labels:
        rows = [n for n in nodes if label in (n['text'],n['content-desc'])]
        if label==labels[2]:
            rows=[primary_location(nodes,labels)]
        assert len(rows)==1 and rows[0]['enabled']=='true', 'ambiguous or missing meal information'
        order.append(rows[0]['index'])
    assert order==sorted(set(order)), 'meal information out of accessibility tree order'
    return order


def check(ui,rec,screen,mode):
    """Require a matching live guest recording on the primary lab AVD."""
    if not __debug__:
        raise AssertionError('accessibility assertions disabled')
    assert screen==PRIMARY and mode in MEALS
    assert ui.serial in ('emulator-5582','emulator-5584') and ui.serial==rec.serial
    assert rec.ui is ui and rec.owner==ui.avd and re.fullmatch('CB050_'+ui.serial[9:]+'_[0-9a-f]{8}',ui.avd)
    display = rec.info['display']
    assert all(display.get(k)==v for k,v in asdict(screen).items())
    left,top,right,bottom = display['content_px']
    assert requests and any(e['path']==SELECT and e['method']=='POST' and e['status']==200 for e in requests)
    assert not any(e['auth'] or e['path'].startswith('/v2/me/') or e['path']=='/v2/me' for e in requests)
    start = len(requests)
    before = ui.actions.copy()
    labels = (*MEALS[mode],CHOOSE)
    evidence = []
    actions = []

    def focus(label,stage):
        print('Accessibility focus', mode, stage, flush=True)
        button = label in (CHOOSE,CANCEL)
        state = ui.read_focus(label,button=button)
        assert state.get('focused') is True, 'accessibility focus failed at '+stage
        assert state.get('important') is True, 'node omitted by default accessibility services at '+stage
        assert state['enabled'] is True and state['label']==label, 'focus label mismatch at '+stage
        assert state['source'] in ('text','content-desc') and state['owner'] in ('self','parent')
        x,y,r,b = bounds(state)
        assert left<=x<r<=right and top<=y<b<=bottom, 'offscreen accessibility focus at '+stage
        if stage=='location':
            actual=primary_location(ui.nodes(),labels)
            assert actual['index']==first[2] and bounds(actual)==(x,y,r,b), 'wrong meal location focused'
        if button:
            assert state['clickable'] is True and state['action'] is True, 'no ACTION_CLICK at '+stage
            assert min(r-x,b-y)>=48*screen.dpi/160-1, 'clipped action at '+stage
        else:
            assert state['owner']=='self', 'ancestor did not expose the expected reading'
        # Only fixture labels and selected measurements may enter the report.
        evidence.append(dict(label=label,source=state['source'],owner=state['owner'],
                             important=state['important'],bounds=[x,y,r,b]))
        rec.shot('a11y-'+stage)
        if button:
            print('Accessibility ACTION_CLICK',mode,stage,flush=True)
            assert ui.read_click(label) is True, 'ACTION_CLICK failed at '+stage
            actions.append(dict(label=label,action='ACTION_CLICK'))

    with ui.reading():
        first = home(ui.nodes(),labels)
        for stage,label in zip(('dish','price','location','reason','choose'),labels):
            focus(label,stage)
        ui.wait('本餐已选',20,True)
        settled(ui)
        chosen = {n['text'] for n in ui.nodes()}
        assert {BADGE,'这餐选好了','尚未记餐，吃过后再确认。',CANCEL,*labels[:3]} <= chosen
        assert not chosen.intersection(('已记录',CHOOSE,'本餐条件'))
        focus(CANCEL,'chosen')
        ui.wait('本餐条件',15,True)
        settled(ui)
        home(ui.nodes(),labels)
    home(ui.nodes(),labels)
    rec.shot('a11y-restored')
    assert ui.actions==before, 'physical input used in accessibility task'
    events = requests[start:]
    assert not any(e['auth'] for e in events), 'guest request carried a session'
    assert [e['status'] for e in events if e['method']=='POST' and e['path']==SELECT]==[200]
    assert all((e['method']=='POST' and e['path']==SELECT) or
               (mode=='demo' and e['method']=='GET' and e['path'].startswith('/v2/media/') and
                e['status']==200) for e in events), 'unexpected write or read during guest choice'
    return dict(focusOrder=[step['label'] for step in evidence],treeOrder=first,focus=evidence,
                actions=actions,selectionHttp=200,guestPrivateWrites=0,restored=True,
                talkBackVoiceTested=False,scope='scripted Android accessibility focus and ACTION_CLICK')
