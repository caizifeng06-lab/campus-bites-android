"""US01 and #53 #54. No device, production credentials or persistent fixture."""
from contextlib import closing
import hashlib
import inspect
import json
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import build_opener, HTTPSHandler, ProxyHandler, Request

import client_lab
from lab import create_tls
import review
import demo_catalog as demo
import catalog_store as store
import media
import policy
import ranking
import server


class DemoTests(unittest.TestCase):
    def test_wrong_name_or_changed_file_cannot_supply_an_hd_photo(self):
        with self.assertRaises(ValueError):
            demo.wide_photo('ref_wontons','牛肉炒河粉')
        with patch.object(Path,'read_bytes',return_value=b'broken'),self.assertRaises(ValueError):
            demo.wide_photo('ref_wontons','清汤抄手')

    def test_hero_resolution_thumb_fallback_and_revoke(self):
        with demo.database('demo') as (db,clock), closing(server.connect(db)) as conn:
            rows=ranking.select(conn,None,demo.NOON_SCOPE)['items']
            self.assertEqual([r['name'] for r in rows],['牛肉炒河粉','清汤抄手','西红柿炒蛋'])
            for row in rows:
                photo=row['media']
                self.assertEqual(photo['width'],1920)
                self.assertEqual(len(photo['variants']),2)
                thumb=photo['variants'][1]
                self.assertIn(thumb['width'],(450,500))
                with patch.object(review,'requests',[dict(method='GET',path=thumb['url'],status=200)]):
                    self.assertEqual(review.media_requests([row]),[200])
                    self.assertEqual(review.media_widths([row]),[[thumb['width']]])
                with patch.object(review,'requests',[dict(method='GET',path=thumb['url'],status=200),
                                                    dict(method='GET',path=photo['url'],status=404)]):
                    self.assertEqual(review.media_requests([row]),[404])
                for item in photo['variants']:
                    mime,data=media.fetch(conn,item['url'],public=True)
                    self.assertEqual(mime,'image/jpeg')
                    self.assertEqual(hashlib.sha256(data).hexdigest(),item['sha256'])
                with conn:
                    conn.execute('BEGIN IMMEDIATE')
                    media.change(conn,'demoaudit',row['id'],None,media.version(conn),'隔离撤图')
                for item in photo['variants']:
                    with self.assertRaises(store.Problem):
                        media.fetch(conn,item['url'],public=True)

    def test_https_guest_media_and_permissions(self):
        with TemporaryDirectory() as temp:
            cert = create_tls(Path(temp))
            ctx = ssl.create_default_context(cafile=str(cert))
            local = build_opener(ProxyHandler({}),HTTPSHandler(context=ctx))
            with patch.object(client_lab,'CERT',cert),client_lab.sandbox([],catalog='demo') as (_,url,_,_):
                req = Request(url+'v2/selection',json.dumps(demo.NOON_SCOPE).encode(),
                              {'Content-Type':'application/json'})
                with local.open(req,timeout=10) as response:
                    self.assertEqual(response.status,200)
                    rows = json.load(response)['items']
                self.assertEqual(len(rows),3)
                for item in rows[:2]:
                    photo = item['media']
                    self.assertTrue(photo['url'].startswith('/v2/media/'+item['id']+'/'))
                    with local.open(url.rstrip('/')+photo['url'],timeout=10) as response:
                        self.assertEqual(response.getheader('Cache-Control'),'no-store')
                        self.assertEqual(hashlib.sha256(response.read()).hexdigest(),photo['sha256'])
                self.assertFalse(any(e['auth'] for e in client_lab.requests))
                self.assertEqual(review.media_requests(rows),[200,200,None])
                with self.assertRaises(RuntimeError):
                    review.require_demo_media(rows,[200,404,200])

    def test_launcher_rejects_mismatched_candidate(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            candidate = folder/'artifacts/candidate.apk'
            candidate.parent.mkdir()
            candidate.write_bytes(b'not an apk')
            (folder/'S5.json').write_text(json.dumps(dict(commit='old',source='old',status='PASS',
                apk=dict(sha256=hashlib.sha256(candidate.read_bytes()).hexdigest()))))
            with patch.object(review,'source',return_value=('new','new')):
                self.assertIsNone(review.current_candidate(folder))

    def test_old_seven_and_history_no_current_claim(self):
        self.assertEqual(inspect.signature(client_lab.sandbox).parameters['catalog'].default,'fixed')
        for mode,count,active,photos in [('history',545,0,116),('fixed',552,7,116)]:
            with self.subTest(mode=mode),demo.database(mode) as (db,_),closing(server.connect(db)) as conn:
                report = demo.coverage(conn)
                self.assertEqual((report['offers'],report['serving'],report['bindings']),(count,active,photos))
                self.assertEqual(report['servingWithImage'],0)
                self.assertEqual(report['distinctPhotos'],90)
                self.assertEqual(report['quarantined'],7)
                self.assertEqual(report['missing'],count-123)
                first = ranking.select(conn,None,demo.NOON_SCOPE)
                if not active:
                    self.assertEqual(first['state'],'pending')
                    self.assertIsNone(report['servingCoverage'])
                else:
                    self.assertEqual(first['items'][0]['name'],'番茄滑蛋饭')
                    self.assertTrue(all(r['media'] is None for r in first['items']))
            self.assertFalse(db.exists())
        with self.assertRaises(ValueError),demo.database('production'):
            self.fail()

    def test_scope_and_walkup(self):
        with demo.database('demo') as (db,_),closing(server.connect(db)) as conn:
            rows = list(store.select_items(conn,None,'2026-12-21','午餐'))
            self.assertTrue(all('演示' in r['source'] and '演示' in r['place'] for r in rows))
            active = [r for r in rows if r['status']=='供应']
            self.assertEqual({r['campus'] for r in active},{'粤海','丽湖'})
            pilot = [r for r in active if r['place']==demo.MAIN]
            self.assertGreaterEqual(len({r['name'] for r in pilot}),20)
            self.assertGreaterEqual(len({r['windowId'] for r in pilot}),2)
            self.assertTrue(all(r['spec'] and r['windowId'] and r['priceCents']>0
                                and r['verifiedAt']<=demo.NOON<r['expiresAt'] for r in active))
            self.assertEqual(len({r['windowId'] for r in pilot if r['name']=='牛肉炒河粉'}),2)
            self.assertIn('暂停供应',{r['status'] for r in rows})
            self.assertIn('待核实',{r['status'] for r in rows})
            self.assertTrue(any(not r['media'] for r in active))
            result = ranking.select(conn,None,demo.NOON_SCOPE)
            self.assertGreaterEqual(len(result['items']),2)
            self.assertTrue(all(r['media'] for r in result['items'][:2]))
            self.assertEqual(ranking.select(conn,None,demo.NOON_SCOPE|dict(budget=1))['state'],'filtered')
            self.assertTrue(all('花生' in r['knownFree'] for r in
                ranking.select(conn,None,demo.NOON_SCOPE|dict(exclude=['花生']))['items']))
            for r in active:
                if r['media']:
                    photo = r['media']
                    self.assertEqual(photo['kind'],'同款参考')
                    self.assertTrue(media.licensed(photo))
                    mime,data = media.fetch(conn,photo['url'])
                    self.assertEqual(mime,'image/jpeg')
                    self.assertEqual(hashlib.sha256(data).hexdigest(),photo['sha256'])
            old = result['items'][0]
            report = demo.coverage(conn)
            guest = report['guestYuehai']
            self.assertEqual(guest['eligibleWithImage'],sum(bool(r['media']) for r in active
                             if r['campus']=='粤海' and r['priceCents']<=1500))
            self.assertEqual(guest['eligible'],result['total'])
            self.assertIsNone(report['rendered'])
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                media.change(conn,'demoaudit',old['id'],None,media.version(conn),'隔离撤图')
            with self.assertRaises(store.Problem):
                media.fetch(conn,old['media']['url'])
            after = ranking.select(conn,None,demo.NOON_SCOPE)
            self.assertEqual([r['id'] for r in result['items']],[r['id'] for r in after['items']])
            self.assertIsNone(after['items'][0]['media'])
            self.assertEqual(demo.coverage(conn)['servingWithImage'],report['servingWithImage']-1)

    def test_period_and_day_never_carry_forward(self):
        with demo.database('demo') as (db,clock),closing(server.connect(db)) as conn:
            sets = []
            for hours in (-24,-4,0,6):
                clock.return_value = demo.NOON+hours*3600
                day,period = policy.today(conn),policy.current_period(conn)
                rows = list(store.select_items(conn,'粤海',day,period))
                current = {r['id'] for r in rows if r['status']=='供应'}
                self.assertTrue(current)
                sets.append(current)
            self.assertEqual(len(set(map(frozenset,sets))),4)
            clock.return_value = demo.NOON+86400
            self.assertTrue(all(not r['verifiedAt'] for r in store.select_items(conn,'粤海','2026-12-21','午餐')))

    def test_wrong_reference_cannot_be_reused(self):
        with demo.database('history') as (db,_),closing(server.connect(db)) as conn:
            with self.assertRaises(ValueError):
                demo.reference(conn,'粤海',demo.MAIN,'宫保鸡丁','单份','ref_curry_rice')


if __name__ == '__main__':
    unittest.main()
