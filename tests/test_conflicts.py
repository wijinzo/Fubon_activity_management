"""Data conflicts: program rules, approximate values, decisions keyed by content."""
import json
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
        # Conflicts about the same value of the same item share one card: the students' count (two records disagree,
        # and 300 responses exceed it) and rec_4's date (before the activity, outside the period).
        self.assertEqual(self.rules(found), [
            ("logic", "lecturer_hours"), ("logic", "merged"), ("logic", "person_hours"),
            ("name", "similar_name"), ("value", "merged")])
        merged = {c["field"]: c for c in found if c["rule"] == "merged"}
        self.assertIn("300", merged["participant_count"]["message"])
        self.assertIn("報告期間", merged["activity_date"]["message"])
        self.assertTrue(all(c["open"] for c in found))

    def test_clue_approx_and_conflict(self):
        out = [record("rec_1", "outputs", {"participant_count": 80})]
        self.db.execute("INSERT INTO clues (id,activity_id,file_id,revision,type,measure,value,value_text,approx,quote,note,location,start,end,record_id,created_at) VALUES ('clu_1','act_1','file_1',3,'participant_count','online',76,'',1,'大概有76個人','','錄音1',0,7.5,NULL,'now')")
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


class SameRowTests(unittest.TestCase):
    """same_field compares whole rows: another filled-in field that differs means a different row, not a conflict."""

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        conflicts.init_db(self.db)
        clues.init_db(self.db)
        self.db.execute("CREATE TABLE file_preparations (file_id TEXT, purpose TEXT, payload_json TEXT, review_status TEXT, revision INTEGER, updated_at TEXT)")

    def same_field(self, *records):
        found = conflicts.compute(self.db, {"id": "act_1", "records": list(records)})
        return [sorted(i["ref"]["record_id"] for i in c["items"]) for c in found if c["rule"] == "same_field"]

    def test_different_school_notes_or_people_are_different_rows(self):
        base = {"participant_group": "學生", "participant_count": 131}
        self.assertEqual(self.same_field(
            record("a", "outputs", {**base, "organization_name": "合成甲校"}, activity_date="2026-10-24"),
            record("b", "outputs", {**base, "organization_name": "合成乙校", "participant_count": 40}, activity_date="2026-10-24")), [])
        self.assertEqual(self.same_field(
            record("a", "outputs", {**base, "notes": "上午場"}, activity_date="2026-10-24"),
            record("b", "outputs", {**base, "notes": "下午場", "participant_count": 40}, activity_date="2026-10-24")), [])
        staff = {"personnel_role": "志工", "personnel_count": 2, "working_hours": 3}
        self.assertEqual(self.same_field(
            record("a", "inputs", staff, people_keys=["p1", "p2"]),
            record("b", "inputs", {**staff, "working_hours": 5}, people_keys=["p3", "p4"])), [])

    def found(self, *records):
        return [c for c in conflicts.compute(self.db, {"id": "act_1", "records": list(records)}) if c["rule"] == "same_field"]

    def test_alike_rows_of_one_worksheet_are_a_possible_duplicate_not_a_disagreement(self):
        staff = {"personnel_role": "外部工作人員", "personnel_type": "合成"}
        cards = self.found(
            record("a", "inputs", {**staff, "personnel_count": 1, "working_hours": 8}, file_id="f1", sheet_name="投入", row_number=14),
            record("b", "inputs", {**staff, "personnel_count": 4, "working_hours": 1}, file_id="f1", sheet_name="投入", row_number=17))
        self.assertEqual([(c["kind"], c["open"]) for c in cards], [("row", True)])
        self.assertIn("14、17", cards[0]["message"])
        # The same entry in two different files (e.g. the SROI sheet and a questionnaire export) is a disagreement.
        cards = self.found(
            record("a", "inputs", {**staff, "personnel_count": 1}, file_id="f1", sheet_name="投入", row_number=14),
            record("b", "inputs", {**staff, "personnel_count": 2}, file_id="f2", sheet_name="投入", row_number=14))
        self.assertEqual([c["kind"] for c in cards], ["value"])
        # Rows that differ elsewhere (here the named people) are separate entries: nothing to check.
        self.assertEqual(self.found(
            record("a", "inputs", {**staff, "personnel_count": 1, "working_hours": 8}, file_id="f1", sheet_name="投入", row_number=14, people_keys=["p1"]),
            record("b", "inputs", {**staff, "personnel_count": 4, "working_hours": 1}, file_id="f1", sheet_name="投入", row_number=17)), [])

    def test_named_people_versus_no_names_are_different_rows(self):
        staff = {"personnel_role": "志工", "personnel_count": 1}
        self.assertEqual(self.same_field(
            record("a", "inputs", staff, people_keys=["p1"]),
            record("b", "inputs", {**staff, "personnel_count": 4})), [])

    def test_same_row_or_blank_field_is_still_compared(self):
        base = {"participant_group": "學生", "organization_name": "合成甲校", "participant_count": 131}
        self.assertEqual(self.same_field(
            record("a", "outputs", base, activity_date="2026-10-24"),
            record("b", "outputs", {**base, "participant_count": 125}, activity_date="2026-10-24")), [["a", "b"]])
        # A blank school is unknown, not different.
        self.assertEqual(self.same_field(
            record("a", "outputs", base, activity_date="2026-10-24"),
            record("b", "outputs", {"participant_group": "學生", "participant_count": 125}, activity_date="2026-10-24")), [["a", "b"]])

    def test_rows_split_into_matching_clusters(self):
        self.assertEqual(self.same_field(
            record("a", "outputs", {"participant_group": "學生", "organization_name": "甲", "participant_count": 10}),
            record("b", "outputs", {"participant_group": "學生", "organization_name": "乙", "participant_count": 20}),
            record("c", "outputs", {"participant_group": "學生", "organization_name": "甲", "participant_count": 12})), [["a", "c"]])


