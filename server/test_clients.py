"""Service projections required by real 0.5 clients."""
from contextlib import closing
import unittest
from test_support import fixture,server
from test_ranking import SCOPE,seed,uid
import ledger,public_api,ranking,catalog_store

class ClientContract(unittest.TestCase):
    def setUp(self):
        self.db=fixture(self)
        self.c=server.connect(self.db)
        self.addCleanup(self.c.close)
        seed(self.c)
        self.uid='rankauthor'

    def test_bootstrap_uses_active_venue_directory(self):
        def config():
            return public_api.read(self.c,'/v2/bootstrap','campus=粤海')
        self.assertEqual(10,config()['deliveryPlaces'])
        self.assertIn('一食堂',config()['places'])
        self.c.execute("UPDATE menu_places SET name='新餐厅' WHERE name='一食堂'")
        self.assertIn('新餐厅',config()['places'])
        self.assertNotIn('一食堂',config()['places'])

    def test_choice_bound_to_rechecked_revision(self):
        result=ranking.select(self.c,None,SCOPE)
        item=result['items'][0]
        context=dict(SCOPE,revision=item['revision'],**{k:result[k] for k in public_api.PINS})
        data=dict(day=SCOPE['day'],period=SCOPE['period'],ids=[item['id']],chosen=item['id'],context=context)
        payload=dict(base=0,data=data,requestId='choice_client_001')
        stale={**context,'catalog_version':context['catalog_version']-1}
        with self.assertRaises(catalog_store.Problem) as e:
            ledger.mutate(self.c,self.uid,'history',dict(payload,data=dict(data,context=stale)))
        self.assertEqual(409,e.exception.status)
        ledger.mutate(self.c,self.uid,'history',payload)
        record=ledger.state(self.c,self.uid)
        self.assertEqual([],record['meals'])
        self.assertEqual(item['id'],record['history'][0]['chosen'])

    def test_feedback_count_separate_from_likes(self):
        data=dict(name='试餐',day=SCOPE['day'],period=SCOPE['period'],source='手填',rating='喜欢')
        for i,entry in enumerate([data,dict(data,note='太油')]):
            ledger.mutate(self.c,self.uid,'meals',dict(base=i,data=entry,requestId='client_record_00'+str(i)))
        report=ledger.report(ledger.state(self.c,self.uid),'',SCOPE['day'])
        self.assertEqual((2,2,1),(report['count'],report['liked'],report['feedback']))
