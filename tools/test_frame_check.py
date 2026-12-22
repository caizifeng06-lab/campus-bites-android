"""Accept stable, legible controls, reject blank/loading frames even with live UI nodes."""
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import struct
import zlib
import unittest

from frame_check import rendered_shot, visible_pair


def frame(drawn, shift=0):
    def chunk(key,raw):
        return struct.pack('>I',len(raw))+key+raw+struct.pack('>I',zlib.crc32(key+raw))
    raw = bytearray()
    for y in range(240):
        raw.append(0)
        for x in range(120):
            label = drawn and (10<=y<32 or 65<=y<91) and (x+shift)%9<3
            loading = 105<y<120 and 30<x<90
            raw.extend(b'\x1a\x17\x14' if label or loading else b'\xff\xff\xff')
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',120,240,8,2,0,0,0))+
            chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))


class RenderingChecks(unittest.TestCase):
    def test_saved_png_must_be_the_successful_pair_and_not_the_transition(self):
        labels = ['先认识一下你的口味','平时在哪吃']
        with TemporaryDirectory() as folder, patch('frame_check.time.sleep'):
            ui = Mock(out=Path(folder))
            nodes = [dict(text=t,password='false',bounds=b)
                     for t,b in zip(labels,['[12,8][106,35]','[14,60][105,95]'])]
            ui.nodes.return_value=nodes
            with patch('frame_check.visible_pair',side_effect=[False,True]):
                ui._rpc.side_effect=[base64.b64encode(frame(state)) for state in [False,False,True,True]]
                saved=rendered_shot(ui,'demo',labels)
                self.assertEqual(saved.read_bytes(),frame(True))
                self.assertEqual(ui._rpc.call_count,4)
            for name in ['../outside','demo']:
                with self.assertRaises(ValueError):
                    rendered_shot(ui,name,labels)
            with self.assertRaises(TimeoutError):
                rendered_shot(ui,'timeout',labels,timeout=0)
            ui.nodes.return_value=[dict(nodes[0],password='true')]
            with self.assertRaises(ValueError):
                rendered_shot(ui,'private',labels)
            self.assertEqual(list(Path(folder).iterdir()),[saved])

    def test_registration_waits_for_home_not_the_previous_profile(self):
        import entry_ui
        labels=['午餐吃什么？','选餐','我的']
        boxes=['[12,8][106,35]','[14,60][43,95]','[65,60][105,95]']
        with TemporaryDirectory() as folder, patch('frame_check.time.sleep'):
            ui=Mock(out=Path(folder))
            ui.nodes.return_value=[dict(password='false',text=t,bounds=b)
                                   for t,b in zip(labels,boxes)]
            loading,home=frame(False),frame(True)
            ui._rpc.side_effect=[base64.b64encode(png) for png in (loading,loading,home,home)]
            entry_ui.registered_home(ui)
            ui.shot.assert_not_called()
            self.assertEqual((ui.out/'entry-registered.png').read_bytes(),home)
            self.assertEqual(ui._rpc.call_count,4)

    def test_controls_must_be_visible_in_both_frames(self):
        good,loading,moved=frame(True),frame(False),frame(True,3)
        regions=[(12,8,106,35),(14,60,105,95)]
        self.assertEqual(visible_pair(good,good,regions),True)
        for first,second in [(loading,loading),(loading,good),(good,loading),(moved,good)]:
            self.assertFalse(visible_pair(first,second,regions))
        for wrong in ([],regions[:1],[regions[0],(10,132,110,170)],[(0,0,200,200),regions[1]]):
            self.assertFalse(visible_pair(good,good,wrong))


if __name__=='__main__':
    unittest.main()
