"""Questionnaire setup, aggregation fixes, provenance, inference/suggestion labels and AI payload.

All data is synthetic. No network or paid service is used.
"""
import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from xml.sax.saxutils import escape
import zipfile

import server
from adapters import a_excel_report, ai_impact, survey
from workspace import enrich_activity
from localization import use_lang


def make_xlsx(path, sheets):
    """Write a minimal .xlsx with inline strings; sheets = {name: [[cell, ...], ...]}."""
    def cell(ref, value):
        if value is None:
            return ""
        if isinstance(value, (int, float)):
            return f'<c r="{ref}"><v>{value}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        archive.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                         + "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheets, 1)) + "</sheets></workbook>")
        archive.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         + "".join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
        for i, rows in enumerate(sheets.values(), 1):
            body = "".join(
                f'<row r="{r}">' + "".join(cell(f"{survey.column_letter(c)}{r}", v) for c, v in enumerate(row)) + "</row>"
                for r, row in enumerate(rows, 1)
            )
            archive.writestr(f"xl/worksheets/sheet{i}.xml", f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>')


HEADER = ["時間戳記", "姓名", "這次的課程我覺得.. [Talk A─Speaker One]", "接下來，你最想做什麼（可複選）",
          "有沒有原本沒注意到、聽完開始好奇的電影？", "平常怎麼看影片（請以逗號分隔）", "想和我們說的話"]
ROWS = [
    [46319.60, "Person A", "非常有收穫", "看電影, 罕見一, 罕見二", "Film X", "YouTube, 電影院", "Thanks"],
    [46319.61, "Person B", "普普通通", "看電影", "沒有", "電影院", None],
    [46319.62, "Person C", "有收穫", "罕見三", "Film Y", "串流", "Great, see you"],
    [46319.70, "Person A", "非常有收穫", "看電影", "Film Z", "YouTube", "Thanks again, contact a@b.com"],
]


REVIEWER_EXCLUDED = {2: {"reason": "重複作答", "note": ""}}


def confirmed_config(proposal, **overrides):
    columns = []
    for column in proposal["columns"]:
        item = {"column": column["column"], "type": overrides.get(column["column"], column["type"])}
        if item["type"] == "rating":
            item.update(scale=column["scale"], positive=column["positive"], confirmed=True)
        columns.append(item)
    return {"columns": columns}


def sheet_rows(rows):
    return [(r, {c: v for c, v in enumerate(row) if v is not None}) for r, row in enumerate(rows, 1)]


class SurveyUnitTests(unittest.TestCase):
    def build(self, overrides=None):
        rows = sheet_rows([HEADER] + ROWS)
        proposal = survey.propose_sheet(rows)
        config = survey.validate_config(proposal, confirmed_config(proposal, **(overrides or {})))
        warnings = []
        # Row 2 is an earlier submission of Person A; a reviewer excluded it (nothing is dropped automatically).
        records = survey.build_records("工作表1", rows, config, "file_test", "synthetic.xlsx", warnings,
                                       excluded_rows=REVIEWER_EXCLUDED)
        return proposal, records, warnings

    def test_proposal_types_and_commas_do_not_make_multiple_choice(self):
        proposal = survey.propose_sheet(sheet_rows([HEADER] + ROWS))
        types = {c["header"]: c["type"] for c in proposal["columns"]}
        self.assertEqual(types["時間戳記"], "metadata")
        self.assertEqual(types["姓名"], "metadata")
        self.assertEqual(types[HEADER[2]], "rating")
        self.assertEqual(types[HEADER[3]], "multiple")
        self.assertNotEqual(types[HEADER[5]], "multiple")  # commas in answers are not enough
        identity = next(c for c in proposal["columns"] if c["header"] == "姓名")
        self.assertEqual(identity["options"], [])
        self.assertEqual(proposal["header_row"], 1)

    def test_no_timestamp_or_known_scale_needed_for_proposals(self):
        rows = sheet_rows([["Q1 評分", "Q2 意見"], [5, "ok"], [4, "fine"], [5, "good"], [3, "meh"]])
        proposal = survey.propose_sheet(rows)
        rating = proposal["columns"][0]
        self.assertEqual(rating["type"], "rating")
        self.assertEqual(rating["scale"], ["5", "4", "3"])
        config = survey.validate_config(proposal, confirmed_config(proposal))
        records = survey.build_records("S", rows, config, "file_test", "x.xlsx", [])
        self.assertTrue(all(r["source"]["activity_date"] is None for r in records))
        self.assertTrue(all("activity_date" not in r["source"].get("inferred", {}) for r in records))

    def test_rating_needs_confirmed_order_and_positive_options(self):
        proposal = survey.propose_sheet(sheet_rows([HEADER] + ROWS))
        config = confirmed_config(proposal)
        rating = next(c for c in config["columns"] if c["type"] == "rating")
        for change, message in (({"confirmed": False}, "Confirm"), ({"positive": ["不存在"]}, "positive"),
                                ({"scale": ["非常有收穫"]}, "distinct options")):
            broken = {"columns": [{**c, **change} if c is rating else c for c in config["columns"]]}
            with use_lang("en"), self.assertRaisesRegex(survey.SurveyConfigError, message):
                survey.validate_config(proposal, broken)
        identity = {"columns": [{**c, "type": "text"} if c["column"] == 1 else c for c in config["columns"]]}
        with use_lang("en"), self.assertRaisesRegex(survey.SurveyConfigError, "identifies respondents"):
            survey.validate_config(proposal, identity)

    def test_user_positive_choice_drives_positive_share(self):
        rows = sheet_rows([HEADER] + ROWS)
        proposal = survey.propose_sheet(rows)
        config = confirmed_config(proposal)
        for c in config["columns"]:
            if c["type"] == "rating":
                c["positive"] = ["非常有收穫"]
        records = survey.build_records("S", rows, survey.validate_config(proposal, config), "file_test", "x.xlsx", [],
                                     excluded_rows=REVIEWER_EXCLUDED)
        rating = next(r for r in records if r["category"] == "impact")
        self.assertIn("正向（非常有收穫）33.3%（n=3）", rating["fields"]["quantitative_results"])

    def test_multiple_choice_other_counts_respondents_not_selections(self):
        counts = survey.option_counts(["看電影, 罕見一, 罕見二", "看電影", "罕見三"], True)
        self.assertEqual(counts, {"看電影": 2, "其他": 2})
        text = survey._counts_text(counts, 3, True)
        self.assertIn("其他：2 人（66.7%）", text)
        self.assertIn("合計可超過 100%", text)
        _, records, _ = self.build()
        intention = next(r for r in records if r["source"].get("survey", {}).get("question") == HEADER[3])
        percents = [float(p) for p in __import__("re").findall(r"（(\d+\.\d)%）", intention["fields"]["content_description"])]
        self.assertTrue(percents and max(percents) <= 100)

    def test_open_answers_keep_provenance_without_identity(self):
        with use_lang("en"):
            _, records, warnings = self.build()
        comments = next(r for r in records if r["source"].get("survey", {}).get("question") == "想和我們說的話")
        responses = comments["source"]["responses"]
        self.assertEqual([r["respondent_id"] for r in responses], ["R002", "R003"])
        self.assertEqual(responses[1], {"respondent_id": "R003", "row_number": 5, "column": 6, "cell": "G5",
                                        "text": "Thanks again, contact a@b.com"})
        self.assertEqual(comments["source"]["file_name"], "synthetic.xlsx")
        self.assertEqual(comments["source"]["sheet_name"], "工作表1")
        self.assertIn("R003（G5）：Thanks again", comments["fields"]["content_description"])
        dump = json.dumps(records, ensure_ascii=False)
        self.assertNotIn("Person A", dump)
        self.assertTrue(any("1 rows excluded by the reviewer" in w for w in warnings))
        self.assertEqual(comments["source"]["survey"]["excluded_rows"], [{"row_number": 2, "reason": "重複作答", "note": ""}])

    def test_keyword_interpretations_are_suggestions_not_impact(self):
        _, records, _ = self.build()
        impact = [r for r in records if r["category"] == "impact"]
        self.assertEqual([r["title"].split(" - ")[1] for r in impact], ["評分結果"])
        suggested = {r["source"]["survey"]["question"]: r for r in records if "suggestion" in r["source"]}
        self.assertEqual(set(suggested), {HEADER[3], HEADER[4]})
        self.assertTrue(all(r["category"] == "observations" for r in suggested.values()))
        self.assertIn("2/3", suggested[HEADER[4]]["source"]["suggestion"]["note"])

    def test_inferences_are_listed_and_shown_as_review_hints(self):
        _, records, _ = self.build()
        speaker = next(r for r in records if r["category"] == "inputs")
        self.assertEqual(set(speaker["source"]["inferred"]), {"activity_date", "speaker", "personnel_count", "contribution_stage"})
        activity = {"records": [{**r, "id": f"rec_{i}", "review_status": "pending_review", "evidence_ids": []}
                                for i, r in enumerate(records)]}
        kinds = {i["kind"] for r in enrich_activity(activity)["records"] for i in r["issues"]}
        self.assertTrue({"inferred", "suggestion"} <= kinds)

    def test_inferred_records_keep_the_columns_they_came_from(self):
        _, records, _ = self.build()
        speaker = next(r for r in records if r["category"] == "inputs")
        output = next(r for r in records if r["category"] == "outputs")
        self.assertEqual([c["column_letter"] for c in speaker["source"]["survey"]["from_columns"]], ["C"])
        self.assertEqual(speaker["source"]["survey"]["from_columns"][0]["question"], HEADER[2])
        self.assertEqual([c["column"] for c in output["source"]["survey"]["from_columns"]], [2])

    def test_session_hours_are_not_double_counted(self):
        def output(name, day, hours, group, count):
            return {"title": name, "fields": {"activity_duration_hours": hours, "participant_count": count, "participant_group": group},
                    "source": {"activity_name": name, "activity_date": day}}
        shared = [output("Workshop", "2026-05-01", 2, "Students", 20), output("Workshop", "2026-05-01", 2, "Teachers", 5)]
        with use_lang("en"):
            line = a_excel_report._column_summary("outputs", shared)[0]
        self.assertIn("25 attendances · 2 hours", line)
        self.assertIn("counted once", line)
        differing = [output("Camp", "2026-05-02", 2, "Students", 20), output("Camp", "2026-05-02", 3, "Teachers", 5),
                     output("Camp", "2026-05-03", 4, "Students", 20)]
        with use_lang("en"):
            line = a_excel_report._column_summary("outputs", differing)[0]
        self.assertIn("4 hours", line)
        self.assertIn("⚠ hours not totaled for 1", line)
        undated = [output("Talk", None, 2, "Students", 20), output("Talk", None, 2, "Teachers", 5)]
        line = a_excel_report._column_summary("outputs", undated)[0]
        self.assertNotIn(" hours ·", line.split("⚠")[0])
        self.assertIn("⚠", line)


class QuestionnaireUploadTests(unittest.TestCase):
    def setUp(self):
        self.test_root = server.ROOT / ".test-runs"
        self.test_root.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=self.test_root)
        self.previous = server.DATA
        server.DATA = Path(self.tmp.name)
        server.init_db()
        self.aid = self.call("/api/activities", "POST", {"activity_name": "Synthetic survey"})["json"]["id"]

    def tearDown(self):
        server.DATA = self.previous
        self.tmp.cleanup()

    def call(self, path, method="GET", body=None):
        raw = json.dumps(body or {}).encode()
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "", "HTTP_HOST": "127.0.0.1:8765",
               "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw)}
        captured = {}
        response = b"".join(server.application(env, lambda status, headers: captured.update(status=status)))
        captured["json"] = json.loads(response)
        return captured

    def upload(self, rows, name="survey.xlsx", **extra):
        path = Path(self.tmp.name) / "source.xlsx"
        make_xlsx(path, {"表單回覆": rows})
        content = path.read_bytes()
        result = self.call(f"/api/activities/{self.aid}/files", "POST", {"name": name, "content": base64.b64encode(content).decode(), **extra})
        return result, content

    def test_questionnaire_upload_waits_for_setup_then_imports(self):
        result, content = self.upload([["Q1 評分", "Q2 意見"], [5, "ok"], [4, "fine"], [5, "good"]], file_type="questionnaire")
        activity = result["json"]
        file = activity["files"][0]
        self.assertEqual(file["status"], "needs_setup")
        self.assertEqual(activity["records"], [])
        proposal = self.call(f"/api/files/{file['id']}/survey")["json"]
        sheet = proposal["sheets"][0]
        self.assertEqual([c["type"] for c in sheet["columns"]], ["rating", "text"])
        body = {"sheet_name": sheet["name"], **confirmed_config(sheet)}
        body["columns"][0]["confirmed"] = False
        self.assertTrue(self.call(f"/api/files/{file['id']}/survey", "POST", body)["status"].startswith("400"))
        body["columns"][0]["confirmed"] = True
        activity = self.call(f"/api/files/{file['id']}/survey", "POST", body)["json"]
        self.assertEqual(activity["files"][0]["status"], "needs_review")
        self.assertTrue(all(r["review_status"] == "pending_review" for r in activity["records"]))
        self.assertEqual(len([r for r in activity["records"] if r["source"].get("responses")]), 1)
        self.assertTrue(self.call(f"/api/files/{file['id']}/survey", "POST", body)["status"].startswith("400"))
        stored = next(server.DATA.glob("uploads/*.xlsx")).read_bytes()
        self.assertEqual(hashlib.sha256(stored).hexdigest(), hashlib.sha256(content).hexdigest())

    def test_auto_upload_of_survey_workbook_needs_setup(self):
        result, _ = self.upload([HEADER] + ROWS)
        file = result["json"]["files"][0]
        self.assertEqual(file["status"], "needs_setup")
        self.assertIn("問卷設定", file["warning"])  # default zh-TW
        self.assertEqual([i["code"] for i in file["warning_items"]], ["excel.warn.survey_sheets"])
        self.assertEqual(result["json"]["records"], [])

    def test_questionnaire_type_requires_xlsx(self):
        payload = {"name": "notes.pdf", "content": base64.b64encode(b"%PDF synthetic").decode(), "file_type": "questionnaire"}
        self.assertTrue(self.call(f"/api/activities/{self.aid}/files", "POST", payload)["status"].startswith("400"))


