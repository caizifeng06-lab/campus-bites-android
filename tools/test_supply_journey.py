"""Offline US01 checks. Never creates an emulator or starts a web listener."""
from contextlib import closing
import gzip
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
from zipfile import ZipFile

import supply_journey as sj
from client_lab import database, server
import catalog_store as store


class Offline(unittest.TestCase):
    def test_pair_rejects_daily_alias_or_changed_owner_before_install(self):
        with patch.object(sj, 'avd_name', return_value='daily'), patch.object(sj, 'adb') as adb:
            for ids in [('emulator-5582', 'emulator-5580'), ('emulator-5582',)*2,
                        ('emulator-5582', 'emulator-5584')]:
                with self.assertRaises(sj.Blocked):
                    sj.owners(ids)
            adb.assert_not_called()

    def test_debug_only_and_matching_tls(self):
        with TemporaryDirectory() as folder:
            apk, cert = Path(folder)/'debug.apk', Path(folder)/'leaf.crt'
            cert.write_bytes(b'lab')
            def build(dex, leaf=b'lab'):
                with ZipFile(apk, 'w') as z:
                    z.writestr('classes.dex', dex)
                    z.writestr('res/raw/lab_leaf.crt', leaf)
            debug = b'https://127.0.0.1:9443/'
            build(debug)
            self.assertEqual(len(sj.check_apk(apk, cert)), 64)
            for dex, leaf in [(b'', b'lab'), (debug, b'other'), (debug+b'api.qianban.cloud', b'lab')]:
                build(dex, leaf)
                with self.assertRaises(sj.Blocked):
                    sj.check_apk(apk, cert)

    def test_watch_observes_only_fresh_selection_without_saving_identity(self):
        observer = sj.Watch()
        start = Mock()
        env = dict(PATH_INFO='/v2/selection', HTTP_AUTHORIZATION='secret')
        body = json.dumps(dict(items=[dict(id=sj.TARGET, priceCents=1000, credential='secret')],
                               catalog_version=8, owner='secret')).encode()
        for payload in [body, gzip.compress(body)]:
            n = len(observer.events)
            with self.assertRaises(AssertionError):
                observer.check(n, 8, 1000)
            chunks = [payload[:4],payload[4:]]
            self.assertEqual(b''.join(observer(lambda *_: iter(chunks), env, start)), payload)
            observer.check(n, 8, 1000)
            for version, cents in [(8, None), (9, 1000), (8, 1100)]:
                with self.assertRaises(AssertionError):
                    observer.check(n, version, cents)
        self.assertNotIn('secret', repr(observer.events))

    def test_omission_not_legacy_empty_array(self):
        observer = sj.Watch()
        for fields, ok in [(dict(ingredientMode='omit'), True), ({}, False),
                           (dict(ingredientMode='omit', tags=[], knownFree=[]), False)]:
            raw = json.dumps(dict(operation='价格变更', item=fields, proof='secret')).encode()
            env = {'PATH_INFO':'/v1/changes','REQUEST_METHOD':'POST','wsgi.input':BytesIO(raw),
                   'CONTENT_LENGTH':str(len(raw))}
            def handler(environ, _):
                self.assertEqual(environ['wsgi.input'].read(), raw)
                return [b'{}']
            observer(handler, env, Mock())
            self.assertEqual(observer.omitted[-1], ok)
            self.assertNotIn('secret', repr(observer.__dict__))

    def test_disabled_path_needs_both_anchors_and_correct_comparison_column(self):
        def node(label,x):
            return {'text':label, 'content-desc':'', 'bounds':f'[{x},80][{x+30},130]'}
        anchors = [node('纠错',85),node('加入对比',85)]
        sj.check_unselectable(anchors)
        for bad in [anchors[:1],anchors+[node('就吃这个',85)]]:
            with self.assertRaises(AssertionError):
                sj.check_unselectable(bad)
        names = [node(sj.NAME,25),node('宫保鸡丁饭',810)]
        sj.check_comparison(names+[node('选这道',875)])
        for bad in [names,names+[node('选这道',25)],names+[node('选这道',50),node('选这道',870)]]:
            with self.assertRaises(AssertionError):
                sj.check_comparison(bad)

    def test_writes_need_single_real_authenticated_request(self):
        path = '/v1/changes'
        ok = dict(path=path,method='POST',status=200,auth=True)
        with patch.object(sj,'requests',[ok]):
            sj.writes(0,path)
            with self.assertRaises(AssertionError):
                sj.writes(1,path)
        for invalid in [[ok,ok],[dict(ok,status=409)],[dict(ok,auth=False)],[dict(ok,method='GET')]]:
            with patch.object(sj,'requests',invalid),self.assertRaises(AssertionError):
                sj.writes(0,path)

    def test_chain_against_real_temporary_store_and_clock(self):
        with database('fixed') as (db,clock), closing(server.connect(db)) as c:
            sj.configure(db)
            with c:
                for name,role in [(sj.A,'student'),(sj.B,'maintainer')]:
                    c.execute("INSERT INTO users VALUES(?,?,X'00',X'00',?,0,NULL)",(name,name,role))
                c.execute("INSERT INTO menu_scopes VALUES(?,?)",(sj.B,'粤海'))
            before = sj.snapshot(db)
            for op,price in sj.STEPS.items():
                clock.return_value += 120
                source = before['offer']
                item = {key:source[key] for key in ('id','name','place','stall','campus','spec','revision','checked','period')}
                if price is not None:
                    item.update(price=price,ingredientMode='omit')
                key = str(uuid4())
                with c:
                    store.create(c,dict(name=sj.A,role='student'),dict(id=key,operation=op,proof=sj.note(op),item=item))
                self.assertEqual(sj.pending(db, before, op), key)
                with c:
                    store.review(c,dict(name=sj.B,role='maintainer'),key,dict(ok=True,reason=sj.reason(op)))
                after = sj.snapshot(db)
                sj.accepted(db, key, before, after, op)
                for bad in [dict(name='同名串店'), dict(revision=source['revision']),
                            dict(priceCents=source['priceCents']),dict(media={'invalid':True})]:
                    with self.assertRaises(AssertionError):
                        sj.transition(before, after | dict(offer=after['offer'] | bad), op)
                if op == '价格变更':
                    for bad in [dict(tags=[]), dict(knownFree=[]), dict(ingredientExpiresAt=after['offer']['expiresAt'])]:
                        with self.assertRaises(AssertionError):
                            sj.transition(before, after | dict(offer=after['offer'] | bad), op)
                with self.assertRaises(AssertionError):
                    sj.transition(before, after | dict(catalog_version=before['catalog_version']+2), op)
                before = after


if __name__ == '__main__':
    unittest.main()
