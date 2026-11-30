"""Correcting a participant count: three plain questions decide where the reviewed number goes."""
import unittest

try:
    from tests import test_app
except ImportError:  # unittest discover -s tests
    import test_app

import workspace


class CountBasisTests(unittest.TestCase):
    def test_legacy_definitions_map_to_three_answers(self):
        self.assertEqual(workspace.count_basis({"measure": "attendances"}), ("attended", "each", "whole"))
        self.assertEqual(workspace.count_basis({"measure": "unique_people"}), ("attended", "once", "whole"))
        self.assertEqual(workspace.count_basis({"measure": "session"}), ("attended", "each", "session"))
        self.assertEqual(workspace.count_basis({"measure": "online", "repeat": "once", "span": "whole"}), ("online", "once", "whole"))

    def test_only_participation_counted_each_time_joins_attendances(self):
        self.assertEqual(workspace.count_field("attended", "each"), "participant_count")
        self.assertEqual(workspace.count_field("online", "each"), "participant_count")
        self.assertEqual(workspace.count_field("online", "once"), "unique_participant_count")
        self.assertEqual(workspace.count_field("registered", "each"), "registration_count")
        self.assertEqual(workspace.count_field("responses", "once"), "response_count")


class CountFixFlowTests(test_app.AppTests):
    """Runs only the tests below, reusing AppTests' temporary database and request helper."""

    def setUp(self):
        super().setUp()
        self.aid = self.new_activity()
        for count in (131, 92):
            self.call(f"/api/activities/{self.aid}/records", "POST",
                      self.record(fields={"participant_group": "學生", "participant_count": count}))
        found = self.call(f"/api/activities/{self.aid}")["json"]["conflicts"]
        self.card = next(c for c in found if "participant_count" in (c.get("fields") or [c["field"]]))

    def fix(self, **body):
        return self.call(f"/api/activities/{self.aid}/conflicts", "PATCH",
                         {"key": self.card["key"], "decision": "manual", "note": "簽到表", "scope": "合成活動", **body})

    def new_record(self, activity):
        return next(r for r in activity["records"] if r["source"].get("kind") == "manual_count")

    def test_unanswered_question_is_refused(self):
        r = self.fix(value=40, measure="attended", repeat="each")
        self.assertNotEqual(r["status"], "200 OK")
        r = self.fix(value=40, measure="attended", repeat="each", span="session")
        self.assertNotEqual(r["status"], "200 OK")  # one session needs its date

    def test_registrations_are_kept_out_of_attendances(self):
        activity = self.fix(value=80, measure="registered", repeat="each", span="whole")["json"]
        rec = self.new_record(activity)
        self.assertEqual(rec["fields"]["registration_count"], 80)
        self.assertIsNone(rec["fields"]["participant_count"])
        self.call(f"/api/records/{rec['id']}/confirm", "POST")
        summary = self.call(f"/api/activities/{self.aid}")["json"]["summary"]
        self.assertIsNone(summary["participant_attendances"])
        self.assertEqual(summary["reviewed_other_counts"][0]["value"], 80)

    def test_session_count_and_approximate_count(self):
        activity = self.fix(value=35, measure="online", repeat="each", span="session", date="2026-10-24", approx=True)["json"]
        rec = self.new_record(activity)
        self.assertEqual((rec["fields"]["participant_count"], rec["fields"]["activity_date"]), (35, "2026-10-24"))
        self.call(f"/api/records/{rec['id']}/confirm", "POST")
        summary = self.call(f"/api/activities/{self.aid}")["json"]["summary"]
        self.assertIsNone(summary["participant_attendances"])  # approximate: reported on its own line, not summed
        line = workspace.count_report_line(rec, "zh")
        self.assertIn("約35人次線上參與", line)
        self.assertIn("2026-10-24", line)


# Do not re-run every inherited AppTests test under this class.
for name in [n for n in dir(test_app.AppTests) if n.startswith("test_")]:
    if name not in CountFixFlowTests.__dict__:
        setattr(CountFixFlowTests, name, None)
