"""Audit A01–03. Recheck money and explanations against the serving code."""
from copy import deepcopy
from unittest import TestCase
from uuid import uuid4

import test_ranking as fixed
import test_collections_api as lists
import test_ledger
import test_companions
from test_ranking import SCOPE, uid, meal
import catalog_store as store
import ledger
import ranking


class Cents(TestCase):
    setUp=fixed.RankingTest.setUp
    ask=fixed.RankingTest.ask
    only=fixed.RankingTest.only

    def test_exact_difference_and_exclusion_first(self):
        self.only(1,4)
        self.conn.execute("UPDATE menu_checks SET cents=950 WHERE offer_id=?",(uid(1),))
        self.state['profile']={'budget':15}
        before=deepcopy(self.state)
        for limit in (949,950,951):
            scope=dict(budgetCents=limit,light=True,exclude=['花生'])
            got=self.ask(**scope)
            self.assertEqual(got['effective']['budgetCents'],limit)
            self.assertEqual(got['total'],int(limit>=950))
            if limit<950:
                t=got['trials'][0]
                self.assertEqual((t['deltaCents'],t['value'],t['key'],t['addedCount']),(1,950,'budgetCents',1))
                self.assertEqual(got['suggestion']['priceOverCents'],1)
                self.assertEqual(got['suggestion']['budgetCents'],950)
                self.assertEqual(self.ask(**(scope|{t['key']:t['value']}))['total'],1)
            else:
                self.assertEqual(got['items'][0]['budgetGapCents'],limit-950)
                self.assertIsNone(got['suggestion'])
            self.assertEqual(self.state,before)
        self.conn.execute("UPDATE menu_checks SET known_free='[]'")
        self.assertIsNone(self.ask(**dict(scope,budgetCents=949))['suggestion'])

    def test_v2_explicit_and_default_minimum(self):
        self.only(1,2)
        self.conn.execute("UPDATE menu_checks SET cents=1501 WHERE offer_id=?",(uid(1),))
        self.conn.execute("UPDATE menu_checks SET cents=1599 WHERE offer_id=?",(uid(2),))
        for scope in ({'moneyVersion':2},{'budgetCents':1500}):
            suggestion=self.ask(**scope)['suggestion']
            self.assertEqual((suggestion['value'],suggestion['deltaCents'],suggestion['addedCount']),(1501,1,1))
        for bad in (None,'950',9.50,0,True,50001,[],{}):
            with self.assertRaises(ranking.Problem):
                self.ask(budgetCents=bad)
        with self.assertRaises(ranking.Problem):
            self.ask(budgetCents=950,budget=9)
        self.conn.execute('UPDATE menu_checks SET cents=1000 WHERE offer_id=?',(uid(1),))
        self.assertEqual(self.ask(budgetCents=1000,budget=10)['total'],1)

    def test_comparison_confirmation_preview_history_keep_original_cents(self):
        self.only(1,2)
        self.conn.execute("UPDATE menu_checks SET cents=950 WHERE offer_id=?",(uid(1),))
        self.conn.execute("UPDATE menu_checks SET cents=1000 WHERE offer_id=?",(uid(2),))
        self.state['profile']['campus']='粤海'
        result=self.ask(budgetCents=999)
        first=result['items'][0]
        self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['priceCents'],950)
        scope=SCOPE|{k:result[k] for k in ranking.api.PINS}|dict(budgetCents=950)
        rev=first['revision']
        offers=[dict(id=uid(1),revision=rev)]
        for value in (949,950,951):
            ctx=dict(scope,budgetCents=value)
            comparison=ranking.inspect_offers(self.conn,self.state,dict(context=ctx,offers=offers))['items'][0]
            self.assertEqual((comparison['budgetGapCents'],comparison['matches']),(value-950,value>=950))
            ctx['revision']=rev
            confirm=dict(ctx,action='confirm',offer=uid(1))
            preview=dict(context=ctx,offer=uid(1),action='仅记录')
            history=dict(context=ctx,ids=[uid(1)],chosen=uid(1),day=ctx['day'],period=ctx['period'])
            actions=[(ranking.select,(confirm,)),(ranking.preview,(preview,)),(ledger.patch,('history',history,fixed.NOON*1000))]
            for fn,args in actions:
                if value<950:
                    with self.assertRaises(store.Problem):
                        fn(self.conn,self.state,*args)
                else:
                    self.assertTrue(fn(self.conn,self.state,*args))
        self.conn.execute("UPDATE menu_checks SET cents=951 WHERE offer_id=?",(uid(1),))
        with self.assertRaises(store.Problem):
            ranking.select(self.conn,self.state,dict(confirm,budgetCents=950))
        self.assertFalse(self.ask(budgetCents=951,action='batch',seen=[uid(1)])['items'])

    def test_truthful_less_oil_why_and_removal(self):
        self.only(1,2)
        self.state['meals']=[meal(offer=uid(3),id='receipt',name='辣炒面',note='太油',action='以后少油')]
        best=self.ask()['items'][0]
        self.assertEqual(best['id'],uid(2))
        self.assertIn('少油',best['whyAhead'])
        self.assertIn('番茄滑蛋饭',best['whyAhead'])
        self.assertIn('辣炒面',''.join(best['whyDetails']))
        self.assertIn('太油',''.join(best['whyDetails']))
        self.assertTrue(best['factors'][0]['promoted'])
        self.assertEqual(best['factors'][0]['withoutRank'],2)
        self.state['meals'][0]['action']='仅记录'
        restored=self.ask()['items'][0]
        self.assertEqual(restored['id'],uid(1))
        self.assertNotIn('太油',''.join(restored['whyDetails']))
        self.conn.execute("UPDATE menu_checks SET cents=900 WHERE offer_id=?",(uid(2),))
        self.state['meals'][0]['action']='以后少油'
        same=self.ask()['items'][0]
        self.assertFalse(same['factors'][0]['promoted'])
        self.assertNotIn('因此',same['shortReason']+same['whyAhead'])
        self.assertIn('仍是首选',''.join(same['whyDetails']))

    def test_tie_and_unknown_staples(self):
        self.only(1,4)
        self.conn.execute("UPDATE menu_checks SET cents=1000")
        self.assertIn('并列',self.ask()['items'][0]['whyAhead'])
        self.conn.execute("UPDATE menu_changes SET record=json_remove(record,'$.ingredients.stapleDeclaration')")
        rows=self.ask(explore=True,anchor=uid(1))['items']
        self.assertNotEqual(rows[0]['category'],rows[1]['category'])
        self.assertTrue(all(r['hasStaple'] is None for r in rows))
        self.assertFalse(any(f['key']=='staple' for r in rows for f in r['factors']))

    def test_staple_proof_bound_to_approved_ingredients(self):
        def get():
            return next(store.select_items(self.conn,**SCOPE,uid=uid(1)))
        def submit(op,**values):
            item=get()|values
            key=str(uuid4())
            store.create(self.conn,dict(name='rankauthor',role='maintainer'),
                         dict(operation=op,id=key,proof='隔离证据',item=item))
            return store.review(self.conn,dict(name='rankreviewer',role='maintainer'),key,
                                dict(ok=True,reason='核对配方'))
        self.assertEqual(get()['stapleKind'],'饭类')
        version=get()['stapleVersion']
        submit('价格变更',price=9.5)
        self.assertEqual(get()['stapleVersion'],version)
        with self.assertRaises(store.Problem):
            submit('价格变更',price=9.51,stapleDeclaration='面食')
        submit('核实供应',ingredientMode='verify',ingredientProof='单份菜品无配饭',stapleDeclaration='无主食')
        self.assertFalse(get()['hasStaple'])
        self.assertGreater(get()['stapleVersion'],version)
        self.assertFalse(any(f['key']=='staple' for r in self.ask(explore=True,anchor=uid(1))['items']
                             for f in r['factors']))
        submit('核实供应',ingredientMode='clear',tags=[],knownFree=[])
        self.assertIsNone(get()['hasStaple'])


