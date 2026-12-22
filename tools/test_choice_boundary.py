"""Exercise the synthetic cases and safety checks without launching an AVD."""
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import choice_boundary as b
from client_lab import database, server
from test_ranking import SCOPE, uid
import ranking


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        db,_=self.enterContext(database('fixed'))
        self.db=db
        self.conn=self.enterContext(closing(server.connect(db)))
        with self.conn:
            for user in (b.A,b.B):
                server.create_user(self.conn,user,'isolated-fixture-credential')
        b.prepare(db)
        self.before=b.snapshot(db)

    def rank(self,user,**fields):
        row=ranking.select(self.conn,b._state(self.db,user),SCOPE|fields)
        return row | dict(ids=[x['id'] for x in row['items']],first=next(iter(row['items']),None))

    def test_eaten_excluded_but_not_choice_only(self):
        prior=b._state(self.db,b.A)
        self.assertEqual([m['name'] for m in prior['meals']],['番茄滑蛋饭'])
        self.assertEqual([x['chosen'] for x in prior['history']],[uid(3)])
        # No offer ID on the manual receipt. It matches yesterday by name,
        # with zero default yesterday points and no offer-specific recent penalty.
        for amount,initial,left in [(12,[1,3],[3]),(10,[1],[])]:
            with self.subTest(amount=amount):
                before=self.rank(b.A,budget=amount)
                self.assertIn('昨天吃过',before['reasons'])
                b.check(before,initial,amount)
                filtered=self.rank(b.A,budget=amount,yesterday=True)
                self.assertEqual(filtered['yesterdayRecords'],1)
                b.check(filtered,left,amount,yesterday=True)
                for bad in [dict(ids=[uid(3),uid(1)]),dict(failures={}),dict(total=3),
                            dict(effective=filtered['effective']|dict(yesterday=False))]:
                    with self.assertRaises(AssertionError):
                        b.check(filtered|bad,left,amount,yesterday=True)
                b.check(self.rank(b.A,budget=amount),initial,amount)
        self.assertEqual(self.before,b.snapshot(self.db))

    def test_real_tie_skips_then_other_window(self):
        for skips,expected in [([1],[2,7,3]),([1,2],[7,3,4]),([1,2,7],[3,4,5])]:
            result=self.rank(b.B,action='replace',previous=uid(skips[-1]),
                             skipped=[uid(i) for i in skips])
            b.check(result,expected,15,skips=skips)
            if len(skips)==1:
                a,c,other=result['items']
                self.assertEqual(a['windowId'],c['windowId'])
                self.assertEqual((a['priceCents'],c['priceCents'],other['priceCents']),(1400,1400,1200))
                self.assertLess(a['id'],c['id'])
                with self.assertRaises(AssertionError):
                    b.check(result|dict(ids=[c['id'],a['id'],other['id']]),expected,15,skips=skips)
            with self.assertRaises(AssertionError):
                b.check(result|dict(reasons=[]),expected,15,skips=skips)
        b.check(self.rank(b.A,budget=10),[1],10)
        self.assertEqual(self.before,b.snapshot(self.db))
        b._fixture(self.db,b.B,'profile',budget=18)
        self.assertNotEqual(self.before,b.snapshot(self.db))

    def test_only_authenticated_selection_and_read_requests(self):
        call=dict(path='/v2/selection',method='POST',status=200,auth=True)
        b.read_only([call,dict(call,path='/v2/bootstrap',method='GET',auth=False)])
        for change in [dict(status=409),dict(auth=False),dict(path='/v1/changes'),
                       dict(path='/v2/me/history'),dict(method='DELETE')]:
            with self.assertRaises(AssertionError):
                b.read_only([call,call|change])
        with self.assertRaises(AssertionError):
            b.read_only([])


class CaptureSafety(unittest.TestCase):
    def test_manifest_needs_same_device_segment_names_and_primary_dimensions(self):
        display=asdict(b.PRIMARY)
        shot=display|dict(file='screens/yesterday-excluded-12.png')
        data=dict(status='CAPTURED',port=5582,display=display,screens=[shot],
                  video=[dict(file='video/yesterday-001.mp4')],actions=dict(tap=3))
        b.validate_record(data,'emulator-5582','yesterday')
        for altered in [dict(port=5584),dict(status='INTERRUPTED'),dict(video=[]),dict(screens=[]),
                        dict(display=display|dict(dpi=320)),dict(screens=[shot|dict(font_scale=1.3)]),
                        dict(screens=[shot|dict(file='screens/login-password.png')]),dict(actions=dict(tap=0))]:
            with self.assertRaises(AssertionError):
                b.validate_record(data|altered,'emulator-5582','yesterday')

    def test_repriced_tie_card_needs_new_price_and_full_target(self):
        def node(index,text,box,button=False):
            return dict(index=index,parent=-1,text=text,bounds=str(box),
                        clickable=str(button).lower(),enabled='true',**{'content-desc':''})
        nodes=[node(0,'豉汁排骨饭',(110,570,500,640)),node(1,'¥14',(1030,570,1220,640)),
               node(2,'就吃这个',(102,1100,710,1280),True),node(3,'换一道',(755,1100,1285,1280),True)]
        self.assertEqual(b.primary(nodes,7)['price'],'¥14')
        for i,wrong in [(1,dict(text='¥16')),(1,dict(bounds='[1030,760][1220,800]')),
                        (2,dict(bounds='[102,1100][710,1150]'))]:
            broken=list(nodes)
            broken[i]=nodes[i]|wrong
            with self.assertRaises(AssertionError):
                b.primary(broken,7)

    def test_existing_or_repo_paths_never_launch(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(b,'devices') as devices, patch.object(b,'adb') as adb:
            for path in [b.ROOT/'build'/'boundary',Path(folder)]:
                with self.assertRaises(b.Blocked):
                    b.run(path)
            devices.assert_not_called()
            adb.assert_not_called()

    def test_wrong_serial_or_switched_owner_never_installs(self):
        with patch.object(b,'adb') as adb, patch('layout_journey.avd_name',return_value='CB050_5582_11111111'):
            for device,name in [('emulator-5554','daily'),('emulator-5582','CB050_5582_22222222')]:
                with self.assertRaises(b.Blocked):
                    b.install(device,name)
            adb.assert_not_called()


if __name__=='__main__':
    unittest.main()
