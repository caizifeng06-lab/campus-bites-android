"""Offline geometry and data guards for the two accessibility probes."""
import struct
import unittest
from contextlib import closing

import target_adapt as a


def nodes(width,checked=False):
    rows=[]
    def add(label,x,y,right,bottom,**kw):
        row=dict(index=len(rows),parent=-1,text=label,**{'content-desc':''},clickable='true',
                 enabled='true',bounds=f'[{x},{y}][{right},{bottom}]')
        row.update(kw)
        rows.append(row)
        return row
    rail=width==1200
    for i,label in enumerate(a.TABS):
        if rail:
            add(label,16,160+140*i,176,272+140*i)
        else:
            add(label,16+154*i,1460,160+154*i,1572)
    left=220 if rail else 32
    add(a.EXIT,left,1290,width-32,1390)
    add('',left,200,width-32,1420,scrollable='true',clickable='false')
    add('',left,540,width-32,820,checked=str(checked).lower(),parent=5)
    add(a.TEXT,left+60,556,width-40,810,parent=6,clickable='false')
    add('',left,850,width-32,956,parent=5,enabled=str(checked).lower(),
        clickable=str(checked).lower(),**{'class':'android.widget.Button'})
    add(a.REVIEW,left+40,876,width-80,920,parent=8,clickable='false')
    return rows


class TargetAdapt(unittest.TestCase):
    def test_swipe_starts_inside_body_above_exit_gap(self):
        from unittest.mock import Mock
        ui=Mock()
        a.scroll_compare(ui,(32,1280,608,1408),[0,48,640,1592])
        x,low,x2,high=ui.swipe.call_args.args
        self.assertTrue(32<x==x2<608 and 160<high<low<1264)

    def test_current_tab_is_selected_and_focusable_but_has_no_navigation_action(self):
        for screen in a.SCREENS:
            viewport=[0,48,screen.width,1592]
            rows=nodes(screen.width)
            rows[1].update(clickable='false',selected='true',focusable='true')
            self.assertEqual(a.exit_rect(rows,screen,viewport)[3],1390)
            for change in (dict(enabled='false'),dict(selected='false'),
                           dict(focusable='false'),dict(bounds='[20,1400][60,1412]')):
                damaged=[dict(n) for n in rows]
                damaged[1].update(change)
                with self.assertRaises(AssertionError):
                    a.exit_rect(damaged,screen,viewport)

    def test_synthetic_pair_and_unillustrated_photo_target(self):
        import compare_journey as pair
        from demo_catalog import database
        from client_lab import server
        with database('demo') as (db,_),closing(server.connect(db)) as conn:
            left,right,delta,_,_=a.PAIRS[0]
            one,two=(pair.offer(conn,label) for label in (left,right))
            self.assertTrue(one['windowId'] and one['windowId']==two['windowId'])
            self.assertEqual(one['spec'],two['spec'])
            self.assertEqual(one['priceCents']-two['priceCents'],delta)
            self.assertEqual(delta,-100)
            dish,=[d for d in a.media.DISHES if d.place==a.media.WEST and d.name=='宫保鸡丁']
            target=pair.api.detail(conn,**a.media.NOON_SCOPE,uid=dish.uid)
            self.assertIsNone(target['media'])

    def test_wide_picker_accepts_only_complete_test_card_in_system_picker(self):
        focus='mCurrentFocus=Window{0123 u0 com.android.providers.media.module/.PhotoPickerActivity}'
        for count in (5,6,7):
            width=1200
            step=(width//count-8)//4
            size=step*4
            colors=[bytes.fromhex(c+'ff')*step for c in '91335B 273570 5584AF E87A35 F1EFE7 F5BD32'.split()]
            pixels=b''.join((b''.join((colors[j:]+colors[:j])[:4])+bytes(4*(width-size)))*step
                            for j in range(4))
            head=struct.pack('<IIII',width,size,1,0)
            raw=head+pixels
            x,y=a.extra_picker(focus,raw)
            self.assertTrue(0<x<size and 0<y<size)
            self.assertIsNone(a.extra_picker('private',raw))
            self.assertIsNone(a.extra_picker(focus,head+bytes(len(pixels))))
            self.assertIsNone(a.extra_picker(focus,raw[:-1]))

    def test_bottom_and_rail_are_distinct_and_protect_exit(self):
        self.assertEqual([(s.width,s.height,s.dpi,s.font_scale) for s in a.SCREENS],
                         [(640,1688,320,2.0),(1200,1688,320,2.0)])
        for screen in a.SCREENS:
            rows=nodes(screen.width)
            viewport=[0,50,screen.width,1592]
            rect=a.exit_rect(rows,screen,viewport)
            self.assertEqual(rect[-1],1390)
            for bad in ('[010,1400][610,1500]','[230,1200][601,1260]','[230,1495][601,1599]'):
                rows[4]['bounds']=bad
                with self.subTest(width=screen.width,bounds=bad),self.assertRaises(AssertionError):
                    a.exit_rect(rows,screen,viewport)
            with self.assertRaises(AssertionError):
                a.exit_rect(nodes(screen.width)[1:],screen,viewport)
            with self.assertRaises(AssertionError):
                a.exit_rect(nodes(screen.width),screen,[0,50,screen.width,1389])

    def test_clipped_or_covered_consent_and_wrong_check_state_fail(self):
        for screen in a.SCREENS:
            viewport=[0,50,screen.width,1592]
            for checked in (False,True):
                rows=nodes(screen.width,checked)
                boxes=a.consent_rects(rows,screen,viewport,checked)
                self.assertEqual(boxes['toggle'][1],540)
                self.assertEqual(boxes['review'][1],850)
                with self.assertRaises(AssertionError):
                    a.consent_rects(rows,screen,viewport,not checked)
            for index,change in ((7,dict(text=a.TEXT[:-6])),(7,dict(bounds='[295,555][590,892]')),
                                 (6,dict(bounds='[260,200][601,815]')),
                                 (6,dict(bounds='[260,730][601,813]')),
                                 (8,dict(bounds='[260,800][601,955]')),
                                 (8,dict(enabled='true',clickable='true')),
                                 (8,dict(bounds='[260,1350][601,1480]'))):
                rows=nodes(screen.width)
                rows[index].update(change)
                with self.subTest(index=index,change=change),self.assertRaises(AssertionError):
                    a.consent_rects(rows,screen,viewport,False)

    def test_scroll_must_move_content_and_pin_exit(self):
        rect=(40,1200,600,1300)
        a.check_motion(1,3,rect,rect,False)
        for args in ((1,1,rect,rect,False),(1,2,rect,rect,True),
                     (1,2,rect,(40,1190,600,1290),False)):
            with self.assertRaises(AssertionError):
                a.check_motion(*args)

    def test_preview_and_cancel_are_read_only(self):
        events=[dict(method='GET',path='/v2/compare',status=200),
                dict(method='POST',path='/v2/selection/inspect',status=200)]
        a.read_only(events)
        for path in ('/v2/media-changes','/v2/me/meals','/v1/login','/v2/me/history'):
            with self.assertRaises(AssertionError):
                a.read_only(events+[dict(method='POST',path=path,status=200)])
        with self.assertRaises(AssertionError):
            a.read_only([dict(method='GET',path='/v2/compare',status=409)])

    def test_existing_output_blocked_before_install(self):
        with self.assertRaises(a.Blocked):
            a.run(a.ROOT)


if __name__=='__main__':
    unittest.main()
