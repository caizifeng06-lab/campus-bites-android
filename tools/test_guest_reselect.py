"""US27. A changed price at login must leave the same student able to reconsider."""
import unittest
from unittest.mock import Mock, patch

import entry_ui as entry


class ChangedOffer(unittest.TestCase):
    def exercise(self, *, detail='¥11 · 份', confirm='¥11 · 份 · 供应',
                 account_writes=False, cached=False):
        name=entry.FIXTURE[0][0]
        ui=Mock()
        calls=[]
        ui.nodes.side_effect=lambda:[{'text':s,'content-desc':'','password':'false'}
                                     for s in ('一食堂 · 03 号窗口', name,
                                               confirm if ui.screen=='mark' else detail)]
        ui.screen='search'
        def tap(_ui,target):
            if target==name:
                ui.screen='detail'
                if not cached:
                    calls.append(dict(method='GET',path='/v2/offers/'+entry.OFFER_IDS[name],
                                      auth=True,status=200))
            elif target=='收藏':
                ui.screen='mark'
            elif target=='取消':
                ui.screen='detail'
                if account_writes:
                    calls.append(dict(method='POST',path='/v2/me/marks',auth=True,status=200))
            else:
                self.fail('unexpected action')
        with patch.object(entry,'findtap',tap),patch.object(entry,'requests',calls), \
                patch.object(entry,'rendered_shot') as shot,patch.object(entry,'_favorites',return_value=[]):
            entry.reselect(ui,None,name,{'oldCents':1000,'newCents':1100,'offer':entry.OFFER_IDS[name]},0)
            self.assertEqual(ui.screen,'detail')
            self.assertEqual([c.args[1] for c in shot.call_args_list],
                             ['guest-updated-detail','guest-recheck-cancelled'])

    def test_fresh_price_then_cancel(self):
        self.exercise()

    def test_stale_or_missing_target_blocks_evidence(self):
        for override in (dict(detail='¥10 · 份'),dict(confirm='¥10 · 份 · 供应'),
                         dict(account_writes=True),dict(cached=True)):
            with self.subTest(override=override),self.assertRaises(AssertionError):
                self.exercise(**override)
