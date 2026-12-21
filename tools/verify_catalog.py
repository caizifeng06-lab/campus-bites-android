"""S1 gates: full row reconciliation, media, detached restarts and two Android read clients."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
import uuid
from urllib.parse import urlsplit
from unittest.mock import patch

from verify import ROOT, save, Blocked, guard
from lab import adb, devices, https, create_tls

sys.path.insert(0, str(ROOT/'server'))
import server
import catalog_store as store
import media
import policy
import migrate
from test_support import NOON, maintainers, assert_unrated_view


def tests(out,modules):
    suite=unittest.defaultTestLoader.loadTestsFromNames(modules)
    with (out/'tests.log').open('w',encoding='utf8') as f:
        outcome=unittest.TextTestRunner(stream=f,verbosity=2).run(suite)
    if not outcome.wasSuccessful() or outcome.skipped or outcome.testsRun < len(modules):
        raise ValueError((out/'tests.log').read_text(encoding='utf8')[-1800:])
    return outcome.testsRun


def inventory(db,out):
    assert not db.exists()
    preview=migrate.run(db,preview=True)
    assert not db.exists()
    actual=migrate.run(db,out)
    again=migrate.run(db)
    assert actual['added']==preview['added']==545 and again['added']==again['aliases']==0
    with (out/'reconciliation.csv').open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==len({r['legacy_id'] for r in rows})==545
    assert all(r['old_fields']==r['target_fields'] for r in rows)
    assert sum(r['kind']=='校内' for r in rows)==325
    with closing(server.connect(db)) as c:
        assert c.execute('SELECT count(*) FROM menu_checks').fetchone()[0]==0
        assert c.execute('SELECT count(cents) FROM menu_sources').fetchone()[0]==231
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
    save(out/'imports.json',dict(preview=preview,actual=actual,again=again))
    return '325 校内、220 周边逐行相符，231 有价、314 缺价、0 当餐，重跑新增 0，外键无异常。'


def photos(db,out):
    stats=migrate.run(db)['media']
    assert [stats[k] for k in ['photos','reference','illustration','missing']]==[90,116,7,422]
    folder=db.parent/'images'
    folder.mkdir()
    rows=[]
    with closing(server.connect(db)) as c:
        for key, in c.execute('SELECT id FROM menu_offers'):
            item=media.inventory(c,key)
            info=media.lookup(c,key)
            if info:
                assert item['kind']=='同款参考' and item['status']=='approved'
                mime,image=media.fetch(c,info['url'])
                (folder/(info['asset']+'.jpg')).write_bytes(image)
            else:
                assert item['kind'] in ('AI 示意','缺图')
            rows.append(dict(offer=key,kind=item['kind'],status=item['status'],public=info))
    java=folder.parent/'Decode.java'
    java.write_text('''import java.io.*;import javax.imageio.ImageIO;
class Decode {public static void main(String[] args)throws Exception{
for(File f:new File(args[0]).listFiles()){
var image=ImageIO.read(f);
System.out.println(f.getName()+" "+image.getWidth()+" "+image.getHeight());}}}''')
    decoded=sp.check_output([Path(os.environ['JAVA_HOME'])/'bin/java',java,folder],text=True)
    dims={k:(int(w),int(h)) for k,w,h in (s.split() for s in decoded.splitlines())}
    assert len(dims)==90
    for row in rows:
        item=row['public']
        if item:
            assert dims[item['asset']+'.jpg']==(item['width'],item['height'])
    save(out/'media.json',dict(stats=stats,decoded=dims,rows=rows))
    return '90 张授权参考图实际解码，116 条绑定，7 条示意隔离、422 条缺图。'


def restart(db,out):
    migrate.run(db)
    with closing(server.connect(db)) as c,c:
        maintainers(c)
        rev=policy.publish(c,'approver',policy.draft(c,'editor','粤海',1,{'announcement':'隔离重启检查'}))
    service=db.parent/'runtime'
    service.mkdir()
    for src in (ROOT/'server').glob('*.py'):
        if not src.stem.startswith('test') and src.stem!='wsgi':
            shutil.copyfile(src,service/src.name)
    script="""
import sys,json,threading,urllib.request,urllib.parse
sys.path.insert(0,'.')
import server
with server.service(sys.argv[1],0) as http:
    t=threading.Thread(target=http.serve_forever)
    t.start()
    try:
        client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def read(path):
            with client.open('http://127.0.0.1:'+str(http.server_port)+path,timeout=10) as r:
                return json.load(r)
        b=read('/v2/bootstrap?'+urllib.parse.urlencode({'campus':'粤海'}))
        print(json.dumps([b['announcement'],b['config_version'],read('/v1/menus')['total'],b['media_version']]))
    finally:
        http.shutdown()
        t.join()
