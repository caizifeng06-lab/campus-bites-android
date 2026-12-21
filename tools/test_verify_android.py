"""Offline safety tests. Never query a host ADB server or install an APK."""
from contextlib import nullcontext
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import verify_android as runner

FIRST, SECOND = "emulator-5582", "emulator-5584"
AVDS = {FIRST:"CB050_5582_12345678", SECOND:"CB050_5584_abcdef01"}
TRANSPORTS = b"List of devices attached\nemulator-5582 device transport_id:3\nemulator-5584 device transport_id:7\n"


class Safety(unittest.TestCase):
    def setUp(self):
        self.adb = self.enterContext(patch.object(runner,"adb"))
        self.ui = self.enterContext(patch.object(runner,"UI"))
        self.sandbox = self.enterContext(patch.object(runner,"sandbox"))
        self.build = self.enterContext(patch.object(runner,"build"))
        self.devices = self.enterContext(patch.object(runner.lab,"devices"))
        self.name = self.enterContext(patch.object(runner,"avd_name",side_effect=AVDS.get))
        self.ps = self.enterContext(patch.object(runner.sp,"check_output",return_value=TRANSPORTS))
        self.run_cmd = self.enterContext(patch.object(runner.sp,"run"))
        self.popen = self.enterContext(patch.object(runner.sp,"Popen"))
        self.enterContext(patch.dict(runner.os.environ,{},clear=True))

    def tearDown(self):
        for call in (self.adb,self.ui,self.sandbox,self.build,self.run_cmd,self.popen):
            call.assert_not_called()

    def test_check_cannot_attach_to_any_caller_supplied_device(self):
        for dev in (False,True):
            for ids in ([],[FIRST],[FIRST,SECOND],["emulator-5554"],[FIRST,"emulator-5554"]):
                with self.assertRaises(runner.Blocked):
                    runner.check("ENTRY",None,ids,dev)
        self.name.assert_not_called()
        self.ps.assert_not_called()

    def test_external_serial_and_case_are_checked_before_side_effects(self):
        for args in (["ENTRY","--serial","emulator-5554"], ["ENTRY","emulator-5554"],
                     ["PAIR",FIRST],["PAIR",FIRST,FIRST],["ENTRY",FIRST,SECOND],
                     ["ENTRY",SECOND],["MONKEY",FIRST],["../x",FIRST]):
            with self.subTest(args=args), self.assertRaises(runner.Blocked):
                runner.main([str(runner.ROOT.parent / "never-written"),*args])
        self.devices.assert_not_called()
        self.ps.assert_not_called()
        self.name.assert_not_called()

    def test_mixed_set_wrong_name_or_stale_port_prevents_reverse_and_install(self):
        self.devices.return_value = nullcontext([FIRST,SECOND])
        for bad in ("","daily","CB050_5582_abcdef01","CB050_5584_stale"):
            self.name.side_effect = lambda serial: AVDS[FIRST] if serial==FIRST else bad
            with self.assertRaises(runner.Blocked),runner.devices(Path("unused"),2):
                self.fail("accepted a foreign peer")
        self.name.side_effect=AVDS.get
        with runner.devices(Path("unused"),2) as ids:
            self.name.side_effect=lambda serial: AVDS[FIRST] if serial==FIRST else "CB050_5584_ffffffff"
            with self.assertRaises(runner.Blocked):
                runner.check("PAIR",None,ids)
        with self.assertRaises(runner.Blocked):
            runner.check("PAIR",None,ids)

    def test_command_rebinding_blocks_replacement_even_during_cleanup(self):
        self.devices.return_value=nullcontext([FIRST])
        with runner.devices(Path("unused"),1):
            import device_ui, storage_ui
            for module in (runner.lab,device_ui,storage_ui):
                self.assertEqual(module.sp.bound(["adb","-s",FIRST,"reverse","--list"]),
                                 ["adb","-t","3","reverse","--list"])
                with self.assertRaises(runner.Blocked):
                    module.sp.run(["adb","-s",SECOND,"shell","input","keyevent","82"])
                with self.assertRaises(runner.Blocked):
                    module.sp.run(["adb","uninstall","cn.campusbites"])
            self.name.side_effect=lambda _: "CB050_5582_33333333"
            with self.assertRaises(runner.Blocked):
                runner.lab.sp.run(["adb","-s",FIRST,"reverse","--remove","tcp:9443"])
            with self.assertRaises(runner.Blocked):
                device_ui.sp.Popen(["adb","-s",FIRST,"shell","am","instrument"])
            with self.assertRaises(runner.Blocked):
                storage_ui.sp.run(["adb","-s",FIRST,"shell","run-as","cn.campusbites"])

    def test_real_lab_adapter_uses_serial_only_for_readback_then_pinned_transport(self):
        self.devices.return_value=nullcontext([FIRST,SECOND])
        calls=[]
        def intercept(args,**_):
            calls.append(args)
            if args[1]=="-s":
                self.assertEqual(args[3:],["emu","avd","name"])
                return Mock(stdout=(AVDS[args[2]]+"\nOK").encode())
            return Mock(stdout=b"Success")
        with patch.object(runner,"avd_name",runner.lab.avd_name), patch.object(runner.sp,"run",intercept):
            with runner.devices(Path("unused"),2) as ids:
                self.assertEqual(tuple(ids),(FIRST,SECOND))
                self.assertEqual(runner.lab.adb(SECOND,"reverse","tcp:9443","tcp:3030"),"Success")
                self.assertEqual(calls[-2],["adb","-s",SECOND,"emu","avd","name"])
                self.assertEqual(calls[-1],["adb","-t","7","reverse","tcp:9443","tcp:3030"])
                expired=runner.lab.sp
            self.assertIs(runner.lab.sp,runner.sp)
            with self.assertRaises(runner.Blocked):
                expired.bound(["adb","-s",FIRST,"uninstall","cn.campusbites"])

    def test_check_never_uninstalls_a_preexisting_package(self):
        self.devices.return_value=nullcontext([FIRST])
        with patch.object(Path,"mkdir"), patch("supply_journey.check_apk",return_value="fixture"), \
                patch.object(runner,"adb",return_value="package:existing") as adb:
            with runner.devices(Path("unused"),1) as ids, self.assertRaises(runner.Blocked):
                runner.check("ENTRY",runner.ROOT.parent/"unused",ids,dev=True)
            adb.assert_called_once_with(FIRST,"shell","pm","path",runner.PACKAGE,check=False)

    def test_serial_only_requests_a_new_device_and_never_adopts_an_occupied_port(self):
        self.devices.side_effect=runner.Blocked("occupied")
        with patch.object(Path,"mkdir"), self.assertRaisesRegex(runner.Blocked,"occupied"):
            runner.main([str(runner.ROOT.parent/"unused"),"ENTRY","--serial",FIRST])
        self.devices.assert_called_once()
        self.name.assert_not_called()
        self.ps.assert_not_called()

    def test_no_transport_or_remote_host_never_allowed(self):
        self.devices.return_value=nullcontext([FIRST])
        for raw in (b"",TRANSPORTS.replace(b"device ",b"offline "),TRANSPORTS.replace(b"transport_id",b"x"),
                    TRANSPORTS+TRANSPORTS):
            self.ps.return_value=raw
            with self.assertRaises(runner.Blocked),runner.devices(Path("unused"),1):
                self.fail("ambiguous or missing ADB transport accepted")
        self.devices.reset_mock()
        with patch.dict(runner.os.environ,{"ADB_SERVER_SOCKET":"tcp:example.invalid:5037"}):
            with self.assertRaises(runner.Blocked),runner.devices(Path("unused"),1):
                self.fail("custom ADB host allowed")
        self.devices.assert_not_called()


if __name__=="__main__":
    unittest.main()
