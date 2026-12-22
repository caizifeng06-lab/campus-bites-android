"""US09 recovery fault assertions on loopback HTTPS and synthetic ledgers."""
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
import recovery_journey as j
from supply_journey import snapshot, public_api


def event(path,status=200,auth=True,method='POST'):
    return dict(path=path,method=method,status=status,auth=auth)


class RecoveryTests(unittest.TestCase):
    def test_no_implicit_writes_or_automatic_preview(self):
        login=[event('/v1/login',auth=False),event('/v2/me',method='GET'),event('/v2/selection')]
        j.no_replay(login)
        for path in (j.MEALS,'/v2/me/history','/v2/me/undo',j.TRIAL,'/v2/me/feedback'):
            with self.assertRaises(AssertionError):
                j.no_replay(login+[event(path)])
        with self.assertRaises(AssertionError):
            j.no_replay(login+[event('/v2/me/requests/other',method='GET')])
        j.denied([event(j.TRIAL,401)],j.TRIAL)
        for wrong in ([],[event(j.TRIAL,403)],[event(j.MEALS,401)],[event(j.TRIAL,401,False)],
                      [event(j.TRIAL,401),event(j.TRIAL,401)]):
            with self.assertRaises(AssertionError):
                j.denied(wrong,j.TRIAL)
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'private')
            avds.assert_not_called()
            adb.assert_not_called()

    def test_selected_option_must_match_its_own_parent(self):
        nodes=[dict(index=0,parent=-1,text='',selected='true'),
               dict(index=1,parent=0,text='喜欢',selected='false'),
               dict(index=2,parent=-1,text='太油',selected='false')]
        self.assertTrue(j.selected(nodes,'喜欢'))
        self.assertFalse(j.selected(nodes,'太油'))
        self.assertFalse(j.selected(nodes,'不喜欢'))
        nodes[0].update(selected='false',checked='true')
        self.assertTrue(j.selected(nodes,'喜欢'))
        self.assertFalse(j.selected(nodes,'太油'))

    def test_real_expiry_reauth_and_other_writer(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            tls=ssl.create_default_context(cafile=str(client_lab.CERT))
            def call(path,data,auth='',code=200):
                headers={'Content-Type':'application/json'}
                if auth:
                    headers['Authorization']='Bearer '+auth
                with closing(HTTPSConnection('127.0.0.1',urlsplit(url).port,context=tls,timeout=15)) as c:
                    c.request('POST',path,json.dumps(data),headers)
                    response=c.getresponse()
                    value=json.loads(response.read())
                    self.assertEqual(response.status,code)
                    return value
            def login(user):
                return call('/v1/login',dict(user=user,password=client_lab.PASSWORD))['token']
            a=login(j.A)
            b=login(j.B)
            before=j.identity(db,j.A)
            item=snapshot(db)
            ctx=dict(j.SCOPE,revision=item['offer']['revision'],**{k:item[k] for k in public_api.PINS})
            trial=dict(base=0,offer=j.TARGET,context=ctx,**{k:j.FEEDBACK[k] for k in ('action','rating','note')})
            details=dict(offer=j.TARGET,context=ctx,**j.FEEDBACK)
            write=dict(base=0,requestId=uuid4().hex,data=details)
            j.expire(db)
            for path,data in [(j.TRIAL,trial),(j.MEALS,write)]:
                where=len(j.requests)
                call(path,data,a,401)
                j.denied(j.requests[where:],path)
            self.assertEqual(call(j.TRIAL,trial,b)['base'],0)
            self.assertEqual(j.identity(db,j.B)['meals'],[])
            a=login(j.A)
            self.assertEqual(call(j.TRIAL,trial,a)['base'],0)
            self.assertEqual(j.identity(db,j.A),before)
            call(j.MEALS,write,a)
            after=j.identity(db,j.A)
            j.saved(before,after,'trial')
            for key,bad in [('note',''),('priceCents',999),('comment',''),('offer',''),('action','仅记录')]:
                with self.assertRaises(AssertionError):
                    j.saved(before,dict(after,meals=[after['meals'][0]|{key:bad}]),'trial')
            self.assertFalse(j.identity(db,j.B)['meals'])

    def test_two_post_commit_401_paths_recover_only_by_original_id(self):
        for mode in ('snapshot401','receipt401'):
            with self.subTest(mode=mode),TemporaryDirectory() as tmp, \
                    patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                    client_lab.sandbox([]) as (db,url,proxy,clock):
                tls=ssl.create_default_context(cafile=str(client_lab.CERT))
                headers={'Content-Type':'application/json'}
                def call(path,body=None,code=200):
                    with closing(HTTPSConnection('127.0.0.1',urlsplit(url).port,context=tls,timeout=12)) as c:
                        c.request('GET' if body is None else 'POST',path,
                                  None if body is None else json.dumps(body),headers)
                        response=c.getresponse()
                        raw=response.read()
                        self.assertEqual(response.status,code)
                        if path==j.MEALS and mode=='receipt401':
                            self.assertEqual(raw,b'{')
                            return
                        return json.loads(raw)
                def login():
                    headers.clear()
                    headers['Content-Type']='application/json'
                    login=call('/v1/login',dict(user=j.A,password=client_lab.PASSWORD))
                    headers['Authorization']='Bearer '+login['token']
                login()
                item=snapshot(db)
                ctx=dict(j.SCOPE,revision=item['offer']['revision'],**{k:item[k] for k in public_api.PINS})
                original=uuid4().hex
                data=dict(offer=j.TARGET,context=ctx,**j.FEEDBACK)
                before=j.identity(db,j.A)
                proxy.inject=j.AfterCommit(db,mode)
                start=len(j.requests)
                call(j.MEALS,dict(base=0,requestId=original,data=data))
                lookup=j.RECEIPTS+original
                call(lookup if mode=='receipt401' else '/v2/me',code=401)
                trace=j.requests[start:]
                j.after_denied(trace,original,mode)
                with self.assertRaises(AssertionError):
                    j.after_denied(trace+[trace[0]],original,mode)
                proxy.inject=None
                saved=j.identity(db,j.A)
                j.saved(before,saved,'save')
                login()
                start=len(j.requests)
                receipt=call(lookup)
                self.assertEqual(receipt['result']['id'],saved['meals'][0]['id'])
                self.assertEqual(call('/v2/me')['revision'],saved['revision'])
                j.only_lookup(j.requests[start:],original)
                for events in (j.requests[start:]+[trace[0]],j.requests[start:][::-1]):
                    with self.assertRaises(AssertionError):
                        j.only_lookup(events,original)
                with self.assertRaises(AssertionError):
                    j.only_lookup(j.requests[start:],'other')
                self.assertEqual(j.identity(db,j.A),saved)

    def test_existing_manual_conflict_and_deletion(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            j.seed_manual(db)
            before=j.identity(db,j.A)
            changed=j.other_edit(db,'changed')
            self.assertEqual(changed['meals'][0]['name'],j.OTHER_NAME)
            self.assertEqual(changed['meals'][0]['id'],before['meals'][0]['id'])
            self.assertEqual(changed['revision'],before['revision']+1)
            removed=j.other_edit(db,'deleted')
            self.assertEqual(removed['meals'],[])
            self.assertEqual(removed['revision'],before['revision']+2)
            for mode in ('manual','edit'):
                if mode=='edit':
                    j.seed_manual(db)
                initial=j.identity(db,j.A)
                fields=dict(j.MANUAL)
                fields.pop('offer')
                if mode=='edit':
                    fields['id']=initial['meals'][0]['id']
                    fields.pop('source')
                j._fixture(db,j.A,'meals',**fields)
                result=j.identity(db,j.A)
                j.saved(initial,result,mode)
                with self.assertRaises(AssertionError):
                    j.saved(initial,dict(result,meals=[result['meals'][0]|{'spec':''}]),mode)
                j.other_edit(db,'deleted')


if __name__=='__main__':
    unittest.main()
