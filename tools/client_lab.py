"""A fresh HTTPS database per UI journey. Never store credentials or response bodies in evidence."""
from contextlib import closing,contextmanager
import secrets, sys, time
from urllib.parse import urlsplit
from verify import ROOT
sys.path.insert(0,str(ROOT/'server'))
import server,policy
from demo_catalog import database
from test_support import NOON
from lab import adb,https,read_screen
from device_ui import bounds

PACKAGE='cn.campusbites'
PASSWORD=secrets.token_hex(12)
requests=[]
CERT=ROOT/'build/lab/tls/leaf.crt'
APK=ROOT/'app/build/outputs/apk/debug/app-debug.apk'
OLD=ROOT/'build/acceptance/artifacts/BASE/baseline-040.apk'

def launch(ui):
    adb(ui.serial,'shell','am','force-stop',PACKAGE)
    adb(ui.serial,'shell','am','start','-W','-n',PACKAGE+'/.MainActivity')
    for _ in range(120):
        if any(n['text'] in ('登录','升级前核对资料') for n in ui.nodes()):
            return
        time.sleep(.1)
    raise AssertionError('cold start did not show entry or migration')

def settled(ui,timeout=20):
    end=time.monotonic()+timeout
    while any('ProgressBar' in n['class'] for n in ui.nodes()):
        if time.monotonic()>end:
            raise TimeoutError('app busy')
        time.sleep(.1)

def find(ui,text,exact=True,scrolls=12):
    settled(ui)
    last=None
    for rev in (False,True):
        for _ in range(scrolls):
            try:
                n=ui.wait(text,.45,exact)
                l,t,r,b=bounds(n)
                if b-t>=24:
                    return n
            except TimeoutError:
                pass
            snapshot=[(n['text'],n['bounds']) for n in ui.nodes()]
            if last==snapshot: break
            last=snapshot
            ui.scroll(rev)
        last=None
    raise AssertionError('not reachable: '+text)

def _tap_edge(ui,nodes,label):
    """Return the viewport and direction only when a tap is clipped at its edge."""
    parents={row['index']:row for row in nodes}
    row=label
    action=None
    while row is not None:
        if row.get('scrollable')=='true' and row.get('editable')!='true':
            break
        # Disabled Compose buttons can expose an enabled text child without
        # offering a click action. Tests must still exercise that disabled state.
        if action is None and (row.get('clickable')=='true' or row['class']=='android.widget.Button'):
            action=row
        row=parents.pop(row['parent'],None)
    _,start,_,end=bounds(label)
    _,a,_,b=bounds(action or label)
    if row is None:
        # Android can omit the scroll container. A button's centered label
        # sharing just one of its edges is also evidence of clipped padding.
        if not action or action['class']!='android.widget.Button' or (start==a)==(end==b):
            return None
        return bounds(nodes[0]),start==a
    viewport=bounds(row)
    _,top,_,bottom=viewport
    if a>top+1 and b<bottom-1:
        return None
    if label is not action and (start<=top+1 or end>=bottom-1):
        return viewport,start<=top+1
    if min(b,bottom)-max(a,top)<48*read_screen(ui.serial).dpi/160-1:
        return viewport,a<=top+1
    return None


def findtap(ui,text,exact=True,scrolls=12):
    seen=set()
    for _ in range(scrolls+1):
        n=find(ui,text,exact,scrolls)
        nodes=ui.nodes()
        # The label may have moved as the layout settled. Never tap stale coordinates.
        if n not in nodes:
            continue
        edge=_tap_edge(ui,nodes,n)
        if edge is None:
            break
        key=(edge,bounds(n))
        if key in seen or len(seen)>=scrolls:
            raise AssertionError('control remains clipped: '+text)
        seen.add(key)
        (left,top,right,bottom),reverse=edge
        x=(left+right)//2
        third=(bottom-top)//3
        y1,y2=top+third,bottom-third
        ui.swipe(x,y1 if reverse else y2,x,y2 if reverse else y1)
    else:
        raise AssertionError('control did not settle: '+text)
    l,t,r,b=bounds(n)
    if text not in ('登录','注册'):
        print('tap',text,(l,t,r,b),flush=True)
    ui.tap_xy((l+r)//2,(t+b)//2)
    settled(ui)
    return n

def login(ui,user='studenta'):
    ui.tap('登录',True)
    ui.wait('登录食间')
    ui.field(0,user.lower())
    ui.field(1,PASSWORD)
    findtap(ui,'登录')
    ui.wait('本餐条件',20)

class Proxy:
    def __init__(self,app):
        self.app=app
        self.inject=None
    def __call__(self,env,start):
        entry=dict(path=env['PATH_INFO'],method=env['REQUEST_METHOD'],auth=bool(env.get('HTTP_AUTHORIZATION')),status=0)
        if entry['path'].startswith('/v2/reviews/'):
            # Only retain whether this is the single public preview. Never log query strings.
            entry['exactPreview']=env.get('QUERY_STRING')=='sort=recent&hasText=true&preview=true&limit=1'
        requests.append(entry)
        def respond(status,headers,*args):
            entry['status']=int(status.split()[0])
            return start(status,headers,*args)
        if self.inject:
            return self.inject(self.app,env,respond)
        return self.app(env,respond)

@contextmanager
def sandbox(ids, *, catalog='fixed'):
    requests.clear()
    with database(catalog) as (db,clock):
        with closing(server.connect(db)) as conn,conn:
            for u in ['studenta','studentb']:
                server.create_user(conn,u,PASSWORD)
            server.create_user(conn,'reviewer',PASSWORD,'maintainer','粤海')
        proxy=Proxy(server.application(db))
        with https(proxy,CERT) as (url,_):
            for serial in ids:
                adb(serial,'reverse','tcp:9443','tcp:'+str(urlsplit(url).port))
            try:
                yield db,url,proxy,clock
            finally:
                for serial in ids:
                    adb(serial,'reverse','--remove','tcp:9443',check=False)
