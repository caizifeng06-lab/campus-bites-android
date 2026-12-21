"""US25 test driver checks. Only a disposable local TLS database; no devices."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import client_lab
from lab import create_tls
import place_reviews_journey as j
import welcome_journey as welcome


class BeforeTyping(Exception):
    """Stop the offline trace at the next intentional login."""


def cancel_trace(module,changing='',offer=False):
    path=module.PATH if offer else '/v2/reviews/place/test'
    title=['菜品口碑','粤海 · '+module.NAME,module.LABEL] if offer else ['店铺口碑','粤海 · 一食堂']
    clips,events={},[]
    active=None
    auth=returned=False
    order='近期'

    def nodes():
        assert not auth, 'credential screen read during capture'
        labels=[*title,'退出','写评价',j.caption(j.BASE),'近期','低分','4 星','4 星','5 星','5 星']
        if (changing=='before' and not returned) or (changing=='after' and returned):
            labels[-1]='1 星'
        if returned and changing=='member':
            labels.remove('退出')
        if returned and changing=='form':
            labels.append('密码')
        return [dict(index=i,parent=-1,text=t,clickable='true',enabled='true',
                     selected=str(t==order).lower(),bounds=f'[1,{i*60}][110,{i*60+55}]')
                for i,t in enumerate(labels)]

    @contextmanager
    def recording(serial,out,key,ui):
        nonlocal active
        assert not auth and active is None
        assert not (returned and changing in ('form','unstable')), 'recorder opened too early'
        active=clips[key]=[]
        try:
            yield Mock(shot=lambda label:active.append('shot:'+label))
        finally:
            active=None

    def tap(ui,label):
        nonlocal auth,returned,order
        if label in ('写评价','返回'):
            assert active is None, 'recording a login transition'
            auth=label=='写评价'
            if not auth:
                returned=True
                if changing=='login':
                    events.append(dict(path='/v1/login',method='POST',status=200,auth=False))
        if label in ('低分','近期'):
            assert not auth and active is not None
            active.append(label)
            if changing!='stuck':
                order=label
            if changing!='stale':
                events.append(dict(path=path+('-other' if changing=='target' else ''),
                                   method='PUT' if changing=='write' else 'GET',
                                   status=200,auth=changing=='auth'))

    ui=Mock(serial='no-device',nodes=nodes,field=Mock(side_effect=BeforeTyping))
    with ExitStack() as stack:
        for source in {j,module}:
            stack.enter_context(patch.multiple(source,Recording=recording,tap=tap,requests=events,
                                                see=Mock(),find=Mock(),launch=Mock()))
        stack.enter_context(patch.multiple(welcome,frame=Mock(return_value=b'frame'),
                                           visible_pair=Mock(return_value=changing!='unstable')))
        try:
            if offer:
                stack.enter_context(patch.multiple(module,identity=Mock(return_value={'meals':[]}),
                                    open_offer=Mock(),sign_in=Mock(),rank_oracle=Mock()))
                api=Mock(call=Mock(return_value={'mine':None}))
                module.guest_star(Mock(),ui,None,api,None,None)
            else:
                with patch.object(j,'enter'):
                    j.guest(ui,None,path,'other')
        except BeforeTyping:
            assert auth and returned and active is None
            return clips['offer-star-cancel' if offer else 'store-cancel-login']
    raise AssertionError('missing second login')


class PlaceReviewsJourney(unittest.TestCase):
    def test_cancel_is_an_anonymous_public_round_trip_on_video(self):
        trace=cancel_trace(j)
        self.assertIn('shot:returned',trace)
        self.assertEqual([v for v in trace if not v.startswith('shot:')],['低分','近期'])
        for fault in ('before','after','member','login','write','stale','target','auth','stuck'):
            with self.subTest(fault=fault),self.assertRaises(AssertionError):
                cancel_trace(j,fault)
        for fault in ('form','unstable'):
            with self.subTest(fault=fault),self.assertRaises(j.Blocked):
                cancel_trace(j,fault)

    def test_unchanged_member_page_sort_requires_new_authenticated_read(self):
        path='/v2/reviews/place/twin'
        row=dict(path=path,method='GET',status=200,auth=True)
        ui=Mock()
        ui.nodes.return_value=[dict(index=0,parent=-1,text='低分',clickable='true',
                                    enabled='true',selected='true')]
        for change in ({},{'auth':False},{'status':403},{'method':'DELETE'},{'path':path+'2'}):
            events=[row]
            def tap(*args):
                events.append(dict(row,**change))
            with self.subTest(change=change),patch.multiple(j,tap=tap,see=Mock(),requests=events):
                if change:
                    with self.assertRaises(AssertionError):
                        j.sort_read(ui,path,'低分',(1,),member=True)
                else:
                    j.sort_read(ui,path,'低分',(1,),member=True)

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