class AIPayloadTests(unittest.TestCase):
    def test_payload_separates_evidence_from_ai_conclusions_and_drops_pii(self):
        records = [
            {"id": "rec_s", "category": "stakeholders", "title": "Camp - 講師 - Real Name", "review_status": "confirmed",
             "fields": {"personnel_role": "講師"}, "source": {"kind": "excel", "inferred": {"title": "from name list"}}},
            {"id": "rec_o", "category": "outputs", "title": "Camp - 活動產出", "review_status": "confirmed",
             "fields": {"participant_count": 20, "participant_group": "call 0912-345-678 or x@y.org"}, "source": {"kind": "excel"}},
            {"id": "rec_ai", "category": "impact", "title": "AI 衝擊草稿", "review_status": "confirmed",
             "fields": {"evaluation_notes": "earlier AI text"}, "source": {"kind": "ai"}},
            {"id": "rec_obs", "category": "observations", "title": "comments", "review_status": "confirmed",
             "fields": {"content_description": "R001: private"}, "source": {"responses": [{"text": "private"}]}},
        ]
        evidence = ai_impact.build_evidence({"activity_name": "Camp"}, records)
        dump = json.dumps(evidence, ensure_ascii=False)
        self.assertEqual([r["id"] for r in evidence["records"]], ["rec_s", "rec_o"])
        self.assertEqual(evidence["records"][0]["basis"], "inferred")
        self.assertEqual(evidence["records"][1]["basis"], "fact")
        for secret in ("Real Name", "0912-345-678", "x@y.org", "private", "earlier AI text"):
            self.assertNotIn(secret, dump)


if __name__ == "__main__":
    unittest.main()