"""
    results=[]
    for _ in range(2):
        report=json.loads(sp.check_output([sys.executable,'-I','-B','-X','utf8','-c',script,db],cwd=service,timeout=40))
        assert report==['隔离重启检查',rev,545,1],report
        results.append(report)
    save(out/'restart.json',dict(runtime=sorted(p.name for p in service.iterdir()),processes=results))
    return '独立 Python 服务进程冷启动 2 次，无 app 和种子文件，均读到 545 条、同一媒体版本和更新后的公告。'


def compile_probe(tmp):
    sdk=Path(os.environ['ANDROID_HOME'])
    jar=sdk/'platforms/android-35/android.jar'
    probe=tmp/'probe.jar'
    sp.run([Path(os.environ['JAVA_HOME'])/'bin/javac','--release','8','-Xlint:-options','-encoding','UTF-8',
            '-classpath',jar,'-d',tmp,ROOT/'tools/ReadProbe.java'],check=True)
    sp.run([sdk/'build-tools/35.0.0/d8.bat','--lib',jar,'--output',probe,tmp/'ReadProbe.class'],check=True)
    return probe


def publish(db, op, item=None, **updates):
    proposal=dict(item or dict(id=str(uuid.uuid4()),name='CB050 联调样品',campus='粤海',place='合成食堂',
                              stall='03号窗口',price=12,kind='校内',revision=0,spec='份'))
    proposal.update(period='午餐',checked='2026-12-21',**updates)
    with closing(server.connect(db)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        pending=store.create(c,dict(name='editor',role='maintainer'),
            dict(id=str(uuid.uuid4()),operation=op,item=proposal,proof='隔离测试'))
        accepted=store.review(c,dict(name='approver',role='maintainer'),pending['id'],dict(ok=True,reason='联调'))
        assert accepted['result']=='已采纳'
        return accepted['item']


def check_projection(db,stage,visible,frozen):
    """Zero reviews in this scenario. Only the public view has the two exact summaries."""
    test=unittest.TestCase()
    fields=('ratingSummary','placeRatingSummary')
    for key in fields:
        test.assertIsInstance(visible.get(key),dict,stage)
        test.assertIs(type(visible[key].get('count')),int,stage)
    assert_unrated_view(test,visible,frozen)
    def no_scores(obj):
        test.assertFalse(obj.keys() & {*fields,'rating_version'},stage)
        return obj
    no_scores(frozen)
    with closing(server.connect(db)) as conn:
        test.assertEqual(conn.execute('SELECT count(*) FROM reviews').fetchone()[0],0,stage)
        test.assertEqual(conn.execute('SELECT version FROM review_head').fetchone()[0],1,stage)
        snapshots=conn.execute('SELECT request,record FROM menu_changes').fetchall()
        test.assertTrue(snapshots,stage)
        for request,record in snapshots:
            json.loads(request,object_hook=no_scores)
            json.loads(record,object_hook=no_scores)


def observe_versions(app,seen):
    """Observe metadata on actual probe responses; leave ReadProbe and the wire bytes intact."""
    def observe(env,start_response):
        path=env['PATH_INFO']
        if path not in ('/v2/bootstrap','/v1/catalog','/v1/menus','/v2/compare') and not path.startswith('/v2/offers/'):
            return app(env,start_response)
        info={}
        def start(status,headers):
            info.update(headers)
            info['ok']=status.startswith('200 ')
            return start_response(status,headers)
        chunks=app(env,start)
        if info['ok']:
            raw=b''.join(chunks)
            if info.get('Content-Encoding')=='gzip':
                raw=gzip.decompress(raw)
            data=json.loads(raw)
            seen.append(dict(path=path,**{k:data.get(k) for k in (*server.public_api.PINS,'rating_version')}))
        return chunks
    return observe


def check_versions(stage,seen,probe,offer):
    expected={p:2 for p in ('/v2/bootstrap','/v1/catalog','/v1/menus','/v2/compare','/v2/offers/'+offer)}
    assert Counter(row['path'] for row in seen)==expected,(stage,seen)
    versions={key:probe[key] for key in server.public_api.PINS}
    versions['rating_version']=1
    for row in seen:
        for key,value in versions.items():
            assert type(row[key]) is int and row[key]==value,(stage,row,key,value)


def consistency(db,out):
    probe=compile_probe(db.parent)
    migrate.run(db)
    with closing(server.connect(db)) as c,c:
        maintainers(c)
    other=migrate.rows()[0]['id']
    cert=create_tls(db.parent/'tls')
    steps=[]
    seen=[]
    observed=observe_versions(server.application(db),seen)
    with devices(out/'emulator.log') as ends, patch.object(policy,'now',return_value=NOON), \
            https(observed,cert) as (url,_),ThreadPoolExecutor(2) as pool:
        port=str(urlsplit(url).port)
        for s in ends:
            adb(s,'reverse','tcp:'+port,'tcp:'+port)
            adb(s,'push',str(probe),'/data/local/tmp/cb050.jar')
            adb(s,'push',str(cert),'/data/local/tmp/cb050.crt')
        def check(stage,expected,old_image='-',config=None):
            previous=steps[-1]['clients'][ends[0]]['page'] if steps else '-'
            def load(s):
                value=adb(s,'shell','CLASSPATH=/data/local/tmp/cb050.jar','app_process','/system/bin',
                          'ReadProbe',port,expected['id'],other,old_image,previous,timeout=65)
                try:
                    return json.loads(value.splitlines()[-1])
                except Exception:
                    raise ValueError(value[-1800:])
            seen.clear()
            results=dict(zip(ends,pool.map(load,ends)))
            steps.append(dict(operation=stage,clients=results,responseVersions=list(seen)))
            save(out/'clients.json',steps)
            assert results[ends[0]]==results[ends[1]],stage
            actual=results[ends[0]]
            check_projection(db,stage,actual['item'],expected)
            check_versions(stage,seen,actual,expected['id'])
            if config:
                for k in config:
                    assert actual[k]==config[k],stage
            print(stage,actual['item']['priceCents'],actual['item']['status'],actual['page'],flush=True)
        row=publish(db,'新增')
        check('initial',row)
        row=publish(db,'价格变更',row,price=13)
        check('price',row)
        row=publish(db,'核实供应',row,tags=['清淡'],knownFree=['花生'])
        check('tags',row)
        for asset in ['ref_1_0','ref_2_9',None]:
            old=(row['media'] or {}).get('url','-')
            with closing(server.connect(db)) as c,c:
                c.execute('BEGIN IMMEDIATE')
                media.change(c,'editor',row['id'],asset,media.version(c),'仅合成联调样品')
                row['media']=media.lookup(c,row['id'])
            check('media '+str(asset),row,old)
        for op in ['窗口关闭','窗口复业','重新供应']:
            row=publish(db,op,row,price=13)
            check(op,row)
            if op=='窗口复业':
                assert row['status']=='待核实'
        with closing(server.connect(db)) as c:
            initial=policy.get(c,'粤海')
            config={k:initial[k] for k in ['budgets','announcement']}
            for key,value in [('budgets',[9,15,22]),('announcement','隔离联调公告')]:
                with c:
                    config[key]=value
                    ver=policy.get(c,'粤海')['config_version']
                    rev=policy.publish(c,'approver',policy.draft(c,'editor','粤海',ver,{key:value}))
                check(key,row,config=config)
            with c:
                policy.rollback(c,'approver','粤海',rev)
            config['announcement']=initial['announcement']
            check('rollback',row,config=config)
    return len(steps),f'两台独立 Android 15 模拟器通过 HTTPS 执行 {len(steps)} 轮目录、详情、比较与版本更新一致性校验。此为 S1 读取探针，非 APP 验收。'


def main():
    guard(os.environ)
    out=Path(sys.argv[1]).resolve()
    out.mkdir(exist_ok=True,parents=True)
    key=sys.argv[2]
    modules={'MIG':['test_migration','test_revert','test_catalog.ImportTest','test_menus','test_catalog.CatalogTest.test_seed_counts_and_strict_validation'],
             'MEDIA':['test_media'],'BOOT':['test_policy','test_menus','test_public.Public.test_no_implicit_install'],
             'CONSIST':['test_public','test_venue','test_catalog.CatalogTest']}[key]
    count=tests(out,modules)
    with tempfile.TemporaryDirectory(dir=Path(os.environ['ANDROID_HOME']).parent,prefix='cb050-') as tmp:
        db=Path(tmp)/'catalog.sqlite'
        if key=='CONSIST':
            n,desc=consistency(db,out)
            count+=n
        else:
            desc={'MIG':inventory,'MEDIA':photos,'BOOT':restart}[key](db,out)
            count+=1
    save(out/'result.json',dict(id=key,count=count,skipped=0,observed=desc,modules=modules))


if __name__=='__main__':
    try:
        main()
    except Blocked as error:
        print(error,file=sys.stderr)
        sys.exit(75)
