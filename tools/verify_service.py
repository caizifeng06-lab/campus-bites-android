"""Exercise S2 against a disposable, certificate-verified HTTPS service."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from verify import ROOT, save, guard, Blocked
from lab import create_tls, https

sys.path.insert(0,str(ROOT/'server'))
import server
import policy
import migrate
from test_support import NOON
from test_ranking import SCOPE, seed


class Wire:
    """Healthy API except one controlled loss after a committed response."""
    def __init__(self,db):
        self.app=server.application(db)
        self.events=[]

    def __call__(self,env,start):
        lost = env.get('HTTP_X_TEST_DROP')=='yes'
        def headers(status,items):
            self.events.append(dict(path=env['PATH_INFO'],method=env['REQUEST_METHOD'],status=int(status[:3]),lost=lost))
            return start(status,items)
        body=self.app(env,headers)
        return [b'{'] if lost else body

    def request(self,path,data=None,token=None,expect=200,drop=False):
        headers={'Content-Type':'application/json'}
        if token:
            headers['Authorization']='Bearer '+token
        if drop:
            headers['X-Test-Drop']='yes'
        with closing(http.client.HTTPSConnection('127.0.0.1',self.port,context=self.ctx,timeout=12)) as client:
            client.request('GET' if data is None else 'POST',path,None if data is None else json.dumps(data),headers)
            response=client.getresponse()
            assert response.getheader('Cache-Control')=='no-store'
            if drop:
                try:
                    response.read()
                except http.client.IncompleteRead:
                    return
                raise ValueError('failure injection did not truncate the body')
            reply=json.loads(response.read())
            if response.status not in (expect if isinstance(expect,tuple) else (expect,)):
                raise ValueError((path,response.status,expect,reply.get('error')))
            return reply


def body(base,data):
    return dict(base=base,data=data,requestId=secrets.token_hex(16))


def wire_test(out,key):
    with tempfile.TemporaryDirectory() as td, patch.object(policy,'now',return_value=NOON):
        folder=Path(td)
        db=folder/'db.sqlite'
        migrate.run(db)
        pwd=secrets.token_urlsafe(18)
        with closing(server.connect(db)) as c,c:
            offers=seed(c)
            server.create_user(c,'review',pwd,'maintainer','粤海')
        api=Wire(db)
        get=api.request
        with https(api,create_tls(folder/'tls')) as (url,api.ctx):
            api.port=urlsplit(url).port
            student=dict(user='student',password=pwd)
            auth=get('/v1/register',student)
            a=auth['token']
            b=get('/v1/login',student)['token']
            operator=get('/v1/login',dict(user='review',password=pwd))
            admin=operator['token']
            assert operator['scopes']==['粤海'] and not auth['scopes']
            if key=='AUTH':
                get('/v1/register',student,expect=409)
                get('/v1/register',student|{'role':'maintainer'},expect=400)
                get('/v2/me',expect=401)
                get('/v2/me?uid='+auth['uid'],token=admin,expect=403)
                get('/v1/logout',{},a)
                get('/v2/me',token=a,expect=401)
                assert get('/v2/me',token=b)['uid']==auth['uid']
                with closing(server.connect(db)) as c,c:
                    c.execute("UPDATE sessions SET expires=0 WHERE owner='student'")
                get('/v2/me',token=b,expect=401)
                get('/v2/selection',SCOPE,a,401)
                assert get('/v2/selection',SCOPE)['items']
            if key=='PRIVATE':
                req=body(0,dict(name='手填记录',period=SCOPE['period'],day=SCOPE['day'],priceCents=1080,source='手填'))
                get('/v2/me/meals',req,a)
                meal=get('/v2/me',token=b)['meals'][0]
                assert meal['priceCents']==1080 and not get('/v2/me',token=admin)['meals']
                get('/v2/me/feedback',body(1,dict(mealId=meal['id'],rating='喜欢',note='太油',action='以后少油')),b)
                assert get('/v2/me/report?rating=%E5%96%9C%E6%AC%A2',token=a)['report']['count']==1
                get('/v2/me/meals',body(2,dict(id=meal['id'],delete=True)),a)
                get('/v2/me/meals',req,b,409)
                assert not get('/v2/me',token=b)['meals']
                assert not get('/v2/me/report',token=b)['report']['count']
            if key=='RACE':
                req=body(0,dict(budget=19))
                get('/v2/me/profile',req,a,drop=True)
                check=get('/v2/me/requests/'+req['requestId'],token=b)
                assert check['revision']==1 and get('/v2/me/profile',req,b)['replay']
                barrier=threading.Barrier(2)
                def update(pair):
                    token,budget=pair
                    barrier.wait(timeout=6)
                    r=get('/v2/me/profile',body(1,dict(budget=budget)),token,(200,409))
                    return None if 'error' in r else budget
                with ThreadPoolExecutor(2) as pool:
                    values=list(pool.map(update,[(a,15),(b,20)]))
                final=get('/v2/me',token=a)
                assert values.count(None)==1 and final['revision']==2 and final['profile']['budget'] in values
                get('/v2/me/profile',req,a,409)
            if key=='RANK':
                scope=dict(SCOPE,budget=15,light=True,exclude=['花生'])
                results=get('/v2/selection',scope)
                assert [i['id'] for i in results['items']]==offers[:2]
                replaced=dict(scope,action='replace',previous=offers[0],skipped=[offers[0]])
                assert [i['id'] for i in get('/v2/selection',replaced)['items']]==[offers[1]]
                assert get('/v2/selection',dict(replaced,budget=12))['state']=='filtered'
                assert get('/v2/selection',dict(scope,budget=12))['items'][0]['id']==offers[0]
                ctx={**scope,**{k:results[k] for k in ('config_version','media_version','catalog_version')},
                     'revision':results['items'][0]['revision']}
                trial=dict(offer=offers[0],action='以后少油',context=ctx,keep=True)
                get('/v2/preview',trial,expect=401)
                preview=get('/v2/preview',trial,a)
                assert preview['before']['items'][0]['id']==offers[0]
                assert preview['after']['items'][0]['id']==offers[1]
                assert get('/v2/me',token=b)['revision']==0
            if key=='REVIEW':
                scope=dict(SCOPE,light=True,exclude=['花生'])
                original=get('/v2/selection',scope,a)
                first=original['items'][0]
                context={**scope,**{k:original[k] for k in ('config_version','media_version','catalog_version')},
                         'revision':first['revision']}
                proposal=dict(id=str(__import__('uuid').uuid4()),operation='价格变更',item=dict(first,price=13),proof='合成证据')
                pending=get('/v1/changes',proposal,a)
                assert pending['result']=='待审核'
                assert get('/v2/selection',scope)['items'][0]['priceCents']==1000
                path='/v1/changes/'+pending['id']+'/review'
                decision=dict(ok=True,reason='合成审核')
                get(path,decision,a,403)
                assert get(path,decision,admin)['result']=='已采纳'
                assert get(path,decision,admin)['result']=='已采纳'
                assert get('/v2/selection',scope)['items'][0]['priceCents']==1300
                get('/v2/me/meals',body(0,dict(offer=offers[0],context=context)),b,409)
                assert not get('/v2/me',token=a)['meals']
        save(out/'https.json',dict(transport='verified TLS loopback',events=api.events))
        return len(api.events)


def main():
    guard(os.environ)
    out=Path(sys.argv[1]).resolve()
    out.mkdir(parents=True,exist_ok=True)
    key=sys.argv[2]
    group={
        'AUTH':['test_sync.SyncTest.test_role_and_ownership','test_sync.SyncTest.test_logout_and_expiry',
                'test_sync.SyncTest.test_bad_auth_retries_are_bounded'],
        'PRIVATE':['test_legacy','test_ledger','test_sync.SyncTest.test_no_invalid_snapshot',
                   'test_sync.SyncTest.test_restore_after_delete_never_resurrects'],
        'RACE':['test_sync.SyncTest.test_retries_and_version_conflict','test_ledger.Ledger.test_two_concurrent_sessions_commit_exactly_once',
                'test_ledger.Ledger.test_dropped_reply_and_deletion_prevent_replay','test_catalog.CatalogTest.test_concurrent_reviews_commit_only_once'],
        'RANK':['test_ranking'],
        'REVIEW':['test_catalog.CatalogTest','test_revert','test_venue']
    }[key]
    suite=unittest.defaultTestLoader.loadTestsFromNames(group)
    path=out/'tests.log'
    with path.open('w',encoding='utf8') as log:
        outcome=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    report=path.read_text(encoding='utf8')
    if not outcome.wasSuccessful() or outcome.skipped or outcome.testsRun < len(group):
        raise ValueError(report[-1700:])
    if key=='RANK':
        assert set(re.findall(r'test_RANK_(\d\d)',report))=={f'{i:02}' for i in range(1,32)}
    n=wire_test(out,key)
    desc={'AUTH':'角色、校区、过期、退出、重名与隔离','PRIVATE':'迁移、分项读写、删除防复活、撤销和统计',
          'RACE':'提交后截断响应、回执核对、重放和并发写冲突','RANK':'限制、排序、换批、同窗替换与反馈试算',
          'REVIEW':'审核权限、冲突、停复业、过餐及重新确认'}[key]
    save(out/'result.json',dict(id=key,count=outcome.testsRun+1,skipped=0,modules=group,
         observed=f'{desc}。{outcome.testsRun} 项单测及 {n} 次隔离 HTTPS 请求通过。'))


if __name__=='__main__':
    try:
        main()
    except Blocked as err:
        print(err,file=sys.stderr)
        sys.exit(75)
