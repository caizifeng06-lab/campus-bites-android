"""No device, network, or spoken output. Exercise the accessibility RPC contract."""
from dataclasses import asdict
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from device_ui import UI
from lab import PRIMARY, Screen
import a11y_choice as choice


def post(path='/v2/selection',auth=False):
    return dict(path=path,method='POST',auth=auth,status=200)


class Page:
    def __init__(self,mode):
        self.expected = (['番茄滑蛋饭','¥10','一食堂 · 03 号窗口','5 道中价格最低 · 比预算少 5 元']
                         if mode=='fixed' else
                         ['牛肉炒河粉','¥9','南区二楼餐厅·演示 · 03 面档','23 道中价格最低 · 比预算少 6 元'])
        self.expected.append('就吃这个')
        self.ui = UI.__new__(UI)
        self.ui.serial = 'emulator-5582'
        self.ui.avd = 'CB050_5582_12345678'
        self.ui.actions = {'tap':1}
        self.ui._rpc = self.rpc
        self.frames = []
        self.rec = SimpleNamespace(ui=self.ui,serial=self.ui.serial,owner=self.ui.avd,shot=self.frames.append,
                                   info=dict(display=dict(asdict(PRIMARY),content_px=[0,84,1440,3032])))
        self.active = self.selected = self.swap = False
        self.focused = self.refuse = None
        self.bad = {}
        self.calls = []
        self.events = [post()]

    def nodes(self):
        labels = ['隔离演示 · 2026-12-21 午餐 · 非实际在售']
        if self.selected:
            labels += ['这餐选好了','取消选定',*self.expected[:3],'本餐已选','尚未记餐，吃过后再确认。','吃过了，记一餐']
        else:
            labels += ['本餐条件','15 元 · 默认预算',*self.expected,'换一道']
        if self.swap:
            labels[3],labels[4] = labels[4],labels[3]
        return [{'class':'android.view.View','text':label,'content-desc':'','hint':'','index':i,'password':'false',
                 'enabled':'true','editable':'false','bounds':'[63,1000][650,1175]'}
                for i,label in enumerate(labels)]

    def rpc(self,op,**args):
        self.calls.append(op)
        if op=='nodes':
            return self.nodes()
        if op=='reading':
            self.active = args['enabled']
            return True
        if not self.active:
            raise AssertionError('accessibility session required')
        label = args['label']
        if op=='readFocus':
            self.focused = label
            button = label in ('就吃这个','取消选定')
            assert args['button']==button
            response = dict(label=label,source='text',focused=True,enabled=True,owner='parent' if button else 'self',
                            clickable=button,action=button,bounds='[63,1000][650,1175]',important=True)
            response.update(self.bad.get(label,{}))
            return response
        if op=='readClick':
            assert self.focused==label
            if self.refuse==label:
                return False
            if label=='就吃这个':
                choice.requests.extend(self.events)
                self.selected = True
            elif label=='取消选定':
                self.selected = False
            else:
                raise AssertionError('unexpected action')
            return True
        raise AssertionError('No touch, field, focus fallback, or back RPC allowed')


