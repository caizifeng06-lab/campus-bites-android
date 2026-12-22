"""US05 isolated group membership and moderation. No device or external service."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import client_lab
from lab import create_tls
import group_journey as j


class GroupJourneyTests(unittest.TestCase):
    def test_peer_records_empty_to_pending_without_reopening_profile(self):
        events = []
        class Screen:
            def nodes(self):
                return [dict(text='2 人 · 已加入')]
        class Capture:
            def shot(self, name):
                events.append(('shot', name))
        with patch.object(j, 'see', side_effect=lambda ui,*labels: events.append(('see', *labels))), \
             patch.object(j, 'tap', side_effect=lambda ui,*labels: events.append(('tap', *labels))), \
             patch.object(j, 'peer_progress', side_effect=lambda ui,label: events.append(('check',label))):
            j.refresh_pending(Screen(), Capture())
        self.assertEqual(events, [('see', j.GROUP, '2 人 · 已加入', '暂时没有关联申请'),
                                  ('shot', 'before-refresh'), ('tap', '刷新'),
                                  ('check', '待审核'), ('shot', 'pending')])

    def test_reject_proof_identity_and_privileged_peer_actions(self):
        base=dict(campus=j.CAMPUS,items=[],changes=[],unread=0)
        j.safe_summary(base)
        for extra in ({'proof':'hidden'},{'owner':j.A},{'uid':'private'},
                      {'meta':{'ingredients':['hidden']}},{'name':j.PROOFS[0]}):
            with self.assertRaises(AssertionError):
                j.safe_summary(dict(base,changes=[extra]))
        self.assertIsNone(j.peer_view([dict(text='待审核')]))
        for denied in (j.PROOFS[0],j.PROOFS[1],j.A,'撤回申请','标为已读','采纳','申请编号 · 隔离','确认采纳'):
            with self.assertRaises(AssertionError):
                j.peer_view([dict(text=denied)])
            with self.assertRaises(AssertionError):
                j.peer_view([{'content-desc':denied}])
        j.peer_view([dict(text='已采纳'),dict(text='已驳回')])
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'group')
            avds.assert_not_called()
            adb.assert_not_called()

    def test_exact_one_authorized_mutation(self):
        good=dict(path=j.GROUPS,method='POST',auth=True,status=200)
        j.wrote([good],j.GROUPS)
        for bad in ([],[good,good],[dict(good,status=409)],[dict(good,auth=False)],
                    [dict(good,path=j.CHANGES)],[dict(good,method='GET')],
                    [good,dict(good,path='/v2/me/meals')]):
            with self.assertRaises(AssertionError):
                j.wrote(bad,j.GROUPS)

    def test_real_https_membership_withdraw_approval_and_read(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,clock):
            j.supply.configure(db)
            api=j.Probe(url,client_lab.CERT)
            before=j.supply.snapshot(db)
            clock.return_value+=120
            group=api.call(j.A,j.GROUPS,dict(requestId=str(uuid4()),campus=j.CAMPUS,name=j.GROUP))['group']
            gid=group['id']
            self.assertEqual(api.member(j.A,1,True)['id'],gid)
            def membership(who,op):
                current=api.summary(who)['items'][0]
                route=j.GROUPS+'/'+gid+'/'+op
                data=dict(requestId=str(uuid4()),baseRevision=current['revision'])
                result=api.call(who,route,data)
                self.assertFalse(result['replay'])
                self.assertTrue(api.call(who,route,data)['replay'])
            membership(j.B,'join')
            self.assertTrue(api.member(j.B,2,True)['joined'])
            stale=dict(requestId=str(uuid4()),baseRevision=group['revision'])
            api.call(j.A,j.GROUPS+'/'+gid+'/leave',stale,409)
            api.member(j.A,2,True)
            for i,proof in enumerate(j.PROOFS):
                row=before['offer']
                item={k:row[k] for k in ('id','name','place','stall','campus','spec','revision','checked','period')}
                item.update(price=11,ingredientMode='omit')
                body=dict(id=str(uuid4()),operation=j.OP,item=item,proof=proof,groupId=gid)
                api.call(j.A,j.CHANGES,body)
                api.call(j.A,j.CHANGES,dict(body,id=str(uuid4())),409)
                key=j.pending(db,before,gid,proof)
                self.assertEqual(key,body['id'])
                api.activity(j.A,gid,key,'待审核')
                api.activity(j.B,gid,key,'待审核')
                api.protected(key)
                path=j.CHANGES+'/'+key
                if i==0:
                    for attempt in range(2):
                        api.call(j.A,path+'/withdraw',{})
                    api.call(j.A,path+'/read',{},409)
                    api.call(j.REVIEWER,path+'/review',dict(ok=True,reason=j.supply.reason(j.OP)),409)
                    api.activity(j.A,gid,key,'已撤回')
                    self.assertEqual(j.supply.snapshot(db),before)
                else:
                    api.call(j.REVIEWER,path+'/review',dict(ok=True,reason=j.supply.reason(j.OP)))
                    api.activity(j.A,gid,key,'已采纳',unread=True)
                    api.activity(j.B,gid,key,'已采纳')
                    j.supply.accepted(db,key,before,j.supply.snapshot(db),j.OP)
                    api.call(j.A,path+'/withdraw',{},409)
                    api.call(j.A,path+'/read',{})
                    api.call(j.A,path+'/read',{})
                    api.activity(j.A,gid,key,'已采纳')
            membership(j.B,'leave')
            api.member(j.B,1,False)
            self.assertFalse(api.summary(j.B)['changes'])
            membership(j.A,'leave')
            api.member(j.A,0,False)
            api.activity(j.A,gid,key,'已采纳')
            membership(j.A,'join')
            api.member(j.A,1,True)


if __name__=='__main__':
    unittest.main()
