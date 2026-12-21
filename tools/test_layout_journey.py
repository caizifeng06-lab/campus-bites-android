"""Offline only. No device or Gradle commands."""
import unittest
from unittest.mock import Mock, patch

import layout_journey as lj
from lab import PRIMARY, Blocked, Screen


def node(i, text, box, parent=-1, desc="", click=False):
    return {"index": i, "text": text, "parent": parent, "content-desc": desc,
            "clickable": str(click).lower(), "enabled": "true", "bounds": str(box)}


class LayoutChecks(unittest.TestCase):
    def setUp(self):
        self.serial="emulator-5582"
        self.owner="CB050_5582_1234abcd"
        self.rows=[node(0,"",(0,100,1440,3100)),
                   node(1,"",(50,450,1390,1200),0,"同款参考 · 署名 · 许可"),
                   node(2,"同款参考",(55,1150,160,1199),0),
                   node(3,"牛肉炒河粉",(50,1220,480,1290),0),
                   node(4,"¥9",(520,1220,630,1290),0),
                   node(5,"",(50,2000,860,2175),0,click=True),
                   node(6,"就吃这个",(240,2035,600,2110),5)]

    def test_matrix(self):
        self.assertEqual(len(set(lj.SCREENS)),15)
        for screen in [PRIMARY, Screen(1080,2400,480), Screen(640,1688,320), Screen(), Screen(1200,1688,320)]:
            self.assertEqual([s.font_scale for s in lj.SCREENS if s.width==screen.width],[1.0,1.3,2.0])

    def test_click_parent_and_hero_ratio(self):
        view=lj.measure(self.rows,PRIMARY,[0,100,1440,3100])
        self.assertTrue(view["actionVisible"])
        self.assertEqual(view["actionHeightDp"],50)
        self.assertEqual(view["heroFraction"],.25)
        self.assertFalse(view["overlaps"])

    def test_no_image_label_does_not_count_as_hero(self):
        self.rows.pop(1)
        self.assertIsNone(lj.measure(self.rows,PRIMARY,[0,100,1440,3100])["heroFraction"])

    def test_clipping_and_text_overlap(self):
        self.rows[4]["bounds"]=str((411,1220,511,1280))
        view=lj.measure(self.rows,PRIMARY,[0,100,1440,2100])
        self.assertFalse(view["actionVisible"])
        self.assertEqual(len(view["overlaps"]),1)

    @patch.object(lj,"launch")
    @patch.object(lj,"settled")
    @patch.object(lj,"requests",[])
    @patch.object(lj.time,"sleep")
    def test_failed_focus_preserves_tap_and_observation(self,_sleep,_settled,_launch):
        ui=Mock(actions={})
        ui.nodes.return_value=self.rows+[node(i,label,(80,400,800,600),0,click=True)
                                      for i,label in enumerate(("取消选定","刷新","调整条件"),7)]
        ui.focus.return_value=False
        def tap(*args,**kwargs):
            ui.actions["tap"]=ui.actions.get("tap",0)+1
        ui.tap.side_effect=tap
        ui.tap_xy.side_effect=tap
        rec=Mock(info={"screens":[{"content_px":[0,100,1440,3100]}]})
        row=dict(findings=[],review=[])
        lj.home(ui,rec,PRIMARY,"demo",row)
        self.assertEqual(row["selectionTaps"],1)
        self.assertEqual(len(row["findings"]),2)
        self.assertIn("FOCUS",row["findings"][1])
        self.assertFalse(row["focus"])
        self.assertEqual(row["step"],"complete")

    @patch.object(lj,"adb")
    @patch.object(lj,"avd_name")
    def test_reject_wrong_avd_without_mutation(self, avd, adb):
        avd.return_value="CB050_5582_99999999"
        for args in [(self.serial,self.owner),("emulator-5580",self.owner),(self.serial,"Campus_API_35")]:
            with self.assertRaises(Blocked):
                lj.guard(*args)
        adb.assert_not_called()

    @patch.object(lj,"read_screen",return_value=PRIMARY)
    @patch.object(lj,"adb")
    @patch.object(lj,"avd_name")
    def test_restore_on_failure_and_preserve_existing_override(self,avd,adb,_read):
        avd.return_value=self.owner
        adb.side_effect=lambda *args: {"size":"Physical size: 1440x3200","density":"Physical density: 320\nOverride density: 560"}.get(args[-1],"")
        with self.assertRaises(TimeoutError):
            with lj.restore(self.serial,self.owner):
                raise TimeoutError()
        adb.assert_any_call(self.serial,"shell","wm","size","reset")
        adb.assert_any_call(self.serial,"shell","wm","density","560")
        adb.assert_any_call(self.serial,"shell","settings","put","system","font_scale","1.0")

    @patch.object(lj,"read_screen",return_value=PRIMARY)
    @patch.object(lj,"adb",return_value="")
    @patch.object(lj,"avd_name")
    def test_reused_port_is_not_restored(self,avd,adb,_read):
        avd.return_value=self.owner
        with self.assertRaises(Blocked):
            with lj.restore(self.serial,self.owner):
                adb.reset_mock()
                avd.return_value="CB050_5582_99999999"
        adb.assert_not_called()


if __name__=="__main__":
    unittest.main()
