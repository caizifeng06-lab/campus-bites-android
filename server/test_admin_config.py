"""US31 configuration contract tests. No admin UI or production database."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from test_support import server, NOON, policy, maintainers
from test_ranking import seed, SCOPE, uid
import admin_config as cfg
import catalog_store
import ledger
import public_api

CAMPUS='粤海'
BASE='/v2/admin/config'


def write(version=1,**kw):
    return dict(requestId=str(uuid4()),base=version,reason='校区隔离复核') | kw


class ConfigContract(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'config.sqlite'
        clock=patch.object(policy,'now',return_value=NOON)
        self.clock=clock.start()
        self.addCleanup(clock.stop)
        server.initialize(self.path)
        self.c=c=server.connect(self.path)
        self.addCleanup(c.close)
        with c:
            policy.install(c)
            cfg.install(c)
            maintainers(c)
            seed(c)
            for name,role in [('outside','maintainer'),('student','student')]:
                c.execute("INSERT INTO users VALUES(?,?,X'00',X'00',?,0,NULL)",(name,name,role))
            c.execute("INSERT INTO menu_scopes VALUES('outside','丽湖')")
        self.initial=policy.get(c,CAMPUS)
        self.other=policy.get(c,'丽湖')

    def send(self,who,path='',body=None,expect=200,**query):
        c=self.c
        user=c.execute('SELECT * FROM users WHERE name=?',(who,)).fetchone()
        method='GET' if body is None else 'POST'
        try:
            with c:
                c.execute('BEGIN IMMEDIATE' if method=='POST' else 'BEGIN')
                response=cfg.route(c,user,method,BASE+path,body or {},urlencode(query))
        except catalog_store.Problem as err:
            self.assertEqual(err.status,expect,err.body)
            return err.body
        self.assertEqual(expect,200,response.keys())
        self.assertNotIn('password_hash',json.dumps(response))
        return response

    def submit(self,value=12,**kw):
        form=write(campus=CAMPUS,patch={'defaultBudget':value}) | kw
        return self.send('editor','/drafts',form)

    def review(self,row,actor='approver',ok=True,expect=200):
        return self.send(actor,'/drafts/'+row['id']+'/review',write(row['revision'],ok=ok),expect)

    def test_preview_and_versioned_publish_with_cross_campus_rollback(self):
        body=dict(campus=CAMPUS,patch=dict(defaultBudget=9,budgets=[9,12,17],announcement='测试开放'))
        preview=self.send('editor','/preview',body)
        self.assertEqual(next(d for d in preview['diff'] if d['field']=='defaultBudget')['after'],9)
        self.assertEqual(preview['base'],1)
        self.assertEqual(self.send('editor','/drafts',campus=CAMPUS)['items'],[])
        self.assertEqual(self.send('editor',campus=CAMPUS)['config_version'],1)
        item=public_api.detail(self.c,CAMPUS,SCOPE['day'],'午餐',uid(1))
        meta=public_api.context(self.c,CAMPUS)[1]
        ctx=SCOPE|dict(revision=item['revision'])|{k:meta[k] for k in public_api.PINS}
        with self.c:
            ledger.mutate(self.c,'student','meals',dict(base=0,requestId=str(uuid4()),
                data=dict(offer=item['id'],context=ctx)))
        private=ledger.state(self.c,'student')
        saved=self.send('editor','/drafts',write(**body))
        self.assertEqual(saved['state'],'pending')
        detail=self.send('approver','/drafts/'+saved['id'])
        self.assertTrue(detail['canReview'])
        self.assertFalse(detail['mine'])
        self.assertEqual(detail['diff'],preview['diff'])
        self.assertEqual(policy.get(self.c,CAMPUS),self.initial)
        self.review(saved,'editor',expect=403)
        approved=self.review(saved)
        self.assertEqual((approved['state'],approved['config_version']),('approved',2))
        self.assertEqual(public_api.read(self.c,'/v2/bootstrap',urlencode(dict(campus=CAMPUS)))['defaultBudget'],9)
        history=self.send('editor','/history',campus=CAMPUS)
        self.assertEqual([r['config_version'] for r in history['items']],[2,1])
        self.assertTrue(history['items'][1]['canRestore'])
        self.assertFalse(history['items'][0]['canRestore'])
        back=self.send('editor','/drafts',write(2,campus=CAMPUS,restoreVersion=1))
        self.assertEqual(policy.get(self.c,CAMPUS)['defaultBudget'],9)
        self.assertEqual(self.review(back)['config_version'],3)
        self.assertEqual(policy.get(self.c,CAMPUS),dict(self.initial,config_version=3))
        self.assertEqual(policy.get(self.c,'丽湖'),self.other)
        self.assertEqual(ledger.state(self.c,'student'),private)
        self.assertEqual(catalog_store.current(self.c),ctx['catalog_version'])

    def test_scope_actor_revocation_and_author_only_withdraw(self):
        for who in ('student','outside'):
            for path in ('','/drafts','/history'):
                self.send(who,path,expect=403,campus=CAMPUS)
            self.send(who,'/preview',dict(campus=CAMPUS,patch=dict(defaultBudget=11)),403)
        saved=self.submit()
        path='/drafts/'+saved['id']
        self.send('outside',path,expect=403)
        self.review(saved,'outside',expect=403)
        self.send('approver',path+'/withdraw',write(),403)
        with self.c:
            self.c.execute("DELETE FROM menu_scopes WHERE owner='editor'")
        self.review(saved,expect=403)
        self.send('editor',path+'/withdraw',write(),403)
        with self.c:
            self.c.execute("INSERT INTO menu_scopes VALUES('editor','粤海')")
        self.assertEqual(self.send('editor',path+'/withdraw',write())['state'],'withdrawn')
        self.review(saved,expect=409)
        self.assertEqual(policy.get(self.c,CAMPUS),self.initial)

    def test_same_id_receipt_changed_payload_conflict_and_concurrent_review(self):
        request=write(campus=CAMPUS,patch=dict(defaultBudget=14))
        row=self.send('editor','/drafts',request)
        self.assertEqual(row,self.send('editor','/drafts',request))
        self.send('editor','/drafts',request|dict(reason='其他原因'),409)
        stale=self.submit()
        action='/drafts/'+row['id']+'/review'
        self.send('approver',action,write(2,ok=True),409)
        decision=write(ok=True)
        receipt=self.send('approver',action,decision)
        self.assertEqual(self.send('approver',action,decision),receipt)
        self.send('approver',action,dict(decision,ok=False),409)
        self.review(row,'rankreviewer',False,409)
        self.review(stale,expect=409)
        self.assertTrue(self.send('approver','/drafts/'+stale['id'])['stale'])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM config_releases WHERE campus=?",(CAMPUS,)).fetchone()[0],2)
        self.assertNotEqual(row['traceId'],receipt['traceId'])

    def test_rejected_pending_cursor_and_audit_safety(self):
        one=self.submit()
        two=self.submit(value=11)
        limit=dict(campus=CAMPUS,status='pending',limit=1)
        first=self.send('editor','/drafts',**limit)
        next_page=self.send('editor','/drafts',cursor=first['nextCursor'],**limit)
        self.assertEqual(first['total'],2)
        self.assertNotEqual(first['items'][0]['id'],next_page['items'][0]['id'])
        self.assertIsNone(next_page['nextCursor'])
        self.assertEqual(self.review(two,ok=False)['state'],'rejected')
        self.send('editor','/drafts',expect=409,cursor=first['nextCursor'],**limit)
        rejected=self.send('editor','/drafts',campus=CAMPUS,status='rejected')
        self.assertEqual([r['id'] for r in rejected['items']],[two['id']])
        self.assertEqual(self.send('editor','/drafts',**limit)['items'][0]['id'],one['id'])
        self.assertNotIn('approver',json.dumps(rejected))
        self.assertNotIn('editor',json.dumps(rejected))
        self.send('editor','/drafts',expect=400,campus=CAMPUS,limit=101)
        self.send('editor','/drafts',expect=400,campus=CAMPUS,status='other')
        self.send('editor','/drafts/'+str(uuid4()),expect=404)
        self.send('editor','/drafts',expect=400)

    def test_whitelist_bounds_safety_and_order(self):
        for patch in [dict(defaultBudget=True),dict(defaultBudget=501),dict(defaultBudget=12.0),
                      dict(allergens=['花生']),dict(allowAdmin=True),dict(budgets=[12,10]),dict(topN=4),
                      dict(flags=dict(showImages=False)),dict(announcement='<img>'),dict(tags=['家常']),
                      dict(slots={}),dict(weights={}),dict(reviewMinCount=4)]:
            with self.subTest(patch=patch):
                self.send('editor','/drafts',write(campus=CAMPUS,patch=patch),422)
        for base in (-1,1.0,True,0):
            self.send('editor','/drafts',write(base,campus=CAMPUS,patch=dict(defaultBudget=7)),400)
        self.send('editor','/drafts',write(2,campus=CAMPUS,patch=dict(defaultBudget=7)),409)
        self.send('editor','/drafts',write(campus=CAMPUS,restoreVersion=42),404)
        self.send('editor','/drafts',write(campus=CAMPUS,patch={'topN':2},restoreVersion=1),400)
        self.send('editor','/drafts',write(campus=CAMPUS,patch={'topN':2},owner='outside'),403)
        self.assertEqual(self.send('editor','/drafts',campus=CAMPUS)['items'],[])

    def test_timed_policy_and_late_approval(self):
        row=self.submit(starts=NOON+10,ends=NOON+25)
        receipt=self.review(row)
        self.assertEqual(receipt['config_version'],2)
        self.assertEqual(self.send('editor',campus=CAMPUS)['config_version'],1)
        self.clock.return_value+=10
        self.assertEqual(self.send('editor',campus=CAMPUS)['config_version'],2)
        self.clock.return_value+=15
        self.assertEqual(self.send('editor',campus=CAMPUS)['config_version'],3)
        expired=self.submit(base=3,starts=NOON+28)
        self.clock.return_value+=4
        self.review(expired,expect=409)
        self.assertEqual(policy.get(self.c,CAMPUS)['config_version'],3)

    def test_storage_failure_rolls_back_and_migration_is_idempotent(self):
        with self.c:
            old=policy.draft(self.c,'editor',CAMPUS,1,{'defaultBudget':7})
            cfg.install(self.c)
            cfg.install(self.c)
        migrated=self.send('approver','/drafts',campus=CAMPUS)
        self.assertEqual(migrated['total'],1)
        saved=migrated['items'][0]
        fault="""CREATE TRIGGER fail_config_receipt BEFORE INSERT ON admin_config_receipts
            BEGIN SELECT RAISE(ABORT,'simulated interruption'); END"""
        self.c.execute(fault)
        with self.assertRaises(sqlite3.IntegrityError):
            self.review(saved)
        self.assertEqual(policy.get(self.c,CAMPUS),self.initial)
        self.assertEqual(self.c.execute("SELECT state FROM config_drafts WHERE id=?",(old,)).fetchone()[0],'draft')
        self.c.execute("DROP TRIGGER fail_config_receipt")
        self.assertEqual(self.review(saved)['state'],'approved')
    def test_disabled_author_cannot_publish_even_if_scope_row_retained(self):
        row=self.submit()
        with self.c:
            self.c.execute("INSERT INTO admin_access VALUES('editor',0,2)")
        self.review(row,expect=403)
        self.assertFalse(self.send('approver','/drafts/'+row['id'])['canReview'])
        self.assertEqual(policy.get(self.c,CAMPUS),self.initial)

    def test_wsgi_session_audit_and_no_republish_after_author_revocation(self):
        import hashlib
        from io import BytesIO
        app=server.application(self.path)
        tokens={}
        with self.c:
            for actor in ('editor','approver','outside','student'):
                token=uuid4().hex
                self.c.execute('INSERT INTO sessions VALUES(?,?,?)',
                               (hashlib.sha256(token.encode()).digest(),actor,9999999999))
                tokens[actor]='Bearer '+token
        def call(actor,path,body=None,expect=200,**params):
            raw=b'' if body is None else json.dumps(body).encode()
            statuses=[]
            def start(status,headers):
                statuses.append(int(status.split()[0]))
                self.assertEqual(dict(headers)['Cache-Control'],'no-store')
            data=json.loads(b''.join(app(dict(PATH_INFO=BASE+path,QUERY_STRING=urlencode(params),
                REQUEST_METHOD='GET' if body is None else 'POST',HTTP_AUTHORIZATION=tokens.get(actor,''),
                CONTENT_LENGTH=str(len(raw)),CONTENT_TYPE='application/json',**{'wsgi.input':BytesIO(raw)}),start)))
            self.assertEqual(statuses,[expect],data.get('error'))
            return data
        for actor,status in [('',401),('student',403),('outside',403)]:
            call(actor,'/drafts',expect=status,campus=CAMPUS)
        saved=call('editor','/drafts',write(campus=CAMPUS,patch=dict(defaultBudget=13)))
        path='/drafts/'+saved['id']+'/review'
        call('editor',path,write(ok=True),403)
        self.assertTrue(call('approver','/drafts/'+saved['id'])['canReview'])
        body=write(ok=True)
        receipt=call('approver',path,body)
        self.assertEqual(call('approver',path,body),receipt)
        self.assertEqual(call('editor','',campus=CAMPUS)['values']['defaultBudget'],13)
        self.assertEqual(self.c.execute('SELECT count(*) FROM admin_events WHERE trace=?',
                                        (receipt['traceId'],)).fetchone()[0],1)
        with self.c:
            self.c.execute("DELETE FROM menu_scopes WHERE owner='approver'")
        call('approver',path,body,403)

    def test_two_independent_connections_race_same_revision(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import closing
        from threading import Barrier
        row=self.submit()
        gate=Barrier(2,timeout=10)
        def decide(actor):
            with closing(server.connect(self.path)) as conn:
                gate.wait()
                try:
                    with conn:
                        conn.execute('BEGIN IMMEDIATE')
                        user=conn.execute('SELECT * FROM users WHERE name=?',(actor,)).fetchone()
                        result=cfg.route(conn,user,'POST',BASE+'/drafts/'+row['id']+'/review',
                                         write(row['revision'],ok=True),'')
                        self.assertEqual(result['state'],'approved')
                    return 200
                except catalog_store.Problem as err:
                    return err.status
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(decide,['approver','rankreviewer'])),[200,409])
        self.assertEqual(policy.get(self.c,CAMPUS)['config_version'],2)
        self.assertEqual(self.c.execute("""SELECT count(*) FROM config_audit
            WHERE campus=? AND action='publish'""",(CAMPUS,)).fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM admin_config_receipts').fetchone()[0],2)
