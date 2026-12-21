"""Prerequisites for the real US30 Android picker journey. No device required."""
import base64
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import client_lab
from lab import create_tls
import media_journey as m


class MediaJourneyTests(unittest.TestCase):
    def test_guest_cancel_returns_to_same_offer_even_when_heading_scrolled_offscreen(self):
        from unittest.mock import Mock,call
        ui,rec=Mock(),Mock()
        ui.wait.side_effect=TimeoutError('heading outside viewport')
        with patch.object(m,'find') as find:
            m.guest_return(ui,rec,[])
            ui.back.assert_called_once()
            self.assertEqual(find.call_args_list,[call(ui,'详情'),call(ui,'宫保鸡丁'),call(ui,m.WEST,False),call(ui,'补充实拍')])
            rec.shot.assert_called_once_with('return')
            with self.assertRaises(AssertionError):
                m.guest_return(ui,rec,[{'operation':'upload'}])
            find.side_effect=AssertionError('wrong offer')
            with self.assertRaisesRegex(AssertionError,'wrong offer'):
                m.guest_return(ui,rec,[])
        rec.shot.assert_called_once()

    def test_original_fixture_and_scrub_checks(self):
        png=m.test_card()
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertIn(m.MARKER,png)
        self.assertIn(b'eXIf',png)
        self.assertGreater(len(png),1000)
        self.assertLess(len(png),16*1024*1024)
        for raw in (png,b'not a photo',b'\xff\xd8'+m.MARKER+b'\xff\xd9',bytes(1024*1024+1)):
            with self.assertRaises(AssertionError):
                m.check_jpeg(base64.b64encode(raw).decode())

    def test_never_tap_a_non_picker_or_blank_thumbnail(self):
        import struct
        raw=struct.pack('<IIII',160,160,1,0)+b''.join(
             b''.join((bytes.fromhex(c)+b'\xff')*40 for c in row)*40 for row in (
               ('91335B','273570','5584AF','E87A35'),('273570','5584AF','E87A35','F1EFE7'),
               ('5584AF','E87A35','F1EFE7','F5BD32'),('E87A35','F1EFE7','F5BD32','91335B')))
        focus='mCurrentFocus=Window{0123 u0 com.android.providers.media.module/.PhotoPickerActivity}'
        x,y=m.picker_target(focus,raw)
        self.assertTrue(0<x<160 and 0<y<160)
        self.assertIsNone(m.picker_target('invalid',raw))
        self.assertIsNone(m.picker_target(focus,raw[:16]+bytes(len(raw)-16)))

    def test_report_is_text_only_and_neither_variant_can_leak_metadata(self):
        report={'operation':'report'}
        self.assertEqual(m.inspect_upload(report),{'operation':'report','images':0})
        with self.assertRaises(AssertionError):
            m.inspect_upload(dict(report,photo={}))
        def encode(marker):
            return base64.b64encode(b'\xff\xd8'+marker+b'\xff\xd9').decode()
        photo=dict(author=m.ALIAS,kind='本店实拍',license='作者授权',consent=True)
        for marker in (b'GPS',b'Exif\0\0',b'content://',m.MARKER):
            for first,second in ((marker,b''),(b'',marker)):
                with self.subTest(marker=marker,thumbnail=bool(second)),self.assertRaises(AssertionError):
                    m.inspect_upload(dict(operation='submit',
                        photo=dict(photo,jpeg=encode(first),variants=[encode(second)])))

    def test_local_api_target_and_negative_uploads(self):
        with TemporaryDirectory() as temp:
            cert=create_tls(Path(temp))
            with patch.object(client_lab,'CERT',cert),client_lab.sandbox([],catalog='demo') as (db,url,_,clock):
                api=m.Api(db,url,cert)
                # Both the reporter and a second, unprivileged reader are needed.
                self.assertEqual(set(api.tokens),{m.AUTHOR,m.REVIEW,m.OUTSIDE,'studenta','studentb'})
                self.assertEqual(api.item['name'],api.peer['name'])
                self.assertNotEqual(api.item['placeId'],api.peer['placeId'])
                self.assertIsNone(api.item['media'])
                self.assertTrue(api.peer['media'])
                api.invalid_files()
                with closing(client_lab.server.connect(db)) as conn:
                    self.assertEqual(conn.execute('SELECT count(*) FROM media_changes').fetchone()[0],0)


if __name__=='__main__':
    unittest.main()
