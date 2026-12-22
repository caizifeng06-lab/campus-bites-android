"""US30 • upload and moderate an original synthetic calibration card on two disposable AVDs.

No existing device, external image, personal account or database can be supplied.
Use the same isolated APK/TLS pair as verify_android. Preserve private evidence
outside the checkout. Synthetic labels and the simulated grant are not field data.
"""
import argparse
import base64
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
from io import BytesIO
import json
from pathlib import Path
import re
import ssl
import struct
import tempfile
import time
from urllib.parse import urlsplit,urlencode
from uuid import uuid4
import zlib

from client_lab import APK,CERT,PACKAGE,PASSWORD,NOON,find,findtap,launch,requests,sandbox,server,settled
from demo_catalog import DISHES,MAIN,WEST,NOON_SCOPE
from device_record import Recording
from device_ui import UI
from lab import PRIMARY,adb,avd_name,devices
from supply_journey import check_apk, installed_hashes
from verify import ROOT,environment,isolated,save
import catalog_store as store
import media
import policy

FILENAME='CB-US30-LAB.png'
MARKER=b'LAB-LOCATION-TEST'
BASE='/v2/media-changes'
AUTHOR='labartist'
REVIEW='reviewer'
OUTSIDE='othercampus'
ALIAS='隔离测试色卡'
QUERY=urlencode(NOON_SCOPE)


def test_card():
    """Original colour bars with zero-coordinate synthetic GPS IFD and sentinel."""
    def chunk(tag,data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
    height,width=640,960
    bars=[bytes.fromhex(rgb)*160 for rgb in ('F5BD32','91335B','273570','5584AF','E87A35','F1EFE7')]
    scan=b''.join((b'\0'+b''.join(bars[shift:]+bars[:shift]))*160 for shift in range(4))
    # IFD0 at 8, GPS directory at 26. Both coordinates point at three zero rationals.
    entry=lambda tag,kind,n,off:struct.pack('<HHII',tag,kind,n,off)
    gps=(b'II*\0\x08\0\0\0\x01\0'+entry(0x8825,4,1,26)+bytes(4)+b'\x04\0'
         +entry(1,2,2,ord('N'))+entry(2,5,3,80)+entry(3,2,2,ord('E'))+entry(4,5,3,80)
         +bytes(4)+struct.pack('<II',0,1)*3)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))
            +chunk(b'eXIf',gps)+chunk(b'tEXt',b'Comment\0'+MARKER)
            +chunk(b'IDAT',zlib.compress(scan))+chunk(b'IEND',b''))


def check_jpeg(encoded):
    data=base64.b64decode(encoded,validate=True)
    assert data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9') and len(data)<=1024*1024
    assert not any(mark in data for mark in (MARKER,b'Exif\0\0',b'GPS',b'CB-US30',b'content://'))
    return data


