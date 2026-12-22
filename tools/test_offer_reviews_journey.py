"""US26 driver tests. Only loopback TLS and temporary data, no device operations."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import client_lab
from lab import create_tls
import offer_reviews_journey as j
import public_api
from test_place_reviews_journey import cancel_trace


class OfferReviewJourneyTests(unittest.TestCase):
    def test_details_bind_place_window_and_size_in_the_same_view(self):
        labels = ['菜品详情', j.NAME, '一食堂 · 09 号窗口', '份']
        nodes = lambda xs: [{'text': text} for text in xs]
        j.detail_identity(nodes(labels), 1)
        for index in (0, 2, 3):
            with self.assertRaises(AssertionError):
                j.detail_identity(nodes(labels), index)
        for invalid in (labels[:-1], labels[1:], labels[:-1]+['小份'], labels+['小份']):
            with self.assertRaises(AssertionError):
                j.detail_identity(nodes(invalid), 1)

    def test_cancel_stays_on_guest_offer_with_two_recorded_sort_actions(self):
        trace=cancel_trace(j,offer=True)
        self.assertIn('shot:returned',trace)
        self.assertEqual([v for v in trace if not v.startswith('shot:')],['低分','近期'])
        for fault in ('before','after','member','login','write','stale','target','auth','stuck'):
            with self.subTest(fault=fault),self.assertRaises(AssertionError):
                cancel_trace(j,fault,offer=True)
        for fault in ('form','unstable'):
            with self.subTest(fault=fault),self.assertRaises(j.Blocked):
                cancel_trace(j,fault,offer=True)

    def test_stale_confirmation_cannot_issue_a_second_request_before_readback(self):
        put=dict(method='PUT',path=j.PATH,auth=True,status=409)
        read=dict(put,method='GET',status=200)
        j.reread([put,read])
        for invalid in ([put],[read,put],[put,put,read],[put,dict(read,status=409)],
                        [put,dict(read,path=j.PATH+'-other')],[put,dict(read,auth=False)]):
            with self.assertRaises(AssertionError):
                j.reread(invalid)

    def test_ledger_leaks_and_missing_conflict_cannot_pass(self):
        for field in ({'mealId':'masked'},{'comment':j.PRIVATE},{'meta':{'action':'仅记录'}},
                      {'comment':'公开'+j.PRIVATE},{'uid':'masked'},{'note':'太油'}):
            with self.assertRaises(AssertionError):
                j.no_private(field)
        good=dict(method='PUT',path=j.PATH,status=409,auth=True)
        j.conflict([good])
        for wrong in ([],[good,good],[good,dict(good,status=200)],[dict(good,auth=False)],
                      [dict(good,status=200)],[dict(good,path=j.PATH+'-old')]):
            with self.assertRaises(AssertionError):
                j.conflict(wrong)
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'offer-reviews')
            avds.assert_not_called()
            adb.assert_not_called()

    def test_identity_matrix_without_optional_review_projection(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            api=j.Probe(url,client_lab.CERT)
            rows=j.fixture(db)
            self.assertEqual(len({row['id'] for row in rows}),4)
            self.assertEqual(len({row['name'] for row in rows}),1)
            self.assertEqual(len({row['placeId'] for row in rows}),2)
            self.assertEqual(len({row['windowId'] for row in rows}),3)
            self.assertEqual(len({row['spec'] for row in rows}),2)
            for row,alias in zip(rows,j.ALIASES):
                response=api.call(None,'/v2/directory','POST',dict(j.SCOPE,q=alias))
                card,=response['items']
                hit,=card['hits']
                self.assertEqual(hit['id'],row['id'])
                self.assertEqual(hit['supplyState'],row['supplyState'])

    def test_offer_binding_price_change_privacy_conflict_and_replay(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            api=j.Probe(url,client_lab.CERT)
            rows=j.fixture(db)
            api.seed(rows)
            api.verify(j.BASE)
            with closing(j.server.connect(db)) as c:
                _,meta=public_api.context(c,j.SCOPE['campus'])
            scope=dict(j.SCOPE,revision=rows[0]['revision'],**{k:meta[k] for k in public_api.PINS})
            data=dict(offer=j.TARGET,context=scope,comment=j.PRIVATE,note='太油',action='仅记录')
            api.call(j.A,'/v2/me/meals','POST',dict(base=0,requestId=j.uuid4().hex,data=data))
            meal=j.private_meal(db)
            before=j.ledgers(db)
            api.verify(j.BASE)
            api.forbidden(meal)
            body=j.payload(0,stars=2,comment=j.COMMENT,mealId=meal['id'])
            with j.replay(proxy,api,'PUT',meal['id']):
                created=api.call(j.A,j.PATH,'PUT',body)
            api.verify(j.LOW,True)
            key=created['id']
            report=j.action(key,'report')
            api.call(j.B,report,'POST',j.payload(created['revision'],reason='隐私'))
            api.dismiss(key)
            api.verify(j.LOW,True)
            api.reprice(db)
            api.verify(j.LOW,True)
            api.call(j.A,j.PATH,'PUT',j.payload(created['revision'],stars=5),409)
            fresh=api.owner(j.PATH,'visible')
            self.assertGreater(fresh['revision'],created['revision'])
            with j.replay(proxy,api,'PUT'):
                updated=api.call(j.A,j.PATH,'PUT',j.payload(fresh['revision'],stars=5,comment=j.COMMENT))
            self.assertEqual(updated['id'],key)
            api.call(j.A,j.PATH,'PUT',j.payload(fresh['revision'],stars=3),409)
            api.call(j.B,j.PATH,'DELETE',j.payload(updated['revision']),409)
            api.verify(j.HIGH,False)
            with j.replay(proxy,api,'DELETE'):
                api.call(j.A,j.PATH,'DELETE',j.payload(updated['revision']))
            api.verify(j.BASE)
            self.assertEqual(before,j.ledgers(db))
            self.assertEqual(j.private_meal(db),meal)
            before_stars=j.rank_oracle(api,j.BASE)
            self.assertEqual(before_stars['points'],0)
            only=api.call(j.B,j.PATH,'PUT',j.payload(0,stars=5))
            current=j.star_only(api,j.BASE+(5,))
            self.assertGreater(current['points'],0)
            self.assertGreater(current['version'],before_stars['version'])
            api.call(j.B,j.PATH,'DELETE',j.payload(only['revision']))
            after=j.rank_oracle(api,j.BASE)
            self.assertEqual(after['points'],0)
            self.assertGreater(after['version'],current['version'])
            self.assertEqual(j.ledgers(db),before)


if __name__=='__main__':
    unittest.main()
