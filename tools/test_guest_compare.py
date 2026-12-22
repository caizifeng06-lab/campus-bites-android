"""US27-02 isolated guest comparison. No Android or credentials needed."""
from contextlib import closing
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import guest_compare as g
from client_lab import database,server
import compare_journey as compare
from test_ranking import uid
import ranking


class CompareGuest(unittest.TestCase):
    def test_guest_login_prompt_has_no_visible_identifier_or_private_screen(self):
        plain=dict(text='',editable='true',password='false')
        masked=plain|dict(password='true')
        g.guard_prompt([plain,masked])
        for bad in [[plain],[plain|dict(text='entered value'),masked],
                    [plain,masked,dict(text='已记录',editable='false')],
                    [plain,plain],[plain,masked,plain]]:
            with self.assertRaises(AssertionError):
                g.guard_prompt(bad)

    def test_signed_difference_guest_match_and_right_confirmation(self):
        with database('fixed') as (db,_), closing(server.connect(db)) as conn:
            state=g.snapshot(db)
            scope=compare.context(conn)
            pair=compare.api.read(conn,g.PAIR,urlencode(dict(scope,left=uid(1),right=uid(3))))
            facts=ranking.inspect_offers(conn,None,dict(context=scope,offers=[
                dict(id=row['id'],revision=row['revision']) for row in pair['items']]))
            selected=ranking.select(conn,None,dict(scope,action='confirm',offer=uid(3),
                                                  revision=pair['items'][1]['revision']))
            observed=g.prove(pair,facts,selected)
            self.assertEqual(observed['differenceCents'],-200)
            self.assertEqual(observed['selected'],'宫保鸡丁饭')
            self.assertEqual(state,g.snapshot(db))
            for obj,patcher in [(0,lambda x:x.update(differenceCents=200)),
                                (0,lambda x:x['items'].reverse()),
                                (0,lambda x:x['items'][1].update(stall='03 号窗口')),
                                (1,lambda x:x['items'][1].update(matches=False)),
                                (1,lambda x:x['items'][1].update(revision=99)),
                                (2,lambda x:x['items'][0].update(id=uid(1))),
                                (2,lambda x:x.update(catalog_version=80))]:
                sample=deepcopy([pair,facts,selected])
                patcher(sample[obj])
                with self.assertRaises(AssertionError):
                    g.prove(*sample)
            conn.execute('UPDATE menu_head SET version=version+1')
            conn.commit()
            self.assertNotEqual(state,g.snapshot(db))

    def test_authenticated_private_mutating_partial_and_wrong_method_cannot_pass(self):
        rows=[dict(method=method,path=path,auth=False,status=200) for method,path in [
            ('POST',g.SELECT),('GET',g.PAIR),('POST',g.INSPECT),('POST',g.SELECT)]]
        g.public(rows)
        preview=dict(path="/v2/reviews/offer/"+g.IDS[0],method="GET",auth=False,status=200,exactPreview=True)
        g.public(rows+[preview])
        for wrong in (dict(preview,auth=True),dict(preview,exactPreview=False),
                      dict(preview,path="/v2/reviews/offer/"+uid(5)),dict(preview,method="POST")):
            with self.assertRaises(AssertionError):
                g.public(rows+[wrong])
        for bad in [dict(auth=True),dict(status=401),dict(path='/v2/me/history'),
                    dict(path='/v2/me/meals'),dict(path='/v1/login'),dict(path='/v2/me'),
                    dict(path='/v2/compare',method='POST'),dict(method='DELETE')]:
            with self.assertRaises(AssertionError):
                g.public(rows+[rows[0]|bad])
        for bad in [[],rows[:1],rows[:3],rows[:1]+rows[2:],rows+[rows[1]]]:
            with self.assertRaises(AssertionError):
                g.public(bad)

    def test_interceptor_preserves_bytes_and_ignores_unrelated_paths(self):
        watch=g.Trace()
        raw=json.dumps(dict(items=[],differenceCents=-200)).encode()
        for payload in [raw,gzip.compress(raw)]:
            for path in (g.PAIR,'/v2/me'):
                body=watch(lambda *_:[payload],dict(PATH_INFO=path),None)
                self.assertEqual(b''.join(body),payload)
        self.assertEqual([x[0] for x in watch.events],[g.PAIR,g.PAIR])

    def test_comparison_columns_reject_hidden_or_swapped_prices(self):
        nodes=[]
        for i,labels in enumerate(g.COLUMNS):
            for n,text in enumerate(labels):
                x,y=100+i*720,150+n*105
                nodes.append(dict(text=text,bounds=f'[{x},{y}][{x+400},{y+80}]'))
        g.assert_columns(nodes)
        for bad in [nodes[:-1],nodes+[nodes[0]],nodes[:1]+[dict(nodes[1],bounds='[830,240][1250,305]')]+nodes[2:]]:
            with self.assertRaises(AssertionError):
                g.assert_columns(bad)

    def test_no_install_outside_disposable_5582_or_primary_screen(self):
        with patch.object(g,'adb') as adb, patch('layout_journey.avd_name',return_value='CB050_5582_abcdef01'), \
                patch.object(g,'read_screen',return_value=None):
            for name in ['daily','CB050_5582_badbadba','CB050_5582_abcdef01']:
                with self.assertRaises(g.Blocked):
                    g.install('emulator-5582',name)
            with self.assertRaises(g.Blocked):
                g.install('emulator-5554','daily')
            adb.assert_not_called()

    def test_existing_and_in_repo_output_refused_before_build_or_device(self):
        with TemporaryDirectory() as tmp,patch.object(g,'check_apk') as check,patch.object(g,'devices') as start:
            for path in [Path(tmp),g.ROOT/'build'/'capture']:
                with self.assertRaises(g.Blocked):
                    g.run(path)
            check.assert_not_called()
            start.assert_not_called()


if __name__=='__main__':
    unittest.main()
