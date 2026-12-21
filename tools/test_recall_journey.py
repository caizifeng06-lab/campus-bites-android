"""Loopback TLS and independent checks for #52. No device is opened here."""
from contextlib import closing, contextmanager
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import client_lab
from lab import create_tls
from place_reviews_journey import Probe
import recall_journey as j


class RecallTests(unittest.TestCase):
    def test_clip_blocks_still_video_and_missing_or_static_transition(self):
        def screen(taps,digit):
            return dict(actions=dict(tap=taps),sha256=digit*64)
        good = [screen(0,'a'),screen(1,'b')]
        with patch('pilot_journey.Recording') as recording,patch.object(j,'safe_view'), \
                patch.object(j,'ready'):
            rec = recording.return_value.__enter__.return_value
            for frames,screens in (([1],good),([9,1],good),([],good),([9],good[1:]),
                                   ([9],[screen(0,'a'),screen(0,'b')]),
                                   ([9],[screen(0,'a'),screen(1,'a')])):
                rec.info = dict(status='CAPTURED',video=[dict(frames=f) for f in frames],
                                actions=dict(tap=1),screens=screens)
                with self.subTest(frames=frames,n=len(screens)),self.assertRaises(j.Blocked):
                    with j.capture(Mock(),None,'recall-history-before','推荐历史',j.HERO):
                        pass
            rec.info.update(video=[dict(frames=9)],screens=good)
            with j.capture(Mock(),None,'recall-history-before','推荐历史',j.HERO) as active:
                self.assertIs(active,rec)

    def test_clip_must_not_start_on_account_or_during_transition(self):
        ui = Mock()
        with patch('pilot_journey.Recording') as recording,patch.object(j,'settled'), \
                patch.object(j,'frame') as frame,patch.object(j.time,'sleep'):
            for label in ('退出登录','登录食间','密码','账号'):
                ui.nodes.return_value = [dict(text=label)]
                with self.assertRaises(j.Blocked):
                    with j.capture(ui,None,'recall-other-journal',*j.HOME):
                        self.fail()
            frame.assert_not_called()
            with patch.object(j,'regions',return_value=[(0,0,100,50),(20,80,125,150)]), \
                    patch.object(j,'visible_pair',return_value=False):
                ui.nodes.return_value = [dict(text=t) for t in j.HOME]
                with self.assertRaises(j.Blocked):
                    with j.capture(ui,None,'recall-other-journal',*j.HOME):
                        self.fail()
            recording.assert_not_called()

    def test_clip_detail_reads_bound_to_item_auth_and_withdrawal(self):
        item = dict(id='chosen',media=dict(url='/main',variants=[dict(url='/small')]))
        get = dict(path='/v2/offers/chosen',method='GET',auth=False,status=200)
        inspect = dict(path='/v2/selection/inspect',method='POST',auth=True,status=200)
        j.detail_reads([get,inspect],item,False)
        j.detail_reads([get,inspect,dict(get,path='/small')],item,True)
        for events in ([get],[inspect],[inspect,get],[dict(get,path='/v2/offers/wrong'),inspect],
                       [dict(get,auth=True),inspect],[get,dict(inspect,auth=False)],
                       [get,dict(inspect,status=409)],[get,inspect,dict(get,path='/main')],
                       [get,inspect,dict(get,path='/small',status=404)],
                       [get,inspect,dict(inspect,path='/v2/me/history')]):
            with self.assertRaises(AssertionError):
                j.detail_reads(events,item,False)

    def test_clip_collection_detail_and_back_without_account_navigation(self):
        item = dict(id='chosen',media=dict(url='/main',variants=[dict(url='/small')],
                                          author='a',license='b',kind='同款参考'))
        inside,events = [],[]
        @contextmanager
        def capture(ui,out,key,*labels):
            self.assertFalse(inside)
            inside.append(key)
            yield None
            inside.pop()
        def tap(ui,*labels):
            if '我的' in labels:
                self.assertFalse(inside)
                return
            self.assertTrue(inside)
            events.extend(labels)
            if j.HERO in labels:
                j.requests.extend([dict(path='/v2/offers/chosen',method='GET',auth=False,status=200),
                                   dict(path='/v2/selection/inspect',method='POST',auth=True,status=200)])
        with patch.object(j,'capture',capture),patch.object(j,'tap',tap),patch.object(j,'requests',[]), \
                patch.object(j,'safe_view'),patch.object(j,'settled'),patch.object(j,'see'), \
                patch.object(j,'thumbnail'),patch.object(j,'shot') as shot,patch.object(j,'find'), \
                patch.object(j,'absent'):
            for history in (False,True):
                for shown in (False,True):
                    events.clear()
                    shot.reset_mock()
                    j.collection(Mock(),None,item,shown,{},history)
                    self.assertEqual(events,[j.HERO,'返回'])
                    self.assertEqual([call.args[2] for call in shot.call_args_list],
                                     ['history' if history else 'favorite','current','returned'])

    def test_clip_other_account_excludes_login_and_mine(self):
        trace = Mock(snapshots=[])
        clips,inside = {},[]
        @contextmanager
        def capture(ui,out,key,*labels):
            inside.append(key)
            clips[key] = []
            yield None
            inside.pop()
        def login(ui,who):
            self.assertEqual(who,j.B)
            self.assertFalse(inside)
            trace.snapshots.append(dict(user=who,meals=[],history=[],favorites=[],blocked=[]))
        def tap(ui,*labels):
            if inside:
                self.assertEqual(labels,('记录',))
                clips[inside[0]].append('tap')
        def shot(ui,rec,key):
            clips[inside[0]].append(key)
        with patch.object(j,'capture',capture),patch.object(j,'tap',tap),patch.object(j,'requests',[]), \
                patch.object(j,'safe_view'),patch.object(j,'settled'),patch.object(j,'see'), \
                patch.object(j,'shot',shot),patch.object(j,'login',login),patch.object(j,'absent') as absent:
            j.other_account(Mock(),None,trace,dict(media=dict(url='/main',variants=[])))
            self.assertEqual(clips,{'recall-other-journal':['home','tap','empty'],
                                    'recall-other-favorite':['empty','tap','journal'],
                                    'recall-other-history':['empty','tap','journal']})
            self.assertGreaterEqual(absent.call_count,5)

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
