"""Only the temporary AVD radio shutdown is eligible for a bounded startup retry."""
import subprocess
from unittest import TestCase
from unittest.mock import patch

import lab

SERIAL='emulator-5582'
OWNER='CB050_5582_112233aa'
OFF=('shell','svc','data','disable')


class StartupIsolation(TestCase):
    def test_transient_radio_error_requires_same_owned_device_then_success(self):
        error=subprocess.CalledProcessError(20,OFF)
        with patch.object(lab,'avd_name',return_value=OWNER) as owner, \
             patch.object(lab.sp,'run',side_effect=[error,subprocess.CompletedProcess(OFF,0,b'ok')]) as run, \
             patch.object(lab.time,'sleep'):
            self.assertEqual(lab.adb(SERIAL,*OFF),'ok')
            self.assertEqual(run.call_count,2)
            self.assertEqual(run.call_args_list[0],run.call_args_list[1])
            self.assertGreaterEqual(owner.call_count,2)

    def test_reassigned_or_unidentified_device_is_untouched(self):
        for names,expected in (([''],0),(['CB050_5584_112233aa'],0),([OWNER,'CB050_5582_334455aa'],1)):
            with self.subTest(names=names),patch.object(lab,'avd_name',side_effect=names), \
                 patch.object(lab.sp,'run',side_effect=subprocess.CalledProcessError(20,OFF)) as run, \
                 patch.object(lab.time,'sleep'):
                with self.assertRaises(lab.Blocked):
                    lab.adb(SERIAL,*OFF)
                self.assertEqual(run.call_count,expected)

    def test_permanent_error_and_other_commands_must_stop(self):
        for command,code,expected in ((OFF,20,3),(OFF,1,1),(('shell','input','tap','1','1'),20,1)):
            with self.subTest(code=code),patch.object(lab,'avd_name',return_value=OWNER), \
                 patch.object(lab.sp,'run',side_effect=subprocess.CalledProcessError(code,command)) as run, \
                 patch.object(lab.time,'sleep'):
                with self.assertRaises(subprocess.CalledProcessError):
                    lab.adb(SERIAL,*command)
                self.assertEqual(run.call_count,expected)

    def test_existing_unmanaged_serial_is_never_queried(self):
        with patch.object(lab.sp,'run') as run:
            with self.assertRaises(lab.Blocked):
                lab.adb('emulator-5580',*OFF)
            run.assert_not_called()
