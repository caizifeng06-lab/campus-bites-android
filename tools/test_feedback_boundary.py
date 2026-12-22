"""No AVD: replay the additional US04/06 assertions against an isolated ledger."""
from contextlib import closing
from copy import deepcopy
import unittest
from unittest.mock import Mock,patch

import feedback_boundary as f
from client_lab import PASSWORD,database,server
from journal_ui import _fixture
from test_ranking import uid


class BoundaryTests(unittest.TestCase):
    def test_relogin_captures_visible_budget_and_avoidance_without_writes(self):
        for key,stage in [('edited-again','edit'),('cleared-again','clear'),
                          ('undo-again','restored'),('other','other')]:
            with self.subTest(key=key):
                ui=Mock()
                default=stage in ('clear','other')
                source='默认预算 15 元 · 午餐' if default else '档案预算 18 元 · 午餐'
                home=[dict(text='理由')]
                dialog=[dict(text=source)]
                if not default:
                    dialog.append(dict(text='已排除含有 花生 或配料不明的菜'))
                ui.nodes.side_effect=[home,dialog,home]
                info=dict(budget=15 if default else 18,budgetSource='default' if default else 'profile',
                          avoids=[] if default else ['花生'],name='模拟菜',price='¥12')
                page={'items':[{'shortReason':'理由'}]}
                with patch.multiple(f,shot=Mock(),settled=Mock(),check_rank=Mock(return_value=info),
                                    primary_card=Mock(return_value={}),visible=Mock(),see=Mock(),
                                    requests=[],writes=Mock(),tap=Mock()):
                    f.home(ui,Mock(),key,stage,page,{},dict(observations={}))
                    self.assertEqual([c.args[1] for c in f.tap.call_args_list],['为什么','收起依据'])
                    self.assertEqual([c.args[2] for c in f.shot.call_args_list],[key,key+'-reason',key+'-return'])
                    self.assertEqual(f.see.call_args_list[0].args[1:],('为什么选这道',source,'模拟菜 · ¥12','收起依据'))
                    f.writes.assert_called_once_with([])

    def test_local_https_two_logins_read_back_exact_cleared_and_restored_states(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from uuid import uuid4
        import client_lab
        from lab import create_tls
        from place_reviews_journey import Probe
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([]) as (db,url,proxy,_):
            f.seed(db)
            proxy.inject=trace=f.Trace()
            left,right=Probe(url,client_lab.CERT),Probe(url,client_lab.CERT)
            def read(session,stage,user=f.A):
                state=f.identity(db,user)
                session.call(user,'/v2/me')
                f.projection(state,trace.snapshots[-1],user)
                rank=session.call(user,'/v2/selection','POST',f.SCOPE)
                f.check_rank(state,trace.results[-1],stage)
                return rank
            def write(session,area,**data):
                body=dict(requestId=str(uuid4()),base=f.identity(db,f.A)['revision'],data=data)
                start=len(f.requests)
                response=session.call(f.A,'/v2/me/'+area,'POST',body)
                f.writes(f.requests[start:],area)
                return response['requestId']
            initial=read(left,'two')
            item=initial['items'][0]
            context=dict(f.SCOPE,revision=item['revision'])
            context.update({k:initial[k] for k in ('catalog_version','media_version','config_version')})
            write(left,'history',ids=[r['id'] for r in initial['items']],chosen=item['id'],
                  day=f.SCOPE['day'],period=f.SCOPE['period'],context=context)
            write(left,'meals',offer=item['id'],note='太油',action='仅记录',context=context)
            hint=read(left,'pending')['feedbackSuggestion']
            proof={k:hint[k] for k in ('sources','campus','config_version')}
            applied=write(left,'feedback',mealId=hint['mealId'],action='以后少油',confirmSuggestion=proof)
            row=read(right,'applied')['items'][0]
            self.assertTrue(any(x['key']=='lessOil' and x['points']==6 for x in row['factors']))
            write(right,'profile',budget=18,onboardingState='completed')
            read(Probe(url,client_lab.CERT),'edit')
            write(left,'undo',target=applied)
            read(right,'restored')
            cleared=write(right,'profile',budget=None,avoids=[],campus='',place='',spice='',
                          likes=[],strictNoSpice=False,onboardingState='skipped')
            read(Probe(url,client_lab.CERT),'clear')
            write(right,'undo',target=cleared)
            read(Probe(url,client_lab.CERT),'restored')
            read(right,'other',f.B)

    def test_no_nonlab_serial_or_checkout_path(self):
        with patch.object(f,'devices') as lab,patch.object(f,'adb') as shell:
            with self.assertRaises(f.Blocked):
                f.run(f.ROOT/'build'/'private-evidence')
            with self.assertRaises(f.Blocked):
                f.owners(['emulator-5580','emulator-5582'])
            lab.assert_not_called()
            shell.assert_not_called()

    def test_invisible_terms_or_account_screen_block_capture(self):
        for label in (f.A,f.B,PASSWORD,'登录食间','退出登录'):
            ui=Mock()
            ui.nodes.return_value=[dict(text=label)]
            with self.assertRaises(f.Blocked):
                f.safe_view(ui)
        ready=[dict(text=t) for t in ('本餐条件','就吃这个','换一道')]
        f.visible(ready+[dict(text='18 元 · 常用预算'),dict(text='长期避花生')],18,False)
        f.visible(ready+[dict(text='15 元 · 默认预算')],15,True)
        with self.assertRaises(AssertionError):
            f.visible(ready+[dict(text='18 元 · 常用预算')],18,False)
        with self.assertRaises(AssertionError):
            f.visible(ready+[dict(text='15 元 · 默认预算'),dict(text='长期避花生')],15,True)

    def test_cross_device_undo_then_clear_and_undo_keep_source_and_meals(self):
        with database('fixed') as (db,_):
            with closing(server.connect(db)) as c,c:
                for user in (f.A,f.B):
                    server.create_user(c,user,PASSWORD)
            other=f.identity(db,f.B)
            f.seed(db)
            initial=f.identity(db,f.A)
            self.assertEqual(len(initial['meals']),2)
            f.check_rank(initial,f.ranked(db),'two')
            f.record_fixture(db)
            pending=f.identity(db,f.A)
            page=f.ranked(db)
            f.check_rank(pending,page,'pending')
            hint=page['feedbackSuggestion']
            proof={k:hint[k] for k in ('sources','campus','config_version')}
            apply=_fixture(db,f.A,'feedback',mealId=hint['mealId'],action='以后少油',confirmSuggestion=proof)
            applied=f.identity(db,f.A)
            f.check_rank(applied,f.ranked(db),'applied')
            f.assert_applied(pending,applied,f.ranked(db))
            _fixture(db,f.A,'profile',budget=18,onboardingState='completed')
            edited=f.identity(db,f.A)
            f.check_rank(edited,f.ranked(db),'edit')
            _fixture(db,f.A,'undo',target=apply['requestId'])
            restored=f.identity(db,f.A)
            page=f.ranked(db)
            f.independent(pending,edited,restored)
            f.check_rank(restored,page,'restored')
            for wrong in (dict(profile=pending['profile']),dict(meals=[]),dict(history=[]),
                          dict(meals=edited['meals']),dict(revision=edited['revision'])):
                with self.subTest(wrong=next(iter(wrong))),self.assertRaises(AssertionError):
                    f.independent(pending,edited,restored|wrong)
            for damage in ('hidden-peanut','unknown','sources','budget','suggestion','first'):
                bad=deepcopy(page)
                if damage=='hidden-peanut':
                    bad['effective']['profileAvoids']=[]
                elif damage=='unknown':
                    bad['items'][1]['knownFree']=[]
                elif damage=='sources':
                    bad['effective']['lessOilSources']=[hint['mealId']]
                elif damage=='budget':
                    bad['effective']['budgetSource']='meal'
                elif damage=='suggestion':
                    bad['feedbackSuggestion']['sources']=[]
                else:
                    bad['items'][0]['id']=uid(3)
                with self.subTest(damage=damage),self.assertRaises(AssertionError):
                    f.check_rank(restored,bad,'restored')
            clear=_fixture(db,f.A,'profile',budget=None,avoids=[],campus='',place='',spice='',
                           likes=[],strictNoSpice=False,onboardingState='skipped')
            cleared=f.identity(db,f.A)
            f.check_rank(cleared,f.ranked(db),'clear')
            _fixture(db,f.A,'undo',target=clear['requestId'])
            undone=f.identity(db,f.A)
            f.check_rank(undone,f.ranked(db),'restored')
            f.profile_cycle(restored,cleared,undone)
            with self.assertRaises(AssertionError):
                f.profile_cycle(restored,dict(cleared,meals=[]),undone)
            self.assertEqual(f.identity(db,f.B),other)

    def test_projection_uses_current_identity_and_every_field(self):
        with database('fixed') as (db,_):
            with closing(server.connect(db)) as c,c:
                server.create_user(c,f.A,PASSWORD)
            f.seed(db)
            state=f.identity(db,f.A)
            snap=dict(state,user=f.A,profile=dict(state['profile'],strictNoSpice=False))
            f.projection(state,snap,f.A)
            for wrong in (dict(user=f.B),dict(revision=0),dict(meals=[]),dict(history=[]),
                          dict(profile=dict(snap['profile'],avoids=[]))):
                with self.assertRaises(AssertionError):
                    f.projection(state,snap|wrong,f.A)


if __name__=='__main__':
    unittest.main()
