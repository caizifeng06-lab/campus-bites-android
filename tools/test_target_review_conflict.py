"""Offline store conflict regression. No Android, sockets or production DB."""
from contextlib import closing, nullcontext
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import target_review_conflict as t
import place_reviews_journey as p
from client_lab import PASSWORD, Proxy, server
from demo_catalog import database


class InProcess(p.Probe):
    def __init__(self,db):
        self.app=Proxy(server.application(db))
        self.tokens={}

    def call(self,who,path,method='GET',body=None,code=200):
        if who and who not in self.tokens:
            self.tokens[who]=self.call(None,'/v1/login','POST',dict(user=who,password=PASSWORD))['token']
        raw=b'' if body is None else json.dumps(body).encode()
        env={'PATH_INFO':path,'REQUEST_METHOD':method,'wsgi.input':BytesIO(raw),
             'CONTENT_LENGTH':str(len(raw)),'CONTENT_TYPE':'application/json'}
        if who:
            env['HTTP_AUTHORIZATION']='Bearer '+self.tokens[who]
        got=[]
        response=b''.join(self.app(env,lambda status,headers:got.append(int(status[:3]))))
        assert got==[code],got
        return json.loads(response)


def node(idx,label,clickable=False):
    return dict(text=label,index=idx,parent=-1,enabled='true',clickable=str(clickable).lower(),
                bounds=f'[20,{idx*52}][200,{idx*52+50}]',**{'content-desc':''})


class ConflictTests(unittest.TestCase):
    def test_store_conflict_in_process_one_failed_refresh_then_new_revision(self):
        with database('fixed') as (db,_):
            with closing(server.connect(db)) as conn,conn:
                for user in (p.A,p.B,p.FIRST):
                    server.create_user(conn,user,PASSWORD)
            path,other=p.fixture(db)
            api=InProcess(db)
            state=p.ledgers(db)
            original=t.prepare(api,path,other)
            updated=t.peer(api,path,original)
            trace=t.Trace(path)
            start=len(p.requests)
            api.app.inject=trace
            api.call(p.A,path,'PUT',p.payload(original['revision'],stars=1,comment=t.OLD,tags=[]),409)
            t.check(p.requests[start:],trace,original,updated,1)
            api.call(p.A,path,code=503)
            t.check(p.requests[start:],trace,original,updated,2)
            self.assertEqual(api.owner(path,'visible'),updated)
            t.check(p.requests[start:],trace,original,updated,3)
            api.call(p.A,path,'PUT',p.payload(updated['revision'],stars=3,comment=p.COMMENT,tags=[]))
            last=api.owner(path,'visible')
            rows=p.requests[start:]
            t.check(rows,trace,original,updated,5)
            api.app.inject=None
            self.assertEqual(t.completed(api,path,other,updated),last)
            self.assertEqual(state,p.ledgers(db))
            for bad in (rows[:1]+rows,rows[:-1],rows[1:],rows[:2]+rows[1:],
                        [dict(rows[0],auth=False),*rows[1:]],[dict(rows[0],path=other),*rows[1:]]):
                with self.assertRaises(AssertionError):
                    t.check(bad,trace,original,updated,5)
            correct=trace.writes[1]
            for invalid in (dict(requestId=trace.writes[0]['requestId']),dict(baseRevision=original['revision']),
                            dict(tags=['unexpected']),dict(comment=t.OLD),dict(stars=1)):
                trace.writes[1]=dict(correct,**invalid)
                with self.assertRaises(AssertionError):
                    t.check(rows,trace,original,updated,5)

    def test_public_star_cannot_substitute_for_personal_star(self):
        rows=[node(1,t.MINE),node(2,'5 星'),node(3,p.COMMENT),node(4,'修改评价',True),node(5,'3 星')]
        t.own_card(rows,5,p.COMMENT)
        for bad in (rows[1:],rows[:1]+rows[2:],rows+[node(0,t.LOCKED)],
                    [rows[0],node(2,'3 星'),*rows[2:],node(7,'5 星')]):
            with self.assertRaises(AssertionError):
                t.own_card(bad,5,p.COMMENT)

    def test_failed_refresh_exposes_no_old_or_new_edit(self):
        good=[node(1,'店铺口碑'),node(2,t.SERVICE),node(3,'刷新评价',True)]
        t.failed_page(good)
        for label in ('确认发布','修改评价','写评价','保存修改','撤回评价',t.OLD):
            with self.assertRaises(AssertionError):
                t.failed_page(good+[node(4,label,True)])
        with self.assertRaises(AssertionError):
            t.failed_page(good[:-1])

    def test_refuse_repo_existing_and_wrong_avd(self):
        with TemporaryDirectory() as root,patch.object(t,'devices',return_value=nullcontext(['emulator-5554'])) as devices, \
                patch.object(t,'install') as install,patch.object(p,'check_apk',return_value='a'*64):
            for out in (p.ROOT/'build'/'private',Path(root)):
                with self.assertRaises(p.Blocked):
                    t.run(out)
            devices.assert_not_called()
            with self.assertRaises(p.Blocked):
                t.run(Path(root)/'capture')
            install.assert_not_called()


if __name__=='__main__':
    unittest.main()
