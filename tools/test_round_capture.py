"""Entirely disposable filesystem and stubbed processes. No Git, SDK, or emulator."""
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from zipfile import ZipFile
import zlib

import round_capture as rc


def write(path, obj):
    path.write_text(json.dumps(obj), encoding='utf8')


def fake_media(raw, apk):
    for sub in ['screens', 'tests', 'video']:
        (raw/sub).mkdir(parents=True)
    def chunk(tag, b):
        return struct.pack('>I',len(b))+tag+b+struct.pack('>I',zlib.crc32(tag+b))
    png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1440,3200,1,0,0,0,0))
           +chunk(b'IDAT',zlib.compress(bytes(181*3200)))+chunk(b'IEND',b''))
    def box(tag, b):
        return struct.pack('>I4s',len(b)+8,tag)+b
    track = box(b'tkhd',struct.pack('>II',720<<16,1600<<16))
    mp4 = box(b'moov',track+b'vide'+box(b'stsz',struct.pack('>III',0,1,64)))+box(b'mdat',bytes(64))
    def media(name, b, **details):
        (raw/name).write_bytes(b)
        return dict(file=name,sha256=sha256(b).hexdigest(),**details)
    display = asdict(rc.PRIMARY)
    info = dict(api='35',package='cn.campusbites',version='0.6.0',code=6,port=5582,
                display=display,status='CAPTURED',
                screens=[media('screens/first.png',png,**display)],
                video=[media('video/movie.mp4',mp4,width=720,height=1600,frames=64)])
    write(raw/'tests/a-device.json',info)
    write(raw/'tests/pilot.json',dict(apkSha256=apk,status='CAPTURED'))


