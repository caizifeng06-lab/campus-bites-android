"""US30: restored SQLite rows must satisfy the same grant rules as new submissions."""
import unittest

import media
import test_media_changes as photos
from test_support import NOON


class RestoredGrants(unittest.TestCase):
    def setUp(self):
        f = self.f = photos.MediaChanges()
        self.addCleanup(f.doCleanups)
        f.setUp()

    def restore(self, **fields):
        values = dict(at=NOON, captured=NOON-600, expires=NOON+600)
        values.update(fields)
        with self.f.c:
            self.f.c.execute("""UPDATE media_changes SET captured=:captured,at=:at,expires=:expires
                                WHERE operation='submit'""", values)

    def test_invalid_restored_expiry_does_not_revive_public_urls_or_receipt_photos(self):
        f = self.f
        path, photo = f.publish()
        with f.c:
            f.c.execute("INSERT INTO ledger_heads VALUES('author',1)")
            f.c.execute("""INSERT INTO meals VALUES ('author','meal',?,'合成菜',1200,'份','','',
                         '2026-12-21','午餐',1,'推荐')""", (f.item['id'],))
        self.assertEqual(f.send('author','/v2/me')['meals'][0]['media'],photo)
        f.time.return_value = NOON+600
        for label, end in [('text','unknown'), ('fraction',NOON+600.5),
                           ('beyond-grant',NOON+366*86400+1), ('missing',None)]:
            with self.subTest(label=label):
                self.restore(expires=end)
                self.assertTrue(media.lookup(f.c,photo['offerId']) is None, 'invalid photo grant exposed')
                for url in [v['url'] for v in photo['variants']]:
                    f.send('',url,status=404)
                for resource in ('/v2/me','/v2/me/meals'):
                    self.assertIsNone(f.send('author',resource)['meals'][0]['media'])
                f.send('other',body=f.proposal(report=True),status=404)
        self.assertEqual(f.send('author',path+'/withdraw',f.pull)['state'],'withdrawn')
        self.restore(expires=NOON+800)
        self.assertIsNone(media.lookup(f.c,photo['offerId']))

    def test_bad_pending_evidence_cannot_preview_or_publish_but_may_be_withdrawn(self):
        f = self.f
        pending = f.send('author',body=f.proposal())
        path = photos.PATH+'/'+pending['id']
        before = media.version(f.c)
        self.assertIn('jpeg',f.send('editor',path)['photo'])
        f.time.return_value = NOON+1
        for key, value in [('captured',None), ('captured',NOON+1), ('expires','unknown'),
                           ('expires',None), ('expires',NOON+10.5), ('at',NOON+2),
                           ('expires',NOON+366*86400+1)]:
            with self.subTest(field=key,value=value):
                self.restore(**{key:value})
                for actor in ('author','editor'):
                    detail = f.send(actor,path)
                    self.assertFalse({'jpeg','variants'} & detail.get('photo',{}).keys())
                error = f.send('editor',path+'/review',f.vote,status=409)
                self.assertEqual(error['error'],'invalid_grant_time')
                self.assertEqual(media.version(f.c),before)
                self.assertIsNone(media.lookup(f.c,f.item['id']))
        self.assertEqual(f.send('author',path+'/withdraw',f.pull)['state'],'withdrawn')

    def test_approval_not_effective_before_review_or_without_a_valid_review_time(self):
        f = self.f
        pending = f.send('author',body=f.proposal())
        f.time.return_value = NOON+12
        f.send('editor',photos.PATH+'/'+pending['id']+'/review',f.vote)
        photo = media.lookup(f.c,f.item['id'])
        self.assertIsNotNone(photo)
        f.time.return_value = NOON+11
        f.send('',photo['url'],status=404)
        f.time.return_value = NOON+13
        self.assertEqual(media.lookup(f.c,f.item['id']),photo)
        for reviewed in (None, NOON-1, NOON+12.5):
            with self.subTest(reviewed=reviewed):
                with f.c:
                    f.c.execute("UPDATE media_changes SET reviewed=? WHERE id=?", (reviewed,pending['id']))
                f.send('',photo['url'],status=404)

    def test_valid_maximum_grant_survives_until_the_exclusive_deadline(self):
        f = self.f
        end = NOON+366*86400
        f.photo.update(capturedAt=NOON,validUntil=end)
        path, photo = f.publish()
        f.time.return_value = end-1
        self.assertEqual(media.lookup(f.c,photo['offerId']),photo)
        f.time.return_value = end
        self.assertIsNone(media.lookup(f.c,photo['offerId']))
        for variant in photo['variants']:
            f.send('',variant['url'],status=404)
        self.assertEqual(f.send('author',path+'/withdraw',f.pull)['state'],'withdrawn')