class Profile(TestCase):
    setUp=test_ledger.Ledger.setUp
    post=test_ledger.Ledger.post
    get=test_ledger.Ledger.get
    denied=test_ledger.Ledger.denied

    def test_legacy_profile_read_and_replay_only_expose_cents_when_needed(self):
        old=self.get()["profile"]
        self.assertNotIn("budgetCents",old)
        for data,budget,cents in (({"budget":17},17,None),({"budgetCents":951},None,951),
                                  ({"budget":18},18,None),({"budget":None},None,None)):
            saved=self.post("profile",data)
            readback=self.get()["profile"]
            expected=dict(old,budget=budget)
            if cents is not None:
                expected["budgetCents"]=cents
            self.assertEqual(expected,readback)
            self.assertEqual(saved["result"],expected)
            self.assertEqual(self.post("profile",data,saved["requestId"],saved["revision"]-1)["result"],expected)
            ledger.check_snapshot(self.c,self.a["uid"])

    def test_partial_write_replay_undo_and_conflicts_with_old_clients(self):
        self.post('profile',dict(budget=17))
        first=self.post('profile',dict(budgetCents=950))
        self.assertEqual(self.post('profile',dict(budgetCents=950),first['requestId'],1)['result'],first['result'])
        self.assertEqual(self.get()['profile']['budgetCents'],950)
        self.post('profile',dict(likes=['清淡']))
        self.post('undo',dict(target=first['requestId']))
        self.assertEqual(self.get()['profile']['budget'],17)
        first=self.post('profile',dict(budgetCents=951))
        self.post('profile',dict(budget=17))
        self.denied(409,self.post,'undo',dict(target=first['requestId']))
        self.denied(400,self.post,'profile',dict(budgetCents=951,budget=9))
        self.post('profile',dict(budgetCents=None))
        self.assertIsNone(self.get()['profile'].get('budgetCents'))
        self.assertIsNone(self.get()['profile']['budget'])
        ledger.check_snapshot(self.c,self.a['uid'])


    def test_cleared_whole_budget_undo_cannot_resurrect_over_fractional_edit(self):
        self.post("profile",dict(budget=17))
        cleared=self.post("profile",dict(budget=None))
        self.post("profile",dict(budgetCents=951))
        self.denied(409,self.post,"undo",dict(target=cleared["requestId"]))
        self.assertEqual(self.get()["profile"]["budgetCents"],951)
        ledger.check_snapshot(self.c,self.a["uid"])


