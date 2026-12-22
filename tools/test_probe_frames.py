"""Reject a partial frame without retrying or consuming the next action."""
import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import zlib

from device_ui import UI


PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFgAI/ScLxtAAAAABJRU5ErkJggg==')


def header(png):
    return (json.dumps(dict(pngBytes=len(png),crc32=zlib.crc32(png)))+'\n').encode()


class ProbeFrames(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.ui=UI.__new__(UI)
        self.ui.out=Path(self.folder.name)
        self.ui.sock=Mock()
        self.ui.stream=io.BytesIO()

    def test_old_truncated_response_never_creates_png_or_replays_command(self):
        self.ui.stream=io.BytesIO(b'{"data":"iVBORw0K')
        with self.assertRaisesRegex(RuntimeError,'incomplete'):
            self.ui.shot('empty-filtered')
        self.ui.sock.sendall.assert_called_once()
        self.ui.sock.close.assert_called_once()
        self.assertFalse(list(self.ui.out.iterdir()))

    def test_binary_frame_and_following_rpc_are_separate(self):
        self.ui.stream=io.BytesIO(header(PNG)+PNG+b'{"data":true}\n')
        self.assertEqual(self.ui.shot('empty-filtered').read_bytes(),PNG)
        self.assertTrue(self.ui._rpc('back'))
        self.assertEqual(self.ui.sock.sendall.call_count,2)

    def test_missing_corrupt_oversize_and_wrong_content(self):
        for reply in (header(PNG)+PNG[:-1],header(PNG)+PNG[:-1]+b'X',
                      b'{"pngBytes":33554433,"crc32":0}\n',
                      b'{"pngBytes":true,"crc32":0}\n',b'{"data":"unexpected"}\n',
                      header(b'not PNG')+b'not PNG',b'{"data":\n',b''):
            with self.subTest(n=len(reply)):
                self.ui.sock=Mock()
                self.ui.stream=io.BytesIO(reply)
                with self.assertRaises(RuntimeError):
                    self.ui.shot('invalid')
                self.ui.sock.close.assert_called_once()
                self.assertFalse(list(self.ui.out.iterdir()))

    def test_touch_and_probe_errors_are_not_retried(self):
        self.ui.stream=io.BytesIO(b'{"error":"IllegalStateException"}\n')
        with self.assertRaisesRegex(RuntimeError,'IllegalStateException'):
            self.ui._rpc('gesture')
        self.ui.sock.sendall.assert_called_once()
