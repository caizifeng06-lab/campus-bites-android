"""P0/R01, #52 #45. Only disposable demo data over loopback HTTPS."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import client_lab
from lab import create_tls
from place_reviews_journey import Probe
import recall_journey as recall


def check_neighbors(items, withdrawn):
    def by_price(name, prices):
        rows = [row for row in items if row['name'] == name]
        assert len(rows) == len(prices) == len({r['id'] for r in rows})
        indexed = {row['priceCents']: row for row in rows}
        assert set(indexed) == set(prices)
        return [indexed[p] for p in prices]

    single, other_window, large = by_price(recall.HERO, (900, 1250, 1350))
    assert single['windowId'] != other_window['windowId']
    assert single['windowId'] == large['windowId']
    assert single['spec'] == other_window['spec'] != large['spec']
    first, other_branch = by_price('宫保鸡丁', (1200, 1500))
    assert first['placeId'] != other_branch['placeId']
    for row in (single, other_window, large, first, other_branch):
        photo = row['media']
        if row is first or (row is single and not withdrawn):
            assert photo and photo['offerId'] == row['id']
            assert photo['status'] == 'approved' and photo['variants']
        else:
            assert photo is None
    return single, other_window, large, first, other_branch


class RecallNeighbors(unittest.TestCase):
    def test_same_name_different_store_window_and_portion_on_revocation(self):
        with TemporaryDirectory() as tmp, patch.object(client_lab,'CERT',create_tls(Path(tmp))), \
                client_lab.sandbox([], catalog='demo') as (_,url,_,clock):
            api = Probe(url,client_lab.CERT)
            offer = recall.prepare(api,clock)
            catalog = '/v1/catalog?' + urlencode(recall.SCOPE)

            def observe(withdrawn):
                state = api.call(None,catalog)
                rows = check_neighbors(state['items'],withdrawn)
                self.assertEqual(rows[0]['id'],offer['id'])
                for row in rows:
                    detail = recall.detail(api,row)
                    self.assertEqual(detail['item']['media'],row['media'])
                    self.assertEqual(detail['media_version'],state['media_version'])
                return state, rows

            before, rows = observe(False)
            for target, source in [(1,0),(2,0),(4,3)]:
                wrong = deepcopy(rows)
                wrong[target]['media'] = dict(wrong[source]['media'],offerId=wrong[target]['id'])
                with self.assertRaises(AssertionError):
                    check_neighbors(wrong,False)
            recall.remove_photo(api,offer)
            after, fresh = observe(True)
            with self.assertRaises(AssertionError):
                check_neighbors(rows,True)
            self.assertEqual(fresh[1:],rows[1:])
            self.assertEqual(after['media_version'],before['media_version']+1)
            recall.check_snapshot(api.call(recall.A,'/v2/me'),offer,False)
            recall.check_empty(api.call(recall.B,'/v2/me'))


if __name__ == '__main__':
    unittest.main()
