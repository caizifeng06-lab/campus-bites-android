"""Queue fixtures use temporary files and stubbed rc subprocesses, never Git, SDK or devices."""
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import round_capture as rc
import round_queue as q
import test_round_capture as fixtures


class QueueTests(unittest.TestCase):
    def setUp(self):
        case = fixtures.Capture()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.root, self.folder, self.child = case.tree,case.folder,case.child
        self.case = case
        self.steps = []
        self.child.side_effect = self.simulate
        self.allow = {name for name in ('pilot','recall','layout')}
        for name in self.allow:
            (self.root/'tools'/(name+'_journey.py')).touch()
        self.before = {p:p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        self.limit = patch('layout_journey.SCREENS',(rc.PRIMARY,))
        self.limit.start()
        self.addCleanup(self.limit.stop)

    def simulate(self,args,**kw):
        name = Path(args[-2]).name.removesuffix('_journey.py')
        self.assertIn(name,self.allow)
        self.assertFalse(kw['shell'])
        self.assertTrue(self.case.lock.exists())
        self.assertNotIn(name,self.steps)
        self.steps.append(name)
        raw = self.folder/'tests'/name/'raw'
        self.assertEqual(raw,Path(args[-1]))
        fixtures.fake_media(raw,self.case.digest)
        if name!='pilot':
            (raw/'tests/pilot.json').rename(raw/'tests'/(rc.REPORT[name]+'.json'))
        return SimpleNamespace(returncode=0)

    def reports(self):
        return [rc.read(p) for p in sorted((self.folder/'tests/queue').glob('run-*.json'))]

    def test_order_has_exact_allowlist_and_rejects_unsafe_or_duplicate_names(self):
        self.assertCountEqual(q.order([]),rc.REPORT)
        self.assertEqual(q.order(['recall','pilot']),['recall','pilot'])
        for items in (['pilot','pilot'],['pilot; echo'],['../pilot'],['PILOT'],['pilot','ghost']):
            with self.assertRaises(ValueError):
                q.run(self.folder,items)
        self.child.assert_not_called()

    def test_default_retains_all_nineteen_then_collects_four_explicit_probes(self):
        original=('welcome catalog supply media layout store choice compare receipt late_receipt '
                  'meal_media recall feedback recovery group change_recovery place_reviews offer_reviews pilot')
        self.assertEqual(q.order([]),original.split()+list(fixtures.EXTRA))
        for name in fixtures.EXTRA:
            self.assertEqual(rc.REPORT[name],name.replace('_','-'))
            for bad in (name+'.py',name+'_journey','../'+name,name+' --case TEST'):
                with self.assertRaises(ValueError):
                    q.run(self.folder,[bad])
        self.child.assert_not_called()

    def probe_child(self,args,**kw):
        script=Path(args[-2])
        name=script.stem
        self.assertIn(name,fixtures.EXTRA)
        self.assertEqual(script,self.root/'tools'/(name+'.py'))
        self.assertEqual(args[-1],str(self.folder/'tests'/name/'raw'))
        self.assertFalse(kw['shell'])
        self.assertNotIn(name,self.steps)
        self.steps.append(name)
        fixtures.extra_media(Path(args[-1]),name,self.case.digest)
        return SimpleNamespace(returncode=0)

    def test_probe_resume_rechecks_all_media_and_avoids_duplicate_runs(self):
        self.child.side_effect=self.probe_child
        names=list(fixtures.EXTRA)
        for name in names:
            (self.root/'tools'/(name+'.py')).touch()
        capture=rc.capture
        def stop(folder,name):
            if name==names[1]:
                raise KeyboardInterrupt()
            return capture(folder,name)
        with patch.object(rc,'capture',side_effect=stop),self.assertRaises(KeyboardInterrupt):
            q.run(self.folder,names)
        self.assertEqual(self.reports()[-1]['pending'],names[1:])
        state=q.run(self.folder,names,resume=True)
        self.assertEqual(state['captured'],names[1:])
        self.assertEqual(state['reused'],names[:1])
        self.assertEqual(self.steps,names)
        self.assertTrue(all(p.read_bytes()==data for p,data in self.before.items()))
        # The original archive is still mandatory when another journey is selected.
        (self.folder/'video/choice_boundary/same-window-001.mp4').write_bytes(b'truncated')
        with self.assertRaises(ValueError):
            q.run(self.folder,['pilot'],resume=True,continue_business=True)
        self.assertEqual(self.steps,names)

    def test_boundary_never_falls_back_to_legacy_suffix(self):
        (self.root/'tools/history_boundary_journey.py').touch()
        with self.assertRaises(ValueError):
            q.run(self.folder,['history_boundary'])
        self.child.assert_not_called()

    def test_success_archive_unchanged_checkpoint_and_revalidated_resume(self):
        first = q.run(self.folder,['pilot'])
        self.assertEqual(first['status'],'REVIEW_REQUIRED')
        self.assertEqual(first['captured'],['pilot'])
        old = (self.folder/'tests/pilot/capture.json').read_bytes()
        with self.assertRaises(ValueError):
            q.run(self.folder,['recall','pilot'])
        result = q.run(self.folder,['pilot','recall'],resume=True)
        self.assertEqual(self.steps,['pilot','recall'])
        self.assertEqual(result['reused'],['pilot'])
        self.assertEqual(result['captured'],['recall'])
        self.assertEqual(old,(self.folder/'tests/pilot/capture.json').read_bytes())
        self.assertTrue(all(p.read_bytes()==data for p,data in self.before.items()))
        self.assertEqual(self.reports()[0],first)

    def test_interruption_is_recoverable_without_overwrite(self):
        capture = rc.capture
        def stop(folder,name):
            if name=='recall':
                raise KeyboardInterrupt()
            return capture(folder,name)
        with patch.object(rc,'capture',side_effect=stop), self.assertRaises(KeyboardInterrupt):
            q.run(self.folder,['pilot','recall'])
        report = self.reports()[-1]
        self.assertEqual((report['status'],report['current']),('STOPPED','recall'))
        self.assertEqual(report['captured'],['pilot'])
        q.run(self.folder,['pilot','recall'],resume=True)
        self.assertEqual(self.steps,['pilot','recall'])

    def test_changed_head_between_journeys_or_from_earlier_attempt_stops(self):
        first = rc.capture
        def switch(folder,name):
            result = first(folder,name)
            self.case.source.return_value = 'b'*40
            return result
        with patch.object(rc,'capture',side_effect=switch),self.assertRaises(ValueError):
            q.run(self.folder,['pilot','recall'])
        self.assertEqual(self.steps,['pilot'])
        self.assertEqual(self.reports()[-1]['status'],'STOPPED')
        self.assertTrue((self.folder/'tests/pilot/capture.json').exists())

    def test_unsafe_parent_and_wrong_level_never_launch(self):
        with self.assertRaises(ValueError):
            q.run(self.root,['pilot'])
        fixtures.write(self.folder/'checkpoint.json',self.case.cp|{'级别':'P1'})
        with self.assertRaises(ValueError):
            q.run(self.folder,['pilot'])
        self.child.assert_not_called()
        self.assertFalse((self.folder/'tests/queue').exists())

    def test_version_and_partial_results_cannot_resume(self):
        q.run(self.folder,['pilot'])
        self.case.apk.write_bytes(b'wrong build')
        with self.assertRaises(Exception):
            q.run(self.folder,['pilot','recall'],resume=True)
        self.assertEqual(self.steps,['pilot'])

    def test_failed_or_tampered_archive_stops_even_with_continue(self):
        q.run(self.folder,['pilot'])
        (self.folder/'screens/pilot/first.png').write_bytes(b'overwritten')
        with self.assertRaises(ValueError):
            q.run(self.folder,['recall'],resume=True,continue_business=True)
        self.assertEqual(self.steps,['pilot'])

    def test_partial_output_and_live_lock_stop_before_first_device(self):
        self.case.lock.mkdir()
        with self.assertRaises((ValueError,FileExistsError)):
            q.run(self.folder,['pilot'])
        self.case.lock.rmdir()
        (self.folder/'tests/recall').mkdir()
        with self.assertRaises(ValueError):
            q.run(self.folder,['pilot','recall'],resume=True)
        self.child.assert_not_called()

    def test_no_generic_assertion_timeout_or_environment_bypass(self):
        def failed(args,**kw):
            self.simulate(args,**kw)
            kw['stdout'].write(b'AssertionError: install failure\n')
            return SimpleNamespace(returncode=1)
        self.child.side_effect = failed
        with self.assertRaises(ValueError):
            q.run(self.folder,['pilot','recall'],continue_business=True)
        self.assertEqual(self.steps,['pilot'])
        self.assertEqual(rc.read(self.folder/'tests/pilot/capture.json')['exitCode'],1)
        self.assertEqual(self.reports()[-1]['status'],'STOPPED')

    def test_checkpoint_drift_even_when_logical_values_are_unchanged(self):
        def replace(args,**kw):
            outcome = self.simulate(args,**kw)
            with (self.folder/'checkpoint.json').open('ab') as fp:
                fp.write(b'\n')
            return outcome
        self.child.side_effect = replace
        with self.assertRaises(ValueError):
            q.run(self.folder,['pilot','recall'],continue_business=True)
        self.assertEqual(self.steps,['pilot'])

    def layout_failure(self,args,**kw):
        if Path(args[-2]).name!='layout_journey.py':
            return self.simulate(args,**kw)
        self.simulate(args,**kw)
        raw = Path(args[-1])
        source = raw/'tests/a-device.json'
        original = rc.read(source)
        source.unlink()
        display = asdict(rc.PRIMARY)
        cases = []
        for mode in ('demo','fixed'):
            key=f'layout-{mode}-1440-10'
            manifest = 'tests/'+key+'-device.json'
            info = dict(original)
            for sub in ('screens','video'):
                item = original[sub][0]
                path = raw/item['file']
                copy = path.with_name(mode+path.suffix)
                copy.write_bytes(path.read_bytes())
                info[sub] = [dict(item,file=copy.relative_to(raw).as_posix())]
            fixtures.write(raw/manifest,info)
            cases.append(dict(id=key,step='complete',recording=manifest,expected=display,
                              actual=display,guestPrivateWrites=0,catalog=mode,focus=False,
                              first=dict(actionVisible=True),imageResponses=[200] if mode=='demo' else [],
                              files=[info['screens'][0]['file']],selectionTaps=1,
                              findings=['ACTION_ACCESSIBILITY_FOCUS did not reach the selection action']))
        for sub in ('screens','video'):
            (raw/original[sub][0]['file']).unlink()
        fixtures.write(raw/'tests/layout.json',dict(apkSha256=self.case.digest,status='FAIL',planned=2,
                       fullMatrix=True,restored=display,cases=cases))
        kw['stdout'].write(b'Traceback (most recent call last):\n  File "layout_journey.py", line 412, in layout\n'
                           b'AssertionError: layout findings: see tests/layout.json\n')
        return SimpleNamespace(returncode=1)

    def test_only_explicit_layout_finding_may_continue_but_is_never_a_success(self):
        self.child.side_effect=self.layout_failure
        with self.assertRaises(ValueError):
            q.run(self.folder,['layout','pilot'])
        self.assertEqual(self.steps,['layout'])
        result=q.run(self.folder,['layout','pilot'],resume=True,continue_business=True)
        self.assertEqual(result['status'],'FAILURES_RETAINED')
        self.assertEqual(result['failures'],['layout'])
        self.assertEqual(result['captured'],['pilot'])
        self.assertEqual(rc.read(self.folder/'tests/layout/capture.json')['status'],'INCOMPLETE')

    def test_fresh_explicit_continuation_still_records_a_failure(self):
        self.child.side_effect=self.layout_failure
        result=q.run(self.folder,['layout','pilot'],continue_business=True)
        self.assertEqual(self.steps,['layout','pilot'])
        self.assertEqual(result['status'],'FAILURES_RETAINED')
        self.assertEqual(result['failures'],['layout'])

    def test_http_error_alongside_business_assertion_must_stop(self):
        def failure(args,**kw):
            outcome=self.layout_failure(args,**kw)
            if Path(args[-2]).name=='layout_journey.py':
                path=Path(args[-1])/'tests/layout.json'
                data=rc.read(path)
                data['cases'][0]['imageResponses']=[200,503]
                fixtures.write(path,data)
            return outcome
        self.child.side_effect=failure
        with self.assertRaises(ValueError):
            q.run(self.folder,['layout','pilot'],continue_business=True)
        self.assertEqual(self.steps,['layout'])

    def test_bad_restore_never_continues(self):
        def failure(args,**kw):
            outcome=self.layout_failure(args,**kw)
            path=Path(args[-1])/'tests/layout.json'
            fixtures.write(path,dict(rc.read(path),restored=None))
            return outcome
        self.child.side_effect=failure
        with self.assertRaises(ValueError):
            q.run(self.folder,['layout','pilot'],continue_business=True)
        self.assertEqual(self.steps,['layout'])


if __name__=='__main__':
    unittest.main()
