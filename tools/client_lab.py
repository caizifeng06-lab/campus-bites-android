"""A fresh HTTPS database per UI journey. Never store credentials or response bodies in evidence."""
from contextlib import closing,contextmanager
from pathlib import Path
import secrets, sys, time, tempfile
from unittest.mock import patch
from urllib.parse import urlsplit
from verify import ROOT
sys.path.insert(0,str(ROOT/'server'))
import server,policy,migrate
from test_ranking import seed
from test_support import NOON
from lab import adb,https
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

def findtap(ui,text,exact=True,scrolls=12):
    n=find(ui,text,exact,scrolls)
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
        requests.append(entry)
        def respond(status,headers,*args):
            entry['status']=int(status.split()[0])
            return start(status,headers,*args)
        if self.inject:
            return self.inject(self.app,env,respond)
        return self.app(env,respond)

@contextmanager
def sandbox(ids):
    requests.clear()
    with tempfile.TemporaryDirectory() as temp,patch.object(policy,'now',return_value=NOON) as clock:
        db=Path(temp)/'isolated.sqlite'
        migrate.run(db)
        with closing(server.connect(db)) as conn,conn:
            seed(conn)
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
