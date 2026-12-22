"""US10 synthetic fixtures are never evidence of a human pilot."""
import csv
from pathlib import Path
import unittest
from unittest.mock import patch

import field_rehearsal as field


class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = field.run()

    def test_isolated_replay(self):
        self.assertEqual(self.result, field.run())
        self.assertEqual(self.result["realParticipants"], 0)
        self.assertEqual(self.result["fieldStatus"], "FIELD_PENDING")
        self.assertIsNone(self.result["humanResults"])
        self.assertEqual(self.result["hardViolations"], 0)
        self.assertEqual(self.result["observationDays"], 7)

    def test_frozen_catalog(self):
        menu = self.result["menu"]
        self.assertEqual(len(menu["items"]), 24)
        self.assertEqual(len(menu["windows"]), 3)
        self.assertEqual(menu["pictures"], field.rate(13, 24))
        self.assertEqual(menu["pictureGapTo80"], 7)
        self.assertIsNone(menu["rendered"])
        self.assertEqual(menu["ingredientEvidence"], field.rate(18, 24))
        for row in menu["items"]:
            self.assertTrue(row["entry"] and row["source"])
            self.assertEqual(row["checked"], "2026-12-21")
            self.assertGreater(row["priceCents"], 0)
            self.assertLess(row["verifiedAt"], row["expiresAt"])
            self.assertEqual(set(row["knownFree"]), set(row["declaredFree"]))
            self.assertEqual(row["ingredientState"], "verified")  # tags alone also set this flag
        self.assertEqual(sum(x["checked"] for x in self.result["maintenance"]["windows"]), 24)
        self.assertGreater(self.result["maintenance"]["personMinutes"], 0)

    def test_balanced_same_menu_and_constraints(self):
        events = self.result["tasks"]
        self.assertEqual(len(events), 16)
        for i in range(0, 16, 2):
            a, b = events[i:i+2]
            for key in ("role", "menuHash", "conditions", "previous", "eligible", "eligibleWindows"):
                self.assertEqual(a[key], b[key])
            self.assertEqual(a["menuHash"], self.result["menu"]["hash"])
            self.assertEqual([a["arm"], b["arm"]], ["LIST", "APP"] if i % 4 == 0 else ["APP", "LIST"])
            for task in (a, b):
                self.assertNotIn(task["previous"], task["eligible"])
                if task["outcome"] == "PICK":
                    self.assertIn(task["picked"], task["eligible"])
                    if task["arm"] == "APP":
                        self.assertTrue(task["confirmChecked"])
                else:
                    self.assertIsNone(task["picked"])
                    self.assertTrue(task["failure"])
        self.assertEqual(set(t["outcome"] for t in events), {"PICK", "EMPTY", "STOP", "TIMEOUT"})
        self.assertTrue(any(t["eligibleWindows"] >= 2 for t in events))
        self.assertTrue(any(t["picked"] not in t["top"] for t in events if t["picked"] and t["arm"] == "APP"))

    def test_denominators(self):
        self.assertIsNone(field.rate(0, 0)["value"])
        self.assertIsNone(field.metrics([])["medianSeconds"])
        for arm in ("APP", "LIST"):
            m = self.result["metrics"][arm]
            self.assertEqual(m["compliant"], field.rate(6, 8))
            self.assertEqual(m["sameWindow"]["denominator"], 6)
            self.assertEqual(m["abandoned"]["denominator"], 8)
            self.assertEqual(m["timeSample"], 6)
        app = self.result["metrics"]["APP"]
        self.assertLess(app["unpromptedReason"]["numerator"], 6)
        self.assertEqual(app["unpromptedReason"]["denominator"], 8)
        self.assertEqual(app["topThree"]["denominator"], 8)
        self.assertEqual(self.result["paired"]["completed"], 5)
        follow = self.result["followup"]
        self.assertTrue(follow["unknownReuse"])
        self.assertGreater(follow["confirmed"]["denominator"], 0)
        self.assertNotEqual(follow["reuse"], follow["wouldReturnTomorrow"])

    def test_hard_violation_aborts_first_request(self):
        original = field.ranking.select

        def corrupt(*args):
            result = original(*args)
            result["items"][0]["priceCents"] += 1
            return result

        with patch.object(field.ranking, "select", side_effect=corrupt) as probe:
            with self.assertRaises(field.HardStop):
                field.run()
            self.assertEqual(probe.call_count, 1)

    def test_undocumented_recipe_cannot_pass_exclusion(self):
        row = next(x for x in self.result["menu"]["items"] if not x["knownFree"])
        self.assertFalse(field.eligible(row, {"budget": 20, "exclude": ["花生"]}))
        self.assertFalse(field.eligible(row | {"knownFree": ["花生"]}, {"budget": 20, "exclude": ["花生"]}))
        declared = next(x for x in self.result["menu"]["items"] if "花生" in x["knownFree"])
        self.assertFalse(field.eligible(declared | {"ingredientState": "unknown"},
                                        {"budget": 20, "exclude": ["花生"]}))
        self.assertFalse(field.eligible(row | {"expiresAt": field.NOON}, {"budget": 20}))

    def test_false_price_explanation_stops_immediately(self):
        original = field.ranking.select

        def corrupt(*args):
            result = original(*args)
            result["items"][0]["shortReason"] = "比预算少 999 元"
            return result

        with patch.object(field.ranking, "select", side_effect=corrupt) as probe:
            with self.assertRaisesRegex(field.HardStop, "SIM-01/rank/EXPLANATION"):
                field.run()
            self.assertEqual(probe.call_count, 1)

    def test_no_replies(self):
        report = field.followup([])
        self.assertIsNone(report["confirmed"]["value"])
        self.assertIsNone(report["reuse"]["value"])

    def test_blank_forms(self):
        directory = Path(__file__).resolve().parents[1] / "docs/delivery/field"
        for name in ("menu", "tasks", "followup", "maintenance", "summary"):
            with (directory / (name + ".csv")).open(encoding="utf-8-sig", newline="") as handle:
                header, *data = list(csv.reader(handle))
            self.assertEqual(data, [])
            self.assertEqual(len(header), len(set(header)))
            self.assertIn("session", header)
            self.assertIn("menu_hash", header)
            self.assertFalse(set(header) & {"identity", "phone", "email", "student_id", "full_name", "account"})


if __name__ == "__main__":
    unittest.main()
