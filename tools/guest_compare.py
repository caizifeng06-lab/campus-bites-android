"""US27-02. Guest compares two actual fixed offers, selects, then cancels.

Run python tools/guest_compare.py NEW_PRIVATE_OUTPUT with a loopback debug APK.
No login data, device identifiers or target servers are accepted as arguments.
"""
import argparse
from contextlib import closing
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import re

from choices_ui import primary_card
from client_lab import APK,CERT,PACKAGE,find,findtap,launch,requests,sandbox,server
from compare_journey import column,tap_column
from device_record import Recording
from device_ui import UI
from entry_ui import _guard,_welcome,open_tomato
from lab import PRIMARY,Blocked,adb,avd_name,devices,read_screen
from layout_journey import guard
from supply_journey import check_apk,installed_hashes
from test_ranking import SCOPE,uid
from verify import ROOT,isolated,read,save
from welcome_journey import shot as stable_shot


PAIR='/v2/compare'
SELECT='/v2/selection'
INSPECT=SELECT+'/inspect'
COLUMNS=(('番茄滑蛋饭','¥10 · 份','一食堂 · 03 号窗口'),
         ('宫保鸡丁饭','¥12 · 份','一食堂 · 06 号窗口'))
IDS=[uid(1),uid(3)]
QUICK='吃过了，记一餐'


class Trace:
    """Read the three public response types in memory. Never export HTTP bodies."""
    def __init__(self):
        self.events=[]

    def __call__(self,app,env,respond):
        response=app(env,respond)
        path=env['PATH_INFO']
        if path not in (PAIR,INSPECT,SELECT):
            return response
        raw=b''.join(response)
        data=json.loads(gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw)
        self.events.append((path,data))
        return [raw]


def prove(pair,facts,selected):
    for key in ('catalog_version','config_version','media_version','rating_version'):
        assert pair[key]==facts[key]==selected[key]
    for data,ids in [(pair,IDS),(facts,IDS),(selected,IDS[1:])]:
        assert all(data[k]==v for k,v in SCOPE.items())
        assert [row['id'] for row in data['items']]==ids
    left,right=pair['items']
    assert pair['differenceCents']==-200 and left['windowId']!=right['windowId']
    for i,(item,fact) in enumerate(zip(pair['items'],facts['items'])):
        actual=(item['name'],item['priceCents'],item['place'],item['stall'],item['spec'])
        assert actual==(COLUMNS[i][0],1000+200*i,'一食堂',('03','06')[i]+' 号窗口','份')
        assert item['status']=='供应' and item['windowId'] and item['revision']==fact['revision']
        assert fact['matches'] is True and fact['budgetGapCents']==500-200*i
    chosen,=selected['items']
    assert selected['state']=='ok' and chosen['shortReason'].startswith('已核对本餐条件')
    assert all(chosen[k]==right[k] for k in ('revision','name','priceCents','windowId','spec'))
    return dict(left=left['name'],right=right['name'],differenceCents=pair['differenceCents'],
                selected=chosen['name'],selectedCents=chosen['priceCents'],catalogVersion=pair['catalog_version'])


def public(rows):
    allowed={'GET':{'/v2/bootstrap','/v1/menus',PAIR,*('/v2/offers/'+i for i in IDS)},
             'POST':{SELECT,INSPECT,'/v2/directory'}}
    for row in rows:
        path,method=row['path'],row['method']
        assert row['auth'] is False and row['status']==200
        preview=(row.get('exactPreview') is True and method=='GET' and
                 path in {'/v2/reviews/offer/'+i for i in IDS})
        assert preview or path in allowed.get(method,()) or (method=='GET' and
            re.fullmatch(r'/v2/media/[-_A-Za-z0-9]{1,128}/[1-9][0-9]*/[0-9a-f]{64}',path))
    paths=[r['path'] for r in rows if r['path'] in (SELECT,INSPECT,PAIR)]
    assert paths.count(PAIR)==1 and paths[:1]==[SELECT] and paths[-3:]==[PAIR,INSPECT,SELECT]


