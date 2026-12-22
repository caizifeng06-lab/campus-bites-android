"""Device-free diagnostics for the PREF/SWAP UI journey."""
from contextlib import closing
import gzip
import json
import unittest
from unittest.mock import Mock, patch

import choices_ui as app
import choice_journey as capture
from client_lab import database, server
from lab import PRIMARY
from test_ranking import FIXTURE, SCOPE, uid
import ranking


def node(i, text, box, clickable=False):
    return dict(index=i,parent=-1,text=text,bounds=str(box),clickable=str(clickable).lower(),
                enabled='true',**{'content-desc':''})


class Choices(unittest.TestCase):
    def test_partial_apply_at_navigation_edge_is_not_a_valid_tap(self):
        for bottom in (2790,2900):
            btn = node(0,'',(63,2710,1377,bottom),True)
            label = node(1,'应用条件',(616,2761,824,min(2836,bottom))) | dict(parent=0)
            ui = Mock()
            ui.nodes.return_value=[btn,label]
            journey=app.Journey(ui,None)
            journey.screen=PRIMARY
            with patch.object(app,'findtap') as tap:
                if bottom==2790:
                    with self.assertRaisesRegex(AssertionError,'clipped'):
                        journey.tap('应用条件')
                    tap.assert_not_called()
                else:
                    journey.tap('应用条件')
                    tap.assert_called_once_with(ui,'应用条件')

    def test_first_card_needs_matching_visible_price_and_hit_area(self):
        nodes = [node(0,FIXTURE[0][0],(100,900,400,980)),node(1,'¥10',(1120,900,1320,980)),
                 node(2,'就吃这个',(80,1350,710,1525),True),node(3,'换一道',(730,1350,1360,1525),True),
                 node(4,FIXTURE[2][0],(100,1910,520,1990)),node(5,'¥12',(1120,1910,1320,1990))]
        self.assertEqual(app.primary_card(nodes,1,PRIMARY)['price'],'¥10')
        for index,bad in [(0,dict(text=FIXTURE[2][0])),(1,dict(text='¥12')),
                          (1,dict(bounds='[1120,1910][1320,1990]')),(2,dict(enabled='false')),
                          (2,dict(bounds='[80,1350][710,1480]')),(3,dict(bounds='[680,1350][1360,1525]'))]:
            broken = list(nodes)
            broken[index] = nodes[index] | bad
            with self.assertRaises(AssertionError):
                app.primary_card(broken,1,PRIMARY)

    def test_observer_preserves_wire_and_reads_short_reason(self):
        j = app.Journey(None,None)
        with database('fixed') as (db,_), closing(server.connect(db)) as c:
            data = ranking.select(c,dict(profile={'likes':['少油']},history=[],meals=[],favorites=[],blocked=[]),SCOPE)
        raw = json.dumps(data | dict(secret='never-capture-this')).encode()
        for payload in (raw,gzip.compress(raw)):
            env = dict(PATH_INFO='/v2/selection')
            self.assertEqual(b''.join(j.observe(lambda *_: iter([payload]),env,None)),payload)
            event = j.events[-1]
            self.assertNotIn('never-capture-this',repr(event))
            self.assertEqual(event['ids'],[uid(n) for n in (4,2,1)])
            self.assertIn('偏好少油',event['first']['shortReason'])
            self.assertIn('口味档案 · 偏好少油 +3 分',app.reason_lines(event))
            self.assertIn('去掉这项会排第 3',app.reason_lines(event))
            event['first']['factors'][0]['withoutRank']=1
            with self.assertRaises(AssertionError):
                app.reason_lines(event)

    def test_single_batch_exhausted_and_budget_preview_with_real_ranker(self):
        with database('fixed') as (db,_), closing(server.connect(db)) as c:
            def rank(**patch):
                return ranking.select(c,None,SCOPE|patch)
            def ids(result):
                return [item['id'] for item in result['items']]
            seen = ids(rank())[:1]
            first = rank(action='batch', seen=seen)
            self.assertEqual(ids(first),[uid(n) for n in (3,4,2)])
            seen += ids(first)
            batch = rank(action='batch',seen=seen)
            self.assertEqual(ids(batch),[uid(5)])
            full = rank(action='batch',seen=seen+ids(batch))
            self.assertEqual(full['state'],'exhausted')
            self.assertEqual(full['effective']['skipped'],[])
            scope = dict(light=True,exclude=['花生'],skipped=[uid(1)])
            trial = rank(**scope,budget=12)
            self.assertEqual(trial['suggestion']['budget'],14)
            self.assertEqual(trial['effective']['budget'],12)
            self.assertEqual(ids(rank(**scope,budget=14)),[uid(2)])
            self.assertEqual(ids(rank(**scope,budget=12)),[])

    def test_light_trial_retains_avoidance_and_sorted_effective_union(self):
        with database('fixed') as (db,_), closing(server.connect(db)) as c:
            conditions = SCOPE | dict(light=True,exclude=['花生','海鲜'],skipped=[uid(1),uid(2)],budget=15)
            result = ranking.select(c,None,conditions)
            self.assertIsNone(result['suggestion'])
            trial, = result['trials']
            self.assertEqual((trial['key'],trial['value'],trial['addedCount']),('light',False,1))
            self.assertEqual(trial['added'][0]['id'],uid(5))
            applied = ranking.select(c,None,conditions | dict(light=False))
            self.assertEqual(applied['effective']['exclude'],['花生','海鲜'])
            self.assertEqual(applied['effective']['avoids'],['海鲜','花生'])
            self.assertEqual([x['id'] for x in applied['items']],[uid(5)])

    def test_recorder_rejects_repo_or_daily_device_before_install(self):
        with patch.object(capture,'adb') as adb, patch.object(capture,'devices') as devices:
            with self.assertRaises(capture.Blocked):
                capture.run(capture.ROOT/'build'/'choice-dev')
            with self.assertRaises(capture.Blocked):
                capture.run_case('emulator-5580','daily',None,'PREF','unused')
            adb.assert_not_called()
            devices.assert_not_called()

    def test_capture_stops_for_each_login_even_when_failed(self):
        calls = []
        class Capture:
            def __init__(self,name):
                self.name=name
            def __enter__(self):
                calls.append('start')
                return self
            def __exit__(self,*_):
                calls.append('stop')
        proxy=Mock(inject=None)
        with patch.object(app,'launch',lambda _:calls.append('launch')), \
             patch.object(app,'login',lambda _:calls.append('login')):
            with self.assertRaisesRegex(RuntimeError,'expected'):
                with app.journey([Mock()],None,proxy,capture=Capture) as j:
                    j.restart()
                    raise RuntimeError('expected')
        self.assertIsNone(proxy.inject)
        self.assertEqual(calls,['launch','login','start','stop']*2)


if __name__=='__main__':
    unittest.main()
