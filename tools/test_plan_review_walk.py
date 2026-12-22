"""US26. Changing a review must never change which offer the test reads back."""
from contextlib import closing
import unittest
from uuid import uuid4

import client_lab
import plan_review_walk as walk
from demo_catalog import database
import reviews


class ReviewReadbackTests(unittest.TestCase):
    def test_update_tracks_original_offer_when_two_stars_change_ranking(self):
        with database('demo') as (db, _):
            route, before, allowed = walk._fixture(db)
            offer = before['target']['id']
            self.assertEqual(before['summary']['count'], 6)
            with closing(client_lab.server.connect(db)) as conn:
                actor = conn.execute('SELECT * FROM users WHERE name=?', (sorted(allowed)[0],)).fetchone()
                version = 0
                for method, stars in [('PUT', 5), ('PUT', 2), ('DELETE', None)]:
                    with conn:
                        conn.execute('BEGIN IMMEDIATE')
                        body = dict(requestId=str(uuid4()), baseRevision=version)
                        if stars:
                            body.update(stars=stars, comment=walk.COMMENT)
                        version = reviews.handle(conn, actor, method, route, body, '')['revision']
                    path, current, _ = walk._fixture(db, offer)
                    self.assertEqual((path, current['target']['id']), (route, offer))
                    self.assertEqual(current['summary']['count'], 7 if stars else 6)
                    self.assertEqual([r['stars'] for r in current['items'] if r['comment']==walk.COMMENT],
                                     [stars] if stars else [])
                    if stars == 2:
                        self.assertNotEqual(route, walk._fixture(db)[0])
                self.assertEqual(before['summary'], current['summary'])
