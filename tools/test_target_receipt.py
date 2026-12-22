"""Offline assertions for the extra US04-02 review and single-tap receipt."""
from contextlib import closing
import unittest
from unittest.mock import Mock,patch

import target_receipt as t


def nodes():
    rows=[]
    def add(label,rect,**kw):
        row=dict(index=len(rows),parent=-1,text=label,bounds=rect,clickable='true',
                 enabled='true',**{'content-desc':''})
        row.update(kw)
        rows.append(row)
    for i,name in enumerate(t.TABS):
        add(name,f'[{12+i*154},1450][{154+i*154},1570]')
    add(t.EDIT,'[36,1300][308,1410]')
    add(t.SAVE,'[332,1300][604,1410]')
    add(t.LAST,'[38,1100][602,1210]',clickable='false')
    return rows


def event(path):
    return dict(method='POST',path=path,auth=True,status=200)


class TargetReceipt(unittest.TestCase):
    def test_large_budget_is_two_lines_in_the_same_condition_block(self):
        labels=['本餐条件','12 元','仅本餐','调整条件','清淡 · 本餐避花生']
        t.assert_conditions([{'text':label} for label in labels])
        for wrong in ('15 元','默认预算','清淡'):
            altered=labels.copy()
            altered[{'15 元':1,'默认预算':2,'清淡':4}[wrong]]=wrong
            with self.assertRaises(AssertionError):
                t.assert_conditions([{'text':label} for label in altered])

    def test_middle_swipe_avoids_sticky_apply_control(self):
        ui=Mock()
        ui.nodes.return_value=[{'bounds':'[0,0][640,1688]'},
                              {'bounds':'[0,184][640,1110]','scrollable':'true'}]
        t.TrialUI.scroll(ui)
        x,y,u,v=ui.swipe.call_args.args
        self.assertTrue(0<x==u<640 and 184<v<y<1110)

    def test_current_tab_has_bounds_even_without_click(self):
        rows=nodes()
        rows[0].update(clickable='false',selected='true',focusable='true')
        self.assertEqual(t.controls(rows,[0,48,640,1592],True)['save'],(332,1300,604,1410))

    def test_both_full_actions_and_last_notice_clear_bottom_navigation(self):
        viewport=[0,50,640,1592]
        self.assertEqual(t.controls(nodes(),viewport,True)['save'],(332,1300,604,1410))
        for i,change in [(4,dict(text='')),(4,dict(enabled='false')),
                         (5,dict(bounds='[332,1387][604,1450]')),
                         (5,dict(bounds='[332,1359][604,1470]')),
                         (4,dict(bounds='[36,1300][324,1410]')),
                         (6,dict(bounds='[38,1190][602,1312]'))]:
            rows=nodes()
            rows[i].update(change)
            with self.subTest(index=i,change=change),self.assertRaises(AssertionError):
                t.controls(rows,viewport,True)
        with self.assertRaises(AssertionError):
            t.controls(nodes(),[0,50,640,1350],True)

    def test_double_click_is_one_committed_meal_and_zero_hidden_previews(self):
        a=t.receipt
        meal=dict(id='1',day=a.SCOPE['day'],period='午餐',offer=a.TARGET,name=a.NAME,
                  priceCents=1000,spec='份',source='推荐',rating='喜欢',note='太油',action='以后少油',comment='')
        before=dict(revision=1,meals=[],profile={},history=[{}])
        saved=dict(before,revision=2,meals=[meal])
        events=[event(a.MEALS)]
        t.saved_once(before,saved,events,'key',2)
        for change in (dict(meals=[meal,meal]),dict(profile={'avoids':['花生']}),
                       dict(meals=[dict(meal,action='')]),dict(revision=3)):
            with self.assertRaises(AssertionError):
                t.saved_once(before,dict(saved,**change),events,'key',2)
        for bad in ([],events*2,[event('/v2/preview')]+events):
            with self.assertRaises(AssertionError):
                t.saved_once(before,saved,bad,'key',2)
        with self.assertRaises(AssertionError):
            t.saved_once(before,saved,events,'key',1)

    def test_direct_branch_blocks_preview_even_before_quick_tap(self):
        direct=[event(t.receipt.HISTORY),event(t.receipt.MEALS)]
        t.quick_wire(direct)
        for bad in ([event('/v2/preview')]+direct,direct*2,direct[:-1]):
            with self.assertRaises(AssertionError):
                t.quick_wire(bad)

    def test_double_hold_releases_on_failure(self):
        proxy=Mock(inject=None)
        ui=Mock()
        ui.tap_xy.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            t.repeat_tap(ui,proxy,(36,1300,308,1410))
        self.assertIsNone(proxy.inject)

    def test_double_physical_tap_during_single_inflight_write(self):
        hook=Mock(timeout=False)
        proxy=Mock(inject=None)
        points=[]
        ui=Mock()
        rows=nodes()
        for idx in (4,5):
            rows[idx]['enabled']='false'
        ui.nodes.return_value=rows
        def tap(x,y):
            self.assertIs(proxy.inject,hook)
            self.assertFalse(hook.release.set.called)
            points.append((x,y))
        ui.tap_xy.side_effect=tap
        with patch.object(t.receipt,'Delivery',return_value=hook):
            t.repeat_tap(ui,proxy,(332,1300,604,1410))
        self.assertEqual(points,[(468,1355)]*2)
        hook.release.set.assert_called_once()
        self.assertIsNone(proxy.inject)

    def test_trial_swipe_stays_in_body_and_out_of_the_footer(self):
        ui=Mock()
        boxes=t.controls(nodes(),[0,50,640,1592],False)
        t.scroll_body(ui,boxes)
        x,low,r,high=ui.swipe.call_args.args
        self.assertTrue(0<x==r<640 and 150<high<low<boxes['save'][1])

    def test_original_seven_dishes_have_the_expected_preview(self):
        from client_lab import database,server,PASSWORD
        import ranking
        with database('fixed') as (db,_),closing(server.connect(db)) as conn:
            with conn:
                server.create_user(conn,t.receipt.A,PASSWORD)
            state=t.receipt.identity(db,t.receipt.A)
            query=dict(t.receipt.SCOPE,budget=12,light=True,exclude=['花生'])
            rank=ranking.select(conn,state,query)
            ctx=dict(query,revision=rank['items'][0]['revision'],
                     **{k:rank[k] for k in ('catalog_version','media_version','config_version')})
            for keep,want in ((True,t.KEPT),(False,t.RELEASED)):
                result=ranking.preview(conn,state,dict(offer=t.receipt.TARGET,context=ctx,keep=keep,
                                       action='以后少油',note='太油',rating='喜欢'))
                for k in ('before','after'):
                    self.assertEqual(result[k]['items'][0]['name'],t.receipt.NAME)
                self.assertEqual(result['next']['items'][0]['name'],want)
            self.assertEqual(state,t.receipt.identity(db,t.receipt.A))


if __name__=='__main__':
    unittest.main()
