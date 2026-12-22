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
import supply_journey as supply


class Prerequisites(unittest.TestCase):
    def test_boundary_scripts_use_exact_tracked_filenames(self):
        for name in EXTRA:
            files=[]
            def git(cmd,**kw):
                if cmd[2]=='ls-files':
                    files.append(cmd[-1])
                return str(rc.ROOT) if cmd[-1]=='--show-toplevel' else ('a'*40 if cmd[-1]=='HEAD' else '')
            with self.subTest(name=name),patch.object(rc.subprocess,'check_output',side_effect=git):
                self.assertEqual(rc.source(name),'a'*40)
                self.assertEqual(files,['tools/'+name+'.py'])
        with patch.object(rc.subprocess,'check_output') as git:
            for bad in ('../choice_boundary','guest_compare.py','feedback_boundary_journey','pilot/../../x'):
                with self.assertRaises(ValueError):
                    rc.source(bad)
            git.assert_not_called()

    def test_history_digest_is_read_from_device_before_and_after_the_journey(self):
        import history_boundary as h
        from contextlib import nullcontext
        ui=SimpleNamespace(serial='emulator-5582',avd='owner')
        db=(None,'https://127.0.0.1:9443/',SimpleNamespace(inject=None),None)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(h,'devices',return_value=nullcontext([ui.serial])), \
                patch.object(h,'source',return_value=('a'*40,'b'*64)), \
                patch.object(h,'guard'),patch.object(h,'check_apk',return_value='c'*64), \
                patch.object(h,'owner_of',return_value=ui.avd),patch.object(h,'adb',return_value='Success'), \
                patch.object(h,'sandbox',return_value=nullcontext(db)),patch.object(h,'exercise'), \
                patch.object(h,'UI',return_value=nullcontext(ui)),patch.object(h,'installed') as installed:
            installed.side_effect=['c'*64,'c'*64,'c'*64,'d'*64]
            h.run(Path(tmp)/'valid')
            report=rc.read(Path(tmp)/'valid/tests/history-boundary.json')
            self.assertEqual(report['installedSha256'],{'5582':'c'*64})
            self.assertEqual(installed.call_count,2)
            with self.assertRaises(AssertionError):
                h.run(Path(tmp)/'drift')
            self.assertEqual(rc.read(Path(tmp)/'drift/tests/history-boundary.json')['status'],'INCOMPLETE')

    def test_utf8_checkout_even_on_cp936_host(self):
        root = Path.cwd()/'食间'
        def git(cmd, **kw):
            results = {'rev-parse': str(root) if cmd[-1]=='--show-toplevel' else 'a'*40,
                       'status':'','ls-files':'tools/pilot_journey.py'}
            return results[cmd[2]].encode('utf8').decode(kw.get('encoding','cp936'),errors='replace')
        with patch.object(rc,'ROOT',root), patch.object(rc.subprocess,'check_output',side_effect=git):
            self.assertEqual(rc.source('pilot'),'a'*40)

    def test_wrong_key_pair_is_rejected_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert = Path(tmp)/'leaf.crt'
            cert.write_bytes(b'test-only-invalid-certificate')
            with self.assertRaisesRegex(ValueError,'TLS'):
                rc.check_tls(cert)
            cert.with_suffix('.key').write_bytes(b'test-only-invalid-key')
            with self.assertRaisesRegex(ValueError,'TLS') as failure:
                rc.check_tls(cert)
            self.assertNotIn('test-only',str(failure.exception))

    def test_installed_identity_on_every_client(self):
        clients = [SimpleNamespace(serial=f'emulator-{p}',avd=f'CB050_{p}_abcdef12') for p in (5582,5584)]
        with patch.object(supply,'guard') as guard, patch.object(supply,'installed',create=True) as installed:
            installed.side_effect = ['a'*64,'c'*64]
            with self.assertRaisesRegex(ValueError,'installed APK'):
                supply.installed_hashes('a'*64,*clients)
            self.assertEqual(guard.call_count,2)
            installed.side_effect = ['a'*64,'a'*64]
            self.assertEqual(supply.installed_hashes('a'*64,*clients),{'5582':'a'*64,'5584':'a'*64})

    def test_history_failure_stops_early(self):
        with patch.object(rc.subprocess,'check_output',return_value=b'bad') as git:
            with self.assertRaisesRegex(ValueError,'history'):
                rc.check_history()
            self.assertEqual(git.call_count,1)
            self.assertEqual(git.call_args.kwargs['env']['GIT_NO_LAZY_FETCH'],'1')
        valid = [('one','校内',sha256(b'one').hexdigest()),('two','周边',sha256(b'two').hexdigest())]
        with patch.object(rc.migrate,'FILES',valid), patch.object(rc.subprocess,'check_output',side_effect=[b'one',b'two']) as git:
            rc.check_history()
            self.assertEqual(git.call_count,2)
        with patch.object(rc.subprocess,'check_output',side_effect=rc.subprocess.CalledProcessError(128,'git')):
            with self.assertRaisesRegex(ValueError,'missing offline fixture history'):
                rc.check_history()

    def test_child_sdk_is_pinned_without_launching_any_tool(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            with patch.dict(os.environ,{'ANDROID_HOME':tmp,'JAVA_HOME':tmp,'PATH':'unknown'}):
                with self.assertRaisesRegex(ValueError,'SDK'):
                    rc.child_env()
                for name in ('platform-tools/adb.exe','bin/javac.exe','bin/keytool.exe','emulator/emulator.exe',
                             'cmdline-tools/latest/bin/avdmanager.bat','platforms/android-35/android.jar',
                             'system-images/android-35/default/x86_64/system.img','build-tools/35.0.0/aapt.exe',
                             'build-tools/35.0.0/d8.bat','build-tools/35.0.0/apksigner.bat'):
                    f = tree/name
                    f.parent.mkdir(parents=True,exist_ok=True)
                    f.touch()
                env = rc.child_env()
                self.assertEqual(Path(env['PATH'].split(os.pathsep)[0]),tree/'platform-tools')
                self.assertEqual(os.environ['PATH'],'unknown')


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


EXTRA = {
    'choice_boundary': [('yesterday',5582),('same-window',5584),('unaffected-peer',5582)],
    'history_boundary': [('boundary-'+step,5582) for step in ('select','history','same-name','delete','restart')],
    'feedback_boundary': [('boundary-'+step,port) for step,port in zip(
        ('third-meal','suggestion','later-edit','edit-readback','undo-feedback','clear',
         'clear-readback','undo-clear','undo-readback','different-account'),
        (5582,5582,5584,5584,5582,5584,5582,5584,5582,5584))],
    'guest_compare': [('anonymous',5582)]
}


def extra_media(raw,name,digest):
    """Temporary format-only fixtures for the queue. Never target real round output."""
    from copy import deepcopy
    fake_media(raw,digest)
    initial=raw/'tests/a-device.json'
    template=rc.read(initial)
    initial.unlink()
    (raw/'tests/pilot.json').unlink()
    report=dict(apkSha256=digest,visualReview='REQUIRED',formalRound=False,status='CAPTURED',
                installedSha256={str(p):digest for _,p in EXTRA[name]})
    original={kind:(raw/template[kind][0]['file']) for kind in ('screens','video')}
    for stem,port in EXTRA[name]:
        manifest=stem+'-device.json'
        item=deepcopy(template)
        item.update(port=port,actions=dict(tap=2,swipe=1,back=0))
        for kind,path in original.items():
            row=item[kind][0]
            row['file']=kind+'/'+stem+'-001'+path.suffix
            (raw/row['file']).write_bytes(path.read_bytes())
        write(raw/'tests'/manifest,item)
        rec=dict(manifest=manifest,actions=item['actions'])
        if name=='choice_boundary':
            report.setdefault('captures',[]).append(rec)
        if name=='feedback_boundary':
            report.setdefault('sessions',[]).append(dict(rec,label=stem.removeprefix('boundary-')))
    for path in original.values():
        path.unlink()
    dest=raw/'tests'/(name.replace('_','-')+'.json')
    write(dest,report)
    return dest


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
        self.start(patch.object(rc,'child_env',return_value={'PATH':'stub'},create=True))
        self.start(patch.object(rc,'check_tls',create=True))
        self.start(patch.object(rc,'check_history',create=True))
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

    def test_extra_reports_require_all_installations_and_owner_recordings(self):
        for name,parts in EXTRA.items():
            with self.subTest(name=name):
                raw=self.folder/'tests'/name/'raw'
                dest=extra_media(raw,name,self.digest)
                report=rc.read(dest)
                self.assertEqual(rc.validate(raw,name,self.digest)['recordings'],len(parts))
                for patching in [dict(visualReview='PASS'),dict(status='PASS'),dict(installedSha256={}),
                                 dict(installedSha256=dict(report['installedSha256'],**{'5580':self.digest})),
                                 dict(installedSha256=dict(report['installedSha256'],**{'5582':'f'*64})),
                                 dict(apkSha256='f'*64)]:
                    write(dest,report|patching)
                    with self.assertRaises(ValueError):
                        rc.validate(raw,name,self.digest)
                if name in ('choice_boundary','feedback_boundary'):
                    for key in ('5582','5584'):
                        write(dest,report|dict(installedSha256={key:self.digest}))
                        with self.assertRaises(ValueError):
                            rc.validate(raw,name,self.digest)
                write(dest,report)
                path=raw/'tests'/(parts[0][0]+'-device.json')
                item=rc.read(path)
                for changes in [dict(port=5584),dict(port=5580),dict(video=[]),dict(screens=[]),
                                dict(port=5582.0),dict(status='INTERRUPTED')]:
                    write(path,item|changes)
                    with self.assertRaises(ValueError):
                        rc.validate(raw,name,self.digest)
                write(path,item)
                path.unlink()
                with self.assertRaises(ValueError):
                    rc.validate(raw,name,self.digest)

    def test_extra_crossed_owners_redirection_and_mixed_filename(self):
        raw=self.folder/'tests/choice_boundary/raw'
        dest=extra_media(raw,'choice_boundary',self.digest)
        report=rc.read(dest)
        first,second=[raw/'tests'/row['manifest'] for row in report['captures'][:2]]
        one,two=rc.read(first),rc.read(second)
        for key in ('screens','video','port'):
            write(first,one|{key:two[key]})
            write(second,two|{key:one[key]})
            with self.subTest(swapped=key),self.assertRaises(ValueError):
                rc.validate(raw,'choice_boundary',self.digest)
        write(first,one)
        write(second,two)
        report['captures'][0]['manifest']='../tests/'+first.name
        write(dest,report)
        with self.assertRaises(ValueError):
            rc.validate(raw,'choice_boundary',self.digest)
        self.child.assert_not_called()

    def test_guest_media_cannot_reference_absolute_path_even_inside_archive(self):
        raw=self.folder/'tests/guest_compare/raw'
        extra_media(raw,'guest_compare',self.digest)
        path=raw/'tests/anonymous-device.json'
        data=rc.read(path)
        screen=data['screens'][0]
        screen['file']=(raw/screen['file']).as_posix()
        write(path,data)
        with self.assertRaises(ValueError):
            rc.validate(raw,'guest_compare',self.digest)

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

    def test_unsupported_links_stop_before_child_and_leave_no_output(self):
        with patch.object(Path,'hardlink_to',side_effect=OSError('unsupported')):
            with self.assertRaisesRegex(ValueError,'hard links'):
                rc.capture(self.folder,'pilot')
        self.child.assert_not_called()
        for d in ('tests','screens','video'):
            self.assertFalse(list((self.folder/d).iterdir()))

    def test_installed_hash_in_five_reports(self):
        fake_media(self.raw,self.digest)
        for name in ('catalog','store','media','supply','welcome'):
            report = self.raw/'tests'/(rc.REPORT[name]+'.json')
            obj = dict(apk=self.digest,status='CAPTURED',complete=True)
            write(report,obj)
            with self.subTest(journey=name), self.assertRaises(ValueError):
                rc.validate(self.raw,name,self.digest)
            obj['installedSha256'] = {'5582':self.digest}
            if name in ('media','supply'):
                write(report,obj)
                with self.assertRaises(ValueError):
                    rc.validate(self.raw,name,self.digest)
                obj['installedSha256']['5584'] = self.digest
            write(report,obj)
            self.assertEqual(rc.validate(self.raw,name,self.digest)['recordings'],1)

    def test_layout_needs_fixed_and_demo_primary_and_restored_size(self):
        import layout_journey
        fake_media(self.raw,self.digest)
        path = self.raw/'tests/layout.json'
        info = rc.read(self.raw/'tests/a-device.json')
        screen = asdict(rc.PRIMARY)
        data = dict(status='CAPTURED',apkSha256=self.digest,fullMatrix=True,planned=2,
                    restored=screen,cases=[])
        with patch.object(layout_journey,'SCREENS',(rc.PRIMARY,)):
            for mode in ('demo','fixed'):
                tag = 'layout-'+mode+'-1440-10'
                meta = 'tests/'+tag+'-device.json'
                info = rc.read(self.raw/'tests/a-device.json')
                for kind in ('screens','video'):
                    entry = info[kind][0]
                    original = self.raw/entry['file']
                    entry['file'] = kind+'/'+tag+original.suffix
                    (self.raw/entry['file']).write_bytes(original.read_bytes())
                write(self.raw/meta,info)
                data['cases'].append(dict(id=tag,catalog=mode,expected=screen,actual=screen,recording=meta,
                                          findings=[],files=[info['screens'][0]['file']]))
            for file in ('tests/a-device.json','screens/first.png','video/movie.mp4'):
                (self.raw/file).unlink()
            write(path,data)
            self.assertEqual(rc.validate(self.raw,'layout',self.digest)['recordings'],2)
            for change in (dict(restored=screen|{'dpi':320}),dict(fullMatrix=False),dict(cases=data['cases'][:1]),
                           dict(cases=data['cases'][:1]*2),dict(planned=1)):
                write(path,data|change)
                with self.assertRaises(ValueError):
                    rc.validate(self.raw,'layout',self.digest)
            fixed = data['cases'].pop()
            (self.raw/fixed['recording']).unlink()
            (self.raw/fixed['files'][0]).unlink()
            (self.raw/('video/'+fixed['id']+'.mp4')).unlink()
            write(path,data)
            with self.assertRaises(ValueError):
                rc.validate(self.raw,'layout',self.digest)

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
