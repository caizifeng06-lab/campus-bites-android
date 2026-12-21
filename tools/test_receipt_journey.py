"""US08 device-free tests of receipt, privacy, idempotence and fault assertions."""
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4
import unittest

import receipt_journey as flow
from client_lab import database, server, PASSWORD
import ledger
import public_api


def event(path,method='POST',status=200,auth=True):
    return dict(path=path,method=method,status=status,auth=auth)


class ReceiptTests(unittest.TestCase):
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
