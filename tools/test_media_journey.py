"""Prerequisites for the real US30 Android picker journey. No device required."""
import base64
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import client_lab
from lab import create_tls
import media_journey as m


class MediaJourneyTests(unittest.TestCase):
    def test_consent_cannot_be_clipped_hidden_or_prechecked(self):
        label="我确认无私人信息，同意将照片与署名交给食间审核，通过后公开展示一年，可撤回。"
        checkbox=dict(index=0,parent=-1,text=label,clickable='true',enabled='true',
                      checked='false',bounds='[63,2415][1377,2632]')
        review=dict(index=1,parent=-1,text='核对投稿',bounds='[607,2695][831,2770]')
        self.assertTrue(m.consent_visible([checkbox,review],False))
        for change in (dict(bounds='[63,2590][1377,2632]'),dict(checked='true'),dict(enabled='false'),
                       dict(bounds='[63,2590][1377,2815]'),dict(text=label[:14])):
            with self.assertRaises(AssertionError):
                m.consent_visible([{**checkbox,**change},review],False)
        with self.assertRaises(AssertionError):
            m.consent_visible([checkbox,checkbox,review],False)
        self.assertTrue(m.consent_visible([{**checkbox,'checked':'true'},review],True))

    def test_held_read_cannot_refresh_the_screen_or_leak_the_old_asset(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from idle_expiry import Hold, counts
        marker=Event()
        def application(env,start):
            marker.set()
            return [b'{}']
        hold=Hold(None)
        hold.pause=True
        with ThreadPoolExecutor(1) as pool:
            read=pool.submit(hold,application,dict(PATH_INFO='/v2/me',REQUEST_METHOD='GET'),None)
            try:
                self.assertTrue(hold.waiting.wait(1))
                self.assertFalse(read.done())
                self.assertFalse(marker.is_set())
            finally:
                hold.release.set()
            self.assertEqual(read.result(),[b'{}'])
        self.assertFalse(hold.timed_out)
        def photo(uid):
            return dict(offerId=uid,variants=[dict(url='/v2/media/'+uid+'/1/'+v) for v in ('large','small')])
        one,two=photo('one'),photo('two')
        def image(row,i,status=200):
            return dict(path=row['variants'][i]['url'],method='GET',auth=False,status=status)
        before=[image(one,0),image(one,1),image(two,1)]
        after=[image(two,1)]
        self.assertEqual(counts(before,after,one,two)['expiredGets'],0)
        for stale in (image(one,0),image(one,1,404),dict(image(one,1),path='/v2/media/one/2/new')):
            with self.assertRaises(AssertionError):
                counts(before,after+[stale],one,two)
        for bad in (before[1:],before[:2],[*before,image(one,0,403)],[*before,dict(image(one,0),auth=True)]):
            with self.assertRaises(AssertionError):
                counts(bad,after,one,two)

    def test_idle_nodes_require_exact_grant_and_correct_history_peer(self):
        from idle_expiry import verify_view
        def node(text='',desc=''):
            return {'text':text,'content-desc':desc}
        live='本店实拍 · '+m.ALIAS+' · 作者授权'
        ref='同款参考 · 来源 · CC BY'
        image=[node('本店实拍'),node(desc=live)]
        detail=[node('菜品详情'),node('宫保鸡丁'),node(m.WEST.replace('·演示','（演示）')+' · 01 铁板')]
        missing=[node('饭类 · 暂无可用图片')]
        verify_view(detail+image,live,ref,False,True)
        verify_view(detail+missing,live,ref,False,False)
        for bad in (detail+[node(live)],detail+[node(desc='暂无图片')],detail+missing+image,
                    detail+missing+[node('用户自摄 · 仅授权食间展示')],
                    detail+missing+[node('补充实拍或举报错图')]):
            with self.assertRaises(AssertionError):
                verify_view(bad,live,ref,False,False)
        history=[node('推荐历史'),node('当时选定'),node('当时备选'),node('宫保鸡丁'),node('宫保鸡丁'),
                 node('同款参考'),node(desc=ref)]
        placeholder=[node(desc='暂无可用图片')]
        verify_view(history+image,live,ref,True,True)
        verify_view(history+placeholder,live,ref,True,False)
        for bad in (history[:-1]+placeholder,history,history+placeholder*2,history+image+placeholder):
            with self.assertRaises(AssertionError):
                verify_view(bad,live,ref,True,False)

    def test_automatic_read_timeout_fails_open_without_blocking_follow_up_requests(self):
        import idle_expiry as idle
        observed=[]
        def observe(app,env,start):
            observed.append(env['PATH_INFO'])
            return [b'ok']
        with patch.object(idle,'HOLD_LIMIT',0.01):
            hold=idle.Hold(observe)
            hold.pause=True
            for path in ('/v2/bootstrap','/v2/media/one/img'):
                hold(None,dict(PATH_INFO=path,REQUEST_METHOD='GET'),None)
                self.assertFalse(hold.waiting.is_set())
            hold(None,dict(PATH_INFO='/v2/me',REQUEST_METHOD='GET'),None)
            self.assertTrue(hold.timed_out)
            self.assertTrue(hold.waiting.is_set())
            hold.release.set()
            hold(None,dict(PATH_INFO='/v2/me',REQUEST_METHOD='GET'),None)
            self.assertEqual(len(hold.waits),1)
            self.assertEqual(observed,['/v2/bootstrap','/v2/media/one/img','/v2/me','/v2/me'])

    def test_idle_history_does_not_accept_swapped_namesake_thumbnails(self):
        from idle_expiry import history_cover
        rows=[{'text':'当时选定','content-desc':'','bounds':'[260,180][430,216]'},
              {'text':'当时备选','content-desc':'','bounds':'[260,450][430,486]'},
              {'text':'','content-desc':'暂无可用图片','bounds':'[20,144][104,228]'},
              {'text':'','content-desc':'同款参考 · 来源 · 许可','bounds':'[20,330][236,546]'}]
        self.assertEqual(history_cover(rows,'同款参考 · 来源 · 许可','当时备选'),(20,330,236,546))
        self.assertEqual(history_cover(rows,'暂无可用图片','当时选定'),(20,144,104,228))
        with self.assertRaises(AssertionError):
            history_cover(rows,'同款参考 · 来源 · 许可','当时选定')

    def test_idle_snapshot_failure_restores_observer_and_clock(self):
        import idle_expiry as idle
        from unittest.mock import Mock
        a,b,record,observer=Mock(),Mock(),Mock(),Mock()
        proxy=client_lab.Proxy(None)
        proxy.inject=observer
        clock=Mock(return_value=100)
        photo=dict(offerId='A',kind='本店实拍',author='测试',license='授权',validUntil=500,revision=1)
        peer=dict(photo,offerId='B',kind='同款参考',validUntil=None)
        def failure(*args):
            self.assertIsInstance(proxy.inject,idle.Hold)
            self.assertGreater(clock(),100)
            raise TimeoutError('disconnected')
        a.tap.side_effect=failure
        report={}
        with patch.object(idle,'findtap'),patch.object(idle,'find'),self.assertRaises(TimeoutError):
            idle.observe_expiry(a,b,record,record,clock,proxy,photo,peer,report)
        self.assertIs(proxy.inject,observer)
        self.assertEqual(clock(),500)
        self.assertIsNone(clock.side_effect)
        self.assertFalse(report['timedOut'])

    def test_idle_clock_and_seed_against_real_approved_grant(self):
        from test_media_changes import sample
        from uuid import uuid4
        from idle_expiry import advance, history
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,clock):
            api=m.Api(db,url,client_lab.CERT)
            with closing(m.server.connect(db)) as c:
                base=m.media.version(c)
            end=m.NOON+365*86400
            body=dict(id=str(uuid4()),offer=api.uid,operation='submit',revision=api.item['revision'],
                      reason='测试图',base=base,photo=dict(jpeg=sample(64),variants=[sample(32)],
                      kind='本店实拍',author=m.ALIAS,license='作者授权',consent=True,
                      capturedAt=m.NOON-60,validUntil=end))
            api.req(m.BASE,m.AUTHOR,body)
            api.req(m.BASE+'/'+body['id']+'/review',m.REVIEW,dict(ok=True,reason='复核'))
            photo=api.offer(api.uid)['media']
            api.show(False)
            self.assertIsNone(api.offer(api.uid)['media'])
            api.show(True)
            self.assertEqual(api.offer(api.uid)['media'],photo)
            expected=history(api)
            version=api.page()
            with patch('idle_expiry.monotonic',return_value=100.) as tick:
                deadline=advance(clock,end)
                tick.return_value=deadline-.05
                snapshot=api.req('/v2/bootstrap')
                self.assertEqual(snapshot['server_time'],end-1)
                query=m.urlencode(dict(m.NOON_SCOPE,day=snapshot['day']))
                detail=api.req('/v2/offers/'+api.uid+'?'+query)['item']
                self.assertEqual(detail['media'],photo)
                context=dict(m.NOON_SCOPE,day=snapshot['day'],action='rank')
                context.update({key:snapshot[key] for key in ('catalog_version','media_version','config_version')})
                for who in (m.AUTHOR,'studenta'):
                    selection=api.req('/v2/selection',who,context)
                    self.assertEqual(selection['items'],[])
                    self.assertEqual(selection['state'],'pending')
                matches=api.req('/v2/selection/inspect',m.AUTHOR,dict(context=context,
                        offers=[dict(id=api.uid,revision=detail['revision'])]))
                self.assertFalse(matches['items'][0]['matches'])
                menu=api.req('/v1/menus?'+query+'&limit=100')['items']
                self.assertFalse(any(row.get('expiresAt') for row in menu))
                self.assertEqual(next(row['media'] for row in menu if row['id']==api.uid),photo)
                tick.return_value=deadline
                self.assertEqual(api.req('/v2/bootstrap')['server_time'],end)
                api.gone(photo,version)
                self.assertIsNone(api.req('/v2/offers/'+api.uid+'?'+query)['item']['media'])
                self.assertEqual(api.offer(api.peer['id'])['media'],api.peer['media'])
                state=api.req('/v2/me','studenta')
                self.assertEqual(state['history'],expected)
                self.assertFalse(state['meals'])

    def test_guest_cancel_returns_to_same_offer_even_when_heading_scrolled_offscreen(self):
        from unittest.mock import Mock,call
        ui,rec=Mock(),Mock()
        ui.wait.side_effect=TimeoutError('heading outside viewport')
        with patch.object(m,'find') as find:
            m.guest_return(ui,rec,[])
            ui.back.assert_called_once()
            self.assertEqual(find.call_args_list,[call(ui,'菜品详情'),call(ui,'宫保鸡丁'),call(ui,m.WEST.replace('·演示','（演示）'),False),call(ui,'补充实拍')])
            rec.shot.assert_called_once_with('return')
            with self.assertRaises(AssertionError):
                m.guest_return(ui,rec,[{'operation':'upload'}])
            find.side_effect=AssertionError('wrong offer')
            with self.assertRaisesRegex(AssertionError,'wrong offer'):
                m.guest_return(ui,rec,[])
        rec.shot.assert_called_once()

    def test_original_fixture_and_scrub_checks(self):
        png=m.test_card()
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertIn(m.MARKER,png)
        self.assertIn(b'eXIf',png)
        self.assertGreater(len(png),1000)
        self.assertLess(len(png),16*1024*1024)
        for raw in (png,b'not a photo',b'\xff\xd8'+m.MARKER+b'\xff\xd9',bytes(1024*1024+1)):
            with self.assertRaises(AssertionError):
                m.check_jpeg(base64.b64encode(raw).decode())

    def test_never_tap_a_non_picker_or_blank_thumbnail(self):
        import struct
        raw=struct.pack('<IIII',160,160,1,0)+b''.join(
             b''.join((bytes.fromhex(c)+b'\xff')*40 for c in row)*40 for row in (
               ('91335B','273570','5584AF','E87A35'),('273570','5584AF','E87A35','F1EFE7'),
               ('5584AF','E87A35','F1EFE7','F5BD32'),('E87A35','F1EFE7','F5BD32','91335B')))
        focus='mCurrentFocus=Window{0123 u0 com.android.providers.media.module/.PhotoPickerActivity}'
        x,y=m.picker_target(focus,raw)
        self.assertTrue(0<x<160 and 0<y<160)
        self.assertIsNone(m.picker_target('invalid',raw))
        self.assertIsNone(m.picker_target(focus,raw[:16]+bytes(len(raw)-16)))

    def test_report_is_text_only_and_neither_variant_can_leak_metadata(self):
        report={'operation':'report'}
        self.assertEqual(m.inspect_upload(report),{'operation':'report','images':0})
        with self.assertRaises(AssertionError):
            m.inspect_upload(dict(report,photo={}))
        def encode(marker):
            return base64.b64encode(b'\xff\xd8'+marker+b'\xff\xd9').decode()
        photo=dict(author=m.ALIAS,kind='本店实拍',license='作者授权',consent=True)
        for marker in (b'GPS',b'Exif\0\0',b'content://',m.MARKER):
            for first,second in ((marker,b''),(b'',marker)):
                with self.subTest(marker=marker,thumbnail=bool(second)),self.assertRaises(AssertionError):
                    m.inspect_upload(dict(operation='submit',
                        photo=dict(photo,jpeg=encode(first),variants=[encode(second)])))

    def test_local_api_target_and_negative_uploads(self):
        with TemporaryDirectory() as temp:
            cert=create_tls(Path(temp))
            with patch.object(client_lab,'CERT',cert),client_lab.sandbox([],catalog='demo') as (db,url,_,clock):
                api=m.Api(db,url,cert)
                # Both the reporter and a second, unprivileged reader are needed.
                self.assertEqual(set(api.tokens),{m.AUTHOR,m.REVIEW,m.OUTSIDE,'studenta','studentb'})
                self.assertEqual(api.item['name'],api.peer['name'])
                self.assertNotEqual(api.item['placeId'],api.peer['placeId'])
                self.assertIsNone(api.item['media'])
                self.assertTrue(api.peer['media'])
                api.invalid_files()
                with closing(client_lab.server.connect(db)) as conn:
                    self.assertEqual(conn.execute('SELECT count(*) FROM media_changes').fetchone()[0],0)


if __name__=='__main__':
    unittest.main()
