"""Evidence drawer data, file deletion, questionnaire upload by purpose, choice detection by repetition,
column statistics and grouped Impact source units. All data is synthetic; no network is used."""
import base64
import hashlib
import json
import os
from pathlib import Path
import unittest

import impact_workflow
import server
import test_survey
from adapters import survey
from localization import use_lang

REAL_RESPONSE = Path(os.environ.get("FIELDNOTE_RESPONSE_XLSX", server.ROOT / "data" / "uploads" / "Response.xlsx"))
HEADER = ["時間戳記", "姓名", "整體滿意度", "平常透過哪些管道觀看影片？", "想推薦的電影", "想和我們說的話"]
STREAM = "串流平台（Netflix, Disney+）"
ROWS = [
    [46319.60, "Person A", "非常滿意", f"YouTube, {STREAM}", "Film A、Film B", "Great, thanks"],
    [46319.61, "Person B", "滿意", "電影院, YouTube", "Film B、Film C", "Nice, see you next time"],
    [46319.62, "Person C", "非常滿意", "YouTube", "Film A", None],
    [46319.63, "Person D", "普通", f"{STREAM}, 電影院", "沒有", "More sessions, please"],
    [46319.64, "Person E", "滿意", "電視", "Film C、Film D、Film A", "Loved the clips"],
    [46319.65, "Person F", "非常滿意", "YouTube, 電視", "Film E", None],
    [46319.66, "Person G", "滿意", "電影院", "Film B、Film F", "Too short, but fun"],
    [46319.67, "Person H", "非常滿意", STREAM, "Film G", "Thank you"],
]


def proposal_for(rows):
    return survey.propose_sheet(test_survey.sheet_rows([HEADER] + rows))


class ChoiceDetectionTests(unittest.TestCase):
    def test_google_forms_checkbox_column_without_header_keyword_is_multiple(self):
        with use_lang("en"):
            column = proposal_for(ROWS)["columns"][3]
        self.assertNotIn("複選", column["header"])
        self.assertEqual(column["type"], "multiple")
        self.assertEqual(column["separator"], ",")
        self.assertIn("recur", column["reason"])
        options = {o["value"]: o["count"] for o in column["options"]}
        self.assertEqual(options[STREAM], 3)  # never split inside parentheses
        self.assertNotIn("Disney+）", options)

    def test_commas_alone_never_make_multiple_choice(self):
        columns = proposal_for(ROWS)["columns"]
        self.assertEqual(columns[5]["type"], "text")  # comments contain commas but nothing recurs
        self.assertEqual(columns[4]["type"], "text")  # title lists: too few pieces recur
        few = proposal_for(ROWS[:4])["columns"][3]
        self.assertNotEqual(few["type"], "multiple")  # four respondents are not "many"

    def test_separator_is_chosen_by_recurrence_and_whole_answers_can_be_single(self):
        answers = ["影展、講座", "講座", "影展、工作坊", "工作坊、講座", "影展", "講座、影展"]
        self.assertEqual(survey.best_separator(answers)["separator"], "、")
        self.assertEqual(survey.repetition_choice(answers)[:2], ("multiple", "、"))
        repeated = ["Yes, definitely", "No, never", "Yes, definitely", "No, never", "Yes, definitely"]
        self.assertEqual(survey.repetition_choice(repeated)[0], "single")
        self.assertEqual(survey.split_outside_parentheses("A（x、y）、B、(c、d)", "、"), ["A（x、y）", "B", "(c、d)"])

    def test_separator_is_part_of_the_confirmed_config(self):
        proposal = proposal_for(ROWS)
        config = test_survey.confirmed_config(proposal)
        config["columns"] = [{**c, "type": "multiple"} if c["column"] == 4 else c for c in config["columns"]]
        bad = {"columns": [{**c, "separator": "|"} if c["column"] == 4 else c for c in config["columns"]]}
        with use_lang("en"), self.assertRaisesRegex(survey.SurveyConfigError, "separator"):
            survey.validate_config(proposal, bad)
        chosen = {"columns": [{**c, "separator": "、"} if c["column"] == 4 else c for c in config["columns"]]}
        confirmed = survey.validate_config(proposal, chosen)
        self.assertEqual(confirmed[4]["separator"], "、")
        self.assertEqual(confirmed[3]["separator"], ",")  # proposal default when the client omits it
        records = survey.build_records("S", test_survey.sheet_rows([HEADER] + ROWS), confirmed, "file_x", "x.xlsx", [])
        films = next(r for r in records if r["source"].get("survey", {}).get("column") == 4)
        self.assertEqual(films["source"]["choice"]["separator"], "、")
        self.assertIn("Film A：3 人", films["fields"]["content_description"])

    def test_column_statistics(self):
        rows = test_survey.sheet_rows([HEADER] + ROWS)
        proposal = survey.propose_sheet(rows)
        config = survey.validate_config(proposal, test_survey.confirmed_config(proposal))
        stats = {s["column"]: s for s in survey.column_statistics(rows, proposal, config, {9: {"reason": "測試資料"}})}
        self.assertEqual(stats[1]["identity"], True)
        self.assertNotIn("options", stats[1])
        self.assertEqual(stats[1]["answered"], 7)  # row 9 excluded by the reviewer
        self.assertEqual({d["value"]: d["count"] for d in stats[2]["distribution"]}["非常滿意"], 3)
        self.assertEqual(stats[3]["separator"], ",")
        films = stats[4]
        self.assertEqual(films["answered"], 7)
        self.assertGreater(films["average_length"], 0)
        self.assertEqual(films["list_items"]["label"], "約略統計")
        self.assertEqual(films["list_items"]["items"][0], {"value": "Film A", "count": 3})
        self.assertIn("約略統計", survey.statistics_text(films))
        self.assertNotIn("list_items", stats[5])

    @unittest.skipUnless(REAL_RESPONSE.exists(), "real workbook not present (set FIELDNOTE_RESPONSE_XLSX to check it)")
    def test_real_workbook_column_j_counts_only(self):
        """Read-only check on the client workbook; asserts on types and counts, never prints answers."""
        from adapters import a_excel_report
        rows = a_excel_report._read_sheets(REAL_RESPONSE)["工作表1"]
        column = survey.propose_sheet(rows)["columns"][9]
        self.assertEqual((column["letter"], column["type"], column["separator"]), ("J", "multiple", ","))


class EvidenceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_survey.QuestionnaireUploadTests()
        self.fixture.setUp()
        self.call, self.aid = self.fixture.call, self.fixture.aid

    def tearDown(self):
        self.fixture.tearDown()

    def upload_survey(self, **extra):
        result, _ = self.fixture.upload([HEADER] + ROWS, **extra)
        return result["json"]

    def import_survey(self, exclude_row=None):
        activity = self.upload_survey(purpose="survey")
        fid = activity["files"][0]["id"]
        if exclude_row:
            self.call(f"/api/files/{fid}/rows", "POST", {"sheet_name": "表單回覆", "row_numbers": [exclude_row], "action": "exclude", "reason": "測試資料"})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        activity = self.call(f"/api/files/{fid}/survey", "POST", {"sheet_name": sheet["name"], **test_survey.confirmed_config(sheet)})["json"]
        return fid, activity

    def test_survey_purpose_xlsx_uses_questionnaire_setup_and_csv_stays_manual(self):
        activity = self.upload_survey(purpose="survey")
        file = activity["files"][0]
        self.assertEqual(file["status"], "needs_setup")
        self.assertIsNone(file["preparation"])
        self.assertEqual(activity["records"], [])
        csv = {"name": "answers.csv", "content": base64.b64encode(b"q,a\nQ1,A1\n").decode(), "purpose": "survey"}
        file = self.call(f"/api/activities/{self.aid}/files", "POST", csv)["json"]["files"][0]
        self.assertEqual(file["preparation"]["purpose"], "survey")
        self.assertEqual(file["status"], "saved")
        other = {"name": "notes.txt", "content": base64.b64encode(b"synthetic").decode(), "purpose": "evidence"}
        self.assertEqual(self.call(f"/api/activities/{self.aid}/files", "POST", other)["json"]["files"][0]["preparation"]["purpose"], "evidence")

    def test_statistics_are_stored_with_the_import(self):
        fid, activity = self.import_survey()
        file = next(f for f in activity["files"] if f["id"] == fid)
        self.assertEqual([s["sheet_name"] for s in file["survey_stats"]], ["表單回覆"])
        columns = {c["column"]: c for c in file["survey_stats"][0]["columns"]}
        self.assertEqual(columns[3]["type"], "multiple")
        self.assertEqual(columns[4]["list_items"]["label"], "約略統計")
        self.assertNotIn("Person A", json.dumps(file["survey_stats"], ensure_ascii=False))

    def test_impact_sources_have_cells_summaries_statistics_and_groups(self):
        fid, _ = self.import_survey()
        self.call(f"/api/activities/{self.aid}/records", "POST", {"category": "inputs", "title": "Facilitators",
                  "fields": {"personnel_type": "internal", "personnel_count": 2, "working_hours": 3}})
        self.call(f"/api/activities/{self.aid}/records", "POST", {"category": "outputs", "title": "Session",
                  "fields": {"participant_group": "Students", "participant_count": 20}})
        sources = self.call(f"/api/activities/{self.aid}/impact-sources")["json"]["sources"]
        by_key = {s["key"]: s for s in sources}
        response = by_key[f"response:{fid}:表單回覆:F2"]
        self.assertEqual(response["location"], "survey.xlsx › 表單回覆 › F2")
        self.assertEqual(response["respondent_id"], "R001")
        self.assertIn("Great, thanks", response["text"])
        self.assertEqual(response["group"], {"file_id": fid, "file_name": "survey.xlsx", "category": "observations",
                                             "column": "表單回覆:5", "column_label": "想和我們說的話"})
        self.assertTrue(any(k.startswith("record:") for k in by_key))  # record units kept for compatibility
        stats = by_key[f"stats:{fid}:表單回覆:2"]
        self.assertIn("非常滿意：4 人", stats["text"])
        inputs = by_key["summary:activity:inputs"]
        self.assertIn("internal 6", inputs["text"])
        self.assertIsNone(inputs["group"]["file_id"])
        self.assertIn("Students 20", by_key["summary:activity:outputs"]["text"])
        self.assertFalse(any(s["group"]["category"] == "impact" for s in sources))
        for source in sources:
            base = {k: source[k] for k in impact_workflow.FINGERPRINT_KEYS}
            digest = hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            self.assertEqual(source["fingerprint"], digest)

    def test_delete_file_lists_effects_then_removes_it_and_stales_drafts(self):
        fid, activity = self.import_survey(exclude_row=9)
        manual = self.call(f"/api/activities/{self.aid}/records", "POST", {"category": "observations", "title": "Note",
                           "fields": {"content_description": "Synthetic note"}})["json"]["records"][-1]["id"]
        self.call(f"/api/records/{manual}/evidence", "POST", {"file_ids": [fid]})
        ids = [r["id"] for r in self.call(f"/api/activities/{self.aid}")["json"]["records"] if r["category"] != "impact" or r["source"].get("file_id")]
        self.call(f"/api/activities/{self.aid}/confirm", "POST", {"record_ids": ids})
        source = next(s for s in self.call(f"/api/activities/{self.aid}/impact-sources")["json"]["sources"] if s["key"].startswith("response:"))
        draft = self.call(f"/api/activities/{self.aid}/impact-drafts", "POST", {"title": "Learning", "fields": {"evaluation_notes": "Draft [1]"},
                          "selected_sources": [{"key": source["key"], "fingerprint": source["fingerprint"]}], "version": 0})["json"]["record_id"]
        self.assertTrue(self.call(f"/api/records/{draft}/confirm", "POST")["status"].startswith("200"))

        impact = self.call(f"/api/files/{fid}/deletion")["json"]
        imported = [r for r in activity["records"] if r["source"].get("file_id") == fid]
        self.assertEqual(impact["records"], len(imported))
        self.assertEqual(impact["records_by_category"]["impact"], 1)  # the rating result
        self.assertEqual(impact["row_decisions"], 1)
        self.assertEqual(impact["survey_statistics"], 1)
        self.assertEqual([r["id"] for r in impact["impact_drafts"]], [draft])
        self.assertEqual([r["id"] for r in impact["linked_records"]], [manual, draft])
        self.assertIsNone(impact["preparation"])

        result = self.call(f"/api/files/{fid}", "DELETE")
        self.assertTrue(result["status"].startswith("200"))
        after = result["json"]
        self.assertEqual(after["files"], [])
        self.assertEqual({r["id"] for r in after["records"]}, {manual, draft})
        self.assertEqual(list(server.DATA.glob("uploads/*.xlsx")), [])
        kept = next(r for r in after["records"] if r["id"] == draft)
        self.assertTrue(kept["citations_stale"])
        self.assertEqual(kept["review_status"], "pending_review")
        self.assertEqual(kept["citations"][0]["key"], source["key"])  # snapshot kept for auditing
        self.assertEqual(kept["evidence_ids"], [])
        self.assertTrue(self.call(f"/api/records/{draft}/confirm", "POST")["status"].startswith("400"))
        note = next(r for r in after["records"] if r["id"] == manual)
        self.assertEqual((note["evidence_ids"], note["review_status"]), ([], "pending_review"))
        with server.connect() as db:
            for table in ("sheet_row_decisions", "survey_column_stats", "file_preparations", "evidence_links"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table} WHERE {'record_id' if table == 'evidence_links' else 'file_id'}=?",
                                            (fid,)).fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT review_status FROM records WHERE id=?", (draft,)).fetchone()[0], "pending_review")
        self.assertTrue(self.call(f"/api/files/{fid}", "DELETE")["status"].startswith("404"))

    def test_delete_removes_preparation(self):
        payload = {"name": "photo.png", "content": base64.b64encode(b"\x89PNG synthetic").decode(), "purpose": "photo"}
        fid = self.call(f"/api/activities/{self.aid}/files", "POST", payload)["json"]["files"][0]["id"]
        self.assertEqual(self.call(f"/api/files/{fid}/deletion")["json"]["preparation"]["revision"], 1)
        self.call(f"/api/files/{fid}", "DELETE")
        self.assertTrue(self.call(f"/api/files/{fid}/preparation")["status"].startswith("404"))


if __name__ == "__main__":
    unittest.main()