class MergedRowCardTests(unittest.TestCase):
    """same_field shows one card per row with every differing count; decisions made on the old per-field cards stay."""
    setUp = SameRowTests.setUp

    rows = [record("a", "inputs", {"personnel_role": "志工", "personnel_count": 2, "working_hours": 3, "total_person_hours": 6}),
            record("b", "inputs", {"personnel_role": "志工", "personnel_count": 2, "working_hours": 4, "total_person_hours": 8})]

    def cards(self):
        return [c for c in conflicts.compute(self.db, {"id": "act_1", "records": self.rows}) if c["rule"] == "same_field"]

    def test_one_card_lists_every_differing_count(self):
        cards = self.cards()
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["fields"], ["working_hours", "total_person_hours"])
        self.assertEqual(len(cards[0]["items"]), 2)
        self.assertIn("3", cards[0]["items"][0]["value"])
        self.assertIn("6", cards[0]["items"][0]["value"])

    def test_agreeing_old_decisions_are_reused_and_undo_clears_them(self):
        card = self.cards()[0]
        for key in card["legacy_keys"]:
            self.db.execute("INSERT INTO conflict_decisions VALUES ('act_1',?,'both',NULL,'兩組不同志工','now')", (key,))
        card = self.cards()[0]
        self.assertEqual((card["open"], card["decision"]["note"]), (False, "兩組不同志工"))

        class Api:
            class RequestError(Exception):
                def __init__(self, *a): super().__init__(*a)
            def get_activity(api, db, aid):
                return {"id": aid, "records": self.rows, "conflicts": conflicts.compute(db, {"id": aid, "records": self.rows})}
            def record_event(api, *a, **k): pass
        conflicts.dispatch(self.db, "PATCH", "/api/activities/act_1/conflicts", {"key": card["key"], "decision": None}, Api())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM conflict_decisions").fetchone()[0], 0)
        self.assertTrue(self.cards()[0]["open"])

    def test_disagreeing_old_decisions_leave_the_card_open(self):
        card = self.cards()[0]
        self.db.execute("INSERT INTO conflict_decisions VALUES ('act_1',?,'both',NULL,'甲','now')", (card["legacy_keys"][0],))
        self.assertTrue(self.cards()[0]["open"])


class SharedValueMergeTests(unittest.TestCase):
    """The same value compared in several conflicts (a recording's 76 vs the records' 131 and vs 92 responses) is one card."""
    run_rules = ConflictRuleTests.run_rules

    def setUp(self):
        ConflictRuleTests.setUp(self)
        self.db.execute("INSERT INTO clues (id,activity_id,file_id,revision,type,measure,value,value_text,approx,quote,note,location,start,end,record_id,created_at) "
                        "VALUES ('clu_1','act_1','file_1',3,'participant_count','online',76,'',1,'大概有76個人','','錄音1',0,7.5,NULL,'now')")
        self.records = [record("rec_1", "outputs", {"participant_group": "線上參與者", "participant_count": 131}),
                        record("rec_2", "stakeholders", {"participant_group": "學生"}, survey={"responses": 92})]

    def card(self):
        found = [c for c in self.run_rules(self.records) if c["field"] == "participant_count"]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_one_card_shows_the_shared_value_once(self):
        card = self.card()
        self.assertEqual(card["rule"], "merged")
        self.assertEqual(sorted(i["value"] for i in card["items"]), ["131", "76", "92"])
        self.assertIn("131", card["message"]); self.assertIn("92", card["message"])

    def test_decisions_on_the_separate_cards_are_kept(self):
        card = self.card()
        parts = card["legacy_keys"]
        self.assertEqual(len(parts), 2)
        values = {json_value: i for i, json_value in enumerate(i["value"] for i in card["items"])}
        # Before merging: card 1 adopted 131, card 2 adopted the 92 responses (both indexes 0/1 of their own items).
        old = [c for c in conflicts._value_conflicts({"id": "act_1", "records": self.records}, clues.current(self.db, "act_1"))
               + conflicts._logic_conflicts({"id": "act_1", "records": self.records}, clues.current(self.db, "act_1"))
               if c["field"] == "participant_count"]
        for c in old:
            refs = [json.dumps(i["ref"], sort_keys=True) + "=" + i["value"] for i in c["items"]]
            choice = next(n for n, i in enumerate(c["items"]) if i["value"] in ("131", "92"))
            self.db.execute("INSERT INTO conflict_decisions VALUES ('act_1',?,'adopt',?,'','now')", (conflicts._key(c["rule"], refs), choice))
        card = self.card()
        self.assertFalse(card["open"])
        self.assertEqual(sorted(card["decision"]["choices"]), sorted([values["131"], values["92"]]))
