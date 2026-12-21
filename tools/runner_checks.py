"""Negative controls for the acceptance harness. Fixtures never enter real evidence."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import verify as v


class Guards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ev = Path(tmp.name)
        self.head = '1' * 40
        self.fingerprint = '2' * 64
        self.file = self.ev / 'S0.json'
        self.rows = []
        for key in v.STAGES['S0']:
            d = self.ev / 'artifacts' / key
            d.mkdir(parents=True)
            v.save(d / 'result.json', dict(id=key, count=2, observed='negative control', skipped=0))
            self.rows.append(v.record(key, d, self.ev, 'fixture', 0, 0.1))
        v.write_stage(self.ev, 'S0', self.head, self.fingerprint, self.rows)
        self.assertEqual(self.valid(), 1)

    def valid(self):
        return v.prefix(self.ev, self.head, self.fingerprint)

    def mutate(self, **kw):
        d = v.read(self.file)
        d['checks'][0].update(kw)
        v.save(self.file, d)
        self.assertEqual(self.valid(), 0)

    def test_missing(self):
        (self.ev / self.rows[0]['artifacts'][0]['file']).unlink()
        self.assertEqual(self.valid(), 0)

    def test_hash(self):
        (self.ev / self.rows[0]['artifacts'][0]['file']).write_bytes(b'altered')
        self.assertEqual(self.valid(), 0)

    def test_commit(self):
        self.assertEqual(v.prefix(self.ev, '3' * 40, self.fingerprint), 0)

    def test_change_invalidates(self):
        self.assertEqual(v.prefix(self.ev, self.head, '4' * 64), 0)

    def test_skip(self):
        self.mutate(skipped=1)

    def test_unknown(self):
        self.mutate(id='FICTION')

    def test_zero(self):
        self.mutate(count=0)

    def test_command_failed(self):
        self.mutate(exit=1)

    def test_report_errors(self):
        d = self.ev / 'artifacts/BASE'
        for changes in [dict(skipped=1), dict(count=0), dict(count=False), dict(observed=' '), dict(id='BAD')]:
            with self.subTest(changes=changes):
                result = dict(id='BASE', count=2, skipped=0, observed='negative')
                result.update(changes)
                v.save(d / 'result.json', result)
                with self.assertRaises(ValueError):
                    v.record('BASE', d, self.ev, 'fixture', 0, 0)
        (d / 'result.json').unlink()
        with self.assertRaises(FileNotFoundError):
            v.record('BASE', d, self.ev, 'fixture', 0, 0)

    def test_interrupt_resume(self):
        v.save(self.ev / 'progress.json', dict(stage='S0', status='RUNNING', case='RUNNER'))
        self.assertEqual(self.valid(), 0)
        v.save(self.ev / 'progress.json', dict(stage='S0', status='PASS', case='RUNNER'))
        self.assertEqual(self.valid(), 1)
        self.assertEqual(v.sequence(self.ev, self.head, self.fingerprint, None), list(v.STAGES)[1:])
        self.assertEqual(v.sequence(self.ev, self.head, self.fingerprint, 'S0'), ['S0'])

    def test_tls(self):
        for addr in ('', 'http://127.0.0.1:8765/', 'https://api.qianban.cloud/campus-bites/', 'https://localhost@foreign/'):
            with self.assertRaises(v.Blocked):
                v.isolated(addr)
        v.isolated('https://127.0.0.1:9876/')

    def test_pair(self):
        for ids in ([], ['emulator-5582'], ['emulator-5582']*2, ['emulator-5580','emulator-5582']):
            with self.assertRaises(v.Blocked):
                v.pair(ids)
        v.pair(['emulator-5582','emulator-5584'])

    def test_forbid_external_targets(self):
        with self.assertRaises(v.Blocked):
            v.guard({'CAMPUS_DB': 'production.sqlite'})
        with self.assertRaises(v.Blocked):
            v.guard({'CAMPUS_URL': 'https://api.qianban.cloud/'})

    def test_https_server(self):
        from lab import create_tls, https
        import http.client
        import ssl
        from urllib.parse import urlsplit

        def application(env, start):
            self.assertEqual(env['wsgi.url_scheme'], 'https')
            start('200 OK', [('Content-Type', 'text/plain')])
            return [b'tls-probe']

        cert = create_tls(self.ev / 'temporary')
        with https(application, cert) as (url, context):
            port = urlsplit(url).port
            conn = http.client.HTTPSConnection('127.0.0.1', port, context=context, timeout=5)
            conn.request('GET', '/')
            self.assertEqual(conn.getresponse().read(), b'tls-probe')
            conn.close()
            with self.assertRaises(ssl.SSLCertVerificationError):
                http.client.HTTPSConnection('127.0.0.1', port, timeout=5).connect()
        with self.assertRaises(v.Blocked):
            with https(application, self.ev/'missing.crt'):
                self.fail('missing certificate accepted')

    def test_real_nonzero(self):
        code = v.execute([[sys.executable,'-c','import sys;sys.exit(13)']], self.ev / 'probe.txt')
        self.assertEqual(code, 13)


if __name__ == '__main__':
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    with (target / 'tests.log').open('w', encoding='utf-8') as out:
        result = unittest.TextTestRunner(stream=out, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Guards))
    print((target / 'tests.log').read_text(encoding='utf-8'))
    if not result.wasSuccessful() or result.skipped or not result.testsRun:
        raise SystemExit(1)
    v.save(target / 'result.json', dict(id='RUNNER', count=result.testsRun, skipped=0,
        observed=f'{result.testsRun} 项故障注入与恢复断言通过，涵盖证据丢失、改动、错误结果、中断、环境隔离、双端缺失。'))
