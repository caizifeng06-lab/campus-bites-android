"""Targeted guards for home_journal_expiry. No AVD, ADB, app build or external service."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import client_lab
import home_journal_expiry as h
from lab import Blocked, create_tls


class HomeJournalExpiryTests(unittest.TestCase):
    def test_refresh_finds_offscreen_home_link_and_requires_a_fresh_response(self):
        ui=Mock()
        ui.tap.side_effect=TimeoutError('refresh below first screen')
        calls=[dict(path='/v2/bootstrap',status=200)]
        def found(client,text):
            self.assertIs(client,ui)
            self.assertEqual(text,'刷新')
            calls.append(dict(path='/v2/bootstrap',status=200))
        with patch.object(h,'requests',calls),patch.object(h,'findtap',side_effect=found) as touch, \
                patch.object(h,'settled') as ready:
            self.assertEqual(h.refresh(ui),1)
            touch.assert_called_once()
            ready.assert_called_once_with(ui)

    def test_grant_boundary_and_corrupt_restore_no_resurrection(self):
        with TemporaryDirectory() as tmp, patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,clock):
            api=h.m.Api(db,url,client_lab.CERT)
            photo,baseline=h.prepare(api)
            clock.return_value=photo['validUntil']-1
            h.contract(api,photo,baseline,True)
            clock.return_value+=1
            h.contract(api,photo,baseline,False)
            h.broken_restore(api,photo)
            h.contract(api,photo,baseline,False)
            with self.assertRaises(AssertionError):
                h.broken_restore(api,photo)

    def test_views_reject_missing_price_stale_credit_and_wrong_state(self):
        for journal,labels,fallback in [
                (False,['午餐吃什么？','牛肉炒河粉','就吃这个',h.LOCATION.replace('·演示','（演示）'),'¥9'],'面食 · 类别示意'),
                (True,['近 7 天 · 1 餐','牛肉炒河粉','2026-12-21 · 午餐 · 推荐',
                       h.LOCATION+' · 单份','¥9'],'暂无可用图片')]:
            rows=[{'text':label,'content-desc':''} for label in labels]
            live={'text':'本店实拍','content-desc':h.LABEL}
            missing={'text':'' if journal else fallback,'content-desc':fallback if journal else ''}
            h.check(rows+[live],journal,True)
            h.check(rows+[missing],journal,False)
            for invalid in (rows[:-1]+[missing],rows+[live,missing],rows+[live],rows):
                with self.assertRaises(AssertionError):
                    h.check(invalid,journal,False)
            with self.assertRaises(AssertionError):
                h.check(rows+[missing],journal,True)

    def test_response_or_one_device_does_not_prove_idle_expiry(self):
        wait=dict(path='/v2/me',method='GET',status=0,auth=True)
        h.blocked([wait,wait])
        for events in ([wait],[wait,dict(wait,status=200)],[wait,dict(wait,auth=False)],
                       [wait,wait,dict(wait,path='/v2/bootstrap')]):
            with self.assertRaises(AssertionError):
                h.blocked(events)

    def test_interruption_releases_proxy_and_clock(self):
        clock=Mock(return_value=h.m.NOON)
        proxy=Mock(inject=None)
        held=[]
        def interrupt(ui):
            held.append(proxy.inject)
            raise RuntimeError('interrupted')
        with patch.object(h,'refresh',side_effect=interrupt),self.assertRaisesRegex(RuntimeError,'interrupted'):
            h.observe(None,None,None,None,None,{'validUntil':h.m.NOON+90},None,proxy,clock,{})
        self.assertTrue(held[0].release.is_set())
        self.assertIsNone(proxy.inject)
        self.assertIsNone(clock.side_effect)
        self.assertEqual(clock(),h.m.NOON+90)

    def test_refuse_existing_or_in_tree_evidence_before_checking_apk(self):
        with TemporaryDirectory() as tmp,patch.object(h,'check_apk') as check:
            for path in (Path(tmp),h.ROOT/'unused-private'):
                with self.assertRaises(Blocked):
                    h.run(path)
            check.assert_not_called()