def snapshot(db):
    with closing(server.connect(db)) as c:
        tables=('sessions','marks','profiles','ledger_heads','ledger_changes','ledger_requests',
                'meals','selection_history')
        totals={name:c.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in tables}
        assert not any(totals.values())
        return (c.execute('SELECT version FROM menu_head').fetchone()[0],
                c.execute('SELECT count(*) FROM users').fetchone()[0],totals)


def assert_columns(nodes):
    for side,labels in enumerate(COLUMNS):
        for label in labels:
            assert column(nodes,label,side) is not None, 'missing or ambiguous comparison column'


def install(serial,owner):
    if serial!='emulator-5582':
        raise Blocked('expected the temporary primary lab device')
    guard(serial,owner)
    if read_screen(serial)!=PRIMARY or adb(serial,'shell','pm','path',PACKAGE,check=False):
        raise Blocked('expected a clean primary display and fresh install')
    for command in [('cmd','connectivity','airplane-mode','enable'),('svc','wifi','disable'),('svc','data','disable')]:
        guard(serial,owner)
        adb(serial,'shell',*command)
    guard(serial,owner)
    if 'Success' not in adb(serial,'install',str(APK)):
        raise Blocked('isolated APK install failed')


def guard_prompt(nodes):
    # Only a fresh login form is allowed. The probe masks password nodes.
    fields=[n for n in nodes if n['editable']=='true']
    assert len(fields)==2 and sum(n['password']=='true' for n in fields)==1
    assert all(not n['text'] for n in fields)
    assert all(n['text'] not in ('已记录','已收藏','当时选定','我的评价','退出登录') for n in nodes)


def gated(ui,rec,action,purpose,back_to,step):
    start=len(requests)
    findtap(ui,action)
    _guard(ui,purpose,start)
    guard_prompt(ui.nodes())
    # Fresh install, no field entry at any point, including both login prompts.
    rec.shot(step+'-login')
    findtap(ui,'返回')
    ui.wait(back_to,15,True)
    assert len(requests)==start and all(n['text']!='登录食间' for n in ui.nodes())
    rec.shot(step+'-returned')


