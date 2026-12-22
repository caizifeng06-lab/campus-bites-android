"""Offline only. No device or Gradle commands."""
import unittest
from unittest.mock import Mock, patch

import layout_journey as lj
from lab import PRIMARY, Blocked, Screen


def node(i, text, box, parent=-1, desc="", click=False):
    return {"index": i, "text": text, "parent": parent, "content-desc": desc,
            "clickable": str(click).lower(), "enabled": "true", "bounds": str(box)}


class LayoutChecks(unittest.TestCase):
    def test_returning_to_filters_does_not_guarantee_the_badge_is_visible(self):
        ui=Mock()
        near=[node(0,"调整条件",(24,100,192,168))]
        badge=node(1,lj.a11y_choice.BADGE,(36,300,1040,375))
        ui.nodes.side_effect=[near,near+[badge]]
        lj.restore_heading(ui)
        ui.scroll.assert_called_once_with(True)
        ui.nodes.side_effect=None
        ui.nodes.return_value=near
        with self.assertRaises(AssertionError):
            lj.restore_heading(ui)

    def test_failure_location_does_not_export_text_or_stack_paths(self):
        import a11y_choice as choice
        hidden="synthetic-sensitive-sample"
        try:
            choice.home([{"text":hidden}],["unavailable"])
        except AssertionError as failure:
            row=lj.failure_location(failure)
        else:
            self.fail("invalid guest home was accepted")
        self.assertEqual([entry["module"] for entry in row],["a11y_choice"])
        self.assertEqual(set(row[0]),{"module","line"})
        self.assertGreater(row[0]["line"],0)
        self.assertNotIn(hidden,str(row))
        self.assertNotIn("a11y_choice.py",str(row))
        self.assertEqual(lj.failure_location(AssertionError(hidden)),[])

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

    def test_selection_heading_is_exact_for_each_actual_width_and_font(self):
        for screen in lj.SCREENS:
            with self.subTest(screen=screen):
                compact=screen.font_scale==2 or (screen.font_scale==1.3 and screen.width==640)
                wanted='已选' if compact else '这餐选好了'
                ui=Mock()
                def strict(label,timeout,exact):
                    if label!=wanted or not exact:
                        raise TimeoutError('expected '+wanted)
                ui.wait.side_effect=strict
                lj.selected_header(ui,screen)
                ui.wait.assert_called_once_with(wanted,timeout=10,exact=True)

    def test_matrix(self):
        self.assertEqual(len(set(lj.SCREENS)),15)
        for screen in [PRIMARY, Screen(1080,2400,480), Screen(640,1688,320), Screen(), Screen(1200,1688,320)]:
            self.assertEqual([s.font_scale for s in lj.SCREENS if s.width==screen.width],[1.0,1.3,2.0])

    def test_only_three_wide_demo_frames(self):
        self.assertEqual([s.font_scale for s in lj.SCREENS if lj.wide_store(s,'demo')],[1.0,1.3,2.0])
        self.assertFalse(any(lj.wide_store(s,'fixed') for s in lj.SCREENS))

    @staticmethod
    def panels(left=0,right=0):
        return [dict(node(0,"",(210,175,610,295)),editable="true"),
                dict(node(1,"",(665,245,1180,365)),editable="true"),
                node(2,"校内食堂",(220,320-left,410,420-left),click=True),
                node(3,"周边商家",(420,320-left,603,420-left),click=True),
                node(4,"",(670,80,766,176),desc="返回发现",click=True),
                node(5,"评店铺",(665,490-right,855,590-right),click=True),
                node(6,"牛肉炒河粉",(710,980-right,1160,1060-right)),
                node(7,"进店",(230,900-left,600,1080-left),click=True),
                node(8,lj.MAIN,(780,70,1170,200))]

    def test_side_by_side_scrolled_text_and_targets(self):
        screen=Screen(1200,1688,320,2.0)
        panels=lj.split_view(self.panels(),screen,[0,50,1200,1650])
        self.assertEqual(panels['findings'],[])
        self.assertEqual(panels['targets']['返回发现']['heightDp'],48)
        self.assertLess(panels['left'][2],panels['right'][0])
        for index,box in ((1,(520,245,1180,365)),(4,(670,80,740,150)),(4,(670,15,766,111)),
                          (0,(205,190,610,258)),(5,(200,550,500,650))):
            sample=self.panels()
            sample[index]['bounds']=str(box)
            with self.subTest(index=index,box=box):
                self.assertTrue(lj.split_view(sample,screen,[0,50,1200,1650])['findings'])
        self.assertTrue(lj.split_view(self.panels()[1:],screen,[0,50,1200,1650])['findings'])

    @patch.object(lj,"settled")
    @patch.object(lj.time,"sleep")
    def test_discovery_store_independent_scroll_and_real_return(self,_sleep,_settled):
        screen=Screen(1200,1688,320,1.3)
        for coupled in (False,True):
            taps=[]
            offsets=[0,0]
            ui=Mock(actions={})
            home=[node(0,"发现",(20,320,180,490),click=True)]
            directory=[dict(node(0,"",(220,160,1170,284)),editable="true"),
                       node(1,"进店",(235,490,1160,1100),click=True),
                       node(2,lj.MAIN,(250,500,850,595),1),
                       node(3,"周边商家",(420,315,606,420),click=True)]
            def nodes():
                if not taps:
                    return home
                if len(taps)==2:
                    return self.panels(*offsets)
                return directory
            def swipe(x,y,end_x,end_y):
                self.assertEqual(x,end_x)
                offsets[0 if x<640 else 1]=0 if y<end_y else 110
                if coupled:
                    offsets[0]=offsets[1]
            ui.nodes.side_effect=nodes
            ui.swipe.side_effect=swipe
            ui.tap_xy.side_effect=lambda x,y:taps.append((x,y))
            rec=Mock(info={'screens':[{'content_px':[0,50,1200,1650]}]})
            row=dict(findings=[],review=[])
            lj.store_walk(ui,rec,screen,row)
            self.assertEqual(len(taps),3)
            self.assertGreater(taps[-1][0],640)
            self.assertTrue(row['store']['returned'])
            self.assertGreaterEqual(rec.shot.call_count,5)
            self.assertEqual(bool(row['findings']),coupled)
            self.assertEqual(row['store']['scroll']['right']['otherStable'],not coupled)
            self.assertTrue(row['store']['scroll']['left']['restored'])

    def test_split_targets_use_clickable_parent_of_icon(self):
        nodes=self.panels()
        nodes[4]=node(4,"",(690,100,730,140),9,desc="返回发现")
        nodes.append(node(9,"",(665,70,761,166),click=True))
        report=lj.split_view(nodes,Screen(1200,1688,320),[0,50,1200,1650])
        self.assertEqual(report['targets']['返回发现']['widthDp'],48)
        self.assertFalse(report['findings'])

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
                                      for i,label in enumerate(("取消选定","刷新","调整条件","吃过了，记一餐"),7)]
        ui.wait.return_value={"bounds":"[80,400][800,600]"}
        ui.nodes.return_value.append(node(90,lj.a11y_choice.BADGE,(50,180,900,240)))
        for view in ui.nodes.return_value:
            view["class"]="android.view.View"
        ui.focus.return_value=False
        def tap(*args,**kwargs):
            ui.actions["tap"]=ui.actions.get("tap",0)+1
        ui.tap.side_effect=tap
        ui.tap_xy.side_effect=tap
        rec=Mock(info={"screens":[{"content_px":[0,100,1440,3100]}]})
        row=dict(findings=[],review=[])
        with patch.object(lj.a11y_choice,"check",return_value={"restored": True}) as check:
            lj.home(ui,rec,PRIMARY,"demo",row)
            check.assert_called_once_with(ui,rec,PRIMARY,"demo")
        self.assertEqual(row["a11yChoice"],{"restored":True})
        self.assertEqual(row["selectionTaps"],1)
        self.assertTrue(row["actionFrame"]["actionVisible"])
        self.assertIsNot(row["actionFrame"],row["first"])
        self.assertEqual(row["chosenHeading"],"这餐选好了")
        ui.wait.assert_any_call("本餐已选",.45,True)
        ui.wait.assert_any_call("尚未记餐，吃过后再确认。",.45,True)
        rec.shot.assert_any_call("not-recorded")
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
