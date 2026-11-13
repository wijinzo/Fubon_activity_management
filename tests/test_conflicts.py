"""Data conflicts: program rules, approximate values, decisions keyed by content."""
import sqlite3
import unittest

import clues
import conflicts


def record(rid, category, fields, title="t", **source):
    return {"id": rid, "category": category, "title": title, "fields": fields, "review_status": "pending_review",
            "source": {"activity_name": "合成活動", **source}}


class ConflictRuleTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        conflicts.init_db(self.db)
        clues.init_db(self.db)
        self.db.execute("CREATE TABLE file_preparations (file_id TEXT, purpose TEXT, payload_json TEXT, review_status TEXT, revision INTEGER, updated_at TEXT)")
        self.db.execute("INSERT INTO file_preparations VALUES ('file_1','audio','{}','confirmed',3,'now')")

    def run_rules(self, records, **activity):
        return conflicts.compute(self.db, {"id": "act_1", "records": records, **activity})

    def rules(self, found):
        return sorted((c["kind"], c["rule"]) for c in found)

    def test_same_field_and_logic_rules(self):
        found = self.run_rules([
            record("rec_1", "outputs", {"participant_group": "學生", "participant_count": 131, "activity_duration_hours": 2}, activity_date="2026-10-24"),
            record("rec_2", "outputs", {"participant_group": "學生", "participant_count": 125}, activity_date="2026-10-24"),
            record("rec_3", "inputs", {"personnel_role": "講師", "personnel_count": 1, "working_hours": 5, "total_person_hours": 4}, activity_date="2026-10-24"),
            record("rec_4", "stakeholders", {"participant_group": "學生"}, activity_date="2026-10-20",
                   survey={"responses": 300}),
            record("rec_5", "stakeholders", {}, title="合成活動 - 利害關係人 - 講師 - 林治文"),
            record("rec_6", "stakeholders", {"organization_name": "林志文"}),
        ], reporting_period="2026-11-01 ~ 2026-12-31")
        self.assertEqual(self.rules(found), [
            ("logic", "lecturer_hours"), ("logic", "outside_period"), ("logic", "person_hours"),
            ("logic", "responses_over_attendance"), ("logic", "survey_before_activity"),
            ("name", "similar_name"), ("value", "same_field")])
        self.assertTrue(all(c["open"] for c in found))

    def test_clue_approx_and_conflict(self):
        out = [record("rec_1", "outputs", {"participant_count": 80})]
        self.db.execute("INSERT INTO clues VALUES ('clu_1','act_1','file_1',3,'participant_count','online',76,'',1,'大概有76個人','','錄音1',0,7.5,NULL,'now')")
        approx = self.run_rules(out)
        self.assertEqual(self.rules(approx), [("approx", "clue_participant_count")])
        self.assertFalse(approx[0]["open"])  # within 10% and marked approximate: information only
        self.db.execute("UPDATE clues SET value=50")
        self.assertEqual(self.rules(self.run_rules(out)), [("value", "clue_participant_count")])
        self.db.execute("UPDATE file_preparations SET revision=4")  # content edited since extraction → clue hidden
        self.assertEqual(self.run_rules(out), [])

    def test_decision_keyed_by_content(self):
        records = [record("rec_1", "outputs", {"participant_group": "學生", "participant_count": 131}),
                   record("rec_2", "outputs", {"participant_group": "學生", "participant_count": 125})]
        key = self.run_rules(records)[0]["key"]
        self.db.execute("INSERT INTO conflict_decisions VALUES ('act_1', ?, 'both', NULL, '131 為報名人數', 'now')", (key,))
        decided = self.run_rules(records)[0]
        self.assertFalse(decided["open"])
        self.assertEqual(decided["decision"]["note"], "131 為報名人數")
        records[1]["fields"]["participant_count"] = 120  # data changed → a new conflict, open again
        self.assertTrue(self.run_rules(records)[0]["open"])
        records[1]["fields"]["participant_count"] = 131  # fixed → no conflict
        self.assertEqual(self.run_rules(records), [])


if __name__ == "__main__":
    unittest.main()


class AIConflictTests(unittest.TestCase):
    def test_reported_contradictions_need_real_labels(self):
        import impact_ai
        labels = {"S1": {"key": "audio:f:0-7"}, "S2": {"key": "stats:f:s:4"}}
        kept = impact_ai.verify_conflicts([
            {"description": "錄音說約 76 人，問卷有 92 份回覆", "evidence": ["S1", "[S2]"]},
            {"description": "沒有可用的出處", "evidence": ["S9"]},
            {"description": "", "evidence": ["S1"]}], labels)
        self.assertEqual(kept, [{"description": "錄音說約 76 人，問卷有 92 份回覆", "labels": ["S1", "S2"], "keys": ["audio:f:0-7", "stats:f:s:4"]}])
