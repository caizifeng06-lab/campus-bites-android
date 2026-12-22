"""The isolated demo contains independent actors, never new production seeds."""
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import demo_catalog as demo
import companions
import ledger
import ranking
import reviews
import server


class People(unittest.TestCase):
    def test_demo_isolation_and_independent_accounts(self):
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"people.json"
            records=[dict(user=f"diner{i+1}",password=secrets.token_hex(12)) for i in range(3)]
            file.write_text(json.dumps(records),"utf8")
            # Do not clear/restore the native Windows environment. Restoring
            # an empty variable via putenv drops it for later Git subprocesses.
            with patch.object(os,"environ",dict(os.environ,CB_DEMO_ACCOUNTS=str(file))),demo.database("demo") as (db,_),closing(server.connect(db)) as conn:
                keys=set()
                for actor in records:
                    self.assertTrue(server.login(conn,**dict(name=actor["user"],password=actor["password"]))["token"])
                    uid=conn.execute("SELECT uid FROM users WHERE name=?",(actor["user"],)).fetchone()[0]
                    state=ledger.state(conn,uid)
                    self.assertTrue(state["history"])
                    self.assertTrue(state["meals"])
                    orders=ledger.orders(conn,uid)
                    self.assertTrue(orders)
                    self.assertFalse(keys & {m["id"] for m in orders})
                    keys.update(m["id"] for m in orders)
                    self.assertTrue(any(x["day"]=="2026-12-20" for x in state["meals"]))
                for kind in ("place","offer"):
                    ids=[r[0] for r in conn.execute("SELECT id FROM menu_"+kind+"s")]
                    data=reviews.summaries(conn,kind,ids)
                    self.assertEqual(len(ids),len(data))
                    self.assertTrue(all(v["count"]>=5 and v["average"] is not None for v in data.values()))
                for campus in ("粤海","丽湖"):
                    overview=companions.heat_summary(conn,campus,None)
                    windows=[r for p in overview["places"] for r in companions.heat_summary(conn,campus,p["placeId"])["items"]]
                    self.assertTrue(windows and all(r["views24h"] for r in windows))
                    self.assertTrue(any(r["consentedToday"] for r in windows))
                self.assertEqual(ranking.select(conn,None,demo.NOON_SCOPE)["items"][0]["name"],"牛肉炒河粉")
                for limit,expected in [(949,0),(950,1),(951,1)]:
                    reply=ranking.select(conn,None,demo.NOON_SCOPE|dict(moneyVersion=2,budgetCents=limit,light=True))
                    self.assertEqual(reply["total"],expected)
                    if expected:
                        self.assertEqual(reply["items"][0]["name"],"清汤抄手")
                self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())
            self.assertFalse(db.exists())
        for mode in ("fixed","history"):
            with demo.database(mode) as (db,_),closing(server.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM users WHERE name LIKE 'diner%'").fetchone()[0],0)
