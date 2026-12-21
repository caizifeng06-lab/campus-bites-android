"""US12 isolated service, UI oracle and read-only invariants. No AVD required."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import client_lab
from lab import create_tls
import unittest
from urllib.parse import urlencode

import compare_journey as j
from client_lab import NOON


class CompareJourneyTest(unittest.TestCase):
    def test_offscreen_and_wrong_column_never_selected(self):
        def cell(text,box):
            return dict(text=text,bounds=box)
        nodes=[cell('选这道','[100,150][280,230]'),cell('选这道','[870,130][1040,139]'),
               cell('复制菜名','[899,99][1100,180]')]
        self.assertIsNone(j.column(nodes,'选这道',1))
        self.assertEqual(j.column(nodes,'选这道',0),(190,190))
        self.assertEqual(j.column(nodes,'复制菜名',1),(999,139))
        self.assertIsNone(j.column(nodes*2,'选这道',0))

    def test_zero_meals_does_not_hide_wrong_history_or_clipboard_write(self):
        before=dict(revision=0,history=[],meals=[],blocked=[])
        after=dict(before,revision=1,history=[dict(chosen='a',ids=['a'])])
        j.assert_cancelled(before,after,'a')
        for changed in (dict(after,blocked=['a']),dict(after,history=[]),dict(after,revision=2),
                        dict(after,meals=[dict(name='a')]),dict(after,history=[dict(chosen='b',ids=['a'])])):
            with self.assertRaises(AssertionError):
                j.assert_cancelled(before,changed,'a')
        self.assertFalse(j.pasted([dict(text='炸酱面',editable='false')],'炸酱面'))
        self.assertFalse(j.pasted([dict(text='炸酱面 ¥11.5',editable='true')],'炸酱面'))
        self.assertTrue(j.pasted([dict(text='炸酱面',editable='true')],'炸酱面'))

    def test_demo_reasons_differences_and_isolation(self):
        # No APK build or device certificate should be needed for this isolated test.
        with TemporaryDirectory() as folder, patch.object(client_lab, 'CERT', create_tls(Path(folder))), \
                j.sandbox([],catalog='demo') as (db,url,proxy,clock):
            j.setup_profile(db)
            initial=deepcopy(j.identity(db,j.USER))
            report=j.preflight(db)
            self.assertEqual(report['deltaCents'],[-100,100,0,None,None])
            self.assertEqual(report['top'],['牛肉炒河粉','清汤抄手','西红柿炒蛋'])
            self.assertNotIn('香菇滑鸡饭',report['top'])
            self.assertEqual(j.identity(db,j.USER),initial)
            with closing(j.server.connect(db)) as c:
                row=j.offer(c,'三丝汤面')
                scope=j.context(c)
                for kind,changes,why in [
                    ('place',{'place':'别处'},'地点不符'),
                    ('skip',{'skipped':[row['id']]},'本餐已跳过'),
                    ('budget',{'budget':10},'超预算'),
                    ('ingredients',{'exclude':['鸡蛋']},'忌口冲突或配料未知')]:
                    with self.subTest(kind=kind):
                        status=j.inspect(c,None,scope|changes,[row])[0]
                        self.assertFalse(status['matches'])
                        self.assertEqual(status['matchReason'],why)
                stale=dict(row,revision=row['revision']+1)
                with self.assertRaises(j.api.Problem) as err:
                    j.inspect(c,None,scope,[stale])
                self.assertEqual(err.exception.status,409)
                with self.assertRaises(j.api.Problem) as err:
                    j.inspect(c,None,scope,[row,row])
                self.assertEqual(err.exception.status,400)
                self.assertEqual(j.inspect(c,None,scope|dict(light=True),[j.offer(c,'地三鲜')])[0]['matchReason'],
                                 '不符合清淡要求')
                blocked=dict(initial,blocked=[row['id']])
                self.assertEqual(j.inspect(c,blocked,scope,[row])[0]['matchReason'],'已避雷')
                yesterday=dict(initial,meals=[dict(day='2026-12-20',offer=row['id'],name=row['name'])])
                self.assertEqual(j.inspect(c,yesterday,scope|dict(yesterday=True),[row])[0]['matchReason'],
                                 '昨天已吃过')
                self.assertEqual(j.identity(db,j.USER),initial)
                # First expired second at exactly 15:00: references are still
                # visible but no longer evidence for a current price difference.
                self.assertEqual(row['expiresAt'],NOON+10800)
                pair=urlencode(dict(scope,left=row['id'],right=j.dish('炸酱面').uid))
                clock.return_value=row['expiresAt']-1
                self.assertEqual(j.api.read(c,'/v2/compare',pair)['differenceCents'],-100)
                clock.return_value=row['expiresAt']
                expired=j.api.read(c,'/v2/compare',pair)
                self.assertIsNone(expired['differenceCents'])
                self.assertTrue(all(r['supplyState']=='expired' for r in expired['items']))
                self.assertFalse(any(r['matches'] for r in j.inspect(c,initial,scope,expired['items'])))


if __name__=='__main__':
    unittest.main()
