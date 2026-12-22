"""Plan A #61, Android only. Call walk_reviews inside the existing demo sandbox.

    with student_accounts(), sandbox(ids, catalog="demo") as (db, api, proxy, _):
        # Install the matching lab APK before opening the probe.
        with UI(ids[0], out/"screens") as ui:
            result = walk_reviews(ui, out, db, api, proxy)

Do not wrap in another Recording. The login happens between two clips.
The function neither creates an emulator nor submits a review.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from unittest.mock import patch
from urllib.parse import parse_qs

from review import Recording, UI, NOON_SCOPE, ranking
import client_lab as lab
from device_ui import bounds
from layout_journey import guard, button, parents
from verify import Blocked, ROOT, isolated, save
import reviews

COMMENT = '口感不错，午休时间吃一份正好。'
SORTS = {'recent': '近期', 'low': '低分', 'related': '相关'}


def _fixture(db, offer_id=None):
    """Pick the initial guest result once. Re-read by id even if a vote changes ranking."""
    db = Path(db).resolve(strict=True)
    if db.name != 'isolated.sqlite' or db.parent.parent != Path(tempfile.gettempdir()).resolve():
        raise Blocked('expected the disposable demo catalog')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        if offer_id is None:
            offer_id = ranking.select(conn, None, NOON_SCOPE)['items'][0]['id']
        path = '/v2/reviews/offer/'+offer_id
        page = reviews.handle(conn, None, 'GET', path, {}, 'sort=recent')
        allowed = {row[0] for row in conn.execute("""
            SELECT name FROM users u WHERE role='student' AND name IN ('diner1','diner2','diner3')
            AND NOT EXISTS(SELECT 1 FROM reviews r WHERE r.author=u.uid AND r.offer_id=?)
            """, (offer_id,))}
        if not allowed:
            raise Blocked('need a fresh synthetic reviewer')
        return path, page, allowed


def _login(ui, allowed):
    """This function must run off camera. Never return or log a field value."""
    src = Path(os.environ['CB_DEMO_ACCOUNTS']).resolve(strict=True)
    if ROOT in src.parents or src.stat().st_size > 4096:
        raise Blocked('use student_accounts outside the repository')
    rows = json.loads(src.read_text(encoding='utf-8-sig'))
    student = next(r for r in rows if r['user'] in allowed)
    guard(ui.serial, ui.avd)
    ui.wait('登录食间', 15, True)
    ui.field(0, student['user'])
    ui.field(1, student['password'])
    lab.findtap(ui, '登录')
    ui.wait('点亮星星，选个分数', 30, True)
    lab.settled(ui)
    if any(n.get('password') == 'true' or any(v in n.get(k,'') for k in ('text','content-desc','hint')
           for v in (student['user'],student['password'],'登录食间')) for n in ui.nodes()):
        raise Blocked('authentication surface is still visible')


def _active(ui, label):
    rows = ui.nodes()
    for row in rows:
        if label in (row['text'], row['content-desc']):
            for parent in parents(rows, row):
                # Android omits ACTION_CLICK for the already selected radio
                # button. The checked/selected bit must still be explicitly set.
                active = 'true' in (parent.get('selected'), parent.get('checked'))
                if parent['clickable'] == 'true' or (active and re.fullmatch(r"[1-5] 星",label)):
                    assert parent['enabled'] == 'true', 'disabled control'
                    return active
    raise AssertionError('missing control '+label)


def _expect_read(events, path, order, text, member):
    assert len(events) == 1, 'expected exactly one review request'
    actual, method, auth, params = events[0]
    assert (actual, method, auth) == (path, 'GET', member), 'wrong object, mutation or session'
    assert params.get('sort') == [order], 'unexpected review order'
    assert params.get('hasText', ['false']) == [str(text).lower()], 'wrong text filter'
    assert not {'preview', 'cursor'} & params.keys(), 'expected a fresh, full first page'


def _summary(ui, page):
    summary = page['summary']
    count, avg = summary['count'], summary['average']
    dist = summary['distribution']
    assert count == 6 and dist == [0,0,0,4,2] and round(avg,1) == 4.3, 'wrong demo sample'
    for label in (f'{avg:.1f}', f'{count} 人评价',
                  *(f'{n} 星 · {dist[n-1]} 人' for n in range(5,0,-1))):
        ui.wait(label, 4, True)


def walk_reviews(ui: UI, out, db, api, proxy, *, prefix='reviews'):
    """Cold start, one-tap read, independent sort/filter, login, preview, cancel.

    Returns a scrubbed summary and saves it under out/tests. Only for the
    current lab.devices owner and the loopback demo server. Does not issue API
    calls directly. Public API reads and login are performed by the Android UI.
    """
    isolated(api)
    guard(ui.serial, ui.avd)
    out = Path(out).resolve()
    if ROOT == out or ROOT in out.parents or not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', prefix):
        raise Blocked('use a private evidence directory and a short anonymous prefix')
    report = out/'tests'/(prefix+'-walk.json')
    if report.exists():
        raise FileExistsError(report)
    path, page, allowed = _fixture(db)
    subject = page['target']
    title = subject['campus']+' · '+subject['name']
    first_text = page['items'][0]['comment']
    assert first_text.strip() and len(page['items']) == 6
    stamp = page['rating_version']
    events = []
    original = proxy.inject

    def observe(app, env, respond):
        route = env['PATH_INFO']
        if route.startswith('/v2/reviews/'):
            params = parse_qs(env.get('QUERY_STRING',''), keep_blank_values=True)
            events.append((route, env['REQUEST_METHOD'], bool(env.get('HTTP_AUTHORIZATION')), params))
        return original(app, env, respond) if original else app(env, respond)

    def shot(rec, label):
        time.sleep(.4)
        rec.shot(label)

    def tap(label):
        lab.findtap(ui, label, scrolls=6)
        time.sleep(.2)
        lab.settled(ui)

    def check_page(order, text, member, start):
        ui.wait('菜品口碑', 16, True)
        ui.wait('大家怎么说', 16, True)
        ui.wait(title, 4, True)
        _expect_read(events[start:], path, order, text, member)
        _summary(ui, page)
        assert _active(ui, SORTS[order]) and _active(ui, '有文字') == text
        ui.wait('匿名同学', 5, True)
        if text:
            ui.wait('只看文字，评分统计包含全部公开评价。', 4, True)
            assert not any(n['text']=='只评了星级' for n in ui.nodes())

    result = dict(status='RUNNING', step='guest', clips=[prefix+'-guest', prefix+'-editor'])
    save(report, result)
    begin = len(lab.requests)
    try:
        with patch.object(proxy, 'inject', observe):
            lab.launch(ui)
            ui.wait('游客访问', 15, True)
            with Recording(ui.serial, out, prefix+'-guest', ui=ui) as rec:
                tap('游客访问')
                ui.wait('就吃这个', 20, True)
                ui.wait(subject['name'], 6, True)
                score = '查看菜品口碑，4.3 分 · 6 人'
                ui.wait(score, 6, True)
                assert not events, 'home loaded full reviews'
                shot(rec, '01-home')
                # The top offer and its alternative may have identical means.
                # Hit the highest matching score, with no search or scrolling.
                candidates = [n for n in ui.nodes() if score in (n['content-desc'], n['text'])]
                x,y,r,b = min((bounds(n) for n in candidates), key=lambda rect: rect[1])
                assert b <= bounds(ui.wait('就吃这个', 4, True))[1], 'not the primary score'
                taps = ui.actions.get('tap',0)
                ui.tap_xy((x+r)//2, (y+b)//2)
                check_page('recent', False, False, 0)
                assert ui.actions['tap'] == taps+1
                ui.wait(first_text, 5, True)
                result.update(starTaps=1, distribution=page['summary']['distribution'], step='filters')
                shot(rec, '03-public')
                for label,order,text,frame in (
                    ('有文字','recent',True,'text'),
                    ('相关','related',True,'related-text'),
                    ('低分','low',True,'low-text'),
                    ('有文字','low',False,'low'),
                ):
                    start = len(events)
                    tap(label)
                    check_page(order,text,False,start)
                    shot(rec,frame)
                result.update(filterChanges=4, step='cancel-login')
                anchor = bounds(ui.wait('大家怎么说', 4, True))
                tap('游客，登录后写评价')
                ui.wait('登录食间', 15, True)
                start = len(events)
                tap('返回')
                check_page('low', False, False, start)
                lab.settled(ui)
                assert bounds(ui.wait('大家怎么说', 4, True)) == anchor, 'reading position changed'
                assert not any(e['auth'] or e['path']=='/v1/login' for e in lab.requests[begin:])
                shot(rec,'after-login-cancel')
                tap('游客，登录后写评价')
                ui.wait('登录食间', 15, True)

            result.update(step='login-return')
            start = len(events)
            _login(ui, allowed)
            _expect_read(events[start:], path, 'low', False, True)
            ui.wait(title, 5, True)
            assert sum(e['path']=='/v1/login' and e['method']=='POST' and e['status']==200
                       for e in lab.requests[begin:]) == 1
            with Recording(ui.serial, out, prefix+'-editor', ui=ui) as rec:
                result.update(step='stars')
                labels = [f'{s} 星' for s in range(1,6)]
                assert not any(_active(ui, label) for label in labels)
                lab.find(ui, '预览评价')
                assert button(ui.nodes(),'预览评价') is None, 'new rating was submittable before selection'
                lab.find(ui, '1 星')
                shot(rec,'04-empty')
                for n,hint in ((1,'很不满意'), (2,'不满意'), (3,'一般'), (5,'非常满意'), (4,'满意')):
                    tap(f'{n} 星')
                    ui.wait(hint, 5, True)
                    assert [k for k in labels if _active(ui,k)] == [f'{n} 星']
                tap('味道好')
                lab.find(ui,'短评（选填）')
                ui.field(0, COMMENT)
                lab.find(ui, COMMENT)
                shot(rec,'04-selected')
                result.update(step='preview')
                tap('预览评价')
                ui.wait('确认匿名公开 4 星评价？', 10, True)
                for label in ('确认发布','4 星 · 味道好',COMMENT):
                    lab.find(ui,label)
                assert not any(n.get('editable')=='true' for n in ui.nodes())
                shot(rec,'04-preview')
                result.update(step='cancel-editor')
                tap('取消')
                lab.find(ui,COMMENT)
                lab.find(ui,'4 星')
                assert _active(ui,'4 星') and _active(ui,'味道好')
                shot(rec,'04-retained')
                start = len(events)
                tap('取消')
                check_page('low',False,True,start)
                assert all(COMMENT not in n['text'] for n in ui.nodes())
                shot(rec,'03-returned')
            calls = [e for e in lab.requests[begin:] if e['path'].startswith('/v2/reviews/')]
            assert len(calls)==len(events) and all(e['method']=='GET' and e['status']==200 for e in calls)
            _, current, _ = _fixture(db, subject['id'])
            assert current['rating_version']==stamp and current['summary']==page['summary']
            result.update(status='CHECKED', step='done', reviewReads=len(calls), reviewWrites=0,
                          starsChecked=5, loginRestored=True, previewCancelled=True,
                          visualReview='PENDING')
            return result
    except Exception as error:
        result.update(status='FAILED', error=type(error).__name__)
        raise
    finally:
        save(report, result)
