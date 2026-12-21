"""PAIR data parity and FAULT empty catalogue controls, with no Android device."""
import gzip
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode

import client_lab
from lab import create_tls
from place_reviews_journey import Probe

import pair_ui as pair
import fault_ui as faults


def item():
    return dict(id=pair.TARGET,revision=8,priceCents=1200,status='供应',tags=['家常'],media=None)


class ProjectionTests(unittest.TestCase):
    def test_refresh_from_accepted_review_leaves_queue_and_reloads_catalog(self):
        from unittest.mock import call
        with patch.object(pair,'findtap') as tap, patch.object(pair,'find') as find:
            pair.refresh_snapshot('b','b','price')
            self.assertEqual(tap.call_args_list,[call('b','选餐'),call('b','刷新'),call('b','选餐')])
            find.assert_called_with('b','本餐条件')
            tap.reset_mock()
            pair.refresh_snapshot('a','a','withdrawn')
            self.assertEqual(tap.call_args_list,[call('a','刷新'),call('a','选餐')])

    def test_live_fixed_search_and_detail_include_same_projection(self):
        with TemporaryDirectory() as root, patch.object(client_lab,'CERT',create_tls(Path(root))), \
                client_lab.sandbox([]) as (_,url,proxy,_):
            proxy.inject = watch = pair.Observe()
            api = Probe(url,client_lab.CERT)
            query = urlencode(pair.SCOPE)
            boot = api.call(None,'/v2/bootstrap?'+urlencode(dict(campus=pair.SITE)))
            pins = [boot[k] for k in pair.PAIR_VERSIONS]
            page = api.call(None,'/v1/menus?'+query)
            pages = 1
            offset = len(page['items'])
            while offset<page['total']:
                page = api.call(None,'/v1/menus?'+query+'&'+urlencode(dict(offset=offset,version=page['version'])))
                self.assertEqual(page['offset'],offset)
                self.assertTrue(page['items'])
                offset += len(page['items'])
                pages += 1
            self.assertEqual(offset,page['total'])
            api.call(None,'/v2/selection','POST',pair.SCOPE)
            api.call(None,'/v2/directory','POST',dict(pair.SCOPE,q=pair.NAME[:-1]))
            detail = api.call(None,'/v2/offers/'+pair.TARGET+'?'+query)
            self.assertEqual(len(watch.events),4+pages)
            matched = [row['target'] for row in watch.events if row['path']=='/v1/menus' and row['target']]
            self.assertEqual(matched,[pair.compact(detail['item'])])
            for row in watch.events:
                self.assertEqual(row['versions'],pins)
                if row['path'] not in ('/v2/bootstrap','/v1/menus'):
                    self.assertEqual(row['target'],pair.compact(detail['item']),row['path'])

    def test_store_hits_are_not_ignored_even_if_they_are_gzipped(self):
        row=item()
        response=dict(items=[dict(placeId='shop',hits=[row])],catalog_version=8,
                      media_version=2,config_version=3,rating_version=4)
        raw=[gzip.compress(json.dumps(response).encode())]
        watch=pair.Observe()
        self.assertEqual(watch(lambda *_:raw,dict(PATH_INFO='/v2/directory'),None),raw)
        self.assertEqual(len(watch.events),1)
        self.assertEqual(watch.events[0],dict(path='/v2/directory',versions=[8,2,3,4],target=pair.compact(row)))
        for invalid in (0,False,4.0,'4',None):
            bad=json.dumps(dict(response,rating_version=invalid)).encode()
            with self.assertRaises(AssertionError):
                watch(lambda *_:[bad],dict(PATH_INFO='/v2/directory'),None)
        self.assertEqual(len(watch.events),1)

    def test_store_hit_and_other_routes_share_the_four_versions(self):
        row=item()
        for endpoint in ('/v2/selection','/v2/bootstrap','/v1/menus','/v2/offers/'+pair.TARGET):
            data=dict(catalog_version=8,media_version=2,config_version=3,rating_version=4,
                      effective={},failures={},announcement='',budgets=[12])
            if endpoint.startswith('/v2/offers/'):
                data['item']=row
            elif endpoint!='/v2/bootstrap':
                data['items']=[row]
            watch=pair.Observe()
            watch(lambda *_:[json.dumps(data).encode()],dict(PATH_INFO=endpoint),None)
            self.assertEqual(watch.events[0]['versions'],[8,2,3,4])

    def test_real_empty_fault_clears_both_projected_lists_only(self):
        for path in ('/v1/menus','/v2/directory','/v2/selection'):
            payload=dict(items=[item()],total=1,state='ok',nextCursor='stale',catalog_version=4)
            raw=json.dumps(payload).encode()
            def app(env,start):
                start('200 OK',[])
                return [raw]
            result=b''.join(faults.empty_directory(app,dict(PATH_INFO=path),lambda *_:None))
            value=json.loads(result)
            self.assertEqual(value['catalog_version'],4)
            if path=='/v2/selection':
                self.assertEqual(value,payload)
            else:
                self.assertEqual((value['items'],value['total']),([],0))
                if path=='/v2/directory':
                    self.assertEqual((value['state'],value['nextCursor']),('empty',''))


if __name__=='__main__':
    unittest.main()
