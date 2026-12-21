"""US08 late receipts on genuine temporary loopback HTTPS. No Android device."""
from contextlib import closing
from http.client import HTTPSConnection
import json
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import client_lab
from lab import create_tls
import late_receipt_journey as j


class LateReceiptTests(unittest.TestCase):
    def verify_case(self,mode):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            tls=ssl.create_default_context(cafile=str(client_lab.CERT))
            headers={'Content-Type':'application/json'}
            def call(path,data=None,code=200,broken=False):
                with closing(HTTPSConnection('127.0.0.1',urlsplit(url).port,context=tls,timeout=12)) as conn:
                    conn.request('GET' if data is None else 'POST',path,
                                 None if data is None else json.dumps(data),headers)
                    answer=conn.getresponse()
                    raw=answer.read()
                    self.assertEqual(answer.status,code)
                    if broken:
                        self.assertEqual(raw,b'{')
                        return None
                    return json.loads(raw)
            auth=call('/v1/login',dict(user=j.A,password=client_lab.PASSWORD))
            headers['Authorization']='Bearer '+auth['token']
            before=j.identity(db,j.A)
            item=j.supply.snapshot(db)
            ctx=dict(j.SCOPE,revision=item['offer']['revision'],
                     **{k:item[k] for k in j.supply.public_api.PINS})
            key=uuid4().hex
            data=dict(requestId=key,base=before['revision'],data=dict(offer=j.TARGET,context=ctx))
            if mode in j.INVALID:
                answer=j.invalidate(db,clock,mode)
                self.assertNotEqual(answer['status'],'供应')
                start=len(j.requests)
                call(j.MEALS,data,409)
                self.assertEqual(j.identity(db,j.A),before)
                self.assertEqual(j.rejected(j.requests[start:]),409)
                return
            hook=j.Interleave(mode,db,clock,before)
            proxy.inject=hook
            start=len(j.requests)
            saved=call(j.MEALS,data,broken=mode!='late')
            if mode=='late':
                self.assertEqual(saved['requestId'],key)
            else:
                lookup=call(j.RECEIPTS+key)
                self.assertNotIn('result',lookup)
                self.assertEqual('liveMealId' in lookup,mode=='stale')
            loaded=call(j.ME)
            if mode=='stale':
                self.assertEqual(loaded['revision'],lookup['revision'])
                self.assertLess(loaded['revision'],lookup['currentRevision'])
                self.assertEqual(call(j.RECEIPTS+key),lookup)
                loaded=call(j.ME)
                self.assertEqual(lookup['liveMealId'],loaded['meals'][1]['id'])
            self.assertEqual(loaded['meals'][0]['priceCents'],770)
            self.assertEqual(len(loaded['meals']),1 if mode=='deleted' else 2)
            result=hook.check(j.requests[start:])
            self.assertNotIn(key,repr(result))
            self.assertNotIn(auth['token'],repr(result))
            self.assertNotIn(loaded['meals'][0]['id'],repr(result))
            self.assertNotIn(j.A,repr(result))

    def test_advanced_head_and_deleted_target(self):
        for mode in ('late','stale','deleted'):
            with self.subTest(mode=mode):
                self.verify_case(mode)

    def test_sold_and_expired(self):
        for mode in ('sold','expired'):
            with self.subTest(mode=mode):
                self.verify_case(mode)

    def test_fail_closed(self):
        write=dict(path=j.MEALS,method='POST',auth=True,status=200)
        read=dict(path=j.ME,method='GET',auth=True,status=200)
        lookup=dict(read,path=j.RECEIPTS+'private')
        valid=[write,lookup,read,lookup,read]
        self.assertNotIn('private',repr(j.wire(valid,'private','stale')))
        for wrong in (valid[1:],valid[:-1],valid+[write],valid+[dict(write,path='/v2/preview')],
                      [write,dict(lookup,path=j.RECEIPTS+'other'),*valid[2:]],
                      [write,dict(lookup,auth=False),*valid[2:]]):
            with self.assertRaises(AssertionError):
                j.wire(wrong,'private','stale')
        for label in ('已记录','撤销修改','撤销记餐','已记入就餐记录','核对并重试'):
            with self.assertRaises(AssertionError):
                j.assert_no_receipt([dict(text=label)])
        with patch.object(j,'devices') as devices,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'evidence')
            devices.assert_not_called()
            adb.assert_not_called()


if __name__=='__main__':
    unittest.main()
