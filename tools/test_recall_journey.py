"""Loopback TLS and independent checks for #52. No device is opened here."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import client_lab
from lab import create_tls
from place_reviews_journey import Probe
import recall_journey as j


class RecallTests(unittest.TestCase):
    def test_refuse_repository_even_if_no_avd(self):
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'recall')
            avds.assert_not_called()
            adb.assert_not_called()

    def test_last_week_tls_receipt_favorite_history_revocation_and_other_account(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,clock):
            api = Probe(url,client_lab.CERT)
            with patch.object(api,'call',side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    j.prepare(api,clock)
            self.assertEqual(clock.return_value,j.NOON)
            item = j.prepare(api,clock)
            self.assertEqual(clock.return_value,j.NOON)
            self.assertEqual(item['priceCents'],850)
            self.assertEqual(item['checked'],'2026-12-20')
            self.assertEqual(item['media']['kind'],'同款参考')
            self.assertEqual(j.detail(api,item)['item']['priceCents'],900)
            variants = item['media']['variants']
            self.assertGreaterEqual(len(variants),2)
            for variant in variants:
                with closing(HTTPSConnection('127.0.0.1',api.port,context=api.tls,timeout=15)) as c:
                    c.request('GET',variant['url'])
                    response = c.getresponse()
                    self.assertEqual(response.status,200)
                    self.assertEqual(sha256(response.read()).hexdigest(),variant['sha256'])
            self.assertEqual(j.photo_status([item],client_lab.requests),[200])
            before = Probe(url,client_lab.CERT).call(j.A,'/v2/me')
            current,previous = before['meals']
            self.assertEqual(current['name'],j.MANUAL)
            self.assertFalse(current['offer'])
            self.assertIsNone(current.get('media'))
            self.assertEqual((previous['name'],previous['day'],previous['priceCents']),
                             ('牛肉炒河粉','2026-12-20',850))
            self.assertEqual((previous['rating'],previous['comment']),('喜欢',j.REASON))
            self.assertEqual(before['favorites'],[item['id']])
            self.assertEqual(before['history'][0]['chosen'],item['id'])
            self.assertGreater(len(before['history'][0]['ids']),1)
            j.check_snapshot(before,item,True)
            for patch_ in (dict(priceCents=900),dict(rating='一般'),dict(comment=''),
                           dict(media=None),dict(media=dict(previous['media'],offerId='other'))):
                with self.assertRaises(AssertionError):
                    j.check_snapshot(dict(before,meals=[current,dict(previous,**patch_)]),item,True)
            for patch_ in (dict(favorites=[]),dict(history=[]),
                           dict(meals=[dict(current,media=previous['media']),previous])):
                with self.assertRaises(AssertionError):
                    j.check_snapshot(dict(before,**patch_),item,True)
            j.check_empty(api.call(j.B,'/v2/me'))
            for key in ('meals','history','favorites'):
                with self.assertRaises(AssertionError):
                    j.check_empty({**api.call(j.B,'/v2/me'),key:deepcopy(before[key])})
            j.remove_photo(api,item)
            for variant in variants:
                failure = api.call(None,variant['url'],code=404)
                self.assertEqual(failure['error'],'image_unavailable')
            after = Probe(url,client_lab.CERT).call(j.A,'/v2/me')
            j.check_snapshot(after,item,False)
            self.assertGreater(after['media_version'],before['media_version'])
            self.assertEqual(after['revision'],before['revision'])
            self.assertEqual(after['meals'][1]['id'],previous['id'])
            self.assertEqual(after['history'],before['history'])
            with self.assertRaises(AssertionError):
                j.check_snapshot(before,item,False)
            with self.assertRaises(AssertionError):
                j.check_snapshot(after,item,True)
            j.check_empty(api.call(j.B,'/v2/me'))

    def test_stale_fetch_and_accidental_mutation_rejected(self):
        photo = dict(url='/original',variants=[dict(url='/thumb')])
        view = dict(method='GET',path='/v2/me',auth=True,status=200)
        j.read_only([view],photo)
        for event in (dict(view,path='/thumb'),dict(view,path='/original',status=404),
                      dict(view,path='/v2/me/marks',method='POST')):
            with self.assertRaises(AssertionError):
                j.read_only([view,event],photo)

    def test_photo_region_requires_actual_pixels_and_rejects_flat_placeholder(self):
        header = struct.pack('<IIII',240,180,1,0)
        # The right side contains a textured test pattern. It must not affect
        # validation of a blank thumbnail on the left.
        pixels = bytearray(header)
        for y in range(180):
            pixels.extend(b'\x80\x80\x80\xff'*120)
            pixels.extend(b''.join(bytes((x*2,y,120,255)) for x in range(120)))
        self.assertGreaterEqual(j.texture(pixels,(120,0,240,180)),32)
        with self.assertRaises(AssertionError):
            j.texture(pixels,(0,0,120,180))
        with self.assertRaises(AssertionError):
            j.texture(pixels[:-4],(120,0,240,180))
        with self.assertRaises(AssertionError):
            j.texture(pixels,(-1,0,119,180))


if __name__=='__main__':
    unittest.main()
