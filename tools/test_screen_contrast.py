import hashlib
import tempfile
import unittest
from pathlib import Path

import screen_contrast as probe


class ScreenContrastTest(unittest.TestCase):
    def test_relative_luminance(self):
        self.assertAlmostEqual(probe.luma((255,255,255)),1)
        self.assertAlmostEqual(probe.luma((255,0,0)),.2126)
        self.assertAlmostEqual(probe.luma((128,128,128)),.21586,places=4)

    def test_both_polarities_and_low_contrast(self):
        white, red = (255,255,255), (182,54,44)
        for paper, ink in [(white,red),(red,white)]:
            self.assertGreater(probe.sample([(950,paper),(50,ink)]),4.5)
        self.assertLess(probe.sample([(950,white),(50,(145,145,145))]),4.5)

    def test_background_and_sparse_noise_cannot_pass(self):
        self.assertEqual(probe.sample([(1000,(255,255,255))]),1)
        self.assertEqual(probe.sample([(998,(255,255,255)),(2,(0,0,0))]),1)
        with self.assertRaises(ValueError):
            probe.sample([(30,(i,i,i)) for i in range(10)])

    def test_must_see_primary_action_at_default_size(self):
        first = {'visibleText':[{'label':'¥10','rect':[0,0,50,50]}]}
        with self.assertRaises(ValueError):
            probe.regions(first,1.0)

    def test_two_pixel_sliver_is_never_readable(self):
        self.assertEqual(probe.reason([60,1422,546,1424],320,1.0),'short-or-clipped')
        self.assertEqual(probe.reason([0,0,400,58],320,2.8),'low-contrast')
        self.assertEqual(probe.reason([0,0,400,58],320,5.2),'sampled')

    def test_after_scroll_requires_both_actions(self):
        text=[{'label':'就吃这个','rect':[0,0,150,40]}]
        with self.assertRaises(ValueError):
            probe.regions({'visibleText':text},2,action=True)
        text.append({'label':'换一道','rect':[200,0,350,40]})
        self.assertEqual(set(probe.regions({'visibleText':text},2,action=True)),
                         {'primary','secondary'})

    def test_only_files_from_original_capture(self):
        with tempfile.TemporaryDirectory() as root:
            f = Path(root)/'base.png'
            f.write_bytes(b'abc')
            sha=hashlib.sha256(b'abc').hexdigest()
            self.assertEqual(probe.checked(Path(root),f.name,sha),f)
            f.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                probe.checked(Path(root),f.name,sha)
            with self.assertRaises(ValueError):
                probe.checked(Path(root),'../base.png',sha)

    def test_ignore_second_dish_and_reject_shrunken_content(self):
        first={'visibleText':[{'label':s,'rect':[1,1,80,40]}
                              for s in ('¥9','其他选择','一食堂 · 03 号窗口')]}
        with self.assertRaises(ValueError):
            probe.regions(first,2)
        with self.assertRaises(ValueError):
            probe.match_display({'width':640,'height':1688,'dpi':320,'font_scale':1.0},
                                {'width':640,'height':1688,'dpi':160,'font_scale':1.0})

    def test_clipped_and_empty_boxes_are_rejected(self):
        for r in [[1,1,1,50],[-1,1,10,30],[1,0,20,20],[10,2,40,51]]:
            with self.assertRaises(ValueError):
                probe.validate_box(r,[0,1,40,50])