class Capture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tmp = Path(tmp.name).resolve()
        self.tree = tmp/'repo'
        self.folder = tmp/'private data'/'P0'/'R01'
        self.lock = tmp/'mutex'
        for path in [self.tree/'tools',self.folder/'screens',self.folder/'video',self.folder/'tests']:
            path.mkdir(parents=True)
        (self.tree/'tools/pilot_journey.py').write_text('# stub')
        self.apk = self.tree/'app/build/outputs/apk/debug/app-debug.apk'
        cert = self.tree/'build/lab/tls/leaf.crt'
        cert.parent.mkdir(parents=True)
        cert.write_bytes(b'test-leaf')
        self.apk.parent.mkdir(parents=True)
        (self.tree/'app/build.gradle').write_text("versionName '0.6.0'\nversionCode 6\n", encoding='utf8')
        with ZipFile(self.apk,'w') as z:
            z.writestr('classes.dex',b'https://127.0.0.1:9443/')
            z.writestr('res/raw/lab_leaf.crt',cert.read_bytes())
        self.digest = sha256(self.apk.read_bytes()).hexdigest()
        self.sha = 'a'*40
        plan = rc.dm.Plan([],[],{'BASE':'fixture'},{},[],{})
        rows = rc.dm.cases(plan,'P0','R01',self.sha)
        for filename in ('template.csv','cases.csv'):
            (self.folder/filename).write_text(rc.dm.csv_text(rows),encoding='utf-8-sig',newline='')
        self.cp = dict(分支='topic',HEAD=self.sha,级别='P0',轮次='R01',未过项=['OLD-BASE'],
                       数据版本='',上次成功命令='',下一动作='',Issue链接=[])
        write(self.folder/'checkpoint.json',self.cp)
        (self.folder/'summary.md').write_text('# P0/R01\n'+self.sha)
        (self.folder/'issues.csv').write_text('header\n')
        for p in [patch.object(rc,'ROOT',self.tree),patch.object(rc,'LOCK',self.lock),
                  patch.object(rc.dm,'compile_plan',return_value=plan)]:
            p.start()
            self.addCleanup(p.stop)
        self.source = self.start(patch.object(rc,'source',return_value=self.sha))
        self.child = self.start(patch.object(rc.subprocess,'run',side_effect=self.run_fake))
        self.raw = self.folder/'tests/pilot/raw'
        self.index = self.raw.parent/'capture.json'

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_fake(self, args, **kw):
        self.assertEqual(Path(args[-2]),self.tree/'tools/pilot_journey.py')
        self.assertEqual(Path(args[-1]),self.raw)
        self.assertFalse(kw.get('shell'))
        self.assertEqual(kw['cwd'],self.tree)
        self.assertTrue(self.lock.exists())
        fake_media(self.raw,self.digest)
        return SimpleNamespace(returncode=0)

    def test_old_version_is_not_the_current_candidate(self):
        fake_media(self.raw,self.digest)
        manifest=self.raw/'tests/a-device.json'
        info=rc.read(manifest)
        for name,code in [('0.5.0',5),('0.5.0',6),('0.6.0',5)]:
            write(manifest,dict(info,version=name,code=code))
            with self.assertRaises(ValueError):
                rc.validate(self.raw,'pilot',self.digest)

    def test_only_one_command_immutable_metadata_and_relative_index(self):
        old = {p:p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        rc.capture(self.folder,'pilot')
        self.assertEqual(self.source.call_count,2)
        self.assertFalse(self.lock.exists())
        data = json.loads(self.index.read_text(encoding='utf8'))
        self.assertEqual(data['status'],'REVIEW_REQUIRED')
        self.assertEqual(data['apkSha256'],self.digest)
        self.assertEqual(data['head'],self.sha)
        self.assertNotIn(self.folder.name+'\\\\',self.index.read_text(encoding='utf8'))
        self.assertNotIn(str(self.folder),json.dumps(data))
        self.assertGreaterEqual(len(data['files']),4)
        for entry in data['files']:
            path = self.folder/entry['file']
            self.assertEqual(sha256(path.read_bytes()).hexdigest(),entry['sha256'])
        for sub,file in [('screens','first.png'),('video','movie.mp4')]:
            self.assertTrue((self.folder/sub/'pilot'/file).samefile(self.raw/sub/file))
        self.assertEqual(old,{p:p.read_bytes() for p in old})
        with self.assertRaises((ValueError,FileExistsError)):
            rc.capture(self.folder,'pilot')
        self.child.assert_called_once()

    def test_reject_unknown_name_injection_wrong_level_and_sha(self):
        for bad in ('pilot --case x','../pilot','PILOT','pilot;whoami','test_pilot',''):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                rc.capture(self.folder,bad)
        for change in (dict(级别='P1'),dict(轮次='R02'),dict(HEAD='c'*40),dict(HEAD='a'*7)):
            write(self.folder/'checkpoint.json',self.cp|change)
            with self.assertRaises(ValueError):
                rc.capture(self.folder,'pilot')
        self.child.assert_not_called()

    def test_mutated_template_or_cases(self):
        for name in ('template.csv','cases.csv'):
            path = self.folder/name
            old = path.read_bytes()
            path.write_bytes(old.replace(b'OLD-BASE',b'OLD-WRONG'))
            with self.assertRaises(ValueError):
                rc.capture(self.folder,'pilot')
            path.write_bytes(old)
        self.child.assert_not_called()

    def test_private_path_and_lock(self):
        with patch.object(rc,'ROOT',self.folder.parents[1]):
            with self.assertRaises(ValueError):
                rc.capture(self.folder,'pilot')
        self.lock.mkdir()
        with self.assertRaises((FileExistsError,ValueError)):
            rc.capture(self.folder,'pilot')
        self.assertTrue(self.lock.is_dir())
        self.child.assert_not_called()

    def test_reject_preexisting_destination(self):
        (self.folder/'video/pilot').mkdir()
        with self.assertRaises((FileExistsError,ValueError)):
            rc.capture(self.folder,'pilot')
        self.child.assert_not_called()

    def test_previous_journey_build_cannot_change(self):
        past = self.folder/'tests/catalog'
        past.mkdir()
        write(past/'capture.json',dict(head=self.sha,apkSha256='c'*64))
        with self.assertRaises(ValueError):
            rc.capture(self.folder,'pilot')
        self.child.assert_not_called()

    def test_clean_exit_without_raw_media_is_not_ready(self):
        self.child.return_value = SimpleNamespace(returncode=0)
        self.child.side_effect = None
        with self.assertRaises(ValueError):
            rc.capture(self.folder,'pilot')
        data = json.loads(self.index.read_text(encoding='utf8'))
        self.assertEqual(data['status'],'INCOMPLETE')
        self.assertFalse(self.lock.exists())

    def test_interrupt_retains_evidence_and_rechecks_source(self):
        def interrupt(*args, **kw):
            self.run_fake(*args, **kw)
            raise KeyboardInterrupt
        self.child.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            rc.capture(self.folder,'pilot')
        data = json.loads(self.index.read_text(encoding='utf8'))
        self.assertEqual(data['status'],'INCOMPLETE')
        self.assertEqual(data['failureType'],'KeyboardInterrupt')
        self.assertEqual(data['headAfter'],self.sha)
        self.assertEqual(data['apkAfter'],self.digest)
        self.assertTrue((self.raw/'screens/first.png').is_file())
        self.assertFalse(self.lock.exists())

    def test_recall_report_supported_without_new_arguments(self):
        fake_media(self.raw,self.digest)
        (self.raw/'tests/pilot.json').rename(self.raw/'tests/recall.json')
        self.assertEqual(rc.validate(self.raw,'recall',self.digest)['recordings'],1)

    def test_unrecognized_media_and_redirected_parent(self):
        fake_media(self.raw,self.digest)
        (self.raw/'screens/duplicate.png').write_bytes((self.raw/'screens/first.png').read_bytes())
        with self.assertRaises(ValueError):
            rc.validate(self.raw,'pilot',self.digest)
        (self.folder.parents[1]/'.git').mkdir()
        with self.assertRaises(ValueError):
            rc.check_round(self.folder,self.sha)

    def test_nonzero_retains_output_and_never_retries(self):
        def fail(*args, **kw):
            self.run_fake(*args, **kw)
            return SimpleNamespace(returncode=7)
        self.child.side_effect = fail
        with self.assertRaises(ValueError):
            rc.capture(self.folder,'pilot')
        data = json.loads(self.index.read_text(encoding='utf8'))
        self.assertEqual((data['status'],data['exitCode']),('INCOMPLETE',7))
        self.assertTrue((self.raw/'video/movie.mp4').is_file())
        self.assertEqual(self.source.call_count,2)
        self.assertFalse(self.lock.exists())
        self.child.assert_called_once()

    def test_source_changes_while_running(self):
        self.source.side_effect = [self.sha,'b'*40]
        with self.assertRaises(ValueError):
            rc.capture(self.folder,'pilot')
        self.assertEqual(json.loads(self.index.read_text(encoding='utf8'))['status'],'INCOMPLETE')

    def test_apk_changes_while_running(self):
        def changed(*args, **kw):
            result = self.run_fake(*args, **kw)
            self.apk.write_bytes(b'changed')
            return result
        self.child.side_effect = changed
        with self.assertRaises(ValueError):
            rc.capture(self.folder,'pilot')
        self.assertEqual(json.loads(self.index.read_text(encoding='utf8'))['status'],'INCOMPLETE')

    def test_inconsistent_recordings(self):
        for damage in ('missing','port','api','screen','status','video','mismatch','traversal','hash','apk'):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fake_media(root,self.digest)
                meta = root/'tests/a-device.json'
                data = json.loads(meta.read_text())
                if damage=='missing':
                    meta.unlink()
                elif damage=='port':
                    data['port']=5554
                elif damage=='api':
                    data['api']='34'
                elif damage=='status':
                    data['status']='INTERRUPTED'
                elif damage=='screen':
                    data['screens'][0]['width']=720
                elif damage=='mismatch':
                    data['video'][0]['frames']=12
                elif damage=='traversal':
                    data['video'][0]['file']='../movie.mp4'
                elif damage=='video':
                    (root/'video/movie.mp4').write_bytes(b'bad')
                elif damage=='hash':
                    data['screens'][0]['sha256']='0'*64
                elif damage=='apk':
                    write(root/'tests/pilot.json',dict(status='CAPTURED',apkSha256='0'*64))
                if meta.exists():
                    write(meta,data)
                with self.assertRaises(ValueError):
                    rc.validate(root,'pilot',self.digest)


if __name__=='__main__':
    unittest.main()
