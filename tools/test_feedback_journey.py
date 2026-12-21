"""US04. No device, real disposable ledger + recommendation rule checks."""
from contextlib import closing
from unittest.mock import Mock, patch
import unittest

import feedback_journey as journey
from client_lab import database, PASSWORD, server
from journal_ui import _fixture
from test_ranking import SCOPE


class FeedbackTests(unittest.TestCase):
    def test_refuse_daily_serial_repo_output_and_partial_evidence(self):
        with patch.object(journey, "devices") as lab, patch.object(journey, "adb") as shell:
            with self.assertRaises(journey.Blocked):
                journey.run(journey.ROOT / "build" / "cannot-use")
            with self.assertRaises(journey.Blocked):
                journey.run_case("emulator-5554", "daily", None, "RECORD", "unused")
            with self.assertRaises(AssertionError):
                journey.check_evidence("RECORD", {})
            lab.assert_not_called()
            shell.assert_not_called()

    def test_never_start_recording_on_private_surfaces(self):
        ui = Mock()
        for item in [[], [dict(text="登录食间")], [dict(text="退出登录")],
                     [dict(password="true")], [dict(text=journey.A)], [dict(text=journey.B)],
                     [dict(text=PASSWORD)], [{"content-desc": "退出登录"}]]:
            ui.nodes.return_value = item
            with self.assertRaises(journey.Blocked):
                journey.safe_view(ui)
        ui.nodes.return_value = [dict(text="本餐条件"),dict(text="我的")]
        journey.safe_view(ui)

    def test_cancel_or_duplicate_cannot_be_counted_as_one_write(self):
        call = dict(path="/v2/me/feedback",method="POST",auth=True,status=200)
        selection = dict(call,path="/v2/selection")
        journey.writes([selection, call],"feedback")
        journey.writes([selection])
        for rows in [[], [call,call], [dict(call,auth=False)], [dict(call,status=409)],
                     [dict(call,path="/v2/me/meals")], [dict(call,path="/v2/preview"),call]]:
            with self.assertRaises(AssertionError):
                journey.writes(rows,"feedback")
        with self.assertRaises(AssertionError):
            journey.writes([call])

    def test_suggestion_is_opt_in_changes_a_single_source_and_undo_restores_all(self):
        with database("fixed") as (db,_):
            with closing(server.connect(db)) as c, c:
                server.create_user(c,journey.A,PASSWORD)
            for index in range(1,4):
                rank=journey.ranked(db)
                item=rank["items"][0]
                ctx=dict(SCOPE,revision=item["revision"])
                for key in ("config_version","catalog_version","media_version"):
                    ctx[key]=rank[key]
                _fixture(db,journey.A,"history",day=SCOPE["day"],period=SCOPE["period"],
                         ids=[r["id"] for r in rank["items"]],chosen=item["id"],context=ctx)
                before=journey.identity(db,journey.A)
                _fixture(db,journey.A,"meals",offer=item["id"],context=ctx,note="太油",action="仅记录")
                after=journey.identity(db,journey.A)
                journey.assert_meal(before,after,item,index)
                self.assertEqual(journey.ranked(db)["effective"]["lessOilSources"],[])
            original=after
            rank=journey.ranked(db)
            meal=journey.assert_pending(original,rank)
            proof={k:rank["feedbackSuggestion"][k] for k in ("sources","campus","config_version")}
            change=_fixture(db,journey.A,"feedback",mealId=meal["id"],action="以后少油",
                            confirmSuggestion=proof)
            applied=journey.identity(db,journey.A)
            journey.assert_applied(original,applied,journey.ranked(db))
            for damage in [dict(meals=[]),dict(revision=0),dict(history=[]),dict(profile={})]:
                with self.assertRaises(AssertionError):
                    journey.assert_applied(original,applied|damage,journey.ranked(db))
            _fixture(db,journey.A,"undo",target=change["requestId"])
            restored=journey.identity(db,journey.A)
            self.assertEqual(restored,dict(original,revision=original["revision"]+2))
            journey.assert_pending(restored,journey.ranked(db))


if __name__=="__main__":
    unittest.main()
