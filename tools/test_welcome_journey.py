"""No-device regression tests for US27 / US06, including the actual demo HTTPS service."""
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import client_lab
from lab import create_tls
from place_reviews_journey import Probe
import welcome_journey as j


class WelcomeTests(unittest.TestCase):
    def test_clip_requires_multiple_frames_and_an_observed_action_between_distinct_states(self):
        def image(taps,digest):
            return dict(actions=dict(tap=taps),sha256=digest*64)

        start,end=image(0,'1'),image(1,'2')
        good=dict(status='CAPTURED',actions=dict(tap=1),video=[dict(frames=5)],screens=[start,end])
        def capture(info):
            ui=Mock()
            with patch.object(j,'Recording') as recording,patch.object(j,'regions',return_value=[]), \
                    patch.object(j,'visible_pair',return_value=True),patch.object(j,'frame'), \
                    patch.object(j,'settled'),patch.object(j.time,'sleep'),patch.object(j,'public_page'):
                recording.return_value.__enter__.return_value.info=info
                with j.clip(ui,None,'returning','本餐条件','清汤抄手'):
                    pass

        capture(good)
        for cause,bad in [
            ('single frame',dict(video=[dict(frames=1)],actions=dict(tap=0),screens=[start])),
            ('trailing single frame',dict(video=[dict(frames=3),dict(frames=1)])),
            ('no action',dict(actions=dict(tap=0))),
            ('no earlier state',dict(screens=[end])),
            ('action before recording',dict(screens=[image(1,'1'),end])),
            ('same picture',dict(screens=[start,image(1,'1')])),
            ('no video',dict(video=[])),('incomplete',dict(status='INTERRUPTED'))]:
            with self.subTest(cause=cause),self.assertRaises(j.Blocked):
                capture(good|bad)

    def test_edit_cycle_captures_changes_but_never_signout_or_login(self):
        base=dict(user='sample',uid='isolated',role='student',revision=1,meals=[],favorites=[],
                  blocked=[],history=[],profile=dict(onboardingState='completed',campus='',place='',
                  budget=12,likes=['清淡'],avoids=[],spice='',strictNoSpice=True))
        trace=Mock(snapshots=[base],results=[])
        trace.latest.side_effect=lambda offset:trace.results[offset]
        active=[]
        presses={}
        shots={}
        private=[]
        ui=Mock()
        def publish(revision,path):
            cleared=revision==3
            profile=dict(base['profile'],budget=18)
            if cleared:
                profile.update(onboardingState='skipped',budget=None,strictNoSpice=False,likes=[])
            trace.snapshots.append(dict(base,revision=revision,profile=profile))
            source='default' if cleared else 'profile'
            trace.results.append(dict(effective=dict(budgetSource=source,strictSource=source,
                         budget=15 if cleared else 18,strict=not cleared,profileLikes=profile['likes'],
                         profileAvoids=[])))
            j.requests.append(dict(method='POST',status=200,path=path,auth=path!='/v1/login'))
        @contextmanager
        def clip(client,out,key,*labels):
            self.assertFalse(active)
            active.append(key)
            presses[key]=[]
            shots[key]=[]
            yield key
            self.assertEqual(active.pop(),key)
        def press(label,*_):
            self.assertTrue(active)
            presses[active[-1]].append(label)
            if label=='保存档案':
                publish(2,'/v2/me/profile')
            elif label=='确认清除':
                publish(3,'/v2/me/profile')
            elif label=='撤销修改':
                publish(4,'/v2/me/undo')
        def login(client,name):
            self.assertFalse(active)
            private.append('login')
            publish(4,'/v1/login')
        def logout(client):
            self.assertFalse(active)
            private.append('logout')
        def shot(client,rec,label,*labels):
            self.assertEqual(active,[rec])
            shots[rec].append(label)
        def view(client,*labels):
            strict=trace.snapshots[-1]['profile']['strictNoSpice']
            return [dict(text='档案 · 完全不吃辣' if strict else '补充口味')]
        def selected(rows,label):
            return label==('18 元' if '18 元' in presses['profile-edit'] else '12 元')
        ui.tap.side_effect=press
        mocks=dict(clip=clip,shot=shot,login=login,sign_out=logout,requests=[],
                   identity=lambda *_:trace.snapshots[-1],view=view,option_active=selected,
                   tap=lambda client,*labels:[press(label) for label in labels],
                   skipped_entry=Mock(),find=Mock(),settled=Mock())
        with patch.multiple(j,**mocks),patch('entry_ui.requests',mocks['requests']):
            result=j.edit_cycle(ui,None,None,trace,'sample')
        self.assertEqual(private,['logout','login'])
        self.assertEqual(presses,{'profile-edit':['口味档案','18 元','保存档案'],
                         'profile-clear':['口味档案','清除自填档案','取消','清除自填档案','确认清除'],
                         'profile-undo':['撤销修改'],'profile-login':['为什么','收起依据']})
        self.assertEqual(shots['profile-clear'],['before','prompt','cancelled','home'])
        self.assertEqual(shots['profile-login'],['home','reason','return'])
        self.assertEqual(result['cancelWrites'],0)
        self.assertEqual([r['revision'] for r in result['states'].values()],[2,3,4,4])

    def test_private_folder_and_capture_guard(self):
        with patch.object(j,'devices') as avds,patch.object(j,'adb') as adb:
            with self.assertRaises(j.Blocked):
                j.run(j.ROOT/'build'/'welcome')
            avds.assert_not_called()
            adb.assert_not_called()
        ok = dict(text=j.TITLE,editable='false',password='false')
        j.public_page([ok])
        for row in (dict(text='登录食间'),dict(text='注册食间'),dict(text='退出登录'),
                    dict(editable='true'),dict(password='true'),dict(text='账号'),
                    {'content-desc':'welcome_8dbfe127'},dict(hint=client_lab.PASSWORD)):
            with self.assertRaises(j.Blocked):
                j.public_page([ok,row])
        with self.assertRaises(j.Blocked):
            j.public_page([])

    def test_guest_write_or_misplaced_private_request_fails(self):
        rank = dict(method='POST',path=j.SELECT,status=200,auth=False)
        j.check_guest([rank,dict(rank,path=j.SELECT+'/inspect')])
        for row in (dict(rank,auth=True),dict(rank,status=409),dict(rank,path='/v2/me/history'),
                    dict(rank,method='GET',path='/v2/me'),dict(rank,path='/v1/register')):
            with self.assertRaises(AssertionError):
                j.check_guest([rank,row])
        saved = dict(rank,path='/v2/me/profile',auth=True)
        j.check_save([saved,dict(rank,auth=True)])
        for bad in ([],[saved,saved],[dict(saved,status=409)],[dict(saved,auth=False)],
                    [saved,dict(saved,path='/v2/me/meals')]):
            with self.assertRaises(AssertionError):
                j.check_save(bad+[dict(rank,auth=True)])

    def test_skipped_requires_an_action_but_no_nag_and_no_clipped_action(self):
        control = dict(index=0,parent=-1,text='补充口味',**{'content-desc':''},
                       enabled='true',clickable='true',bounds='[28,420][340,588]')
        self.assertEqual(j.skipped_entry([control]),(28,420,340,588))
        for bad in ([],[dict(control,text='口味档案')],[dict(control,enabled='false')],
                    [dict(control,bounds='[28,421][340,522]')],
                    [control,dict(text='不再提醒',index=1)],
                    [control,dict(text='',index=1,**{'content-desc':'常用口味还没填，马上补充'})]):
            with self.assertRaises(AssertionError):
                j.skipped_entry(bad)

    def test_return_from_empty_profile_checks_lower_reminder_area_and_rejects_writes(self):
        def sample(*labels):
            return [dict(index=i,parent=-1,text=label,selected='false',enabled='true',
                         clickable='true',bounds='[20,45][300,260]',**{'content-desc':''})
                    for i,label in enumerate(labels)]
        landing = sample('补充口味',j.HERO,'本餐条件','15 元 · 默认预算')
        empty = sample('口味档案','常去校区','常用预算','未指定时使用云端默认预算 15 元。','清淡','12 元')
        footer = sample('排除昨天','最近记录','刷新')
        def check(bottom,write):
            ui = Mock()
            ui.actions = {'tap':0}
            ui.nodes.side_effect = [landing,empty,landing,landing,bottom]
            def tap(label,exact):
                ui.actions['tap'] += 1
                if write:
                    j.requests.append(dict(path='/v2/me/profile',method='POST'))
            ui.tap.side_effect = tap
            with patch.object(j,'identity',return_value=dict(profile=dict(onboardingState='skipped'))), \
                    patch.object(j,'requests',[]),patch.object(j,'shot'):
                info = j.revisit_empty_profile(ui,None,None,None)
            self.assertEqual([c.args[0] for c in ui.tap.call_args_list],['补充口味','返回'])
            ui.scroll.assert_called_once()
            self.assertEqual(info['profileWrites'],0)
        check(footer,False)
        empty[-1]['checked']='true'
        with self.assertRaises(AssertionError):
            check(footer,False)
        empty[-1]['checked']='false'
        with self.assertRaises(AssertionError):
            check(footer+sample('常用口味还没填'),False)
        with self.assertRaises(AssertionError):
            check(footer,True)

    def test_checked_state_is_scoped_to_its_own_enabled_pill(self):
        ui = Mock()
        rows = [dict(index=0,parent=-1,text='',selected='true',checked='true',
                     enabled='true',clickable='false',**{'content-desc':''})]
        pills = []
        for text in j.INTRO:
            key=len(rows)
            source=dict(index=key,parent=0,text='',selected='false',checked='false',enabled='true',
                        clickable='true',bounds='[297,769][506,937]',**{'content-desc':''})
            rows.extend((source,dict(source,text=text,index=key+1,parent=key,clickable='false')))
            if text in j.CHOSEN:
                pills.append(source)
        ui.nodes.return_value=rows
        j.intro(ui,False)
        for pill in pills:
            pill['checked']='true'
        j.intro(ui,True)
        with self.assertRaises(AssertionError):
            j.intro(ui,False)
        for pill in pills:
            pill['checked']='false'
            with self.assertRaises(AssertionError):
                j.intro(ui,True)
            pill.update(checked='true',enabled='false')
            with self.assertRaises(AssertionError):
                j.intro(ui,True)
            pill.update(enabled='true')
        rows[0].update(checked='false',selected='false')
        j.intro(ui,True)
        rows.append(dict(rows[-1],index=len(rows),text=j.CHOSEN[0]))
        with self.assertRaises(AssertionError):
            j.intro(ui,True)

    def test_one_screen_choices_and_recording_only_after_rendered_check(self):
        ui = Mock()
        rows = [dict(text=t,index=i,parent=-1,enabled='true',clickable='true',selected='false',
                     bounds='[24,20][340,200]',**{'content-desc':''}) for i,t in enumerate(j.INTRO)]
        ui.nodes.return_value = rows
        self.assertIn(j.SAVE,j.intro(ui,False))
        with self.assertRaises(AssertionError):
            j.intro(ui,True)
        for r in rows:
            if r['text'] in j.CHOSEN:
                r['selected']='true'
        j.intro(ui,True)
        ui.nodes.return_value = rows[:-1]
        with self.assertRaises(AssertionError):
            j.intro(ui,True)
        with patch.object(j,'Recording') as recorder,patch.object(j,'visible_pair',return_value=False), \
                patch.object(j,'settled'),patch.object(j.time,'sleep'),patch.object(j,'frame',return_value=b''):
            with self.assertRaises(j.Blocked):
                with j.clip(ui,None,'bad',j.TITLE,j.SKIP):
                    self.fail('unexpected recording')
            recorder.assert_not_called()

    def test_profile_cycle_rejects_stale_or_partially_cleared_projection(self):
        base = dict(user='sample',uid='isolated',role='student',revision=1,meals=[],favorites=[],
                    blocked=[],history=[],profile=dict(onboardingState='completed',campus='',place='',
                    budget=12,likes=['清淡'],avoids=[],spice='',strictNoSpice=True))
        current = dict(base,revision=3,profile=dict(base['profile'],onboardingState='skipped',
                       budget=None,likes=[],strictNoSpice=False))
        page = dict(effective=dict(budgetSource='default',budget=15,strictSource='default',
                    strict=False,profileLikes=[],profileAvoids=[]))
        self.assertEqual(j.cycle_check(base,current,page,3)['budget'],15)
        for stale in (dict(current,uid='else'),dict(current,revision=2),
                      dict(current,profile=dict(current['profile'],budget=12)),
                      dict(current,profile=dict(current['profile'],strictNoSpice=True)),
                      dict(current,history=[{}])):
            with self.assertRaises(AssertionError):
                j.cycle_check(base,stale,page,3)
        with self.assertRaises(AssertionError):
            j.cycle_check(base,current,dict(effective=dict(page['effective'],budgetSource='profile')),3)

    def test_public_rating_is_checked_separately_and_cannot_claim_first(self):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (_,url,_,_):
            page = Probe(url,client_lab.CERT).call(None,j.SELECT,'POST',j.SCOPE)
            hero = j.rank(page,False)
            self.assertGreater(page['rating_version'],1)
            review, = hero['factors']
            self.assertEqual(review,dict(key='offerRating',source='reviews',points=-0.01,
                                         label='菜品口碑低于同校平均',promoted=False,withoutRank=1))
            for wrong in ([],[dict(review,promoted=True)],[dict(review,withoutRank=2)],
                          [dict(review,source='profile')],[dict(review,points=2)],[review,review]):
                with self.subTest(wrong=wrong),self.assertRaises(AssertionError):
                    j.rank(dict(page,items=[dict(hero,factors=wrong),*page['items'][1:]]),False)

    def test_original_unrated_register_choose_skip_and_distinct_unknowns(self):
        # Recreate the original unpopulated release alongside the populated run.
        with patch('demo_people.seed') as populate:
            self._register_choose_skip_and_distinct_unknowns(populated=False)
            populate.assert_called_once()

    def test_https_register_choose_skip_and_distinct_unknowns(self):
        self._register_choose_skip_and_distinct_unknowns(populated=True)

    def _register_choose_skip_and_distinct_unknowns(self,populated):
        with TemporaryDirectory() as tmp,patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([],catalog='demo') as (db,url,proxy,clock):
            api = Probe(url,client_lab.CERT)
            proxy.inject = j.Trace()
            cold = api.call(None,j.SELECT,'POST',j.SCOPE)
            first = j.rank(cold,False)
            if populated:
                self.assertGreater(cold['rating_version'],1)
            else:
                self.assertEqual(cold['rating_version'],1)
                self.assertEqual(first['factors'],[])
            self.assertEqual(first['priceCents'],900)
            pins = {k:cold[k] for k in ('catalog_version','media_version','config_version')}
            selection = dict(j.SCOPE,revision=first['revision'],action='confirm',offer=first['id'],**pins)
            confirmed, = j.checked(api.call(None,j.SELECT,'POST',selection))
            self.assertEqual(confirmed['id'],first['id'])
            j.check_guest(j.requests)
            names = [j.new_name() for _ in range(2)]
            self.assertNotEqual(*names)
            for name,completed in zip(names,(True,False)):
                api.tokens[name] = api.call(None,'/v1/register','POST',
                                            dict(user=name,password=client_lab.PASSWORD))['token']
                before = api.call(name,'/v2/me')
                j.account(before,name,'')
                self.assertEqual(before['revision'],0)
                data = dict(onboardingState='skipped')
                if completed:
                    data = dict(onboardingState='completed',campus='',place='',budget=12,spice='',
                                likes=['清淡'],avoids=[],strictNoSpice=True)
                start = len(j.requests)
                api.call(name,'/v2/me/profile','POST',dict(requestId=str(uuid4()),base=0,data=data))
                after = api.call(name,'/v2/me')
                page = api.call(name,j.SELECT,'POST',j.SCOPE)
                j.check_save(j.requests[start:])
                self.assertEqual(proxy.inject.snapshots[-1],after)
                self.assertEqual(proxy.inject.results[-1],page)
                j.account(after,name,data['onboardingState'])
                self.assertEqual(after['profile']['spice'],'')
                for error in (dict(campus='粤海'),dict(avoids=['花生']),dict(spice='爱辣'),
                              dict(onboardingState=''),dict(strictNoSpice=not completed)):
                    with self.assertRaises(AssertionError):
                        j.account(dict(after,profile=dict(after['profile'],**error)),name,data['onboardingState'])
                with self.assertRaises(AssertionError):
                    j.account(after,names[1] if completed else names[0],data['onboardingState'])
                hero = j.rank(page,completed)
                with self.assertRaises(AssertionError):
                    j.rank(page,not completed)
                if completed:
                    self.assertEqual(hero['name'],'清汤抄手')
                    self.assertEqual(hero['priceCents'],950)
                    self.assertEqual(hero['factors'][0]['withoutRank'],2)
                    if not populated:
                        self.assertEqual(hero['factors'],[dict(key='like:清淡',label='偏好清淡',
                            source='profile',points=3,withoutRank=2,promoted=True)])
                    for bad in (dict(factors=[]),dict(shortReason='预算内'),dict(media=None),
                                dict(tags=['香辣']),dict(ingredientState='unknown')):
                        with self.assertRaises(AssertionError):
                            j.rank(dict(page,items=[dict(hero,**bad),*page['items'][1:]]),True)
                else:
                    self.assertEqual(first['id'],hero['id'])
                    self.assertIsNone(after['profile']['budget'])
                    self.assertEqual(after['profile']['likes'],[])
                safe = json.dumps(j.summary(page,completed))
                for secret in (client_lab.PASSWORD,name,api.tokens[name],after['uid']):
                    self.assertNotIn(secret,safe)
                api.call(name,'/v1/logout','POST',{})
                api.call(name,'/v2/me',code=401)
            again = Probe(url,client_lab.CERT)
            again.tokens[names[0]] = again.call(None,'/v1/login','POST',
                                                dict(user=names[0],password=client_lab.PASSWORD))['token']
            owner = names[0]
            initial = again.call(owner,'/v2/me')
            j.account(initial,owner,'completed')
            clear_id = str(uuid4())
            clear = dict(campus='',place='',budget=None,likes=[],avoids=[],spice='',
                         strictNoSpice=False,onboardingState='skipped')
            for revision,(resource,key,data) in enumerate((
                    ('profile',str(uuid4()),dict(budget=18)),
                    ('profile',clear_id,clear),
                    ('undo',str(uuid4()),dict(target=clear_id))),start=2):
                payload = dict(requestId=key,base=revision-1,data=data)
                again.call(owner,'/v2/me/'+resource,'POST',payload)
                again.call(owner,'/v2/me/'+resource,'POST',payload)
                current = again.call(owner,'/v2/me')
                selection = again.call(owner,j.SELECT,'POST',j.SCOPE)
                j.cycle_check(initial,current,selection,revision)
            again.call(owner,'/v1/logout','POST',{})
            again.call(owner,'/v2/me',code=401)
            def fresh(name):
                again.tokens[name] = again.call(None,'/v1/login','POST',
                                              dict(user=name,password=client_lab.PASSWORD))['token']
                return again.call(name,'/v2/me')
            j.cycle_check(initial,fresh(owner),again.call(owner,j.SELECT,'POST',j.SCOPE),4)
            j.account(fresh(names[1]),names[1],'skipped')


if __name__=='__main__':
    unittest.main()
