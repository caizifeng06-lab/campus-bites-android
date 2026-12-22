"""Device-free checks for the old GUEST, UI and RECORD regression oracles."""
import unittest
from contextlib import closing
from unittest.mock import Mock, patch

import entry_ui
import journal_ui
import journeys
from client_lab import database, NOON, server
import directory
from test_ranking import SCOPE, uid


def call(path, method="GET", auth=False, status=200):
    return dict(path=path, method=method, auth=auth, status=status)


class NavigationTests(unittest.TestCase):
    def test_preview_local_requires_zero_traffic_and_cloud_one_explicit_query(self):
        trial = call("/v2/preview", "POST", auth=True)
        before = dict(revision=1, meals=[])
        journal_ui._check_preview([], before, dict(before), cloud=False)
        journal_ui._check_preview([trial], before, dict(before), cloud=True)
        for extra in [trial, call("/v2/me"), call("/v2/me/meals", "POST", auth=True)]:
            with self.assertRaises(AssertionError):
                journal_ui._check_preview([extra], before, before, cloud=False)
            with self.assertRaises(AssertionError):
                journal_ui._check_preview([trial, extra], before, before, cloud=True)
        for rows in [[], [dict(trial, auth=False)], [dict(trial, status=401)], [dict(trial, method="GET")]]:
            with self.assertRaises(AssertionError):
                journal_ui._check_preview(rows, before, before, cloud=True)
        for cloud in [True, False]:
            with self.assertRaises(AssertionError):
                journal_ui._check_preview([trial] if cloud else [], before, dict(before, revision=2), cloud=cloud)

    def test_guest_accepts_only_successful_public_queries(self):
        requests = [
            call("/v2/bootstrap"), call("/v1/menus"),
            call("/v2/offers/"+uid(1)),
            call("/v2/selection", "POST"), call("/v2/directory", "POST"),
            call("/v2/selection/inspect", "POST"),
        ]
        entry_ui._check_guest_reads(requests)
        preview=dict(call("/v2/reviews/offer/"+uid(1)),exactPreview=True)
        entry_ui._check_guest_reads(requests+[preview])
        for extra in [
            dict(preview,exactPreview=False), dict(preview,auth=True),
            dict(preview,path="/v2/reviews/offer/"+uid(2)), dict(preview,method="POST"),
            dict(preview,path="/v2/reviews/place/"+uid(1)), dict(preview,status=403),
            call("/v2/reviews/offer/"+uid(1)),
            call("/v2/me"), call("/v2/me/report"), call("/v2/media-changes"),
            call("/v1/changes"), call("/v2/me/meals", "POST"),
            call("/v2/directory/write", "POST"), call("/v1/menus", "POST"),
            call("/v2/selection", "PUT"), call("/v2/directory", "POST", auth=True),
            call("/v2/selection/inspect", "POST", status=401),
        ]:
            with self.subTest(extra=extra), self.assertRaises(AssertionError):
                entry_ui._check_guest_reads(requests+[extra])
        for index in (3, 4, 5):
            with self.assertRaises(AssertionError):
                entry_ui._check_guest_reads(requests[:index]+requests[index+1:])

    def test_guest_preview_probe_classifies_exact_query_without_logging_it(self):
        import client_lab
        recorded=[]
        def api(env,start):
            start("200 OK",[])
            return []
        query="sort=recent&hasText=true&preview=true&limit=1"
        with patch.object(client_lab,"requests",recorded):
            for raw in (query,query+"&limit=9",query+"&cursor=private","",query.replace("true","false")):
                client_lab.Proxy(api)(dict(PATH_INFO="/v2/reviews/offer/"+uid(1),
                    REQUEST_METHOD="GET",QUERY_STRING=raw),lambda *_:None)
        self.assertEqual([r["exactPreview"] for r in recorded],[True,False,False,False,False])
        self.assertNotIn("private",str(recorded))
        self.assertNotIn("sort=",str(recorded))

    def test_only_exact_isolation_notice_allowed_on_home(self):
        label = "演示 · 非在售"
        journeys._check_dashboard("选餐", ["午餐吃什么？", label])
        journeys._check_dashboard("发现", ["周边商家", label])
        journeys._check_dashboard("记录", ["用餐记录",label,"导入订单"])
        journeys._check_dashboard("我的", [label,"口味档案"])
        for lines in [
            [], [label, label], [label+" · 示例菜单"], [label.replace("非在售","在售")],
            [label, "演示"], [label, "备份"], [label, "本机模式"], [label, "订单"],
        ]:
            with self.subTest(lines=lines), self.assertRaises(AssertionError):
                journeys._check_dashboard("选餐", lines)
        with self.assertRaises(AssertionError):
            journeys._check_dashboard("记录", [label])
        for invalid in (["导入订单"],[label,"导入订单","我的订单"],[label,"导入订单","导入订单"]):
            with self.assertRaises(AssertionError):
                journeys._check_dashboard("记录", invalid)

    def test_search_and_detail_require_correct_window_and_live_lookup(self):
        for target in (1, 3):
            ui = Mock()
            seen = []
            def click(u, text):
                seen.append(text)
                entry_ui.requests.extend([call("/v2/offers/"+uid(target)),
                                          call("/v2/selection/inspect", "POST")])
            with patch.object(entry_ui, "requests", []), patch.object(entry_ui, "findtap", click), \
                    patch.object(entry_ui, "find", side_effect=lambda u, s: seen.append(s)):
                if target == 3:
                    with self.assertRaises(AssertionError):
                        entry_ui.open_tomato(ui)
                    continue
                self.assertEqual(entry_ui.open_tomato(ui), "番茄滑蛋饭")
                ui.field.assert_called_once_with(0, "番茄滑蛋")
                self.assertEqual(seen, ["番茄滑蛋饭", "番茄滑蛋饭", "一食堂 · 03 号窗口"])

    def test_dinner_retains_profile_history_records_and_marks(self):
        prior = dict(revision=4, history=[dict(chosen=uid(3))], meals=[dict(offer=uid(1))],
                     profile=dict(place="一食堂", budget=12), blocked=[], favorites=[])
        restored = dict(prior, revision=8)
        journal_ui._check_restored_dinner(prior, restored)
        for change in [dict(profile={}), dict(history=[]), dict(meals=[]),
                       dict(blocked=[uid(1)]), dict(favorites=[uid(3)]), dict(revision=6)]:
            with self.subTest(change=change), self.assertRaises(AssertionError):
                journal_ui._check_restored_dinner(prior, restored | change)

    def test_isolated_directory_hit_before_and_after_reprice_and_at_dinner(self):
        with database("fixed") as (db, clock):
            def hit(period):
                with closing(server.connect(db)) as c:
                    request = dict(SCOPE, period=period, q="番茄滑蛋", kind="校内")
                    cards = directory.read(c, None, request, "")["items"]
                    matches = [x for card in cards for x in card["hits"] if x["name"] == "番茄滑蛋饭"]
                    self.assertEqual([x["id"] for x in matches], [uid(1)])
                    row = matches[0]
                    self.assertEqual((row["place"], row.get("floor", ""), row["stall"]),
                                     ("一食堂", "", "03 号窗口"))
                    return row["priceCents"]
            self.assertEqual(hit("午餐"), 1000)
            entry_ui._reprice(db, "番茄滑蛋饭")
            self.assertEqual(hit("午餐"), 1100)
            clock.return_value = NOON+6*3600
            journal_ui._dinner(db)
            self.assertEqual(hit("晚餐"), 1000)


if __name__ == "__main__":
    unittest.main()