class Plans(TestCase):
    kind='plans'
    setUp=lists.Fixture.setUp
    call=lists.Fixture.call
    daily=lists.Plans.daily

    def test_all_limits_rechecked_independently(self):
        self.c.execute("UPDATE menu_checks SET cents=950 WHERE offer_id=?",(uid(1),))
        for cap in (949,950,951):
            for day,slot,meal in [(cap,951,951),(951,cap,951),(951,951,cap)]:
                doc=self.daily(dict(period='午餐',budgetCents=slot),dayBudgetCents=day)
                out=self.call('generate',document=doc,scope=dict(SCOPE,budgetCents=meal))
                self.assertEqual(out['totalCents'],950 if cap>=950 else 0)
                self.assertEqual(out['dayBudgetCents'],day)
                self.assertEqual(out['slots'][0]['budgetCents'],slot)
        self.call('generate',document=self.daily(dayBudget=9,dayBudgetCents=950),expected=400)


class Rooms(TestCase):
    setUp=test_companions.CompanionTests.setUp
    item=test_companions.CompanionTests.item
    context=test_companions.CompanionTests.context
    call=test_companions.CompanionTests.call

    def test_individual_cents_limit(self):
        self.c.execute("UPDATE menu_checks SET cents=950 WHERE offer_id=?",(uid(1),))
        self.c.commit()
        for cap in (949,950,951):
            ctx=self.context(budgetCents=cap)
            del ctx['budget']
            result=self.call('a','preview',context=ctx)
            self.assertEqual(len(result['places']),int(cap>=950))

class Demo(TestCase):
    def test_original_menu_staple_evidence_and_cent_boundaries(self):
        from contextlib import closing
        import demo_catalog
        with demo_catalog.database("demo") as (db,_),closing(fixed.server.connect(db)) as conn:
            rows=list(store.select_items(conn,**SCOPE))
            visible={r["name"]:r for r in rows if r["status"]=="供应"}
            for name in ("西红柿炒蛋","烧鸭套餐","地三鲜"):
                self.assertEqual(visible[name]["category"],"其他")
                self.assertIsNone(visible[name]["hasStaple"])
            for name,kind in [("鱼片粥","粥"),("清汤抄手","面食"),("香菇滑鸡饭","饭类")]:
                self.assertEqual(visible[name]["stapleKind"],kind)
                self.assertTrue(visible[name]["hasStaple"])
                self.assertGreater(visible[name]["stapleVersion"],0)
            start=ranking.select(conn,None,SCOPE)
            first=start["items"][0]
            changed=ranking.select(conn,None,dict(SCOPE,explore=True,anchor=first["id"]))
            top=changed["items"][0]
            self.assertNotEqual(top["id"],first["id"])
            self.assertTrue(top["hasStaple"])
            self.assertNotEqual(top["stapleKind"],first["stapleKind"])
            self.assertTrue(any(f["key"]=="staple" and f["withoutRank"]>1 for f in top["factors"]))
            for limit in [949,950,951]:
                result=ranking.select(conn,None,dict(SCOPE,budgetCents=limit,moneyVersion=2,light=True))
                if limit<950:
                    self.assertEqual(result["total"],0)
                    self.assertEqual(result["suggestion"]["deltaCents"],1)
                    self.assertEqual(result["suggestion"]["value"],950)
                    self.assertEqual(result["suggestion"]["name"],"清汤抄手")
                else:
                    meal=result["items"][0]
                    self.assertEqual((meal["name"],meal["budgetGapCents"]),("清汤抄手",limit-950))
