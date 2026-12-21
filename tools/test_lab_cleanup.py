"""No Android process, shell, adb transport, SDK or shared directory required."""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab


def locked(code=32):
    error=PermissionError('private-marker')
    error.winerror=code
    return error


class Cleanup(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.sdk=self.base/'Sdk'
        self.sdk.mkdir()
        self.peer=self.base/'cb050-avd-another-test'
        self.peer.mkdir()
        self.marker=self.peer/'unrelated'
        self.marker.write_bytes(b'unchanged')
        self.home=None
        self.start_error=None
        self.opens=[]
        self.removals=[]
        self.log=self.base/'log'
        for p in [patch.dict(os.environ,{'ANDROID_HOME':str(self.sdk)}),
                  patch.object(lab,'device',self.fake_device),
                  patch.object(lab,'adb',side_effect=AssertionError('not allowed')),
                  patch.object(lab.sp,'Popen',side_effect=AssertionError('not allowed'))]:
            p.start()
            self.addCleanup(p.stop)
        sleeper=patch.object(lab.time,'sleep')
        self.sleep=sleeper.start()
        self.addCleanup(sleeper.stop)

    @contextmanager
    def fake_device(self,sdk,home,port,*args):
        self.assertEqual(self.sdk,sdk)
        self.assertEqual(self.base,home.parent)
        self.assertNotEqual(home,self.peer)
        if self.home is not None:
            self.assertEqual(self.home,home)
        self.home=home
        self.opens.append(port)
        (home/str(port)).mkdir()
        (home/str(port)/'pid').touch()
        if self.start_error is not None:
            raise self.start_error
        yield 'emulator-'+str(port)

    def failure(self,n,code=32):
        remove=lab.shutil.rmtree
        def simulate(path,*args,**kw):
            self.assertEqual(Path(path),self.home)
            self.removals.append(Path(path))
            if len(self.removals)<=n:
                raise locked(code)
            return remove(path,*args,**kw)
        return patch.object(lab.shutil,'rmtree',side_effect=simulate)

    def tearDown(self):
        self.assertEqual(self.marker.read_bytes(),b'unchanged')
        self.assertTrue(self.sdk.is_dir())

    def test_launch_exit_precedes_transient_sharing_violation(self):
        self.start_error=lab.Blocked('launch exited 1')
        with self.failure(2),self.assertRaises(lab.Blocked) as caught:
            with lab.devices(self.log):
                self.fail('unexpected startup success')
        self.assertIs(caught.exception,self.start_error)
        self.assertEqual(self.opens,[5582])
        self.assertEqual(self.sleep.call_count,2)
        self.assertFalse(self.home.exists())

    def test_teardown_errors_are_notes_not_a_replacement_exit_reason(self):
        events=[]
        def fail(label):
            events.append(label)
            raise locked()
        original=lab.Blocked('launcher exited 1')
        with self.assertRaises(lab.Blocked) as caught:
            with lab._on_exit('launcher',lambda:fail('launcher')),lab._on_exit('owner',lambda:fail('owner')):
                raise original
        self.assertIs(caught.exception,original)
        self.assertEqual(events,['owner','launcher'])
        self.assertEqual(len(original.__notes__),2)
        self.assertNotIn('private-marker',' '.join(original.__notes__))

    def test_normal_return_releases_home_once_without_delay(self):
        with self.failure(0):
            with lab.devices(self.log,1) as ids:
                self.assertEqual(ids,['emulator-5582'])
                self.assertTrue((self.home/'5582/pid').is_file())
        self.assertFalse(self.home.exists())
        self.assertEqual(self.removals,[self.home])
        self.sleep.assert_not_called()

    def test_partial_cleanup_of_pair_retries_only_its_private_home(self):
        with self.failure(1,33):
            with lab.devices(self.log) as ids:
                self.assertEqual(ids,['emulator-5582','emulator-5584'])
        self.assertEqual(self.opens,[5582,5584])
        self.assertEqual(self.removals,[self.home,self.home])
        self.assertFalse(self.home.exists())

    def test_permanent_lock_after_interrupted_test_preserves_first_error(self):
        for original in (AssertionError('business mismatch'),KeyboardInterrupt()):
            with self.subTest(cause=type(original).__name__),self.failure(100),self.assertRaises(type(original)) as caught:
                with lab.devices(self.log,1):
                    raise original
            self.assertIs(caught.exception,original)
            note=' '.join(caught.exception.__notes__)
            self.assertIn('cleanup',note)
            self.assertIn('32',note)
            self.assertNotIn('private-marker',note)
            self.assertNotIn(str(self.base),note)
            self.assertTrue(self.home.exists())
            self.assertLessEqual(sum(c.args[0] for c in self.sleep.call_args_list),25)
            self.assertTrue(1<len(self.removals)<20)
            self.sleep.reset_mock()
            self.home=None
            self.removals.clear()

    def test_cleanup_failure_blocks_an_otherwise_successful_run(self):
        with self.failure(100),self.assertRaisesRegex(lab.Blocked,'cleanup') as caught:
            with lab.devices(self.log,1):
                pass
        self.assertNotIn('private-marker',str(caught.exception))
        self.assertNotIn(str(self.base),str(caught.exception))
        self.assertTrue(self.home.exists())

    def test_unrelated_filesystem_error_not_retried(self):
        with self.failure(100,5),self.assertRaises(lab.Blocked):
            with lab.devices(self.log,1):
                pass
        self.assertEqual(self.removals,[self.home])
        self.sleep.assert_not_called()

    def test_directory_replaced_during_backoff_is_not_deleted(self):
        # Both directories are entirely synthetic children of this test.
        def replace_root(delay):
            self.home.rename(self.base/'original')
            self.home.mkdir()
            (self.home/'other-owner').touch()
        self.sleep.side_effect=replace_root
        with self.failure(1),self.assertRaises(lab.Blocked):
            with lab.devices(self.log,1):
                pass
        self.assertEqual(self.removals,[self.home])
        self.assertTrue((self.home/'other-owner').is_file())
        self.assertTrue((self.base/'original').is_dir())


if __name__=='__main__':
    unittest.main()
