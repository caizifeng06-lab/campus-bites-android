"""Personal collection boundaries, using the same temporary lunch as RANK."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
import json

from test_support import server, policy, NOON
from test_ranking import seed, uid, SCOPE
import catalog_store as store
import ledger
import collections_api as api


def req(**kwargs):
    return dict(requestId=str(uuid4()), **kwargs)


class Fixture(TestCase):
    kind = 'lists'

    def setUp(self):
        clock = patch.object(policy, 'now', return_value=NOON)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = Path(temp.name) / 'private.sqlite'
        server.initialize(db)
        self.c = server.connect(db)
        self.addCleanup(self.c.close)
        policy.install(self.c)
        api.install(self.c)
        api.install(self.c)
        seed(self.c)
        for person in 'abc':
            self.c.execute("INSERT INTO users(name,uid,salt,password_hash,role) VALUES(?,?,X'00',X'00','student')",
                           ('student'+person, person))
        self.c.commit()

    def call(self, op='', who='a', expected=200, kind=None, **body):
        path = '/v2/'+(kind or self.kind)+('/'+op if op else '')
        try:
            with self.c:
                result=api.route(self.c,dict(uid=who) if who else None,'POST' if op else 'GET',path,body,'')
        except store.Problem as error:
            self.assertEqual(error.status, expected, (op,error.body))
            return error.body
        self.assertEqual(expected,200,op)
        return result

    def lists(self):
        return dict(title='课间午餐', campus='粤海', entries=[
            dict(kind='offer',id=uid(1),note='只给自己'),
            dict(kind='offer',id=uid(3),note='这道有花生'),
            dict(kind='offer',id=uid(2),note='不公开此项')])

    def share(self, obj, **options):
        data=dict(id=obj['id'],baseRevision=obj['revision'],days=1,**options)
        preview=self.call('preview',**data)
        return self.call('share',**req(**data,previewHash=preview['previewHash']))

    def write(self, user, resource, **data):
        with self.c:
            ledger.mutate(self.c,user,resource,req(data=data,base=ledger.revision(self.c,user)))


class Lists(Fixture):
    def test_private_order_cas_replay_and_delete(self):
        self.call('',who=None,expected=401)
        body=req(baseRevision=0,document=self.lists())
        item=self.call('save',**body)
        self.assertEqual(self.call('save',**body)['id'],item['id'])
        self.assertEqual(len(self.call()['items']),1)
        self.assertEqual(self.call(who='b')['items'],[])
        self.call('read',who='b',id=item['id'],expected=404)
        self.assertEqual(self.call('read',id=item['id'],scope=SCOPE)['grants'],[])
        doc=self.lists()
        doc['entries']=doc['entries'][2:0:-1]
        doc['title']='晚课前'
        change=req(id=item['id'],baseRevision=1,document=doc)
        self.call('save',who='b',expected=404,**change)
        self.call('save',expected=409,**dict(change,requestId=body['requestId']))
        self.assertEqual(self.call('save',**change)['revision'],2)
        self.call('save',expected=409,**dict(change,requestId=str(uuid4())))
        result=self.call('read',id=item['id'],scope=SCOPE)
        self.assertEqual([r['id'] for r in result['entries']],[uid(2),uid(3)])
        self.assertEqual(result['title'],'晚课前')
        self.call('delete',**req(id=item['id'],baseRevision=2))
        self.assertFalse(self.call()['items'])

    def test_allowlist_recipient_recheck_and_independent_copy(self):
        item=self.call('save',**req(baseRevision=0,document=self.lists()))
        data=dict(id=item['id'],baseRevision=1,selected=[0,1],notes=[1],days=1)
        preview=self.call('preview',**data)
        self.assertFalse(self.call('read',id=item['id'])['grants'])
        self.call('share',**req(**dict(data,notes=[0]),previewHash=preview['previewHash']),expected=409)
        self.call('preview',**dict(data,notes=[2]),expected=400)
        grant=self.call('share',**req(**data,previewHash=preview['previewHash']))
        code=grant['code']
        self.assertRegex(code,r'^[A-F0-9]{16}$')
        self.write('b','profile',avoids=['花生'])
        shared=self.call('open',who='b',code=code,scope=SCOPE)
        self.assertEqual(shared['available'],1)
        self.assertIn('忌口',shared['entries'][1]['reason'])
        self.assertEqual(shared['entries'][1]['note'],'这道有花生')
        for hidden in ('只给自己','不公开此项',uid(2),'owner','uid','student','meals','profile','grants'):
            self.assertNotIn(hidden,json.dumps(shared,ensure_ascii=False))
        self.call('revoke',who='b',expected=404,**req(id=item['id'],code=code))
        copy=req(code=code,scope=SCOPE)
        saved=self.call('copy',who='b',**copy)
        self.assertNotEqual(saved['id'],item['id'])
        self.assertEqual(self.call('copy',who='b',**copy)['id'],saved['id'])
        self.call('save',who='b',**req(baseRevision=1,id=saved['id'],document=dict(self.lists(),title='另存')))
        self.assertEqual(self.call('read',id=item['id'])['title'],'课间午餐')
        self.call('revoke',**req(id=item['id'],code=code))
        self.call('open',who='c',code=code,expected=410)
        self.call('copy',who='c',expected=410,**req(code=code))
        self.assertEqual(self.call('read',who='b',id=saved['id'])['title'],'另存')

    def test_windows_store_coverage_cross_campus_and_expiry(self):
        choices=self.call('options',scope=SCOPE,q='番茄滑蛋饭')['items']
        self.assertEqual({r['kind'] for r in choices},{'offer','window','place'})
        doc=dict(self.lists(),entries=[dict(kind=r['kind'],id=r['id']) for r in choices])
        ref=self.call('save',**req(baseRevision=0,document=doc))
        code=self.share(ref,selected=[0,1,2],notes=[])['code']
        self.assertEqual(self.call('open',who='c',scope=SCOPE,code=code)['available'],5)
        cross=self.call('open',who='c',scope=dict(SCOPE,campus='丽湖'),code=code)
        self.assertEqual(cross['available'],0)
        self.assertTrue(all('校区' in i['reason'] for i in cross['entries']))
        self.clock.return_value=NOON+86400
        self.call('open',who='b',expected=410,code=code)

    def test_no_foreign_fields_duplicate_targets_or_invented_offers(self):
        doc=self.lists()
        for bad in [dict(title='  '),dict(owner='b'),dict(entries=doc['entries']*2),
                    dict(entries=[dict(kind='offer',id=uid(900))]),
                    dict(entries=[dict(kind='offer',id=uid(1),history=['private'])])]:
            self.call('save',**req(baseRevision=0,document=doc|bad),expected=400)
        self.assertFalse(self.call()['items'])

    def test_scope_uses_ranking_not_shared_authors_preferences(self):
        item=self.call('save',**req(baseRevision=0,document=self.lists()))
        code=self.share(item,selected=[0,1,2],notes=[])['code']
        scope=dict(SCOPE,lockTag='清淡',explore=True,anchor=uid(1),softLikes=['家常'],
                   avoidCategories=['面食'],yesterdayPlace=True,place='一食堂',skipped=[uid(2)])
        self.assertEqual(self.call('open',who='c',code=code,scope=scope)['available'],1)
        scope['avoidCategories']=['饭类']
        self.assertEqual(self.call('open',who='c',code=code,scope=scope)['available'],0)


class Plans(Fixture):
    kind='plans'

    def daily(self,*slots,**settings):
        return dict(title='今日三餐',day=SCOPE['day'],campus='粤海',
                    slots=list(slots) or [dict(period='午餐')],**settings)

    def test_optimizer_prefers_coverage_fit_and_variety_within_budget(self):
        def dish(name,price,score):
            return dict(id=name,name=name,priceCents=price,score=score)
        a,b,c=dish('a',1100,15),dish('b',800,14),dish('c',1000,10)
        self.assertEqual(api.optimize([[a,b],[c]],1800,[]),[b,c])
        self.assertEqual(api.optimize([[a,b],[a]],2400,[]),[b,a])
        self.assertEqual(api.optimize([[a,b]],1200,['a']),[b])
        self.assertEqual(api.optimize([[a],[b]],500,[]),[None,None])

    def test_generate_from_owned_list_or_exact_place_and_no_ledger_write(self):
        doc=dict(self.lists(),entries=[dict(kind='offer',id=uid(3))])
        source=self.call('save',kind='lists',**req(baseRevision=0,document=doc))
        plan=self.daily(sourceListId=source['id'])
        self.call('generate',who='b',scope=SCOPE,document=plan,expected=404)
        out=self.call('generate',scope=dict(SCOPE,explore=True,anchor=uid(1)),document=plan)
        self.assertEqual(out['slots'][0]['offer'],uid(3))
        self.assertEqual(out['totalCents'],1200)
        self.assertTrue(out['slots'][0]['detail']['verifiedAt'])
        for scope in (dict(exclude=['花生']),dict(avoidCategories=['饭类']),dict(budget=11),
                      dict(skipped=[uid(3)]),dict(explore=True,lockTag='清淡'),dict(strict=True)):
            slot=self.call('generate',scope=SCOPE|scope,document=plan)['slots'][0]
            self.assertFalse(slot['offer'])
            self.assertTrue(slot['reason'])
        place=self.call('options',kind='lists',scope=SCOPE,q='一食堂')['items']
        key=next(i for i in place if i['kind']=='place')['id']
        out=self.call('generate',document=self.daily(placeId=key,dayBudget=10))
        self.assertEqual(out['slots'][0]['offer'],uid(1))
        self.assertEqual(ledger.personal_state(self.c,'a')['meals'],[])
        self.assertFalse(self.call()['items'])

    def test_lock_manual_gap_expiration_and_resuggest(self):
        plan=self.daily(dict(period='早餐',manual='豆浆',locked=True),
                        dict(period='午餐',offer=uid(3),locked=True),dayBudget=11)
        out=self.call('generate',document=plan)
        first,second=out['slots']
        self.assertIn('手填',first['reason'])
        self.assertEqual(second['offer'],uid(3))
        self.assertIn('预算',second['reason'])
        self.assertEqual(second['suggestion']['id'],uid(1))
        self.assertEqual(out['totalCents'],0)
        self.assertEqual(out['available'],0)
        item=self.call('save',**req(baseRevision=0,document=plan))
        self.call('save',expected=409,**req(id=item['id'],baseRevision=1,document=self.daily()))
        plan['slots'][1]=dict(period='午餐',offer=uid(1),budget=10)
        self.call('save',**req(id=item['id'],baseRevision=1,document=plan))
        self.clock.return_value=NOON+86400
        old=self.call('read',id=item['id'])
        self.assertEqual(old['available'],0)
        self.assertIn('过期',old['slots'][1]['reason'])
        self.assertFalse(ledger.personal_state(self.c,'a')['meals'])

    def test_future_empty_unfillable_and_bad_payloads(self):
        for delta in [dict(day='2026-12-22'),dict(dayBudget=9),dict(slots=[dict(period='午餐',budget=8)])]:
            output=self.call('generate',document=self.daily()|delta)
            self.assertEqual(output['available'],0)
            self.assertFalse(output['slots'][0]['offer'])
            self.assertTrue(output['slots'][0]['reason'])
        for bad in (dict(slots=[]),dict(slots=[dict(period='午餐')]*2),
                    dict(slots=[dict(period='晚餐',manual='无',offer=uid(1))]),
                    dict(dayBudget=True),dict(day='2027-02-29'),dict(slots=[dict(period='午餐',budget=0)]),
                    dict(slots=[dict(period='午餐',offer=uid(876))])):
            self.call('save',expected=400,**req(baseRevision=0,document=self.daily()|bad))

    def test_copy_whole_rechecks_and_leaves_conflicts_empty(self):
        plan=self.daily(dict(period='早餐',manual='牛奶'),dict(period='午餐',offer=uid(3),locked=True),dayBudget=40)
        item=self.call('save',**req(baseRevision=0,document=plan))
        code=self.share(item)['code']
        self.write('b','profile',avoids=['花生'],budget=11)
        data=self.call('open',who='b',code=code,scope=SCOPE)
        self.assertEqual(data['available'],0)
        self.assertIn('忌口',data['slots'][1]['reason'])
        for hidden in ('profile','owner','revisionKey','sourceListId','dayBudget','locked'):
            self.assertNotIn(hidden,json.dumps(data))
        copy=self.call('copy',who='b',**req(code=code,scope=SCOPE))
        new=self.call('read',who='b',id=copy['id'])
        self.assertEqual(len(new['slots']),2)
        self.assertEqual(new['slots'][0]['manual'],'牛奶')
        self.assertFalse(new['slots'][1]['offer'])
        self.assertTrue(new['slots'][1]['reason'])
        self.assertEqual(self.call('read',id=item['id'])['slots'][1]['offer'],uid(3))
        self.assertEqual(ledger.personal_state(self.c,'b')['meals'],[])
        self.call('delete',**req(id=item['id'],baseRevision=1))
        self.call('open',who='b',code=code,expected=410)
        self.assertEqual(self.call('read',who='b',id=copy['id'])['revision'],1)

    def test_approved_price_change_and_unknown_results_recheck_on_copy(self):
        item=self.call('save',**req(baseRevision=0,document=self.daily(dict(period='午餐',offer=uid(1)))))
        old=self.share(item)['code']
        view=self.call('open',who='b',code=old,scope=dict(SCOPE,budget=10))
        self.assertEqual(view['totalCents'],1000)
        dish=next(store.select_items(self.c,**SCOPE,uid=uid(1)))
        with self.c:
            change=store.create(self.c,dict(name='rankauthor',role='maintainer'),
                                dict(operation='价格变更',item=dict(dish,price=11,priceCents=1100),
                                     proof='隔离改价',id=str(uuid4())))
            result=store.review(self.c,dict(name='rankreviewer',role='maintainer'),change['id'],
                                dict(ok=True,reason='隔离复核'))
            self.assertEqual(result['result'],'已采纳')
        saved=self.call('copy',who='b',**req(code=old,scope=dict(SCOPE,budget=10)))
        self.assertFalse(self.call('read',who='b',id=saved['id'])['slots'][0]['offer'])
        self.assertEqual(self.call('read',id=item['id'])['totalCents'],1100)
        self.assertEqual(self.call('open',who='b',code=old,scope=SCOPE)['totalCents'],1100)

    def test_live_labels_after_venue_correction_and_approved_rename(self):
        item=self.call('save',**req(baseRevision=0,document=self.daily(dict(period='午餐',offer=uid(1)))))
        source=self.call('save',kind='lists',**req(baseRevision=0,document=self.lists()))
        with self.c:
            self.c.execute("UPDATE menu_places SET name='新食堂'")
        observed=self.call('read',id=item['id'])['slots'][0]
        self.assertEqual(observed['place'],observed['detail']['place'])
        self.assertEqual(self.call('read',kind='lists',id=source['id'])['entries'][0]['place'],'新食堂')
