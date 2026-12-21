"""P0 US08. No device, network, captured identities, or real clipboard."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import history_boundary as h
from client_lab import PASSWORD, database, server
from storage_ui import identity


def event(path,status=200):
    return dict(method='POST',auth=True,status=status,path=path)


def labels(*values):
    return [dict(text=text,bounds=f'[20,{index*90}][380,{index*90+60}]')
            for index,text in enumerate(values,1)]


class HistoryBoundaryTest(unittest.TestCase):
    def test_roles_are_bound_to_the_right_dish(self):
        pairs=[('番茄滑蛋饭','当时选定'),('宫保鸡丁饭','当时备选'),('菌菇汤面','当时备选')]
        values=[text for pair in pairs for text in pair]
        self.assertEqual(h.visible_rows(labels(*values)),pairs)
        for wrong in (values[:-1],values+values[:2],[values[0],values[3],values[2],values[1]]+values[4:]):
            with self.assertRaises(AssertionError):
                h.visible_rows(labels(*wrong))

    def test_only_expected_requests_can_change_the_ledger(self):
        viewed=event('/v2/selection/inspect')
        history=event('/v2/me/history')
        saved=event('/v2/me/meals')
        h.wire([viewed])
        h.wire([history],'history')
        h.wire([saved,event('/v2/selection')],'meals')
        for bad in ([history],[saved],[event('/v2/preview')],[event('/v2/me/marks')],[event('/v2/me/meals',409)]):
            with self.assertRaises(AssertionError):
                h.wire(bad)
        with self.assertRaises(AssertionError):
            h.wire([saved,saved],'meals')
        with self.assertRaises(AssertionError):
            h.wire([dict(event('/v2/me',401),method='GET')])
        with self.assertRaises(AssertionError):
            h.wire([dict(history,auth=False)],'history')

    def test_blank_until_an_explicit_paste(self):
        def fields(name):
            return [dict(editable='true',text=s) for s in (name,h.SCOPE['day'],'')]
        h.form(fields(''),False)
        h.form(fields(h.PASTE),True)
        for wrong,ready in (([],False),(fields('other'),False),(fields(h.PASTE),False),(fields(''),True)):
            with self.assertRaises(AssertionError):
                h.form(wrong,ready)

    def test_history_and_same_name_records_in_a_fresh_fixed_ledger(self):
        with database('fixed') as (db,_),closing(server.connect(db)) as c:
            with c:
                server.create_user(c,h.A,PASSWORD)
                key='Bearer '+server.login(c,h.A,PASSWORD)['token']
            def mutate(area,**data):
                before=identity(db,h.A)
                body=dict(base=before['revision'],requestId=str(uuid4()),data=data)
                with c:
                    server.route(c,'POST','/v2/me/'+area,key,body)
                return identity(db,h.A)
            empty=identity(db,h.A)
            rank=server.route(c,'POST','/v2/selection',key,h.SCOPE)
            ids=[r['id'] for r in rank['items']]
            context=dict(h.SCOPE,revision=rank['items'][0]['revision'],
                         **{k:rank[k] for k in ('catalog_version','media_version','config_version')})
            history=mutate('history',context=context,chosen=ids[0],ids=ids,day=h.SCOPE['day'],period='午餐')
            h.only_history(empty,history)
            wrong=deepcopy(history)
            wrong['history'][0]['chosen']=ids[1]
            with self.assertRaises(AssertionError):
                h.only_history(empty,wrong)
            noon=dict(name=h.PASTE,day=h.SCOPE['day'],period='午餐')
            pasted=mutate('meals',source='粘贴',**noon)
            h.transition(history,pasted,'paste')
            key1=pasted['meals'][0]['id']
            edited=mutate('meals',id=key1,day=h.YESTERDAY,period='晚餐',priceCents=1250)
            h.transition(pasted,edited,'edit')
            for patch in (dict(id='lost'),dict(source='手填'),dict(priceCents=0),dict(offer=ids[1])):
                bad=deepcopy(edited)
                bad['meals'][0].update(patch)
                with self.assertRaises(AssertionError):
                    h.transition(pasted,bad,'edit')
            both=mutate('meals',source='手填',**noon)
            h.transition(edited,both,'type')
            snapshot=server.route(c,'GET','/v2/me',key,{})
            h.readback(snapshot,both)
            deleted=mutate('meals',id=key1,delete=True)
            h.transition(both,deleted,'delete')
            with self.assertRaises(AssertionError):
                h.readback(snapshot,deleted)
            with self.assertRaises(AssertionError):
                h.transition(both,dict(deleted,meals=edited['meals']),'delete')

    def test_interrupted_install_is_never_a_capture_or_a_reusable_folder(self):
        with TemporaryDirectory() as tmp,patch.object(h,'devices') as devices,patch.object(h,'adb') as adb, \
                patch.object(h,'source',return_value=('head','tree')),patch.object(h,'check_apk',return_value='digest'):
            dest=Path(tmp)/'artifacts'
            devices.return_value.__enter__.side_effect=h.Blocked('sensitive failure context')
            with self.assertRaises(h.Blocked):
                h.run(dest)
            raw=(dest/'tests'/'history-boundary.json').read_text(encoding='utf8')
            report=json.loads(raw)
            self.assertEqual((report['status'],report['failureType']),('INCOMPLETE','Blocked'))
            self.assertIs(report['formalRound'],False)
            self.assertNotIn('sensitive',raw)
            with self.assertRaises(h.Blocked):
                h.run(dest)
            devices.assert_called_once()
            adb.assert_not_called()

    def test_unmanaged_serial_and_non_private_paths_stop_before_adb(self):
        with TemporaryDirectory() as tmp,patch.object(h,'devices') as devices,patch.object(h,'adb') as adb, \
                patch.object(h,'avd_name') as avd,patch.object(h,'check_apk') as apk:
            for path in (Path(tmp),h.ROOT/'build'/'history'):
                with self.assertRaises(h.Blocked):
                    h.run(path)
            with self.assertRaises(h.Blocked):
                h.owner_of('emulator-5554')
            devices.assert_not_called()
            apk.assert_not_called()
            avd.assert_not_called()
            adb.assert_not_called()


if __name__=='__main__':
    unittest.main()
