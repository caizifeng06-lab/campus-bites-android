"""Public WSGI views must share a transaction snapshot and only trust current checks."""
from contextlib import closing
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

import server
import catalog_store as store
from test_support import fixture, maintainers, policy, NOON


def get(test, app, path, expected=200, **query):
    env = dict(PATH_INFO=path, QUERY_STRING=urlencode(query))
    setup_testing_defaults(env)
    headers = {}
    def start(status,h):
        headers.update(h)
        headers['status'] = int(status[:3])
    data = json.loads(b''.join(app(env,start)))
    test.assertEqual(headers['status'],expected,data.get('error'))
    test.assertEqual(headers['Cache-Control'],'no-store')
    return data


class Public(unittest.TestCase):
    def setUp(self):
        self.db = fixture(self)
        self.app = server.application(self.db)
        self.scope = dict(campus='粤海', day='2026-12-21', period='午餐')

    def read(self,path='/v1/catalog',expected=200,**kw):
        return get(self,self.app,path,expected,**(self.scope|kw))

    def test_no_implicit_install(self):
        empty = self.db.with_name('empty.sqlite')
        app = server.application(empty)
        for path in ('/v1/menus','/v1/catalog','/v2/bootstrap'):
            self.assertEqual(get(self,app,path,503)['error'],'not_initialized')
        with closing(server.connect(empty)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM menu_offers').fetchone()[0],0)

    def test_scope_and_pin(self):
        boot=get(self,self.app,'/v2/bootstrap',campus='粤海')
        page=self.read('/v1/menus',limit=5)
        checked=self.read()
        for key in ['schema_version','catalog_version','config_version','media_version','campus','day']:
            self.assertEqual(page[key],boot[key])
            self.assertEqual(checked[key],page[key])
        self.assertEqual(boot['server_time'],NOON)
        one,two=page['items'][:2]
        self.assertEqual(self.read('/v2/offers/'+one['id'])['item'],one)
        result=self.read('/v2/compare',left=one['id'],right=two['id'])
        self.assertEqual(result['items'],[one,two])
        self.assertIsNone(result['differenceCents'])
        with closing(server.connect(self.db)) as c, c:
            store.bump(c)
        self.read('/v1/menus',409,offset=5,limit=5,version=page['version'])
        self.read('/v2/offers/'+one['id'],409,catalog_version=page['catalog_version'])
        self.read('/v2/offers/'+one['id'],404,campus='丽湖')
        self.read('/v1/catalog',400,period='')
        self.read('/v1/catalog',400,unknown='x')

    def test_authoritative_offer_and_retirement(self):
        row = self.read()['items'][0]
        endpoint = '/v2/offers/'+row['id']
        with closing(server.connect(self.db)) as c,c:
            maintainers(c)
            data=dict(row,checked=self.scope['day'],period='午餐',price=13,tags=['清淡'],knownFree=['花生'])
            proposal=store.create(c,dict(name='editor',role='maintainer'),
                dict(operation='核实供应',item=data,id=str(store.uuid.uuid4()),proof='合成证据'))
            store.review(c,dict(name='approver',role='maintainer'),proposal['id'],dict(ok=True,reason='测试审核'))
        active = self.read(endpoint)['item']
        self.assertEqual((active['priceCents'],active['status'],active['knownFree']),(1300,'供应',['花生']))
        self.assertEqual(self.read('/v1/menus')['items'][0],active)
        self.assertEqual(self.read()['items'][0],active)
        self.assertNotEqual(self.read(endpoint,period='早餐')['item']['status'],'供应')
        self.time.return_value = NOON + 12*3600
        expired=self.read(endpoint)['item']
        self.assertEqual((expired['status'],expired['knownFree'],expired['price']), ('待核实',[],row['price']))
        with closing(server.connect(self.db)) as c,c:
            c.execute('INSERT INTO menu_retired VALUES(?,?)',(row['id'],store.bump(c)))
        self.read(endpoint,404)
        self.assertNotIn(row['id'],[x['id'] for x in self.read()['items']])
