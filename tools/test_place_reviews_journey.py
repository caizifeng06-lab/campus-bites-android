"""US25 test driver checks. Only a disposable local TLS database; no devices."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import client_lab
from lab import create_tls
import place_reviews_journey as j


class PlaceReviewsJourney(unittest.TestCase):
    def test_pending_is_private_and_trend_threshold_invalidates_cursor(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            api=j.Probe(url,client_lab.CERT)
            path,twin=j.fixture(db)
            api.seed(path,twin)
            initial=j.ledgers(db)
            pending=api.call(j.A,twin,'PUT',j.payload(0,stars=2,comment=j.PENDING))
            first=j.private_pending(api,twin)
            api.call(j.A,twin,'DELETE',j.payload(pending['revision']))
            self.assertGreater(j.private_pending(api,twin,withdrawn=True),first)
            data=j.trend_fixture(db,api,twin)
            self.assertEqual(data['summary']['count'],21)
            self.assertEqual(len(data['items']),20)
            self.assertEqual(api.page(twin,j.TREND_STARS,'?cursor='+data['next'])['next'],'')
            for wrong in ({'recentCount':4},{'previous':2.0},{'days':31}):
                edited=dict(data['summary']['trend'],**wrong)
                with self.assertRaises(AssertionError):
                    j.check_trend(dict(data,summary=dict(data['summary'],trend=edited)))
            shrunk=j.shrink(api,twin,data)
            self.assertEqual(shrunk['summary']['count'],20)
            self.assertIsNone(shrunk['summary']['trend'])
            self.assertEqual(initial,j.ledgers(db))
            api.page(path,j.BASE)

    def test_analytic_oracle_never_smooths_or_displays_small_groups(self):
        self.assertEqual(j.caption([]),'暂无评分')
        self.assertEqual(j.caption(j.BASE),'4 人 · 样本少')
        self.assertEqual(j.caption(j.LOW),'4.0 分 · 5 人')
        self.assertEqual(j.caption(j.HIGH),'4.6 分 · 5 人')
        self.assertEqual(j.caption([4]*6+[5]*2),'4.3 分 · 8 人')
        low=dict(count=5,average=4.0,distribution=[0,1,0,2,2],sample='充足')
        j.verify_summary(low,j.LOW)
        for bad in (dict(count=4),dict(average=3.67),dict(sample='样本少'),dict(distribution=[0,0,1,2,2])):
            with self.assertRaises(AssertionError):
                j.verify_summary(low|bad,j.LOW)
        for avg,dist in [(4.5,[]),(None,[0,0,0,2,2])]:
            with self.assertRaises(AssertionError):
                j.verify_summary(dict(count=4,average=avg,distribution=dist,sample='样本少'),j.BASE)

    def test_block_private_data_credentials_wrong_device_directory_or_external_host(self):
        for row in [dict(uid='masked'),dict(more=dict(owner='masked')),dict(mealId='masked'),
                    dict(private=dict(history=[])),dict(comment=j.A),dict(comment=j.APPEAL)]:
            with self.assertRaises(AssertionError):
                j.public_only(row)
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'place-test')
            avds.assert_not_called()
            adb.assert_not_called()
        with patch.object(j,'HTTPSConnection') as connection:
            with self.assertRaises(j.Blocked):
                j.Probe('https://example.invalid:9443/',Path('absent'))
            connection.assert_not_called()

    def test_only_intended_authenticated_mutation_allowed(self):
        path=j.REVIEWS+'place/test'
        good=dict(method='PUT',path=path,status=200,auth=True)
        j.only_write([good],'PUT',path)
        j.only_write([dict(good,method='GET')])
        for bad in ([],[good,good],[dict(good,status=409)],[dict(good,auth=False)],
                    [dict(good,method='DELETE')],[dict(good,path=path+'-other')]):
            with self.assertRaises(AssertionError):
                j.only_write(bad,'PUT',path)
        with self.assertRaises(AssertionError):
            j.only_write([good,dict(good,method='POST',path='/v2/me/meals')],'PUT',path)

    def test_same_named_branches_can_be_reached_by_distinct_menu_items(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            targets=j.fixture(db)
            api=j.Probe(url,client_lab.CERT)
            for path,dish in zip(targets,[j.NAME,j.BRANCH]):
                query=dict(j.SCOPE,q=dish[:-1],kind='校内')
                card,=api.call(None,'/v2/directory','POST',query)['items']
                self.assertEqual(card['place'],j.STORE)
                self.assertEqual(card['placeId'],path.rsplit('/',1)[1])
                self.assertEqual(card['hits'][0]['name'],dish)
                j.verify_summary(card['ratingSummary'],())

    def test_isolated_api_review_lifecycle(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            targets=j.fixture(db)
            api=j.Probe(url,client_lab.CERT)
            path,other=targets
            initial=j.ledgers(db)
            api.seed(path,other)
            api.verify(path,other,j.BASE)
            body=j.payload(0,stars=2,comment=j.COMMENT)
            with j.replay_once(proxy,api,path,'PUT'):
                created=api.call(j.A,path,'PUT',body)
            self.assertIsNone(proxy.inject)
            self.assertTrue(api.call(j.A,path,'PUT',body)['replay'])
            key=created['id']
            api.verify(path,other,j.LOW)
            api.protected(path,key,created['revision'])
            report=j.action(key,'report')
            api.call(j.B,report,'POST',j.payload(created['revision'],reason='辱骂'))
            api.verify(path,other,j.LOW)
            api.queue(j.FIRST,key,'hide')
            decision=j.action(key,'decide')
            hidden=api.call(j.FIRST,decision,'POST',j.payload(created['revision'],action='hide',reason=j.HIDE))
            api.verify(path,other,j.BASE)
            api.owner(path,'hidden')
            api.call(j.B,j.action(key,'appeal'),'POST',j.payload(hidden['revision'],reason=j.APPEAL),403)
            appealed=api.call(j.A,j.action(key,'appeal'),'POST',j.payload(hidden['revision'],reason=j.APPEAL))
            api.verify(path,other,j.BASE)
            api.owner(path,'appealed')
            api.queue(j.SECOND,key,'restore')
            restore=j.payload(appealed['revision'],action='restore',reason=j.RESTORE)
            api.call(j.FIRST,decision,'POST',restore,403)
            live=api.call(j.SECOND,decision,'POST',restore)
            self.assertTrue(api.call(j.SECOND,decision,'POST',restore)['replay'])
            api.verify(path,other,j.LOW)
            edited=api.call(j.A,path,'PUT',j.payload(live['revision'],stars=5,comment=j.COMMENT))
            api.call(j.A,path,'PUT',j.payload(live['revision'],stars=4),409)
            api.verify(path,other,j.HIGH)
            withdraw=j.payload(edited['revision'])
            with j.replay_once(proxy,api,path,'DELETE'):
                api.call(j.A,path,'DELETE',withdraw)
            self.assertTrue(api.call(j.A,path,'DELETE',withdraw)['replay'])
            api.verify(path,other,j.BASE)
            api.owner(path,'withdrawn')
            self.assertEqual(initial,j.ledgers(db))


if __name__=='__main__':
    unittest.main()