def picker_target(focus,raw):
    """Find our four-colour thumbnail inside Android 15's system photo picker.

    Compose-based system pickers expose no stable thumbnail resource ID.
    Restrict input to the system package and our own visible test pattern.
    """
    if not re.search(r'mCurrentFocus=.*?com\.(?:android\.documentsui|(?:google\.)?android\.providers\.media\.module)/',focus):
        return None
    w,h,fmt=struct.unpack_from('<III',raw)
    if fmt not in (1,2) or len(raw)!=16+w*h*4:
        return None
    def near(x,y,rgb):
        offset=16+(y*w+x)*4
        return max(abs(a-b) for a,b in zip(raw[offset:offset+3],rgb))<=15
    colors=[bytes.fromhex(c) for c in ('91335B','273570','5584AF','E87A35','F1EFE7','F5BD32')]
    for y in range(8,h-8,8):
        for x in range(8,w-8,8):
            if not near(x,y,colors[0]):
                continue
            for step in (w//12, w//4, w//16):
                if x+3*step>=w or y+3*step>=h:
                    continue
                if all(near(x+i*step,y+j*step,colors[(i+j)%6]) for i in range(4) for j in range(4)):
                    return (x+2*step,y+2*step)
    return None


class Api:
    def __init__(self,db,url,cert):
        isolated(url)
        self.db=db
        self.port=urlsplit(url).port
        self.tls=ssl.create_default_context(cafile=str(cert))
        self.tokens={}
        self.calls=[]
        with closing(server.connect(db)) as conn,conn:
            server.create_user(conn,AUTHOR,PASSWORD,'maintainer','粤海')
            server.create_user(conn,OUTSIDE,PASSWORD,'maintainer','丽湖')
        for user in (AUTHOR,REVIEW,OUTSIDE,'studenta','studentb'):
            self.tokens[user]=self.req('/v1/login',body=dict(user=user,password=PASSWORD))['token']
        def target(place):
            uid=next(x.uid for x in DISHES if x.place==place and x.name=='宫保鸡丁')
            return self.offer(uid)
        self.item=target(WEST)
        self.peer=target(MAIN)
        self.uid=self.item['id']

    def req(self,path,who=None,body=None,status=200):
        headers={'Content-Type':'application/json'}
        if who:
            headers['Authorization']='Bearer '+self.tokens[who]
        method='GET' if body is None else 'POST'
        with closing(HTTPSConnection('127.0.0.1',self.port,context=self.tls,timeout=15)) as c:
            c.request(method,path,None if body is None else json.dumps(body).encode(),headers)
            response=c.getresponse()
            raw=response.read()
            endpoint='/'.join(path.split('?')[0].split('/')[:3])
            self.calls.append(dict(method=method,endpoint=endpoint,status=response.status))
            assert response.status==status,(method,endpoint,status,response.status)
            assert response.getheader('Cache-Control')=='no-store'
            if response.getheader('Content-Type')=='image/jpeg':
                return raw
            return json.loads(raw)

    def offer(self,uid):
        return self.req('/v2/offers/'+uid+'?'+QUERY)['item']

    def invalid_files(self):
        bad=dict(kind='本店实拍',author=ALIAS,license='作者授权',consent=True,
                 capturedAt=NOON-100,validUntil=NOON+400)
        with closing(server.connect(self.db)) as c:
            base=media.version(c)
        for image in (test_card(),b'\xff\xd8x\xff\xd9',bytes(1024*1024+1)):
            body=dict(id=str(uuid4()),offer=self.uid,operation='submit',revision=self.item['revision'],
                      reason='拒绝无效格式',base=base,photo=dict(bad,jpeg=base64.b64encode(image).decode()))
            self.req(BASE,AUTHOR,body,400)

    def pending(self,operation):
        with closing(server.connect(self.db)) as c:
            key,=c.execute("SELECT id FROM media_changes WHERE state='pending'").fetchone()
        path=BASE+'/'+key
        self.req(path,status=401)
        self.req(path,'studentb',status=404)
        self.req(path,OUTSIDE,status=404)
        vote=dict(reason='隔离测试',ok=True)
        for who in (AUTHOR,OUTSIDE):
            self.req(path+'/review',who,vote,403)
        detail=self.req(path,REVIEW)
        assert detail['canReview'] and detail['operation']==operation
        assert detail['offer']==self.uid
        assert all(detail[k]==self.item[k] for k in ('place','placeId','windowId','campus','stall','name','spec'))
        if operation=='submit':
            assert self.offer(self.uid)['media'] is None
            assert not self.req(path,AUTHOR)['canReview']
            assert 'jpeg' not in json.dumps(self.req(BASE,REVIEW))
            photo=detail['photo']
            assert photo['kind']=='本店实拍' and photo['license']=='作者授权' and photo['author']==ALIAS
            assert (photo['width'],photo['height'])==(960,640)
            assert photo['validUntil']==NOON+365*86400
            payloads=[check_jpeg(e) for e in [photo['jpeg'],*photo['variants']]]
            assert len(payloads)==2 and sum(map(len,payloads))<=1024*1024
            for data in payloads:
                self.req(f"/v2/media/{self.uid}/{detail['base']+1}/{sha256(data).hexdigest()}",status=404)
        return path

    def approved(self):
        value=self.offer(self.uid)['media']
        assert value and value['offerId']==self.uid and value['author']==ALIAS
        assert value['kind']=='本店实拍' and value['license']=='作者授权'
        assert {(v['width'],v['height']) for v in value['variants']}=={(960,640),(360,240)}
        for variant in value['variants']:
            data=self.req(variant['url'])
            assert sha256(data).hexdigest()==variant['sha256']
            assert MARKER not in data
        assert self.offer(self.peer['id'])['media']==self.peer['media']
        with closing(server.connect(self.db)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            try:
                media.change(c,REVIEW,self.peer['id'],value['asset'],media.version(c),'同名跨店')
            except store.Problem as ex:
                assert ex.status==403
            else:
                raise AssertionError('cross-store image accepted')
        return value

    def page(self):
        return self.req('/v1/menus?'+QUERY+'&limit=1')['version']

    def gone(self,photo,version,*,irreversible=True):
        assert self.offer(self.uid)['media'] is None
        for variant in photo['variants']:
            self.req(variant['url'],status=404)
        self.req('/v1/menus?'+QUERY+'&limit=1&offset=1&version='+version,status=409)
        if irreversible:
            with closing(server.connect(self.db)) as c,c:
                c.execute('BEGIN IMMEDIATE')
                try:
                    media.change(c,REVIEW,self.uid,photo['asset'],media.version(c),'恢复已失效授权')
                except store.Problem as ex:
                    assert ex.status==403
                else:
                    raise AssertionError('withdrawn image could be restored')

    def show(self,enabled):
        with closing(server.connect(self.db)) as c,c:
            cfg=policy.get(c,'粤海')
            patch=dict(flags=dict(cfg['flags'],showImages=enabled))
            draft=policy.draft(c,AUTHOR,'粤海',cfg['config_version'],patch)
            policy.publish(c,REVIEW,draft)


def inspect_upload(payload):
    # Observe just enough of the Android post to prove pre-network scrubbing.
    if payload['operation']=='report':
        assert 'photo' not in payload
        return dict(operation='report',images=0)
    photo=payload['photo']
    assert photo['consent'] and photo['author']==ALIAS and photo['license']=='作者授权'
    assert photo['kind']=='本店实拍'
    images=[check_jpeg(value) for value in [photo['jpeg'],*photo['variants']]]
    total=sum(map(len,images))
    assert total<=1024*1024 and len(images)==2
    return dict(operation='submit',jpegBytes=total,images=len(images),clean=True)


def install_card(serial):
    asset='/sdcard/Download/'+FILENAME
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/FILENAME
        path.write_bytes(test_card())
        adb(serial,'push',str(path),asset)
    adb(serial,'shell','am','broadcast','-a','android.intent.action.MEDIA_SCANNER_SCAN_FILE','-d','file://'+asset)
    for _ in range(20):
        visible=adb(serial,'shell','content','query','--uri','content://media/external/images/media',
                    '--projection','_display_name')
        if FILENAME in visible:
            assert visible.count('Row:')==1
            return
        time.sleep(.25)
    raise RuntimeError('test card not indexed')


def pick(ui,rec):
    serial=ui.serial
    time.sleep(1)
    assert avd_name(serial)==ui.avd
    rec.shot('picker')
    for _ in range(2):
        assert avd_name(serial)==ui.avd
        focus=adb(serial,'shell','dumpsys','window','displays')
        point=picker_target(focus,adb(serial,'exec-out','screencap',raw=True))
        if point:
            assert avd_name(serial)==ui.avd
            adb(serial,'shell','input','tap',*map(str,point))
            ui.actions['tap']=ui.actions.get('tap',0)+1
            time.sleep(.8)
            return
    raise RuntimeError('test pattern unavailable on system photo picker')


def login_as(ui,user):
    # Always enter credentials before starting a recorder. Never log field payloads.
    launch(ui)
    if user:
        ui.tap('登录',True)
        ui.wait('登录食间')
        ui.field(0,user)
        ui.field(1,PASSWORD)
        ui.tap('登录',True)
    else:
        ui.tap('游客访问',True)
    ui.wait('本餐条件',25)


def detail(ui,api):
    adb(ui.serial,'shell','am','start','-W','-a','android.intent.action.VIEW',
        '-d','campusbites://open/detail/'+api.uid,'-p',PACKAGE)
    ui.wait('菜品详情',15,True)
    find(ui,WEST.replace('·演示','（演示）'),False)


def fill(ui,label,value):
    node=find(ui,label,False)
    editable=[n for n in ui.nodes() if n['editable']=='true']
    def top(n):
        return int(re.findall(r'\d+',n['bounds'])[1])
    if not editable:
        raise AssertionError('field not visible: '+label)
    index=min(range(len(editable)),key=lambda i:abs(top(editable[i])-top(node)))
    ui.field(index,value)


def queue(ui,own=False):
    ui.tap('我的',True)
    findtap(ui,'照片申请与复核')
    findtap(ui,'核对申请')
    find(ui,'撤回理由' if own else '审核理由',False)


def review(ui,rec,action,report=False):
    withdraw=action=='撤回'
    queue(ui,withdraw)
    if not withdraw:
        for i,label in enumerate(['被举报的当前照片'] if report else ['待审原图','待审缩略图 1']):
            find(ui,label,False)
            rec.shot('inspect-'+str(i))
    fill(ui,'撤回理由' if withdraw else '审核理由','隔离色卡 · '+action)
    findtap(ui,{'采纳':'采纳举报并下架' if report else '采纳并公开','撤回':'撤回申请','驳回':'驳回申请'}[action])
    ui.wait('确认'+action+'？')
    rec.shot('confirm')
    ui.tap('确认'+action,True)
    settled(ui)
    if withdraw:
        find(ui,'撤回理由 · 隔离色卡 · 撤回')
        assert all(n['text']!='隔离色卡 · 采纳' for n in ui.nodes())
    rec.shot('result')


def consent_visible(nodes,expected):
    from device_ui import bounds
    from layout_journey import parents
    labels=[n for n in nodes if '我确认无私人信息' in n['text'] and '公开展示一年，可撤回' in n['text']]
    buttons=[n for n in nodes if n['text']=='核对投稿']
    assert len(labels)==len(buttons)==1, 'missing consent or review button'
    hit=next((n for n in parents(nodes,labels[0]) if n['clickable']=='true'),None)
    assert hit and hit['enabled']=='true' and hit['checked']==str(expected).lower()
    left,top,right,bottom=bounds(hit)
    assert min(right-left,bottom-top)>=48*PRIMARY.dpi/160-1, 'consent touch area clipped'
    assert bottom<=bounds(buttons[0])[1], 'consent overlapped by review'
    return True


def submit(ui,rec,api,uploads,report=False):
    count=len(uploads)
    detail(ui,api)
    rec.shot('before')
    if report:
        findtap(ui,'补充实拍或举报错图')
        findtap(ui,'举报当前照片')
        fill(ui,'举报理由','隔离色卡 · 错图演练')
        findtap(ui,'核对举报')
        rec.shot('report')
        ui.tap('确认举报',True)
    else:
        findtap(ui,'补充实拍')
        ui.wait('选择照片')
        ui.tap('选择照片',True)
        pick(ui,rec)
        ui.wait('重新选图',15)
        rec.shot('preview')
        fill(ui,'公开署名',ALIAS)
        fill(ui,'拍摄日期','2026-12-20')
        fill(ui,'来源说明','隔离演练 · 自制色卡')
        # Compose can expose the text child as enabled inside a disabled button.
        # Exercise the actual confirmation guard regardless of node metadata.
        findtap(ui,'核对投稿')
        assert not any('提交实拍审核？' in n['text'] for n in ui.nodes())
        assert len(uploads)==count
        rec.shot('consent-required')
        consent_visible(ui.nodes(),False)
        findtap(ui,'我确认无私人信息',False)
        settled(ui)
        consent_visible(ui.nodes(),True)
        rec.shot('consent-checked')
        findtap(ui,'核对投稿')
        ui.wait('提交实拍审核？')
        rec.shot('consent')
        ui.tap('暂不上传',True)
        settled(ui)
        assert len(uploads)==count
        findtap(ui,'核对投稿')
        ui.tap('确认上传',True)
    ui.wait('申请已提交',15)
    assert len(uploads)==count+1
    rec.shot('pending')
    return api.pending('report' if report else 'submit')


def refresh_detail(ui,rec,label,visible):
    idx=len(requests)
    findtap(ui,'刷新')
    settled(ui)
    find(ui,'菜品详情')
    if visible:
        find(ui,'本店实拍 · '+ALIAS+' · 作者授权')
        ui.wait('本店实拍',15,True)
        assert any(e['path'].startswith('/v2/media/') and e['status']==200 for e in requests[idx:])
    else:
        find(ui,'补充实拍')
        assert not any(ALIAS in row[key] for row in ui.nodes() for key in ('text','content-desc'))
    rec.shot(label)


def guest_return(ui,rec,uploads):
    ui.back()
    # Cancelling sign-in restores the detail's scroll position, sometimes below its title.
    find(ui,'菜品详情')
    find(ui,'宫保鸡丁')
    find(ui,WEST.replace('·演示','（演示）'),False)
    find(ui,'补充实拍')
    assert not uploads
    rec.shot('return')


def journey(a,b,api,clock,out,uploads,finished,proxy):
    def record(ui,name):
        print('US30',name,flush=True)
        return Recording(ui.serial,out,name,ui=ui)
    login_as(a,None)
    with record(a,'guest') as rec:
        detail(a,api)
        findtap(a,'补充实拍')
        a.wait('登录后继续照片维护')
        rec.shot('guard')
        guest_return(a,rec,uploads)
        finished.append('guest_cancel')
    for scenario in ('reject','withdraw','report','expiry'):
        login_as(a,AUTHOR)
        with record(a,scenario+'-submit') as rec:
            path=submit(a,rec,api,uploads)
        if scenario=='reject':
            login_as(b,OUTSIDE)
            with record(b,'outside') as rec:
                b.tap('我的',True)
                findtap(b,'照片申请')
                find(b,'暂无照片申请')
                rec.shot('no-access')
            finished.append('self_and_other_campus_denied')
        login_as(b,REVIEW)
        with record(b,scenario+'-review') as rec:
            review(b,rec,'驳回' if scenario=='reject' else '采纳')
        status=api.req(path,AUTHOR)
        if scenario=='reject':
            assert status['state']=='rejected' and 'jpeg' not in json.dumps(status)
            assert api.offer(api.uid)['media'] is None
            finished.append('rejected')
            continue
        assert status['state']=='approved'
        photo=api.approved()
        with record(a,scenario+'-detail') as rec:
            refresh_detail(a,rec,'published',True)
        version=api.page()
        if scenario=='withdraw':
            detail(b,api)
            find(b,ALIAS,False)
            with record(a,'author-withdraw') as rec:
                review(a,rec,'撤回')
            api.gone(photo,version)
            state=api.req(path,AUTHOR)
            assert state['state']=='withdrawn' and state['withdrawal']=='隔离色卡 · 撤回'
            with record(b,'reviewer-refresh') as rec:
                refresh_detail(b,rec,'removed',False)
            finished.append('author_withdrawn')
        if scenario=='report':
            login_as(a,'studenta')
            with record(a,'reader-report') as rec:
                issue=submit(a,rec,api,uploads,True)
            login_as(b,REVIEW)
            with record(b,'report-decision') as rec:
                review(b,rec,'采纳',True)
            api.gone(photo,version)
            assert api.req(issue,'studenta')['state']=='approved'
            with record(a,'reader-refresh') as rec:
                refresh_detail(a,rec,'removed',False)
            finished.append('report_upheld')
        if scenario=='expiry':
            from idle_expiry import idle_expiry
            with record(a,'availability') as rec:
                api.show(False)
                api.gone(photo,version,irreversible=False)
                refresh_detail(a,rec,'policy-off',False)
                api.show(True)
                assert api.approved()['url']==photo['url']
                refresh_detail(a,rec,'policy-on',True)
                version=api.page()
                idle_expiry(a,b,api,clock,proxy,photo,out,rec,record,login_as)
                clock.return_value=photo['validUntil']
                api.gone(photo,version)
                idx=len(requests)  # Intentional API 404 probes are complete.
                refresh_detail(a,rec,'expired',False)
                assert not any(e['path'].startswith('/v2/media/'+api.uid+'/') for e in requests[idx:])
            finished.extend(['policy_off_on','expired'])


def run(out):
    environment()
    if not __debug__:
        raise RuntimeError('assertions required')
    out=out.resolve()
    if out==ROOT or ROOT in out.parents:
        raise ValueError('private output required')
    out.mkdir(exist_ok=False,parents=True)
    uploads=[]
    finished=[]
    def observe(app,env,start):
        if env['PATH_INFO']==BASE and env['REQUEST_METHOD']=='POST':
            raw=env['wsgi.input'].read(int(env['CONTENT_LENGTH']))
            env['wsgi.input']=BytesIO(raw)
            uploads.append(inspect_upload(json.loads(raw)))
        return app(env,start)
    digest=check_apk(APK,CERT)
    with devices(out/'avd.log',screen=PRIMARY) as ids,sandbox(ids,catalog='demo') as (db,url,proxy,clock):
        api=Api(db,url,CERT)
        report=dict(apk=digest,finished=finished,uploads=uploads,api=api.calls,complete=False)
        try:
            api.invalid_files()
            proxy.inject=observe
            for serial in ids:
                assert 'Success' in adb(serial,'install',str(APK))
            assert sha256(APK.read_bytes()).hexdigest()==digest
            install_card(ids[0])
            with UI(ids[0],out/'screens') as a,UI(ids[1],out/'screens') as b:
                report['installedSha256']=installed_hashes(digest,a,b)
                journey(a,b,api,clock,out,uploads,finished,proxy)
                installed_hashes(digest,a,b)
            report['complete']=True
        finally:
            save(out/'tests/media.json',report)
        print('US30',finished,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    run(parser.parse_args().out)
