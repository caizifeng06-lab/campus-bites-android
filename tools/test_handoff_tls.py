"""P0/R01: actual service-side HTTP for the 14 unverified P0 handoff rows.
Disposable loopback HTTPS, no Web client, no real account, no public writes.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import client_lab
from lab import create_tls
import media_journey as m
from test_media_changes import sample
from web_contract_table import read


class ServiceHandoff(unittest.TestCase):
    def test_trace_public_window_and_scoped_media(self):
        routes = {row['编号']:row for row in read() if row['级别']=='P0'}
        with TemporaryDirectory() as folder, patch.object(client_lab,'CERT',create_tls(Path(folder))), \
                client_lab.sandbox([],catalog='demo') as (db,url,_,clock):
            api = m.Api(db,url,client_lab.CERT)
            covered = set()

            def call(key,who=None,body=None,status=200,query='',uid=None):
                row = routes[key]
                self.assertEqual(row['方法'],'POST' if body is not None else 'GET')
                endpoint = row['路径'].format(id=uid)
                self.assertTrue(endpoint.startswith('/'))
                self.assertNotIn('None',endpoint)
                result = api.req(endpoint+('?' + query if query else ''),who,body,status)
                if status == 200:
                    covered.add(key)
                return result

            self.assertEqual(call('HEALTH'),{'status':'ok','initialized':True})
            campus = urlencode(dict(campus='粤海'))
            boot = call('BOOT',query=campus)
            self.assertEqual((boot['campus'],boot['schema_version']),('粤海',2))
            scope = m.NOON_SCOPE
            catalog = call('CATALOG',query=m.QUERY)
            # Catalog is campus-only. The public directory now also carries unverified
            # local offers. Verify the complete union and retain the original campus invariant.
            full = call('MENUS',query=m.QUERY+'&limit=100')
            rest = call('MENUS',query=m.QUERY+'&offset=100&limit=100&'+urlencode({"version":full["version"]}))
            self.assertEqual((full["total"],rest["total"],len(full["items"]),len(rest["items"])),(150,150,100,50))
            public = full["items"]+rest["items"]
            self.assertEqual(len({r["id"] for r in public}),150)
            self.assertEqual({r["id"] for r in public if r["kind"]=="校内"},{r["id"] for r in catalog["items"]})
            nearby = [r for r in public if r["kind"]=="周边"]
            self.assertEqual(len(nearby),116)
            self.assertTrue(all(r["status"]=="待核实" for r in nearby))
            menus = call('MENUS',query=m.QUERY+'&limit=2&'+urlencode({"kind":"校内"}))
            for key in ('catalog_version','media_version','config_version'):
                self.assertEqual(catalog[key],boot[key])
                self.assertEqual(menus[key],boot[key])
            self.assertEqual((menus['offset'],menus['limit'],len(menus['items'])),(0,2,2))
            self.assertEqual(menus['total'],len(catalog['items']))
            first,second = [next(i for i in catalog['items'] if i['priceCents']==v) for v in (900,950)]
            self.assertEqual(first['price'],9)
            self.assertEqual(call('OFFER',uid=first['id'],query=m.QUERY)['item'],first)
            call('OFFER',uid=first['id'],query=urlencode(dict(scope,campus='丽湖')),status=404)
            cmp = urlencode(dict(scope,left=first['id'],right=second['id']))
            self.assertEqual(call('COMPARE',query=cmp)['differenceCents'],-50)
            empty = call('DIRECTORY',body=dict(scope,q='隔离无此店铺'))
            self.assertEqual([empty[k] for k in ('items','total','nextCursor','state')],[[],0,'','empty'])
            call('DIRECTORY',body=dict(scope,limit=101),status=400)
            def store_card():
                cards = call('DIRECTORY',body=dict(scope,q=first['name']))
                card, = [i for i in cards['items'] if i['placeId']==first['placeId']]
                store = call('DIRECTORY',body=dict(scope,placeId=first['placeId']))['store']
                for k in ('closed','unavailable','closedOffers','pausedWindowOffers','soldOut','pausedOffers'):
                    self.assertIs(type(card[k]),int)
                    self.assertGreaterEqual(card[k],0)
                    self.assertEqual(card[k],store[k])
                self.assertEqual(card['closedOffers']+card['pausedWindowOffers'],card['closed'])
                self.assertEqual(card['soldOut']+card['pausedOffers'],card['unavailable'])
                self.assertTrue(card['locationHint'])
                self.assertEqual(card['locationHint'],store['locationHint'])
                return card
            original = store_card()
            proposal = dict(id=str(uuid4()),item=first,operation='窗口暂停',proof='临时库窗口演练')
            call('WINDOW',body=proposal,status=401)
            self.assertEqual(call('WINDOW','studenta',proposal)['result'],'待审核')
            self.assertEqual(store_card(),original)
            self.assertEqual(call('OFFER',uid=first['id'],query=m.QUERY)['item'],first)

            call('GAPS',query=campus,status=401)
            call('GAPS',m.OUTSIDE,query=campus,status=403)
            gaps = call('GAPS',m.REVIEW,query=campus)
            self.assertIn(api.uid,[i['id'] for i in gaps['items']])
            base = gaps['media_version']
            photo = dict(jpeg=sample(64),variants=[sample(32)],kind='本店实拍',author=m.ALIAS,
                         license='作者授权',consent=True,capturedAt=clock.return_value-60,
                         validUntil=clock.return_value+600)
            req = dict(id=str(uuid4()),offer=api.uid,revision=api.item['revision'],base=base,
                       operation='submit',photo=photo,reason='隔离授权图片')
            pending = call('SUBMIT',m.AUTHOR,req)
            self.assertEqual((pending['state'],pending['mine']),('pending',True))
            self.assertEqual(call('SUBMIT',m.AUTHOR,req),pending)
            call('SUBMIT',m.AUTHOR,dict(req,reason='变更内容'),409)
            self.assertIsNone(api.offer(api.uid)['media'])
            listing = call('PHOTOS',m.REVIEW)
            self.assertEqual(listing['media_version'],base)
            self.assertNotIn('jpeg',str(listing))
            self.assertIn(req['id'],[p['id'] for p in listing['items']])
            uid = req['id']
            call('PRIVATE-PHOTO',m.OUTSIDE,status=404,uid=uid)
            preview = call('PRIVATE-PHOTO',m.REVIEW,uid=uid)
            self.assertEqual((preview['photo']['width'],preview['photo']['height']),(64,64))
            vote = dict(ok=True,reason='隔离复核通过')
            for who in (m.OUTSIDE,m.AUTHOR):
                call('PHOTO-REVIEW',who,vote,403,uid=uid)
            decision = call('PHOTO-REVIEW',m.REVIEW,vote,uid=uid)
            self.assertEqual((decision['state'],decision['media_version']),('approved',base+1))
            self.assertEqual(call('PHOTO-REVIEW',m.REVIEW,vote,uid=uid),decision)
            approved = api.offer(api.uid)
            self.assertEqual(approved['media']['offerId'],api.uid)
            report = dict(id=str(uuid4()),offer=api.uid,revision=approved['revision'],
                          base=base+1,operation='report',reason='隔离举报')
            reported = call('REPORT','studenta',report)
            self.assertEqual((reported['state'],reported['mine']),('pending',True))
            self.assertEqual(api.offer(api.uid)['media'],approved['media'])
            resolved = call('PHOTO-REVIEW',m.REVIEW,vote,uid=report['id'])
            self.assertEqual(resolved['media_version'],base+2)
            self.assertIsNone(api.offer(api.uid)['media'])
            api.req(approved['media']['url'],status=404)
            self.assertEqual(api.offer(api.peer['id'])['media'],api.peer['media'])
            self.assertEqual(covered,set('HEALTH BOOT CATALOG MENUS OFFER COMPARE DIRECTORY WINDOW GAPS '
                                         'SUBMIT REPORT PHOTOS PRIVATE-PHOTO PHOTO-REVIEW'.split()))


if __name__=='__main__':
    unittest.main()
