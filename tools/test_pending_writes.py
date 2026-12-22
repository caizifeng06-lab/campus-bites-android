"""Pending write checks without Android or network access."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pending_writes as p
from client_lab import PASSWORD, server
from demo_catalog import database
from journal_ui import _fixture


class PendingTests(unittest.TestCase):
    def test_wire_fails_closed_on_other_id_extra_writes_or_missing_lookup(self):
        write=dict(method='POST',path=p.PROFILE,status=200,auth=True)
        lookup=dict(method='GET',path=p.LOOKUP+'token',status=200,auth=True)
        lost=[write,lookup,lookup]
        result=p.prove(lost,p.PROFILE,'token','lost')
        self.assertNotIn('token',json.dumps(result))
        self.assertEqual(result['writes'],1)
        self.assertEqual(result['lookups'],[200,200])
        for invalid in ([write,lookup],lost+[write],[write,lookup,dict(lookup,path=p.LOOKUP+'other')],
                        [write,dict(lookup,auth=False),lookup],lost+[dict(write,path=p.MARKS)],
                        [dict(write,status=409),lookup,lookup],[write,lookup,dict(lookup,status=404)]):
            with self.assertRaises(AssertionError):
                p.prove(invalid,p.PROFILE,'token','lost')
        absent=dict(lookup,status=404)
        mark=dict(write,path=p.MARKS)
        self.assertEqual(p.prove([absent,mark],p.MARKS,'token','offline')['lookups'],[404])
        for bad in ([mark,absent],[lookup,mark],[absent,mark,mark],[absent,write]):
            with self.assertRaises(AssertionError):
                p.prove(bad,p.MARKS,'token','offline')

    def test_loss_is_after_commit_and_only_first_lookup_is_dropped(self):
        fault=p.Lost(p.PROFILE)
        fault.release.set()
        calls=[]
        def app(env,send):
            calls.append(env['PATH_INFO'])
            return [b'ok']
        for path,body in ((p.PROFILE,b'{'),(p.LOOKUP+'id',b'{'),(p.LOOKUP+'id',b'ok'),
                          (p.MARKS,b'ok'),(p.PROFILE,b'ok')):
            self.assertEqual(fault(app,{'PATH_INFO':path},None),[body])
        self.assertEqual(len(calls),5)
        self.assertTrue(fault.committed.is_set() and fault.dropped and not fault.timeout)

    def test_only_visible_disabled_action_is_sufficient(self):
        text=dict(text='确认避雷',index=1,parent=0,clickable='false',enabled='true',
                  bounds='[1,5][30,40]',**{'content-desc':''})
        hit=dict(text,index=0,parent=-1,text='',clickable='true',enabled='false')
        p.locked([hit,text],'确认避雷')
        for bad in ([hit],[dict(hit,enabled='true'),text],[text]):
            with self.assertRaises(AssertionError):
                p.locked(bad,'确认避雷')

    def test_no_credentials_in_public_listing(self):
        rows=[dict(text=t) for t in (p.NAME,p.CHANGED)]
        p.public_listing(rows+[dict(editable='true',text='番茄滑蛋')])
        for node in (dict(text='登录食间'),dict(password='true'),dict(editable='true',text='secret'),
                     dict(hint='账号'),dict(text='studentb'),dict(editable='true',text='',hint='账号')):
            with self.assertRaises(p.Blocked):
                p.public_listing(rows+[node])

    def test_fixed_private_receipt_and_real_reprice(self):
        with database('fixed') as (db,_):
            name=p.new_name()
            with closing(server.connect(db)) as c,c:
                server.create_user(c,name,PASSWORD)
            before=p.identity(db,name)
            result=_fixture(db,name,'profile',budget=12,onboardingState='completed')
            self.assertEqual(p.key_for(db,name,0,p.PROFILE),result['requestId'])
            p.profile_change(before,p.identity(db,name))
            with self.assertRaises(AssertionError):
                p.key_for(db,name,0,p.MARKS)
            wrong=p.identity(db,name)
            wrong['profile']['budget']=15
            with self.assertRaises(AssertionError):
                p.profile_change(before,wrong)
            delta=p.entry._reprice(db,p.NAME)
            self.assertEqual((delta['oldCents'],delta['newCents']),(1000,1100))

    def test_no_install_on_existing_dir_or_repo(self):
        with TemporaryDirectory() as d,patch.object(p,'devices') as devices:
            for out in (Path(d),p.ROOT/'build'/'private-pending'):
                with self.assertRaises(p.Blocked):
                    p.run(out)
            devices.assert_not_called()

    def test_wrong_avd_stops_before_install_or_opening_the_sandbox(self):
        from contextlib import nullcontext
        with TemporaryDirectory() as d,patch.object(p,'check_apk',return_value='a'*64), \
                patch.object(p,'devices',return_value=nullcontext(['emulator-5554'])), \
                patch.object(p,'install') as install,patch.object(p,'sandbox') as sandbox:
            out=Path(d)/'new'
            with self.assertRaises(p.Blocked):
                p.run(out)
            install.assert_not_called()
            sandbox.assert_not_called()
            report=json.loads((out/'tests/pending-writes.json').read_text(encoding='utf8'))
            self.assertEqual(report['status'],'INCOMPLETE')


if __name__=='__main__':
    unittest.main()
