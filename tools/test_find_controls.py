"""Device-free controls at the edge of Android's visible Compose viewport."""
import unittest
from unittest.mock import patch

import client_lab as lab
from device_ui import bounds
from lab import PRIMARY, Screen


def node(index,parent,rect,text='',*,click=False,enabled=True,scroll=False,role='android.view.View'):
    return {'index':index,'parent':parent,'class':role,'bounds':str(rect),'text':text,'content-desc':'','hint':'',
            'clickable':str(click).lower(),'enabled':str(enabled).lower(),'scrollable':str(scroll).lower()}


def upload(clipped=True,enabled=False,top=False):
    # R01 meal-media-upload-consent-required.png, 1440 × 3200, 560 dpi.
    upper,lower = (2702,2790) if clipped else (2230,2405)
    text = (2752,2790) if clipped else (2280,2355)
    if top:
        upper,lower = (252,340) if clipped else (684,859)
        text = (252,290) if clipped else (734,809)
    return [node(0,-1,(0,0,1440,3200)),
            node(1,0,(0,252,1440,2790),scroll=True),
            node(2,1,(63,upper,1377,lower),click=enabled,enabled=enabled,role='android.widget.Button'),
            node(3,2,(616,text[0],824,text[1]),'核对投稿')]


class Page:
    serial = 'fake-isolated'
    def __init__(self,*frames):
        self.frames = list(frames)
        self.actions = []

    def nodes(self):
        return self.frames[0]

    def wait(self,label,timeout,exact):
        for n in self.nodes():
            if n['text']==label or (not exact and label in n['text']):
                return n
        raise TimeoutError

    def swipe(self,x,y,end_x,end_y):
        l,t,r,b = bounds(self.nodes()[1])
        assert l<x<r and x==end_x and t<min(y,end_y)<max(y,end_y)<b
        self.actions.append('backward' if y<end_y else 'forward')
        if len(self.frames)>1:
            self.frames.pop(0)

    def tap_xy(self,x,y):
        self.actions.append((x,y))


class FindControlsTest(unittest.TestCase):
    def setUp(self):
        screen = patch.object(lab,'read_screen',return_value=PRIMARY,create=True)
        self.read = screen.start()
        self.addCleanup(screen.stop)
        adb = patch.object(lab,'adb',side_effect=AssertionError('no device'))
        adb.start()
        self.addCleanup(adb.stop)

    def test_disabled_guard_still_gets_a_real_tap_after_scrolling(self):
        ui = Page(upload(),upload(False))
        found = lab.findtap(ui,'核对投稿')
        self.assertEqual(bounds(found),(616,2280,824,2355))
        self.assertEqual(ui.actions,['forward',(720,2317)])

    def test_enabled_button_clipped_above_scrolls_back(self):
        ui = Page(upload(True,True,True),upload(False,True,True))
        lab.findtap(ui,'核对投',False)
        self.assertEqual(ui.actions,['backward',(720,771)])

    def test_label_visible_but_hot_area_below_48dp(self):
        clipped = upload(enabled=True)
        clipped[2]['bounds'] = '(63,2630,1377,2790)'
        clipped[3]['bounds'] = '(616,2680,824,2755)'
        ui = Page(clipped,upload(False,True))
        lab.findtap(ui,'核对投稿')
        self.assertEqual(ui.actions,['forward',(720,2317)])

    def test_does_not_tap_when_scrolling_cannot_reveal_button(self):
        ui = Page(upload())
        with self.assertRaises(AssertionError):
            lab.findtap(ui,'核对投稿',scrolls=3)
        self.assertEqual(ui.actions,['forward'])

    def test_disabled_button_also_recovers_if_scroll_marker_missing(self):
        frames = [upload(),upload(False)]
        for frame in frames:
            frame[1]['scrollable']='false'
        ui = Page(*frames)
        lab.findtap(ui,'核对投稿')
        self.assertEqual(ui.actions,['forward',(720,2317)])

    def test_remeasure_instead_of_tapping_a_moving_label(self):
        ui = Page(upload(False),upload(False,top=True))
        original = ui.wait
        def moving(*args):
            row = original(*args)
            if len(ui.frames)>1:
                ui.frames.pop(0)
            return row
        ui.wait = moving
        lab.findtap(ui,'核对投稿')
        self.assertEqual(ui.actions,[(720,771)])

    def test_clipped_control_in_one_pane_scrolls_only_that_pane(self):
        frames = [upload(True,True),upload(False,True)]
        for frame in frames:
            frame[1]['bounds']='(20,252,540,2790)'
            def narrow(row,left,right):
                _,top,_,bottom = bounds(row)
                row['bounds']=str((left,top,right,bottom))
            narrow(frame[2],48,512)
            narrow(frame[3],176,384)
        ui = Page(*frames)
        lab.findtap(ui,'核对投稿')
        self.assertEqual(ui.actions,['forward',(280,2317)])

    def test_full_edge_button_respects_current_density(self):
        self.read.return_value = Screen()
        ui = Page([node(0,-1,(0,0,780,1688)),node(1,0,(0,110,780,1460),scroll=True),
                   node(2,1,(36,1364,744,1460),click=True),node(3,2,(324,1391,456,1433),'核对投稿')])
        lab.findtap(ui,'核对投稿')
        self.assertEqual(ui.actions,[(390,1412)])

    def test_regular_actions_and_read_only_lookup_do_not_scroll(self):
        ui = Page(upload(False,True))
        lab.findtap(ui,'核对投稿')
        self.assertEqual(ui.actions,[(720,2317)])
        ui = Page(upload())
        self.assertEqual(bounds(lab.find(ui,'核对投稿')),(616,2752,824,2790))
        self.assertEqual(ui.actions,[])
        self.read.assert_not_called()


if __name__=='__main__':
    unittest.main()
