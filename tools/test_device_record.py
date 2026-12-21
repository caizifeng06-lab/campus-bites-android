"""Exercise acceptance recorder boundaries without adb or a project build."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import lab
import device_record as dr
from device_ui import UI


class ScreenTests(unittest.TestCase):
    def test_defaults_and_variants(self):
        self.assertEqual(lab.Screen(), lab.Screen(780,1688,320,1.0))
        self.assertEqual(lab.PRIMARY, lab.Screen(1440,3200,560,1.0))
        for width in (320,390,600):
            for scale in (1.0,1.3,2.0):
                self.assertEqual(lab.Screen(2*width,1688,320,scale).width, 2*width)
        for bad in ((0,2400,320), (1080,2400,0), (1440,3200,560,float('nan'))):
            with self.assertRaises(ValueError):
                lab.Screen(*bad)

    def test_device_boundaries(self):
        with patch('lab.sp.run') as runner:
            with self.assertRaises(lab.Blocked):
                with lab.device(None,None,5580,None):
                    self.fail()
            with self.assertRaises(lab.Blocked):
                lab.adb('emulator-5580','shell','wm','size')
            runner.assert_not_called()
        with patch('device_record.avd_name', return_value='shared'):
            with self.assertRaises(lab.Blocked):
                with dr.Recording('emulator-5582',Path.cwd(),'guest'):
                    self.fail()

    def test_actual_window(self):
        display = """
  InsetsSource id=d type=statusBars frame=[0,0][1080,72] visible=true
  InsetsSource id=f type=navigationBars frame=[0,2256][1080,2400] visible=true
  InsetsSource id=3 type=ime frame=[0,1120][1080,2400] visible=true"""
        self.assertEqual(dr.content_rect(display,1080,2400),[0,72,1080,1120])
        self.assertEqual(dr.content_rect(display.replace('1120][1080,2400] visible=true',
                                                        '1120][1080,2400] visible=false'),
                                         1080,2400),[0,72,1080,2256])
        with self.assertRaises(lab.Blocked):
            dr.content_rect('missing insets',1080,2400)

    def test_api35_keyboard_visible_frame_precedes_visible_flag(self):
        display = """
  InsetsSource id=d type=statusBars frame=[0,0][780,48] visible=true
  InsetsSource id=f type=navigationBars frame=[0,1592][780,1688] visible=true
  InsetsSource id=3 type=ime frame=[0,1108][780,1688] visibleFrame=[0,1108][780,1688] visible=true flags="""
        self.assertEqual(dr.content_rect(display,780,1688),[0,48,780,1108])
        hidden=display.replace('visible=true flags=', 'visible=false flags=')
        self.assertEqual(dr.content_rect(hidden,780,1688),[0,48,780,1592])
        split=display.replace('visibleFrame=[0,1108]', 'visibleFrame=[0,1090]')
        self.assertEqual(dr.content_rect(split,780,1688),[0,48,780,1090])

    def test_effective_config(self):
        with patch('lab.adb', side_effect=['Physical size: 1440x3200\nOverride size: 1080x2400',
                                           'Physical density: 560\nOverride density: 480','1.3']):
            self.assertEqual(lab.read_screen('emulator-5582'),lab.Screen(1080,2400,480,1.3))

    def test_taps_only_include_successful_actions_no_labels(self):
        ui = UI.__new__(UI)
        ui.actions = {}
        with patch.object(ui,'_rpc',return_value=True), patch('device_ui.time.sleep'):
            with patch.object(ui,'wait',return_value={'bounds':'[10,12][30,30]'}):
                ui.tap('sensitive-label')
            ui.tap_xy(1,2)
            ui.swipe(1,2,3,4)
            ui.back()
        with patch.object(ui,'_rpc',side_effect=RuntimeError()):
            with self.assertRaises(RuntimeError):
                ui.tap_xy(1,2)
        self.assertEqual(ui.actions,dict(tap=2,swipe=1,back=1))

    def test_media_rejects_truncated_files(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/'bad.mp4'
            p.write_bytes(b'\0\0\0\x08ftyp\0\0\0\x0amdat')
            with self.assertRaises(lab.Blocked):
                dr.video_info(p)
            with self.assertRaises(lab.Blocked):
                dr.check_png(b'\x89PNG\r\n\x1a\n',lab.PRIMARY)

    def test_single_frame_is_not_a_recording(self):
        def box(kind, data):
            return struct.pack('>I4s', len(data)+8, kind) + data
        track = box(b'tkhd', struct.pack('>II', 720<<16, 1600<<16))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'still.mp4'
            for count in (1, 2):
                stsz = box(b'stsz', struct.pack('>III', 0, 1, count))
                path.write_bytes(box(b'moov', track+b'vide'+stsz)+box(b'mdat', bytes(count)))
                if count == 1:
                    with self.assertRaisesRegex(lab.Blocked, 'single frame'):
                        dr.video_info(path)
                else:
                    self.assertEqual(dr.video_info(path)['frames'], 2)

    def test_android_extended_mdat(self):
        def box(kind,payload):
            return struct.pack('>I4s',len(payload)+8,kind)+payload
        track = box(b'tkhd',struct.pack('>II',720<<16,1600<<16))
        samples = box(b'stsz',struct.pack('>III',0,1,64))
        header = box(b'moov',track+b'vide'+samples)
        media = struct.pack('>I4sQ',1,b'mdat',16+64)+bytes(64)
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/'clip.mp4'
            p.write_bytes(header+media)
            self.assertEqual(dr.video_info(p),dict(width=720,height=1600,frames=64))
            p.write_bytes(header+media[:-1])
            with self.assertRaises(lab.Blocked):
                dr.video_info(p)


if __name__=='__main__':
    unittest.main()
