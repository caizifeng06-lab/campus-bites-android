"""Exercise the persistent console sandbox on an ephemeral loopback port only."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from contextlib import closing, contextmanager
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener
from uuid import uuid4

if __package__:
    from . import connected_service as lab
else:
    import connected_service as lab
from test_media_changes import sample


class Connected(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name).resolve()
        cls.seed = cls.folder / 'seed.sqlite'
        cls.digest = lab.export_seed(cls.seed)
        cls.state = cls.folder / 'preview'
        lab.initialize(cls.state, cls.seed, cls.digest)
        cls.accounts = json.loads((cls.state / 'accounts.json').read_text('utf8'))

    def test_refuse_foreign_existing_or_incomplete_state(self):
        with self.assertRaises(FileExistsError):
            lab.initialize(self.state, self.seed, self.digest)
        with self.assertRaises(FileExistsError):
            lab.export_seed(self.seed)
        for path in (lab.ROOT / 'should-not-exist', Path("relative"), self.folder / 'production'):
            with self.assertRaises(ValueError):
                lab.initialize(path, self.seed, self.digest)
        with self.assertRaises(ValueError):
            lab.initialize(self.folder / 'corrupted', self.seed, '0'*64)
        empty = self.folder / 'empty'
        empty.mkdir(mode=0o700)
        with self.assertRaises((ValueError, FileNotFoundError)):
            with lab.demo_clock(empty):
                self.fail()
        self.assertEqual(list(empty.iterdir()), [])
        if os.name == 'posix':
            for file in (self.state, self.state/'accounts.json', self.state/'console.sqlite', self.seed):
                self.assertFalse(file.stat().st_mode & 0o077)

    def test_seed_no_sessions_independent_logins_and_moving_clock(self):
        with closing(lab.readonly(self.seed)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM sessions').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM admin_operators').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM menu_places').fetchone()[0], 84)
            self.assertEqual(c.execute('SELECT count(*) FROM menu_offers').fetchone()[0], 256)
            self.assertEqual(c.execute('SELECT count(*) FROM reviews').fetchone()[0], 2194)
        second = self.folder / 'second'
        lab.initialize(second, self.seed, self.digest)
        other = json.loads((second / 'accounts.json').read_text('utf8'))
        self.assertEqual(set(other), {'review_a','review_b','review_c','operator_a'})
        self.assertFalse(set(other.values()) & set(self.accounts.values()))
        self.assertTrue(all(len(p) >= 24 for p in other.values()))
        with lab.demo_clock(second):
            before = lab.policy.now()
        time.sleep(1.05)
        with lab.demo_clock(second):
            self.assertGreater(lab.policy.now(), before)
        self.assertLessEqual(abs(lab.policy.now() - time.time()), 2)

    @contextmanager
    def running(self):
        with lab.service(self.state, 0) as server:
            self.assertEqual(server.server_address[0], '127.0.0.1')
            self.url = f'http://127.0.0.1:{server.server_port}/console-api'
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval':.05})
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join(5)

    def call(self, path, token='', data=None, expected=200, raw=False):
        req = Request(self.url + path, headers={'Origin':'https://campus-admin.qianban.cloud'})
        if token:
            req.add_header('Authorization','Bearer '+token)
        if data is not None:
            req.add_header('Content-Type','application/json')
            req.data = json.dumps(data).encode()
        try:
            r = build_opener(ProxyHandler({})).open(req,timeout=10)
        except HTTPError as e:
            r = e
        with r:
            self.assertEqual(r.status, expected, path)
            return r.read() if raw else json.load(r)

    def login(self, person):
        return self.call('/v1/login', data={'user':person,'password':self.accounts[person]})['token']

    def test_real_session_expiry_and_no_student_ledger(self):
        with self.running(), patch.object(lab.server,'SESSION_SECONDS',1):
            token = self.login('operator_a')
            self.call('/v2/me/report',token,expected=404)
            self.call('/v1/register',data={},expected=404)
            time.sleep(1.1)
            self.call('/v2/admin/session',token,expected=401)

    def test_live_gateway_moderation_heat_images_and_restart(self):
        query = '?' + urlencode(dict(campus='粤海', period='午餐'))
        with self.running():
            writer = self.login('review_a')
            reader = self.login('review_b')
            session = self.call('/v2/admin/session', reader)
            self.assertGreater(session['expires'], time.time())
            self.assertLessEqual(session['expires'], time.time() + 8 * 3600 + 2)
            summary = self.call('/v2/admin/summary'+query, reader)
            self.assertTrue(summary['verified'])
            self.assertTrue(summary['heat']['places'])
            self.assertTrue(any(row['views24h'] for row in summary['heat']['items']))
            changes = self.call('/v2/admin/changes'+query+'&limit=100', reader)['items']
            pending = next(x for x in changes if x['result']=='待审核')
            key = pending['item']['id']
            self.assertEqual(pending['item']['priceCents'], 1350)
            decision = self.call('/v1/changes/'+pending['id']+'/review', reader,
                                 dict(ok=True, reason='隔离复核'))
            self.assertEqual(decision['result'], '已采纳')
            catalog = self.call('/v1/catalog'+query+'&day='+summary['day'], reader)
            item = next(x for x in catalog['items'] if x['id']==key)
            self.assertEqual(item['priceCents'], 1350)
            self.assertTrue(self.call(item['media']['url'], reader, raw=True))
            now = catalog['server_time']
            proposal = dict(id=str(uuid4()), offer=key, revision=item['revision'], operation='submit',
                            reason='隔离图片', base=catalog['media_version'],
                            photo=dict(kind='本店实拍', author='样例', license='作者授权', consent=True,
                                       capturedAt=now-120, validUntil=now+86400, jpeg=sample(32)))
            self.assertEqual(self.call('/v2/media-changes',writer,proposal)['state'],'pending')
            photos = self.call('/v2/admin/media?'+urlencode(dict(campus='粤海',status='pending')),reader)
            row = next(x for x in photos['items'] if x['id']==proposal['id'])
            path = '/v2/admin/media/'+row['id']+'/actions'
            approve = dict(requestId=str(uuid4()),action='approve',offerId=key,reason='隔离核查',
                           base=row['base'],assetRevision=row['assetRevision'])
            self.call(path,writer,approve,403)
            self.assertEqual(self.call(path,reader,approve|dict(requestId=str(uuid4())))['state'],'approved')
        with self.running():
            token = self.login('review_b')
            items = self.call('/v1/catalog'+query+'&day='+summary['day'],token)['items']
            item = next(x for x in items if x['id']==key)
            self.assertEqual(item['priceCents'],1350)
            self.assertEqual(item['media']['kind'],'本店实拍')
            self.assertTrue(self.call(item['media']['url'],token,raw=True))
            self.call('/v1/logout', token, {})
            self.call('/v2/admin/session',token,expected=401)
