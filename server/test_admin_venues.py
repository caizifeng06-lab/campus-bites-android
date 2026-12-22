"""US31 isolated hierarchy and approval regressions."""
import json
import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from test_support import NOON,policy,server
from test_ranking import SCOPE,seed,uid
import catalog_store as store
import media
import admin_venues as venues


class VenueAdmin(TestCase):
    def setUp(self):
        clock=patch.object(policy,'now',return_value=NOON)
        clock.start()
        self.addCleanup(clock.stop)
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db=Path(tmp.name)/'venues.sqlite'
        server.initialize(db)
        self.c=server.connect(db)
        self.addCleanup(self.c.close)
        self.c.execute("BEGIN IMMEDIATE")
        policy.install(self.c)
        venues.install(self.c)
        venues.install(self.c)
        seed(self.c)
        self.people=[self.c.execute("SELECT * FROM users WHERE name=?",(name,)).fetchone()
                     for name in ('rankauthor','rankreviewer')]
        self.old=self.offer(uid(1))
        self.pid=self.old['placeId']
        self.wid=self.old['windowId']

    def offer(self,key):
        return next(store.select_items(self.c,uid=key,**SCOPE),None)

    def call(self,route='venues',body=None,actor=0,status=200,**query):
        path='/v2/admin/'+route
        self.c.execute("SAVEPOINT api")
        try:
            out=venues.route(self.c,self.people[actor],'POST' if body is not None else 'GET',
                             path,body or {},urlencode(query))
        except store.Problem as err:
            self.c.execute("ROLLBACK TO api")
            self.assertEqual(err.status,status,err.body)
            return err.body
        finally:
            self.c.execute("RELEASE api")
        self.assertEqual(status,200,out)
        return out

    def nodes(self,**changes):
        return self.call(**(dict(campus='粤海')|changes))['items']

    def submit(self,nodeType,action,nodeId=None,status=200,**changes):
        data=dict(campus='粤海',nodeType=nodeType,action=action,reason='隔离申请',
                  requestId=str(uuid4()),base=store.current(self.c))
        if nodeId:
            data['nodeId']=nodeId
        return self.call('venue-changes',data|changes,status=status)

    def review(self,entry,ok=True,actor=1,status=200,**edits):
        data=dict(requestId=str(uuid4()),base=entry['base'],ok=ok,reason='隔离复核')
        return self.call('venue-changes/'+entry['id']+'/review',data|edits,actor,status)

    def change(self,*args,**kw):
        return self.review(self.submit(*args,**kw))

    def test_traverse_paginate_fail_closed_and_read_only_impact(self):
        self.call(campus='丽湖',status=403)
        place=self.nodes()[0]
        self.assertEqual((place['id'],place['nodeType']),(self.pid,'place'))
        floor=self.nodes(parentId=self.pid)[0]
        page=self.call(campus='粤海',parentId=floor['id'],limit=1)
        self.assertEqual(page['total'],4)
        self.assertIsNotNone(page['nextCursor'])
        self.assertNotEqual(self.nodes(parentId=floor['id'],cursor=page['nextCursor'])[0]['id'],page['items'][0]['id'])
        children=self.nodes(parentId=self.wid)
        self.assertEqual(len(children),3)
        dish=next(r for r in children if r['name']==self.old['name'])
        spec=self.nodes(parentId=dish['id'])[0]
        self.assertEqual(self.nodes(parentId=spec['id'])[0]['id'],uid(1))
        self.assertNotIn('rankauthor',json.dumps(self.nodes(nodeType='offer')))
        initial=self.c.total_changes
        preview=self.call('venue-changes/preview',dict(campus='粤海',nodeType='window',nodeId=self.wid,
                          action='rename',name='鲜味窗口'))
        self.assertEqual(self.c.total_changes,initial)
        self.assertEqual(preview['affectedOffers'],3)
        self.assertTrue(preview['diff'])
        self.assertIn('historicalReferences',preview)
        self.assertEqual(self.offer(uid(1)),self.old)
        self.submit('window','rename',self.wid,status=400,name='一楼')
        self.submit('window','rename',self.wid,status=409,name='06 号窗口')
        self.submit('place','rename',self.pid,status=409,name='新名',base=0)
        self.submit('place','rename',self.pid,status=400,name='新名',base=True)
        self.submit('window','move',self.wid,status=404,parentId=uid(999))

    def test_review_rechecks_roles_scope_concurrent_changes_and_does_not_write_history(self):
        a=self.submit('window','rename',self.wid,name='新窗口')
        other=self.submit('place','rename',self.pid,name='新名称')
        self.assertEqual(self.offer(uid(1)),self.old)
        self.assertEqual(a['state'],'pending')
        self.review(a,actor=0,status=403)
        self.c.execute("DELETE FROM menu_scopes WHERE owner='rankreviewer'")
        self.review(a,status=403)
        self.c.execute("INSERT INTO menu_scopes VALUES('rankreviewer','粤海')")
        preview=self.call('venue-changes',actor=1,campus='粤海')
        self.assertTrue(all(r['canReview'] for r in preview['items']))
        self.assertNotIn('rankauthor',json.dumps(preview))
        accepted=self.review(a)
        self.assertEqual(accepted['state'],'approved')
        self.assertEqual(accepted['catalog_version'],a['base']+1)
        self.review(a,status=409)
        self.review(other,status=409)
        self.review(other,status=409,base=store.current(self.c))
        item=self.offer(uid(1))
        self.assertEqual(item['windowId'],self.wid)
        self.assertEqual(item['stall'],'新窗口')
        self.assertEqual(self.offer(uid(2))['stall'],'新窗口')
        self.assertEqual(self.offer(uid(3))['stall'],'06 号窗口')
        self.assertEqual(self.offer(uid(1))['priceCents'],1000)
        denied=self.submit('place','rename',self.pid,name='驳回示例')
        self.assertEqual(self.review(denied,False)['state'],'rejected')
        self.assertEqual(self.offer(uid(1))['place'],'一食堂')

    def test_disable_restore_invalidates_only_affected_supply_preserving_checks(self):
        checks=list(self.c.execute("SELECT * FROM menu_checks ORDER BY offer_id"))
        self.change('offer','disable',uid(1))
        self.assertIsNone(self.offer(uid(1)))
        self.assertEqual(self.offer(uid(2))['priceCents'],1400)
        self.change('offer','restore',uid(1))
        item=self.offer(uid(1))
        self.assertEqual(item['id'],uid(1))
        self.assertEqual(item['status'],'待核实')
        self.assertEqual(list(self.c.execute("SELECT * FROM menu_checks ORDER BY offer_id")),checks)
        self.assertEqual(self.offer(uid(2))['priceCents'],1400)

    def test_scoped_hierarchy_creation_move_and_preserve_offer_key(self):
        place=self.change('place','create',name='隔离新食堂')['nodeId']
        floor=self.change('floor','create',parentId=place,name='二层')['nodeId']
        self.change('window','move',self.wid,parentId=floor)
        item=self.offer(uid(1))
        self.assertEqual((item['id'],item['windowId'],item['placeId'],item['floor']),
                         (uid(1),self.wid,place,'二层'))
        self.assertEqual(item['status'],'待核实')
        self.assertEqual(self.offer(uid(3))['placeId'],self.pid)
        self.change('floor','rename',floor,name='三层')
        self.assertEqual(self.offer(uid(2))['floor'],'三层')
        window=self.change('window','create',parentId=floor,name='新窗口')['nodeId']
        dish=self.change('dish','create',parentId=window,name='早餐包',category='面食')['nodeId']
        spec=self.change('spec','create',parentId=dish,name='小份')['nodeId']
        key=self.change('offer','create',parentId=spec)['nodeId']
        new=self.offer(key)
        self.assertEqual((new['windowId'],new['name'],new['spec'],new['status']),(window,'早餐包','小份','待核实'))
        self.change('dish','rename',dish,name='新品包')
        self.assertEqual(self.offer(key)['name'],'新品包')
        self.assertEqual(self.nodes(parentId=window)[0]['id'],dish)
        self.change('place','disable',place)
        self.assertIsNone(self.offer(key))
        self.assertIsNone(self.offer(uid(1)))
        self.change('place','restore',place)
        self.assertEqual(self.offer(key)['status'],'待核实')
        self.assertEqual(self.offer(uid(1))['status'],'待核实')
        self.assertEqual(list(self.c.execute("PRAGMA foreign_key_check")),[])

    def test_ambiguous_offers_remain_separate_and_no_cross_campus(self):
        for i in (78,79):
            store.insert_offer(self.c,dict(self.old,id=uid(i),name='不明位置',stall='3-4窗口'),0)
        windows=self.nodes(nodeType='window')
        unknown=[n for n in windows if n['ambiguous']]
        self.assertEqual(len(unknown),2)
        self.assertNotEqual(unknown[0]['id'],unknown[1]['id'])
        self.submit('window','disable',unknown[0]['id'],status=400)
        self.submit('window','rename',unknown[1]['id'],name='猜测窗口',status=400)
        self.submit('window','move',self.wid,campus='丽湖',parentId=self.pid,status=403)
        self.submit('window','create',name='教师窗口',parentId=self.pid,status=400)

    def test_dish_rename_never_reuses_old_media_and_only_updates_scoped_offer(self):
        old=self.old
        store.insert_offer(self.c,dict(old,id=uid(123),stall='06 号窗口'),0)
        self.c.execute("INSERT INTO media_blobs VALUES('opaque','image/jpeg',1,1,X'00')")
        self.c.execute("INSERT INTO media_assets VALUES('sample','opaque','同款参考','示例','https://commons.wikimedia.org/wiki/File:sample','Public domain','https://commons.wikimedia.org/wiki/File:sample','approved','fixture',1)")
        media.change(self.c,'rankauthor',uid(1),'sample',media.version(self.c),'隔离')
        self.assertIsNotNone(media.lookup(self.c,uid(1)))
        dish=next(row for row in self.nodes(parentId=self.wid) if row['name']==old['name'])
        self.change('dish','rename',dish['id'],name='新品鸡蛋饭')
        self.assertEqual(self.offer(uid(1))['name'],'新品鸡蛋饭')
        self.assertIsNone(media.lookup(self.c,uid(1)))
        self.assertEqual(self.offer(uid(123))['name'],old['name'])
        self.assertEqual(self.offer(uid(2))['priceCents'],1400)
        self.assertEqual(self.offer(uid(1))['status'],'待核实')

    def test_shared_wsgi_replay_auth_audit_and_public_read(self):
        keys=[str(uuid4()) for _ in range(2)]
        for person,key in zip(self.people,keys):
            self.c.execute("INSERT INTO sessions VALUES(?,?,?)",
                           (hashlib.sha256(key.encode()).digest(),person['name'],2**40))
        self.c.commit()
        app=server.application(self.c.execute("PRAGMA database_list").fetchone()[2])

        def http(path,actor=0,data=None,expected=200,**q):
            body=json.dumps(data).encode() if data is not None else b''
            env=dict(REQUEST_METHOD='POST' if data is not None else 'GET',PATH_INFO=path,
                     QUERY_STRING=urlencode(q),CONTENT_LENGTH=str(len(body)),CONTENT_TYPE='application/json')
            if actor is not None:
                env['HTTP_AUTHORIZATION']='Bearer '+keys[actor]
            env['wsgi.input']=BytesIO(body)
            result=[]
            payload=json.loads(b''.join(app(env,lambda status,headers:result.append(int(status[:3])))))
            self.assertEqual([expected],result,payload)
            return payload
        root='/v2/admin/'
        submit=root+'venue-changes'
        http(root+'venues',actor=None,campus='粤海',expected=401)
        http(root+'venues',campus='丽湖',expected=403)
        item=http(root+'venues',campus='粤海')['items'][0]
        draft=dict(campus='粤海',nodeType='place',nodeId=item['id'],action='rename',name='指定食堂')
        preview=http(submit+'/preview',data=draft)
        self.assertEqual(preview['affectedOffers'],7)
        data=dict(draft,requestId=str(uuid4()),base=item['revision'],reason='校内复核')
        submitted=http(submit,data=data)
        self.assertEqual(http(submit,data=data),submitted)
        http(submit,data=dict(data,name='另一个名'),expected=409)
        review=submit+'/'+submitted['id']+'/review'
        decision=dict(requestId=str(uuid4()),base=submitted['base'],ok=True,reason='确认')
        http(review,data=decision,expected=403)
        self.assertEqual(http(submit,1,campus='粤海')['total'],1)
        accepted=http(review,1,decision)
        self.assertEqual(accepted,http(review,1,decision))
        self.assertEqual(accepted['catalog_version'],item['revision']+1)
        http(root+'venues',campus='粤海',catalog_version=item['revision'],expected=409)
        self.assertEqual(http(root+'audit',1,campus='粤海',traceId=decision['requestId'])['total'],1)
        self.assertEqual(self.offer(uid(1))['place'],'指定食堂')
        self.assertEqual(self.offer(uid(1))['priceCents'],1000)
        self.c.execute("DELETE FROM menu_scopes WHERE owner='rankauthor'")
        self.c.commit()
        http(submit,data=data,expected=403)

    def test_after_restore_new_verification_allowed_without_rewriting_receipt(self):
        uid_a=self.people[0]['uid']
        self.c.execute("INSERT INTO ledger_heads VALUES(?,1)",(uid_a,))
        self.c.execute("INSERT INTO meals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (uid_a,'receipt',uid(1),self.old['name'],1000,'份','饭类','原地点',SCOPE['day'],'午餐',NOON,'目录'))
        frozen=self.c.execute("SELECT * FROM meals").fetchone()
        self.change('offer','disable',uid(1))
        self.change('offer','restore',uid(1))
        old=self.offer(uid(1))
        self.assertEqual(old['status'],'待核实')
        item=dict(old,price=11,priceCents=1100,checked=SCOPE['day'],period='午餐')
        submitted=store.create(self.c,self.people[0],dict(operation='核实供应',item=item,id=str(uuid4()),proof='隔离'))
        store.review(self.c,self.people[1],submitted['id'],dict(ok=True,reason='异人复核'))
        self.assertEqual(self.offer(uid(1))['priceCents'],1100)
        self.assertEqual(frozen,self.c.execute("SELECT * FROM meals").fetchone())

    def test_floor_move_must_not_merge_stall_names_or_hijack_old_parent(self):
        place=self.change('place','create',name='第二食堂')['nodeId']
        new_floor=self.change('floor','create',parentId=place,name='另一层')['nodeId']
        self.change('window','create',parentId=new_floor,name=self.old['stall'])
        current_floor=self.nodes(parentId=self.pid)[0]['id']
        self.submit('floor','move',current_floor,parentId=place,status=409)
        self.assertEqual(self.offer(uid(1)),self.old)

    def test_move_retains_window_identifier_and_rejects_reuse_of_original_identity(self):
        place=self.change('place','create',name='二食堂')['nodeId']
        new_floor=self.change('floor','create',parentId=place,name='二层')['nodeId']
        self.change('window','move',self.wid,parentId=new_floor)
        self.assertEqual(self.offer(uid(1))['windowId'],self.wid)
        self.submit('window','create',parentId=self.pid,name=self.old['stall'],status=409)
        self.assertEqual(self.offer(uid(1))['placeId'],place)
