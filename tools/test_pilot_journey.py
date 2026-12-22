"""US10 isolated demo assertions. This test never starts a device."""
from contextlib import closing
from copy import deepcopy
from http.client import HTTPSConnection
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import client_lab
from lab import create_tls
from place_reviews_journey import Probe
import pilot_journey as j


class PilotJourneyTests(unittest.TestCase):
    def test_refuses_repository_evidence_and_bad_mutations(self):
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'pilot')
            avds.assert_not_called()
            adb.assert_not_called()
        good=dict(method='POST',path='/v2/me/meals',auth=True,status=200)
        j.expect_write([good],'meals')
        for events in ([],[good,good],[dict(good,auth=False)],[dict(good,status=409)],
                       [good,dict(good,path='/v2/reviews/offer/other')]):
            with self.assertRaises(AssertionError):
                j.expect_write(events,'meals')

    def test_synthetic_lunch_tls_photos_constraints_undo_and_return(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,clock):
            self.assertEqual(clock.return_value,j.NOON)
            stats=j.menu(db)
            self.assertEqual(stats['guestYuehai']['eligible'],23)
            api=Probe(url,client_lab.CERT)
            trace=j.Trace()
            proxy.inject=trace
            def rank(who=None,**args):
                count=len(trace.results)
                response=api.call(who,j.SELECT,'POST',j.SCOPE|args)
                self.assertEqual(trace.results[count:], [response])
                return j.checked(response)
            first=rank()
            hero,second,_=first
            for item in first:
                photo=item['media']
                with closing(HTTPSConnection('127.0.0.1',api.port,context=api.tls,timeout=15)) as c:
                    c.request('GET',photo['url'])
                    res=c.getresponse()
                    self.assertEqual(res.status,200)
                    self.assertTrue(res.read().startswith(b'\xff\xd8\xff'))
            self.assertEqual(j.photo_status(first,client_lab.requests),[200,200,200])
            with self.assertRaises(AssertionError):
                j.photo_status(first,[])
            switched=rank(action='batch',seen=[hero['id']])
            self.assertEqual(switched[0]['id'],second['id'])
            replacement=rank(action='replace',previous=second['id'],skipped=[second['id']],seen=[hero['id']])
            self.assertEqual(replacement[0]['windowId'],second['windowId'])
            self.assertFalse(rank(budget=8,**j.HARD))
            j.filtered(trace.results[-1])
            self.assertEqual(len(rank(budget=10,**j.HARD)),1)
            rows=rank(budget=12,**j.HARD)
            self.assertEqual([r['name'] for r in rows],[j.SECOND,j.MISSING])
            self.assertIsNone(rows[-1]['media'])
            for patch_ in (dict(priceCents=1300),dict(knownFree=[]),dict(tags=['香辣']),
                           dict(status='售罄'),dict(expiresAt=j.NOON),dict(ingredientState='unknown'),
                           dict(media=hero['media']),dict(checked='2026-12-20')):
                bad=deepcopy(trace.results[-1])
                bad['items'][0].update(patch_)
                with self.assertRaises(AssertionError):
                    j.checked(bad)
            rank(j.A)
            meta=trace.results[-1]
            pins={k:meta[k] for k in ('catalog_version','media_version','config_version')}
            context=dict(j.SCOPE,revision=hero['revision'],**pins)
            def mutate(resource,data):
                before=j.identity(db,j.A)
                body=dict(requestId=uuid4().hex,base=before['revision'],data=data)
                return api.call(j.A,'/v2/me/'+resource,'POST',body)
            baseline=j.identity(db,j.A)
            first_write=mutate('meals',dict(offer=hero['id'],context=context))
            j.receipt(baseline,j.identity(db,j.A),hero)
            mutate('undo',dict(target=first_write['requestId']))
            j.undone(baseline,j.identity(db,j.A))
            before=j.identity(db,j.A)
            mutate('meals',dict(offer=hero['id'],context=context))
            meal=j.receipt(before,j.identity(db,j.A),hero)
            restart=Probe(url,client_lab.CERT)
            cloud=restart.call(j.A,'/v2/me')
            j.readback(cloud,meal,hero)
            with self.assertRaises(AssertionError):
                j.readback(dict(cloud,meals=[]),meal,hero)
            self.assertEqual(rank(j.A)[0]['name'],j.SECOND)
            j.after_meal(trace.results[-1],hero)
            self.assertFalse(j.identity(db,j.B)['meals'])


if __name__=='__main__':
    unittest.main()
