"""US08 device-free tests of receipt, privacy, idempotence and fault assertions."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4
import unittest

import receipt_journey as flow
import client_lab
from lab import create_tls
from place_reviews_journey import Probe
from client_lab import database, server, PASSWORD
import ledger
import public_api


def event(path,method='POST',status=200,auth=True):
    return dict(path=path,method=method,status=status,auth=auth)


class ReceiptTests(unittest.TestCase):
    def test_history_race_reprice_and_remove(self):
        self.exercise_selection('price')

    def test_history_race_only_remove(self):
        self.exercise_selection('photo')

    def exercise_selection(self, mode):
        # Use the real loopback TLS server, ledger and moderation routes. UI
        # snapshots below only exercise the oracle, never stand in for the APK.
        with TemporaryDirectory() as tmp, patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,_):
            api = Probe(url,client_lab.CERT)
            hook = flow.SelectionRace(db,mode)
            original = api.call(flow.A,flow.SELECT,'POST',flow.SCOPE)
            item = original['items'][0]
            self.assertEqual(item['id'],hook.item['id'])
            self.assertEqual(item['media']['offerId'],item['id'])
            account = api.call(flow.A,'/v2/me')
            self.assertEqual(len(account['meals']),1)
            witness = api.call(flow.B,'/v2/me')
            context = dict(flow.SCOPE,revision=item['revision'],
                           **{k:original[k] for k in ('catalog_version','config_version','media_version')})
            data = dict(chosen=item['id'],ids=[r['id'] for r in original['items']],
                        day=context['day'],period=context['period'],context=context)
            payload = dict(requestId=uuid4().hex,base=account['revision'],data=data)
            proxy.inject = hook
            try:
                # Failed writes must not fire the moderator.
                api.call(flow.A,flow.HISTORY,'POST',dict(payload,base=0),code=409)
                self.assertFalse(hook.changed.is_set())
                start = len(client_lab.requests)
                confirm = api.call(flow.A,flow.SELECT,'POST',dict(context,action='confirm',offer=item['id']))
                self.assertEqual(confirm['items'][0]['media'],item['media'])
                saved = api.call(flow.A,flow.HISTORY,'POST',payload)
                self.assertTrue(hook.changed.is_set())
                self.assertEqual(saved['result']['chosen'],item['id'])
                fresh = api.call(flow.A,'/v2/me')
                cfg = api.call(None,'/v2/bootstrap?campus=%E7%B2%A4%E6%B5%B7')
                ranked = api.call(flow.A,flow.SELECT,'POST',flow.SCOPE)
            finally:
                proxy.inject = None
            events = client_lab.requests[start:]
            self.assertEqual(account['meals'],fresh['meals'])
            self.assertEqual(len(fresh['history']),1)
            self.assertEqual(witness['meals'],api.call(flow.B,'/v2/me')['meals'])
            self.assertGreater(fresh['media_version'],original['media_version'])
            self.assertEqual(cfg['media_version'],fresh['media_version'])
            self.assertEqual(ranked['items'][0]['id'],item['id'])
            self.assertIsNone(ranked['items'][0]['media'])
            self.assertEqual(ranked['items'][0]['priceCents'],800 if mode=='price' else 900)
            def nodes(*labels):
                return [{'text':s,'content-desc':''} for s in ('牛肉炒河粉','南区二楼餐厅·演示 · 03 面档',*labels)]
            valid = nodes('面食 · 类别示意',*(
                ('本餐条件','就吃这个','¥8','菜品已变更，¥9 → ¥8，请重新选择') if mode=='price' else
                ('本餐已选','¥9',flow.QUICK,flow.PREVIEW)))
            result = hook.check(events,valid)
            self.assertEqual(result['historyWrites'],1)
            self.assertEqual(result['staleFetches'],0)
            for secret in (flow.A,flow.B,payload['requestId'],account['uid'],item['id'],item['media']['url']):
                self.assertNotIn(secret,repr(result))
            for stale in (nodes('本餐已选','¥9',flow.QUICK,flow.PREVIEW,'同款参考'),
                          valid+[{'text':'','content-desc':hook.credit}],
                          valid[0:2]+valid[3:],valid[:-1]):
                with self.assertRaises(AssertionError):
                    hook.check(events,stale)
            for extra in (event(flow.MEALS),event(flow.HISTORY),event('/v2/preview')):
                with self.assertRaises(AssertionError):
                    hook.check(events+[extra],valid)
            for bad in (events[1:],events[:2]+events[3:],events[::-1]):
                with self.assertRaises(AssertionError):
                    hook.check(bad,valid)
            for variant in item['media']['variants']:
                path = variant['url']
                self.assertEqual(api.call(None,path,code=404)['error'],'image_unavailable')
                for status in (200,404):
                    with self.assertRaises(AssertionError):
                        hook.check(events+[event(path,'GET',status,False)],valid)

    def test_reject_preview_duplicate_or_other_writes(self):
        write = event(flow.MEALS)
        for extra in (write,event('/v2/preview'),event('/v2/selection'),event('/v2/me/marks'),event('/v2/me/history')):
            with self.assertRaises(AssertionError):
                flow.wire([extra,write],'private','normal')
        for invalid in [[],[event(flow.MEALS,status=401)],[event(flow.MEALS,auth=False)]]:
            with self.assertRaises(AssertionError):
                flow.wire(invalid,'private','normal')
        self.assertNotIn('private',repr(flow.wire([write],'private','normal')))

    def test_receipt_lookup_is_same_id_in_correct_order(self):
        write = event(flow.MEALS)
        path = flow.RECEIPTS+'hidden'
        lookup = event(path,'GET',200)
        missing = event(path,'GET',404)
        for mode,rows in [('lost',[write,lookup]),('offline',[missing,write])]:
            self.assertNotIn('hidden',repr(flow.wire(rows,'hidden',mode)))
            for bad in (rows[::-1],[write]):
                with self.assertRaises(AssertionError):
                    flow.wire(bad,'hidden',mode)
            with self.assertRaises(AssertionError):
                flow.wire(rows,'different',mode)

    def test_loss_happens_only_after_service_commit_and_does_not_consume_other_reads(self):
        states = []
        def service(env,start):
            states.append(env['PATH_INFO'])
            return [b'wire']
        hook = flow.Delivery('lost')
        for path in ['/v2/me','/v1/login',flow.RECEIPTS+'key']:
            self.assertEqual(hook(service,dict(PATH_INFO=path),None),[b'wire'])
        self.assertFalse(hook.committed.is_set())
        self.assertEqual(hook(service,dict(PATH_INFO=flow.MEALS),None),[b'{'])
        self.assertTrue(hook.committed.is_set())
        self.assertEqual(states[-1],flow.MEALS)
        self.assertEqual(hook(service,dict(PATH_INFO=flow.MEALS),None),[b'wire'])

    def test_receipt_requires_real_values_and_stable_ledger(self):
        with database('fixed') as (db,_),closing(server.connect(db)) as c:
            with c:
                server.create_user(c,flow.A,PASSWORD)
            owner = c.execute('SELECT uid FROM users WHERE name=?',(flow.A,)).fetchone()[0]
            key = uuid4().hex
            _,meta = public_api.context(c,flow.SCOPE['campus'])
            row = public_api.detail(c,**flow.SCOPE,uid=flow.TARGET)
            context = dict(flow.SCOPE,revision=row['revision'],**{k:meta[k] for k in public_api.PINS})
            data = dict(offer=flow.TARGET,context=context)
            before = ledger.state(c,owner)
            with c:
                result = ledger.mutate(c,owner,'meals',dict(requestId=key,base=0,data=data))
            after = ledger.state(c,owner)
            self.assertEqual(flow.receipt_key(db,flow.A,result['revision']),key)
            flow.one_added(before,after)
            for change in ({'rating':'喜欢'},{'offer':''},{'priceCents':1010},{'source':'手填'}):
                with self.assertRaises(AssertionError):
                    flow.one_added(before,dict(after,meals=[after['meals'][0]|change]))
            with self.assertRaises(AssertionError):
                flow.one_added(before,dict(after,favorites=[flow.TARGET]))
            with c:
                ledger.mutate(c,owner,'undo',dict(requestId=uuid4().hex,base=1,data=dict(target=key)))
            flow.undone(before,ledger.state(c,owner))

    def test_existing_pasted_meal_survives_quick_save_and_undo(self):
        with database('fixed') as (db,_),closing(server.connect(db)) as c:
            with c:
                server.create_user(c,flow.B,PASSWORD)
            owner = c.execute('SELECT uid FROM users WHERE name=?',(flow.B,)).fetchone()[0]
            def apply(resource,data):
                with c:
                    return ledger.mutate(c,owner,resource,dict(requestId=uuid4().hex,
                                         base=ledger.revision(c,owner),data=data))
            apply('meals',dict(source='粘贴',name=flow.PASTE,day=flow.SCOPE['day'],period='午餐'))
            before = ledger.state(c,owner)
            self.assertEqual(before['meals'][0]['source'],'粘贴')
            _,meta = public_api.context(c,flow.SCOPE['campus'])
            offer = public_api.detail(c,**flow.SCOPE,uid=flow.TARGET)
            ctx = dict(flow.SCOPE,revision=offer['revision'],**{k:meta[k] for k in public_api.PINS})
            result = apply('meals',dict(offer=flow.TARGET,context=ctx))
            flow.one_added(before,ledger.state(c,owner))
            apply('undo',dict(target=result['requestId']))
            flow.undone(before,ledger.state(c,owner))

    def test_private_directory_only(self):
        with patch.object(flow,'devices') as devices, patch.object(flow,'adb') as adb:
            with self.assertRaises(flow.Blocked):
                flow.run(Path(flow.ROOT)/'build'/'receipt-evidence')
            devices.assert_not_called()
            adb.assert_not_called()

    def test_unstable_or_disabled_quick_action_cannot_pass(self):
        ui = Mock()
        ui.nodes.return_value = []
        with self.assertRaises(AssertionError):
            flow.quick_center(ui)
        ui.tap_xy.assert_not_called()


if __name__=='__main__':
    unittest.main()