class ChoiceAccessibilityTest(unittest.TestCase):
    def execute(self,page,mode='demo',screen=PRIMARY):
        with patch.object(choice,'requests',[post()]):
            return choice.check(page.ui,page.rec,screen,mode)

    def same_stall(self,*,marker=True,extra_in_hero=False):
        page=Page('demo')
        original=page.nodes
        def nodes():
            rows=original()
            if page.selected:return rows
            target=next(n for n in rows if n['text']==page.expected[2])
            if extra_in_hero:
                rows.append(dict(target,index=len(rows)))
            if marker:
                rows.append(dict(target,text='其他选择',index=len(rows),bounds='[63,2160][650,2250]'))
            rows.append(dict(target,text='清汤抄手',index=len(rows),bounds='[63,2290][650,2360]'))
            rows.append(dict(target,index=len(rows),bounds='[63,2390][650,2460]'))
            return rows
        page.nodes=nodes
        return page

    def test_same_stall_must_focus_the_first_meal_not_the_alternative(self):
        page=self.same_stall()
        report=self.execute(page)
        self.assertEqual(report['focus'][2]['bounds'],[63,1000,650,1175])
        self.assertEqual(page.calls.count('readClick'),2)

    def test_duplicate_or_misfocused_stall_cannot_pass(self):
        wrong=self.same_stall()
        wrong.bad[wrong.expected[2]]=dict(bounds='[63,2390][650,2460]')
        for page in (wrong,self.same_stall(marker=False),self.same_stall(extra_in_hero=True)):
            with self.assertRaises(AssertionError):
                self.execute(page)
            self.assertNotIn('readClick',page.calls)

    def test_confirm_cancel_and_restore_both_catalogs(self):
        for mode in ('fixed','demo'):
            with self.subTest(mode=mode):
                page = Page(mode)
                report = self.execute(page,mode)
                self.assertEqual(report['focusOrder'],page.expected+['取消选定'])
                self.assertEqual(len(set(report['treeOrder'])),5)
                self.assertTrue(report['restored'])
                self.assertEqual(report['guestPrivateWrites'],0)
                self.assertFalse(report['talkBackVoiceTested'])
                self.assertFalse(page.active or page.selected)
                self.assertEqual(page.ui.actions['tap'],1)
                self.assertEqual(page.calls.count('readClick'),2)
                self.assertIn('a11y-chosen',page.frames)
                self.assertIn('a11y-restored',page.frames)
                self.assertNotIn(page.ui.avd,repr(report))
                self.assertNotIn(page.ui.serial,repr(report))

    def test_label_must_match_its_actual_focus_and_active_button(self):
        for index,bad in ((0,dict(label='wrong')), (1,dict(focused=False)), (2,dict(owner='parent')),
                          (3,dict(source='hint')), (3,dict(important=False)),
                          (4,dict(enabled=False)), (4,dict(clickable=False)),
                          (4,dict(action=False)), (4,dict(bounds='[70,2752][530,2790]'))):
            with self.subTest(bad=bad):
                page = Page('demo')
                page.bad[page.expected[index]] = bad
                with self.assertRaises(AssertionError):
                    self.execute(page)
                self.assertFalse(page.active)
                self.assertNotIn('readClick',page.calls)

    def test_reversed_tree_order_or_wrong_fixture_is_not_a_pass(self):
        for swap in (True,False):
            page = Page('demo' if swap else 'fixed')
            page.swap = swap
            with self.assertRaises(AssertionError):
                self.execute(page)
            self.assertNotIn('readClick',page.calls)
            self.assertFalse(page.active)

    def test_failed_click_is_not_replaced_by_touch_or_retry(self):
        for count,label in enumerate(('就吃这个','取消选定'),1):
            page = Page('demo')
            page.refuse = label
            with self.assertRaises(AssertionError):
                self.execute(page)
            self.assertFalse(page.active)
            self.assertEqual(page.calls.count('readClick'),count)
            self.assertNotIn('gesture',page.calls)

    def test_wrong_reads_or_guest_mutations_fail(self):
        for events in ([],[post(),post()],[post(auth=True)],[post(),post('/v2/me/history')],
                       [post(),post('/v2/me/meals',True)],[post() | dict(status=409)]):
            page = Page('demo')
            page.events = events
            with self.assertRaises(AssertionError):
                self.execute(page)
            self.assertFalse(page.active)

    def test_unmanaged_or_non_primary_device_is_rejected_before_any_rpc(self):
        page = Page('demo')
        with self.assertRaises(AssertionError):
            self.execute(page,screen=Screen())
        page.ui.serial=page.rec.serial='emulator-5580'
        with self.assertRaises(AssertionError):
            self.execute(page)
        self.assertEqual(page.calls,[])

    def test_driver_restores_mode_on_capture_error(self):
        page = Page('demo')
        def fail(name):
            raise OSError('capture failed')
        page.rec.shot = fail
        with self.assertRaises(OSError):
            self.execute(page)
        self.assertFalse(page.active)
        self.assertEqual(page.calls[-1],'reading')

    def test_private_gateway_or_wrong_owner_stops_before_focus(self):
        page = Page('demo')
        with patch.object(choice,'requests',[post(),post('/v2/me/history',True)]):
            with self.assertRaises(AssertionError):
                choice.check(page.ui,page.rec,PRIMARY,'demo')
        page.rec.owner='wrong'
        with self.assertRaises(AssertionError):
            self.execute(page)
        self.assertEqual(page.calls,[])

    def test_no_gesture_or_ui_input_can_be_counted_as_accessibility(self):
        page = Page('demo')
        def touch(name):
            page.ui.actions['tap'] += 1
        page.rec.shot = touch
        with self.assertRaises(AssertionError):
            self.execute(page)
        self.assertFalse(page.active)


if __name__=='__main__':
    unittest.main()