def exercise(ui,db,watch,out,result):
    before=snapshot(db)
    launch(ui)
    _welcome(ui)
    with Recording(ui.serial,out,'guest-compare',ui=ui) as rec:
        result['stage']='browse'
        findtap(ui,'游客访问')
        ui.wait('午餐吃什么？',20,True)
        find(ui,'换一道')
        primary_card(ui.nodes(),1,PRIMARY)
        rec.shot('home')
        findtap(ui,'发现')
        assert open_tomato(ui)==COLUMNS[0][0]
        for label in COLUMNS[0][1].split(' · '):
            find(ui,label)
        rec.shot('left')
        findtap(ui,'加入对比')
        ui.wait('周边商家',20,True)
        ui.field(0,'宫保鸡丁')
        ui.wait(COLUMNS[1][0],15,True)
        findtap(ui,COLUMNS[1][0])
        ui.wait('菜品详情',20,True)
        for label in (COLUMNS[1][0],*COLUMNS[1][1].split(' · '),COLUMNS[1][2]):
            find(ui,label)
        rec.shot('right')
        result['stage']='compare'
        at=len(watch.events)
        findtap(ui,'查看对比')
        ui.wait('菜品对比',20,True)
        find(ui,'同规格 · 差价 ¥2')
        find(ui,'不同窗口 · 番茄滑蛋饭 更便宜')
        assert_columns(ui.nodes())
        stable_shot(ui,rec,'columns',COLUMNS[0][0],COLUMNS[1][0],'同规格 · 差价 ¥2')
        assert [path for path,_ in watch.events[at:]]==[PAIR,INSPECT]
        for gap in (5,3):
            find(ui,f'符合条件 · 比预算少 {gap} 元')
        from compare_exit import check_exit
        check_exit(ui.nodes(),PRIMARY.dpi)
        find(ui,'复制菜名仅供自行搜索，不代表已购买或吃过。')
        find(ui,'结束对比')
        check_exit(ui.nodes(),PRIMARY.dpi)
        assert all(column(ui.nodes(),'选这道',i) is not None for i in (0,1))
        rec.shot('actions')
        assert snapshot(db)==before
        result['stage']='select-right'
        tap_column(ui,'选这道',1)
        ui.wait('取消选定',20,True)
        for label in ('本餐已选',COLUMNS[1][0],'¥12',COLUMNS[1][2],'尚未记餐，吃过后再确认。',QUICK):
            find(ui,label)
        stable_shot(ui,rec,'selected',COLUMNS[1][0],'本餐已选','尚未记餐，吃过后再确认。')
        assert [path for path,_ in watch.events[at:]]==[PAIR,INSPECT,SELECT]
        result['comparison']=prove(*(row for _,row in watch.events[at:]))
        assert snapshot(db)==before
        result['stage']='login-cancel'
        gated(ui,rec,QUICK,'确认吃过','本餐已选','meal')
        for label in (COLUMNS[1][0],COLUMNS[1][2],QUICK):
            find(ui,label)
        at=len(requests)
        findtap(ui,'取消选定')
        ui.wait('午餐吃什么？',15,True)
        find(ui,'换一道')
        primary_card(ui.nodes(),1,PRIMARY)
        assert all(n['text'] not in ('取消选定','本餐已选',QUICK) for n in ui.nodes())
        assert len(requests)==at and snapshot(db)==before
        stable_shot(ui,rec,'cancelled',COLUMNS[0][0],'午餐吃什么？')
        gated(ui,rec,'我的','我的','午餐吃什么？','personal')
        find(ui,'换一道')
        primary_card(ui.nodes(),1,PRIMARY)
        public(requests)
        assert snapshot(db)==before
    info=read(rec.manifest)
    assert info['port']==5582 and info['status']=='CAPTURED' and info['video'] and len(info['screens'])==11
    assert all(row[k]==v for row in [info['display'],*info['screens']] for k,v in asdict(PRIMARY).items())
    result.update(actions=info['actions'],guestRequests=len(requests),authenticatedRequests=0,
                  privateWrites=0,meals=0,history=0,guardRequests=0,loginCancelled=['确认吃过','我的'],
                  http=[dict(method=e['method'],path='/v2/media' if e['path'].startswith('/v2/media/') else e['path'],
                             status=e['status'],auth=e['auth']) for e in requests])


def run(out):
    out=Path(out).resolve()
    if not __debug__ or out==ROOT or ROOT in out.parents or out.exists():
        raise Blocked('enable assertions and use a new private folder outside this checkout')
    digest=check_apk(APK,CERT)
    out.mkdir(parents=True,exist_ok=False)
    report=out/'tests'/'guest-compare.json'
    result=dict(status='INCOMPLETE',stage='setup',apkSha256=digest,formalRound=False,
                visualReview='REQUIRED',fixture='fixed synthetic lunch',scope=SCOPE,case='US27-02')
    save(report,result)
    try:
        with devices(out/'avd.log',1,screen=PRIMARY) as ids:
            if list(ids)!=['emulator-5582']:
                raise Blocked('expected only the temporary primary')
            serial,=ids
            owner=avd_name(serial)
            install(serial,owner)
            guard(serial,owner)
            with sandbox(ids) as (db,url,proxy,_),UI(serial,out) as ui:
                isolated(url)
                guard(serial,owner)
                assert ui.avd==owner and check_apk(APK,CERT)==digest
                result['installedSha256']=installed_hashes(digest,ui)
                assert result['installedSha256']=={'5582':digest} and proxy.inject is None
                watch=Trace()
                proxy.inject=watch
                try:
                    exercise(ui,db,watch,out,result)
                finally:
                    proxy.inject=None
                guard(serial,owner)
                assert read_screen(serial)==PRIMARY and check_apk(APK,CERT)==digest
                assert installed_hashes(digest,ui)==result['installedSha256']
        result.update(status='CAPTURED',stage='manual-review-required')
    except BaseException as exc:
        result['failureType']=type(exc).__name__
        raise
    finally:
        save(report,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
