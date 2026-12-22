"""Synthetic US19/16 tests. No real identity, food offer or external service."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from test_support import server, NOON, policy
from test_ranking import seed, uid, SCOPE
import catalog_store as store
import ledger
import public_api
import companions as co


class CompanionTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'room.sqlite'
        clock=patch.object(policy,'now',return_value=NOON)
        self.clock=clock.start()
        self.addCleanup(clock.stop)
        server.initialize(self.path)
        c=self.c=server.connect(self.path)
        self.addCleanup(c.close)
        self.auth={}
        with c:
            policy.install(c)
            co.install(c)
            seed(c)
            for name in ('room_a','room_b','room_c','room_d','room_e','room_f'):
                token=uuid4().hex
                c.execute("INSERT INTO users VALUES(?,?,X'00',X'00','student',0,NULL)",(name,name))
                c.execute("INSERT INTO sessions VALUES(?,?,?)",
                          (hashlib.sha256(token.encode()).digest(),name,9999999999))
                self.auth[name[-1]]='Bearer '+token
            # Rows 1/2 in A, 3/5 and 4 in B, 6/7 in C. Keep actual supply and window IDs.
            for n,nums in [(2,(3,4)),(3,(6,))]:
                c.execute('INSERT INTO menu_places VALUES(?,?,?)',(uid(100+n),'粤海','食堂'+str(n)))
                for i in nums:
                    c.execute('UPDATE menu_windows SET place_id=? WHERE id=(SELECT window_id FROM menu_offers WHERE id=?)',
                              (uid(100+n),uid(i)))
            c.execute('UPDATE menu_offers SET window_id=(SELECT window_id FROM menu_offers WHERE id=?) WHERE id=?',
                      (uid(6),uid(7)))
        self.a,self.b,self.d=[self.item(n)['placeId'] for n in (1,3,6)]

    def item(self,n):
        return public_api.detail(self.c,'粤海',SCOPE['day'],'午餐',uid(n))

    def context(self,**more):
        meta=public_api.context(self.c,'粤海')[1]
        return SCOPE | dict(budget=20) | {k:meta[k] for k in public_api.PINS} | more

    def call(self,who,op,expect=200,**fields):
        user=dict(uid='room_'+who)
        path='/v2/'+('heat/' if op in ('read','consent','visit','settings') else 'rooms/')+op
        try:
            with self.c:
                self.c.execute('BEGIN IMMEDIATE')
                result=co.route(self.c,user,'POST',path,fields,'')
        except store.Problem as e:
            self.assertEqual(e.status,expect,e.body)
            return e.body
        self.assertEqual(expect,200,result.keys())
        return result

    def choices(self,who,places,**more):
        data=self.call(who,'preview',context=self.context(**more))
        return dict(ticket=data['ticket'],placeIds=places)

    def room(self,capacity=2):
        first=self.call('a','create',capacity=capacity,**self.choices('a',[self.a,self.b],strict=False,exclude=['花生']))
        self.assertEqual(first['state'],'waiting')
        self.assertEqual(first['places'],[])
        return self.call('b','join',code=first['code'],**self.choices('b',[self.b,self.d],budget=18,skipped=[uid(5)]))

    def act(self,who,op,row,expect=200,**kw):
        return self.call(who,op,expect,code=row['code'],version=row['version'],**kw)

    def test_only_own_dishes_maximin_and_two_signatures(self):
        room=self.room()
        self.assertEqual(room['state'],'ready')
        self.assertEqual([p['placeId'] for p in room['places']],[self.b])
        a=self.call('a','resume')
        self.assertEqual([x['id'] for x in a['places'][0]['items']],[uid(5)])
        self.assertEqual({x['id'] for x in room['places'][0]['items']},{uid(3),uid(4)})
        for secret in ('room_a','花生','黑椒牛柳饭','budget','uid','profile','favorites','ticket'):
            self.assertNotIn(secret,json.dumps(room,ensure_ascii=False))
        self.act('b','propose',room,409,placeId=self.d)
        proposed=self.act('a','propose',room,placeId=self.b)
        self.assertEqual(proposed['confirmed'],0)
        one=self.act('b','confirm',proposed)
        self.assertEqual(one['confirmed'],1)
        self.act('a','confirm',proposed,409)
        self.act('b','confirm',one,409)
        both=self.act('a','confirm',one)
        self.assertEqual((both['state'],both['confirmed']),('agreed',2))
        self.assertTrue(self.call('b','resume')['mineConfirmed'])
        reset=self.act('b','reject',both)
        self.assertEqual((reset['confirmed'],reset['proposal']),(0,None))
        self.assertFalse(ledger.state(self.c,'room_a')['meals'])
        self.assertEqual(co.common_order([{'x':9,'y':6,'z':5},{'x':4,'y':5,'z':5}]),['y','z','x'])
        self.assertEqual(co.common_order([{'z':-1,'a':-1},{'z':2,'a':2}]),['a','z'])

    def test_three_way_no_match_update_exit_and_cancel(self):
        waiting=self.room(3)
        self.assertEqual(waiting['state'],'waiting')
        self.act('a','propose',waiting,409,placeId=self.b)
        empty=self.call('c','join',code=waiting['code'],**self.choices('c',[self.a]))
        self.assertEqual((empty['state'],empty['places']),('empty',[]))
        ready=self.act('c','update',empty,**self.choices('c',[self.b]))
        proposal=self.act('a','propose',ready,placeId=self.b)
        self.act('c','cancel',proposal,403)
        self.act('b','leave',proposal)
        self.act('c','confirm',proposal,409)
        result=self.call('a','resume')
        self.assertEqual((result['state'],result['proposal'],result['members']),('waiting',None,2))
        self.act('a','cancel',result)
        self.assertEqual(self.call('c','resume')['state'],'closed')
        self.call('b','poll',404,code=ready['code'])
        self.assertFalse(self.c.execute('SELECT * FROM room_members').fetchall())

    def test_ticket_bound_to_owner_version_scope_and_acceptable_ids(self):
        create=self.choices('a',[self.b],exclude=['花生'],budget=13)
        self.call('a','create',409,capacity=2,**create)
        live=self.choices('a',[self.a])
        self.call('b','create',403,capacity=2,**live)
        self.call('a','create',400,capacity=True,**live)
        room=self.call('a','create',capacity=2,**live)
        self.call('b','poll',404,code=room['code'])
        self.call('b','preview',409,context=self.context(catalog_version=0))
        self.call('b','preview',409,context=self.context(day='2026-12-20'))
        self.call('b','preview',400,context=self.context(budget=True))
        self.call('a','preview',403,context=self.context(),uid='room_b')
        self.call('b','join',409,code=room['code'],**self.choices('b',[self.b],period='晚餐'))
        expired=self.choices('c',[self.a])
        self.clock.return_value+=co.PREVIEW_TTL
        self.call('c','join',409,code=room['code'],**expired)

    def test_resume_compares_sets_not_order_and_stale_pins_allow_leave(self):
        aa=self.choices('a',[self.a],exclude=['牛肉','花生'],budget=20)
        room=self.call('a','create',capacity=2,**aa)
        agreed=self.call('b','join',code=room['code'],**self.choices('b',[self.a]))
        proposal=self.act('a','propose',agreed,placeId=self.a)
        self.call('a','resume',400,context=self.context(budget=True))
        current=self.context(exclude=['花生','牛肉'],action='rank',seen=[],skipped=[],strict=False)
        restored=self.call('a','resume',context=current)
        self.assertEqual(restored['version'],proposal['version'])
        self.assertEqual(restored['state'],'proposed')
        with self.c:
            store.bump(self.c)
        changed=self.call('a','poll',code=room['code'],context=current)
        self.assertEqual((changed['state'],changed['places'],changed['needsUpdate']),('changed',[],True))
        self.assertIsNone(changed['proposal'])
        self.assertEqual(changed['version'],proposal['version']+1)
        self.assertEqual(self.act('a','cancel',changed)['state'],'closed')

    def test_catalog_change_offline_and_expiry(self):
        room=self.room()
        proposed=self.act('a','propose',room,placeId=self.b)
        with self.c:
            self.c.execute('UPDATE menu_checks SET cents=9900 WHERE offer_id=?',(uid(5),))
            store.bump(self.c)
        self.act('b','confirm',proposed,409)
        state=self.call('b','resume')
        self.assertEqual((state['proposal'],state['state'],state['places']),(None,'changed',[]))
        self.assertGreater(state['version'],proposed['version'])
        self.clock.return_value+=co.OFFLINE-1
        self.call('a','resume')
        self.clock.return_value+=2
        self.assertEqual(self.call('a','resume')['members'],1)
        self.clock.return_value=room['expiresAt']
        self.assertEqual(self.call('a','resume')['state'],'closed')
        self.assertEqual(self.c.execute('SELECT count(*) FROM rooms').fetchone()[0],0)

    def heat(self,who='a'):
        return self.call(who,'read',campus='粤海',placeId=self.a)

    def consent(self,who,views=True,meals=True):
        old=self.heat(who)['consent']
        return self.call(who,'consent',views=views,meals=meals,version=old['version'])['consent']

    def meal(self,who,n=1,**other):
        owner='room_'+who
        data=dict(offer=uid(n),context=self.context(revision=self.item(n)['revision'])) if n else other
        body=dict(requestId=str(uuid4()),base=ledger.revision(self.c,owner),data=data)
        with self.c:
            result=ledger.mutate(self.c,owner,'meals',body)
            co.on_meal(self.c,dict(uid=owner),body,result)
        return result['result']['id']

    def tally(self):
        rows=self.heat()['items']
        row=next(w for w in rows if w['windowId']==self.item(1)['windowId'])
        return row['views24h'],row['consentedToday']

    def test_distinct_scoped_rolling_views_consent_and_meal_retraction(self):
        self.assertEqual(self.tally(),(None,None))
        self.meal('f')
        for who in 'abcde':
            settings=self.consent(who)
            for i in [1,2]:
                self.call(who,'visit',campus='粤海',offer=uid(i),version=settings['version'])
                self.meal(who,i)
            self.assertEqual(self.tally(),(None,None) if who!='e' else (5,5))
        self.consent('f')
        self.meal('f',0,source='手填',name='测试',period='午餐',day='2026-12-20')
        self.assertEqual(self.tally(),(5,5))
        self.assertNotIn('room_',json.dumps(self.heat()))
        self.assertTrue(all(row['views24h'] is None for row in co.heat_summary(self.c,'粤海',self.b)['items']))
        self.consent('e',views=False)
        self.call('e','visit',409,campus='粤海',offer=uid(1),version=settings['version'])
        self.assertEqual(self.tally(),(None,5))
        self.consent('e',False,False)
        self.consent('e')
        self.assertEqual(self.tally(),(None,None))
        self.call('a','read',404,campus='丽湖',placeId=self.a)
        self.call('a','visit',404,campus='丽湖',offer=uid(1),version=1)
        self.call('a','consent',409,version=0,views=False,meals=True)
        self.call('a','consent',400,version=1,views=1,meals=False)

    def test_deletion_and_day_boundary_differ_from_view_window(self):
        for who in 'abcde':
            v=self.consent(who)['version']
            self.call(who,'visit',campus='粤海',offer=uid(1),version=v)
            key=self.meal(who)
        self.meal('e',0,id=key,delete=True)
        self.assertEqual(self.tally(),(5,None))
        self.meal('e')
        self.assertEqual(self.tally(),(5,5))
        self.clock.return_value+=86400-1
        self.assertEqual(self.tally(),(5,None))
        self.clock.return_value+=1
        self.assertEqual(self.tally(),(None,None))

    def test_wsgi_auth_no_store_and_real_meal_hook(self):
        app=server.application(self.path)
        def send(path,body,who,expected=200):
            raw=json.dumps(body).encode()
            codes=[]
            def start(status,headers):
                self.assertEqual(dict(headers)['Cache-Control'],'no-store')
                codes.append(int(status.split()[0]))
            resp=json.loads(b''.join(app(dict(REQUEST_METHOD='POST',PATH_INFO='/v2/'+path,
                CONTENT_TYPE='application/json',CONTENT_LENGTH=str(len(raw)),QUERY_STRING='',
                HTTP_AUTHORIZATION=self.auth.get(who,''),**{'wsgi.input':BytesIO(raw)}),start)))
            self.assertEqual(codes,[expected],resp.get('error'))
            return resp
        send('rooms/resume',{},'',401)
        send('heat/read',dict(campus='粤海'),'',401)
        self.assertEqual(send('rooms/resume',{},'a')['state'],'closed')
        send('heat/consent',dict(version=0,views=False,meals=True),'a')
        body=dict(requestId=str(uuid4()),base=0,data=dict(offer=uid(1),context=self.context(revision=self.item(1)['revision'])))
        send('me/meals',body,'a')
        self.assertTrue(send('me/meals',body,'a')['replay'])
        self.assertEqual(self.c.execute('SELECT count(*) FROM heat_meals').fetchone()[0],1)

    def test_agreed_survives_personal_selection_but_not_avoidance_or_skip(self):
        room=self.room()
        proposed=self.act('b','propose',room,placeId=self.b)
        yes=self.act('a','confirm',proposed)
        done=self.act('b','confirm',yes)
        mine=self.call('a','resume')['places'][0]['items'][0]
        context=self.context(revision=mine['revision'])
        with self.c:
            ledger.mutate(self.c,'room_a','history',dict(requestId=str(uuid4()),base=0,
                data=dict(day=SCOPE['day'],period='午餐',ids=[mine['id']],chosen=mine['id'],context=context)))
        self.assertEqual(self.call('b','resume')['state'],'agreed')
        with self.c:
            ledger.mutate(self.c,'room_a','marks',dict(requestId=str(uuid4()),base=1,
                data=dict(kind='blocked',enabled=True,offer=mine['id'],context=context)))
        changed=self.call('b','resume')
        self.assertGreater(changed['version'],done['version'])
        self.assertEqual((changed['state'],changed['places'],changed['proposal']),('changed',[],None))
        self.assertFalse(changed['needsUpdate'])
        self.assertTrue(self.call('a','resume')['needsUpdate'])
        self.assertEqual(self.call('a','preview',context=self.context(exclude=['花生'],
            skipped=[uid(1),uid(2)],avoidCategories=['饭类']))['places'],[])

    def test_expired_and_declined_visits_are_never_collected(self):
        self.call('a','visit',403,campus='粤海',offer=uid(1),version=0)
        self.assertEqual(self.call('a','settings')['consent'],dict(views=False,meals=False,version=0))
        self.assertFalse(self.c.execute('SELECT * FROM heat_views').fetchall())
        self.consent('a')
        self.meal('a',0,name='测试',source='粘贴',day=SCOPE['day'],period='午餐')
        self.assertFalse(self.c.execute('SELECT * FROM heat_meals').fetchall())
        self.call('a','read',403,uid='room_b',campus='粤海')
        self.call('a','read',400,campus='粤海',placeId=None)
