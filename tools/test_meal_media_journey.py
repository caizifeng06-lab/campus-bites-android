"""D07/US30: isolated ledger projection and evidence oracles, without AVDs."""
from contextlib import closing
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import client_lab
import meal_media_journey as j
import media_journey as m
from lab import create_tls
from test_media_changes import sample


class MealMediaTest(unittest.TestCase):
    def test_card_pixels_and_no_stale_network(self):
        raw=struct.pack('<IIII',240,240,1,0)
        bars=b''.join((rgb+b'\xff')*40 for rgb in j.COLORS)
        self.assertTrue(j.card_present(raw+bars*240))
        self.assertFalse(j.card_present(raw+bytes(240*240*4)))
        self.assertFalse(j.card_present(raw+bars[:160]*6*240))
        events=[dict(path='/v2/me',method='GET',status=200,auth=True)]
        url='/v2/media/test/1/image'
        get=dict(path=url,method='GET',status=200,auth=False)
        self.assertEqual(j.variant(events+[get],url,'test'),1)
        j.no_stale(events,'test')
        for wrong in (dict(get,status=404),dict(get,path=url+'x'),dict(get,auth=True),dict(get,method='POST')):
            with self.assertRaises(AssertionError):
                j.no_stale([wrong],'test')
            with self.assertRaises(AssertionError):
                j.variant(events+[wrong],url,'test')
        with self.assertRaises(AssertionError):
            j.no_stale([dict(get,path='/v2/media/test/1/thumb')],'test')

    def test_approved_projection_stale_read_then_withdrawn(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,clock):
            api=m.Api(db,url,client_lab.CERT)
            with closing(m.server.connect(db)) as c:
                base=m.media.version(c)
            body=dict(id=str(uuid4()),offer=api.uid,operation='submit',revision=api.item['revision'],
                      reason='测试图',base=base,photo=dict(jpeg=sample(64),variants=[sample(32)],
                      kind='本店实拍',author=m.ALIAS,license='作者授权',consent=True,
                      capturedAt=m.NOON-60,validUntil=m.NOON+600))
            api.req(m.BASE,m.AUTHOR,body)
            path=m.BASE+'/'+body['id']
            api.req(path+'/review',m.REVIEW,dict(ok=True,reason='复核'))
            photo=api.offer(api.uid)['media']
            snap=api.req('/v2/bootstrap?campus=%E7%B2%A4%E6%B5%B7')
            context=m.NOON_SCOPE|{k:snap[k] for k in ('config_version','catalog_version','media_version')}
            context['revision']=api.item['revision']
            req=dict(requestId=uuid4().hex,base=0,data=dict(offer=api.uid,context=context))
            api.req(j.MEALS,j.STUDENT,req)
            self.assertNotEqual(api.item['placeId'],api.peer['placeId'])
            for endpoint in (j.ME,j.MEALS):
                self.assertEqual(api.req(endpoint,j.STUDENT)['meals'][0]['placeId'],api.item['placeId'])
            baseline=j.check_ledger(api,photo)
            with patch.dict(api.item,placeId=api.peer['placeId']),self.assertRaises(AssertionError):
                j.check_ledger(api,photo)
            self.assertTrue(api.req(j.MEALS,j.STUDENT)['meals'][0]['media'])
            point=j.Watch(api.uid)
            proxy.inject=point
            point.block=True
            for v in photo['variants']:
                api.req(v['url'],status=503)
            point.block=False
            point.capture=True
            old=api.req(j.ME,j.STUDENT)
            api.req(path+'/withdraw',m.AUTHOR,dict(reason='撤回授权'))
            point.replay=True
            self.assertEqual(api.req(j.ME,j.STUDENT),old)
            current=api.req(j.ME,j.STUDENT)
            self.assertIsNone(current['meals'][0]['media'])
            self.assertGreater(current['media_version'],old['media_version'])
            self.assertTrue(point.replayed)
            self.assertIsNone(point.saved)
            self.assertEqual(j.check_ledger(api,None),baseline)
            for v in photo['variants']:
                api.req(v['url'],status=404)
            key=dict(requestId=uuid4().hex,base=1,data=dict(name='宫保鸡丁',period='午餐',
                     day=m.NOON_SCOPE['day'],source='手填'))
            api.req(j.MEALS,j.STUDENT,key)
            manual,=[r for r in api.req(j.ME,j.STUDENT)['meals'] if not r['offer']]
            self.assertNotIn('media',manual)
            self.assertNotIn('media_version',manual)
            self.assertNotIn('placeId',manual)

    def test_protection(self):
        with patch.object(j,'devices') as avds, patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'private')
            avds.assert_not_called()
            adb.assert_not_called()


if __name__=='__main__':
    unittest.main()
