import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server


class AppTests(unittest.TestCase):
    def setUp(self):
        self.test_root = server.ROOT / ".test-runs"
        self.test_root.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=self.test_root)
        self.previous = server.DATA
        server.DATA = Path(self.tmp.name)
        server.init_db()

    def tearDown(self):
        server.DATA = self.previous
        self.assertEqual(Path(self.tmp.name).resolve().parent, self.test_root.resolve())
        self.tmp.cleanup()

    def call(self, path, method="GET", body=None, origin=None, host="127.0.0.1:8765"):
        raw = json.dumps(body or {}).encode()
        env = {"REQUEST_METHOD": method, "PATH_INFO": path.split("?")[0], "QUERY_STRING": path.partition("?")[2], "HTTP_HOST": host,
               "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw)}
        if origin:
            env["HTTP_ORIGIN"] = origin
        captured = {}
        response = b"".join(server.application(env, lambda status, headers: captured.update(status=status, headers=dict(headers))))
        captured["body"] = response
        if "application/json" in captured["headers"]["Content-Type"]:
            captured["json"] = json.loads(response)
        return captured

    def new_activity(self):
        r = self.call("/api/activities", "POST", {"activity_name": "Test activity", "project_name": "Project", "activity_date": "2026-10-13"})
        self.assertEqual(r["status"], "200 OK")
        return r["json"]["id"]

    def record(self, **overrides):
        return {"category": "outputs", "title": "Attendance", "fields": {"participant_count": 0, "activity_duration_hours": None}, **overrides}

    def test_crud_confirmation_report_and_persistence(self):
        aid = self.new_activity()
        added = self.call(f"/api/activities/{aid}/records", "POST", self.record())["json"]
        r = added["records"][0]
        self.assertEqual(r["fields"]["participant_count"], 0)
        self.assertIsNone(r["fields"]["activity_duration_hours"])
        report = self.call(f"/api/activities/{aid}/report")["body"].decode()
        self.assertNotIn("<h3>Attendance</h3>", report)
        confirmed = self.call(f"/api/records/{r['id']}/confirm", "POST")["json"]
        self.assertEqual(confirmed["records"][0]["review_status"], "confirmed")
        self.assertIn("<h3>Attendance</h3>", self.call(f"/api/activities/{aid}/report")["body"].decode())
        reopened = self.call(f"/api/records/{r['id']}/reopen", "POST")["json"]
        self.assertEqual(reopened["records"][0]["review_status"], "pending_review")
        self.assertNotIn("<h3>Attendance</h3>", self.call(f"/api/activities/{aid}/report")["body"].decode())
        changed = self.call(f"/api/records/{r['id']}", "PATCH", {"title": "Updated", "fields": {"participant_count": 3}, "source": {"label": "forged"}})["json"]["records"][0]
        self.assertEqual(changed["review_status"], "pending_review")
        self.assertEqual(changed["source"]["label"], "Manual entry")
        server.init_db()
        self.assertEqual(len(self.call("/api/activities")["json"]), 1)
        self.assertIn("attachment", self.call(f"/api/activities/{aid}/report?download=1")["headers"]["Content-Disposition"])
        self.assertEqual(self.call(f"/api/activities/{aid}/export")["json"]["id"], aid)

    def test_invalid_inputs(self):
        self.assertTrue(self.call("/api/activities", "POST", {})["status"].startswith("400"))
        self.assertTrue(self.call("/api/activities", "POST", {"activity_name": "X", "activity_date": "2026-02-30"})["status"].startswith("400"))
        aid = self.new_activity()
        for fields in ({"participant_count": -1}, {"participant_count": 2.5}, {"working_hours": -2}, {"working_hours": "two"}, {"bad name": 1}, {"x": [1]}, {"working_hours": float('inf')}):
            self.assertTrue(self.call(f"/api/activities/{aid}/records", "POST", self.record(fields=fields))["status"].startswith("400"), fields)
        self.assertTrue(self.call(f"/api/activities/{aid}/records", "POST", self.record(category="other"))["status"].startswith("400"))

    def test_record_delete_returns_updated_activity(self):
        aid = self.new_activity()
        record = self.call(f"/api/activities/{aid}/records", "POST", self.record())["json"]["records"][0]
        deleted = self.call(f"/api/records/{record['id']}", "DELETE")["json"]
        self.assertEqual(deleted["id"], aid)
        self.assertEqual(deleted["records"], [])
        self.assertTrue(self.call(f"/api/records/{record['id']}", "DELETE")["status"].startswith("404"))

    def test_bulk_review_actions_only_accept_records_from_the_activity(self):
        aid = self.new_activity()
        first = self.call(f"/api/activities/{aid}/records", "POST", self.record(title="First"))["json"]["records"][0]
        second = self.call(f"/api/activities/{aid}/records", "POST", self.record(title="Second"))["json"]["records"][1]
        confirmed = self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": [first["id"], second["id"]]})["json"]
        self.assertTrue(all(record["review_status"] == "confirmed" for record in confirmed["records"]))
        reopened = self.call(f"/api/activities/{aid}/reopen", "POST", {"record_ids": [second["id"]]})["json"]
        self.assertEqual({record["id"]: record["review_status"] for record in reopened["records"]}, {first["id"]: "confirmed", second["id"]: "pending_review"})
        deleted = self.call(f"/api/activities/{aid}/delete-records", "POST", {"record_ids": [first["id"]]})["json"]
        self.assertEqual([record["id"] for record in deleted["records"]], [second["id"]])
        other_aid = self.new_activity()
        other = self.call(f"/api/activities/{other_aid}/records", "POST", self.record(title="Other"))["json"]["records"][0]
        self.assertTrue(self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": [other["id"]]})["status"].startswith("400"))
        self.assertTrue(self.call(f"/api/activities/{aid}/reopen", "POST", {"record_ids": [other["id"]]})["status"].startswith("400"))
        self.assertTrue(self.call(f"/api/activities/{aid}/delete-records", "POST", {"record_ids": [other["id"]]})["status"].startswith("400"))
        self.assertTrue(self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": []})["status"].startswith("400"))

    def test_mock_upload_does_not_invent_data(self):
        aid = self.new_activity()
        payload = {"name": "sample.xlsx", "content": base64.b64encode(b"test fixture, not a real workbook").decode()}
        result = self.call(f"/api/activities/{aid}/files", "POST", payload)["json"]
        self.assertEqual(result["records"], [])
        self.assertEqual(result["files"][0]["status"], "error")
        original = self.call("/api/files/" + result["files"][0]["id"])
        self.assertEqual(original["body"], b"test fixture, not a real workbook")
        for name in ("../sample.xlsx", "script.html", "a\\b.xlsx"):
            self.assertTrue(self.call(f"/api/activities/{aid}/files", "POST", {**payload,"name":name})["status"].startswith("400"))

    def test_excel_adapter_imports_entire_workbook_and_skips_option_list(self):
        workbook_data = {
            "Personnel": [
                (1, {0: "活動名稱", 1: "活動日期", 2: "投入區間", 3: "人力類別", 4: "人員名稱", 5: "人數", 6: "工時", 7: "小計", 8: "備註"}),
                (2, {0: "Activity A", 1: "2026-01-01", 2: "活動期間", 3: "內部人力", 4: "Coordinator", 5: 2, 6: 3, 7: 6, 8: "Preparation"}),
                (3, {2: "活動期間", 3: "內部人力", 4: "Support", 5: 1, 6: 2, 7: 2, 8: "Delivery"}),
                (4, {0: "Activity B", 1: "2026-01-02", 2: "活動期間", 3: "外部人力", 4: "Teacher", 5: 3, 6: 4, 7: 12}),
            ],
            "Outputs": [
                (1, {0: "活動名稱", 1: "活動日期", 2: "活動時數", 3: "參與人數", 4: "參與對象", 5: "所屬單位/學校"}),
                (2, {0: "Activity A", 1: "2026-01-01", 2: 2, 3: 24, 4: "高中生", 5: "XX高中"}),
                (3, {0: "Activity B", 1: "2026-01-02", 2: 3, 3: 30, 4: "高中生", 5: "OO高中"}),
            ],
            "選項清單": [
                (1, {0: "活動名稱", 1: "投入區間", 2: "人力類別", 3: "人員名稱"}),
                (2, {0: "Dropdown value", 1: "活動前期", 2: "內部人力", 3: "Option"}),
            ],
        }
        with patch.object(server.a_excel_report, "_read_sheets", return_value=workbook_data):
            result = server.a_excel_report.parse_excel("unrelated-file-name.xlsx", {
                "activity_id": "act_test",
                "file_id": "file_test",
                "file_name": "unrelated-file-name.xlsx",
                "activity_name": "Different web activity",
            })
        inputs = [record for record in result["records"] if record["category"] == "inputs"]
        outputs = [record for record in result["records"] if record["category"] == "outputs"]
        self.assertEqual(len(inputs), 3)
        self.assertEqual(len(outputs), 2)
        self.assertEqual(inputs[1]["source"]["activity_name"], "Activity A")
        self.assertEqual(inputs[1]["fields"]["total_person_hours"], 2)
        self.assertEqual({record["source"]["activity_name"] for record in outputs}, {"Activity A", "Activity B"})
        self.assertTrue(all(record["source"]["file_id"] == "file_test" for record in result["records"]))
        self.assertFalse(any(record["source"]["sheet_name"] == "選項清單" for record in result["records"]))

    def test_excel_adapter_detects_renamed_sheet_and_late_header(self):
        workbook_data = {
            "Renamed worksheet": [
                (1, {0: "Monthly activity report"}),
                (2, {}),
                (3, {
                    0: "活動名稱", 1: "活動日期", 2: "人員名稱", 3: "人力類別",
                    4: "工時", 5: "人數", 6: "小計",
                }),
                (4, {
                    0: "Excel activity", 1: 43073, 2: "Instructor",
                    3: "外部人力", 4: 2, 5: 1, 6: 2,
                }),
            ],
        }
        with patch.object(server.a_excel_report, "_read_sheets", return_value=workbook_data):
            result = server.a_excel_report.parse_excel("fixture.xlsx", {
                "activity_id": "act_test",
                "file_id": "file_test",
                "file_name": "fixture.xlsx",
            })
        self.assertEqual(len(result["records"]), 1)
        record = result["records"][0]
        self.assertEqual(record["category"], "inputs")
        self.assertEqual(record["source"]["sheet_name"], "Renamed worksheet")
        self.assertEqual(record["source"]["row_number"], 4)
        self.assertEqual(record["source"]["activity_name"], "Excel activity")
        self.assertEqual(record["fields"]["working_hours"], 2)
        self.assertEqual(record["fields"]["total_person_hours"], 2)

    def test_excel_adapter_accepts_header_variants_and_skips_formula_rows(self):
        workbook_data = {
            "活動投入": [
                (1, {0: "活動日期", 1: "活動名稱", 2: "投入區間", 3: "人員類別", 4: "人員類型", 5: "人數", 6: "工時", 7: "小記", 8: "投入人員"}),
                (2, {0: 46156, 1: "Camp planning", 2: "活動籌備期", 3: "內部支援人力", 4: "正職", 5: 2, 6: 5, 7: 10, 8: "Staff A、Staff B、Staff C"}),
                (3, {0: 46240, 1: "Camp", 2: "活動期間", 3: "外部支援人力", 4: "外部工作人員", 5: 4, 6: 8, 7: 32, 8: "4 photographers"}),
                (4, {0: 46240, 1: "Camp", 2: "活動期間", 3: "外部支援人力", 4: "講師", 5: 1, 6: 2, 7: 2, 8: "Lecturer X"}),
                (5, {0: 46241, 1: "Camp", 2: "活動期間", 3: "外部支援人力", 4: "講師", 5: 1, 6: 3, 7: 3, 8: "Lecturer X"}),
                (6, {7: 0}),
                (7, {7: 0}),
            ],
            "活動產出": [
                (1, {0: "活動日期", 1: "活動名稱", 2: "專案別", 3: "活動時數", 4: "參與人數", 5: "參與對象"}),
                (2, {0: "2026/3/22", 1: "Camp Day1", 2: "Project", 3: 8, 4: 24}),
                (3, {0: "2026/3/23", 1: "Camp_Day2", 2: "Project", 3: 6, 4: 24}),
                (4, {0: 46300, 1: "Other workshop", 2: "Project", 3: 2, 4: 10}),
                (5, {}),
            ],
            "支援人員列表": [(1, {0: "內部主責", 1: "外部講師"})],
        }
        with patch.object(server.a_excel_report, "_read_sheets", return_value=workbook_data):
            result = server.a_excel_report.parse_excel("fixture.xlsx", {"activity_id": "act_test", "file_id": "file_test", "file_name": "fixture.xlsx"})
        inputs = [r for r in result["records"] if r["category"] == "inputs"]
        outputs = [r for r in result["records"] if r["category"] == "outputs"]
        stakeholders = [r for r in result["records"] if r["category"] == "stakeholders"]
        self.assertEqual(len(inputs), 4)
        self.assertEqual(inputs[0]["fields"]["contribution_stage"], "before")
        self.assertEqual([r["fields"]["personnel_type"] for r in inputs], ["internal", "external", "external", "external"])
        self.assertEqual(inputs[0]["fields"]["personnel_role"], "正職")
        self.assertEqual(inputs[1]["fields"]["total_person_hours"], 32)
        self.assertNotIn("Staff A", json.dumps(result, ensure_ascii=False))
        self.assertEqual(len(inputs[0]["source"]["people_keys"]), 3)
        self.assertNotIn("people_keys", inputs[1]["source"])
        self.assertEqual(inputs[2]["source"]["people_keys"], inputs[3]["source"]["people_keys"])
        self.assertEqual([r["title"] for r in stakeholders], ["Camp - 講師 - Lecturer X"])
        self.assertEqual(len(outputs), 3)
        self.assertEqual(outputs[0]["source"]["activity_date"], "2026-03-22")
        self.assertEqual(outputs[0]["fields"]["participant_count"], 24)
        self.assertEqual(result["warnings"], [
            "1 output activities have no input rows in this workbook (e.g. Other workshop). Exclude them if they are outside this report's scope.",
            "At row 2, 人數 is 2 but 投入人員 lists 3 names.",
        ])
        confirmed = [{**r, "review_status": "confirmed"} for r in result["records"] if r["source"]["activity_name"] != "Other workshop"]
        report = server.a_excel_report.render_report({"activity_name": "Camp", "is_demo": 0}, confirmed)
        self.assertIn("Internal personnel (內部人力): 3 people · 2 person-times (人次) · 10 person-hours", report)
        self.assertIn("Other external personnel (外部工作人員、志工等): 4 person-times (人次) · 32 person-hours", report)
        self.assertIn("External lecturers (外部講師): 1 people · 2 person-times (人次) · 5 person-hours", report)
        self.assertIn("Camp: 2 dates · 48 attendances · 14 hours", report)
        self.assertIn("Personnel: 講師 × 1", report)

    def test_excel_adapter_aggregates_survey_responses_without_names(self):
        header = {0: "時間戳記", 1: "報名表填寫的名字", 2: "這次的課程我覺得.. [Film Talk─Speaker One]",
                  3: "這次的課程我覺得.. [選片指南─Festival團隊]", 4: "接下來，你最想做什麼（可複選）",
                  5: "有沒有哪部電影，是原本沒注意到，聽完介紹後開始好奇的？", 6: "想和我們說的話"}
        workbook_data = {
            "工作表1": [
                (1, header),
                (2, {0: 46319.60, 1: "Respondent A", 2: "非常有收穫", 3: "有收穫", 4: "查好場次, 找朋友一起看電影", 5: "Film X", 6: "Thanks"}),
                (3, {0: 46319.61, 1: "Respondent B", 2: "普普通通", 3: "非常有收穫", 4: "查好場次", 5: "沒有"}),
                (4, {0: 46319.62, 1: "Respondent C", 2: "有收穫", 3: "有收穫", 4: "找朋友一起看電影, 自己寫的答案", 5: "Film Y"}),
                (5, {0: 46319.70, 1: "Respondent A", 2: "非常有收穫", 3: "非常有收穫", 4: "查好場次", 5: "Film Z", 6: "Thanks again"}),
            ],
            "表單回覆 1": [(1, {index - 1: name for index, name in header.items() if index}), (2, {0: "Respondent A"})],
        }
        with patch.object(server.a_excel_report, "_read_sheets", return_value=workbook_data):
            result = server.a_excel_report.parse_excel("Response.xlsx", {
                "activity_id": "act_test", "file_id": "file_test", "file_name": "Response.xlsx",
            })
        records = result["records"]
        for record in records:
            server.validate_record(record)
        self.assertNotIn("Respondent", json.dumps(records, ensure_ascii=False))
        by_category = {}
        for record in records:
            by_category.setdefault(record["category"], []).append(record)
        self.assertEqual(len(by_category["stakeholders"]), 3)
        self.assertEqual([r["fields"]["personnel_count"] for r in by_category["inputs"]], [1, None])
        self.assertEqual(by_category["stakeholders"][2]["fields"]["organization_name"], "Festival")
        self.assertEqual([r["title"] for r in by_category["outputs"]], ["問卷 - 活動產出 - Film Talk、選片指南 (2026-10-24)"])
        self.assertTrue(all(r["fields"]["participant_count"] is None for r in by_category["outputs"]))
        ratings = [r["fields"] for r in by_category["impact"] if "課程收穫" in r["title"]]
        self.assertIn("正向（非常有收穫＋有收穫）66.7%（n=3）", ratings[0]["quantitative_results"])
        self.assertIn("正向（非常有收穫＋有收穫）100.0%（n=3）", ratings[1]["quantitative_results"])
        self.assertEqual(ratings[0]["evidence_reference"], "Response.xlsx › 工作表1")
        impact = {r["title"].split(" - ")[1].split(" (")[0]: r for r in by_category["impact"]}
        self.assertIn("查好場次 2（66.7%）", impact["活動後行動意向"]["fields"]["quantitative_results"])
        self.assertIn("其他 2", impact["活動後行動意向"]["fields"]["quantitative_results"])
        self.assertTrue(impact["新增關注"]["fields"]["quantitative_results"].startswith("2/3"))
        self.assertEqual(by_category["observations"][0]["fields"]["content_description"], "想和我們說的話：1 則文字回覆（內容未匯入，請見原始檔）。")
        self.assertTrue(all(r["source"]["activity_date"] == "2026-10-24" and "row_number" not in r["source"] for r in records))
        self.assertTrue(any("表單回覆 1" in w for w in result["warnings"]))
        self.assertTrue(any("1 repeated survey responses" in w for w in result["warnings"]))

    def test_report_has_four_columns_and_excludes_pending_records(self):
        report = server.a_excel_report.render_report(
            {"activity_name": "Test", "project_name": "", "activity_date": "", "is_demo": 0},
            [
                {"category": "outputs", "title": "Confirmed output", "fields": {"participant_count": 3},
                 "source": {"label": "Sample sheet, row 2"}, "review_status": "confirmed"},
                {"category": "impact", "title": "Pending impact", "fields": {"evaluation_method": "interview"},
                 "source": {}, "review_status": "pending_review"},
                {"category": "observations", "title": "Hidden observation", "fields": {"content_description": "Text"},
                 "source": {}, "review_status": "confirmed"},
            ],
        )
        self.assertEqual(report.count('<section class="column '), 4)
        self.assertIn("Stakeholders (利害關係人)", report)
        self.assertIn("Impact (衝擊)", report)
        self.assertIn("Confirmed output", report)
        self.assertNotIn("Pending impact", report)
        self.assertNotIn("Hidden observation", report)

    def test_adapter_contract_and_atomic_failure(self):
        aid = self.new_activity()
        payload = {"name": "sample.png", "content": base64.b64encode(b"test").decode()}
        def adapter(path, context):
            self.assertEqual(set(context), {"activity_id", "file_id", "file_name"})
            return {"records": [self.record(source={"file_id":context["file_id"],"label":"Image text"})], "warnings":[]}
        with patch.object(server.c_media, "extract_media", adapter):
            result = self.call(f"/api/activities/{aid}/files", "POST", payload)["json"]
        self.assertEqual(result["files"][0]["status"], "needs_review")
        self.assertEqual(result["records"][0]["review_status"], "pending_review")
        def broken(path, context):
            return {"records": [self.record(source={"file_id":context["file_id"]}), self.record(category="invalid", source={"file_id":context["file_id"]})], "warnings":[]}
        with patch.object(server.c_media,"extract_media",broken):
            result = self.call(f"/api/activities/{aid}/files", "POST", payload)["json"]
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["files"][0]["status"], "error")

    def test_clean_english_interface(self):
        page = self.call("/")["body"].decode()
        script = self.call("/app.js")["body"].decode()
        css = self.call("/style.css")["body"].decode()
        self.assertIn('lang="en"', page)
        self.assertIn("#0095b8", css)
        self.assertIn("#00a29d", css)
        self.assertIn("Preview report", script)
        self.assertIn("Upload media", script)
        self.assertIn('id="sidebar-toggle"', page)
        self.assertIn("activity-manager-sidebar-collapsed", script)
        self.assertIn("data-activity-id", script)
        self.assertIn("cursor:not-allowed", css)
        self.assertIn("button.is-loading", css)
        from localization import display_text
        self.assertEqual(display_text("原始中文資料", True), "原始中文資料")
        for removed in ("展示版本", "展示原型", "welcome-panel", "guidance", "how-button"):
            self.assertNotIn(removed, page + script)
        for action in ("upload-excel", "upload-media", "add-record", "confirm", "confirm-selected", "reopen", "reopen-selected", "delete-record", "delete-selected"):
            self.assertIn(action, script)

    def test_sample_security_and_escaping(self):
        sample = self.call("/api/demo", "POST")["json"]
        self.assertEqual(sample["is_demo"], 1)
        self.assertEqual(self.call("/api/demo", "POST")["json"]["id"], sample["id"])
        report = self.call(f"/api/activities/{sample['id']}/report")["body"].decode()
        self.assertIn("Synthetic sample data", report)
        self.assertIn("No evaluation evidence provided", report)
        self.assertIn('lang="en"', report)
        self.assertIn("Stakeholders", report)
        self.assertIn("Film &amp; Storytelling Workshop", report)
        self.assertEqual(sample["activity_name"], "Film & Storytelling Workshop")
        self.assertTrue(self.call("/api/demo", "POST", origin="https://evil.example")["status"].startswith("403"))
        self.assertTrue(self.call("/api/activities", host="evil.example")["status"].startswith("403"))
        a = self.call("/api/activities", "POST", {"activity_name":"<script>alert(1)</script>"})["json"]
        self.assertNotIn("<script>", self.call(f"/api/activities/{a['id']}/report")["body"].decode())
        for p in ("/", "/app.js", "/style.css", "/zh.css"):
            self.assertEqual(self.call(p)["status"], "200 OK")
        self.assertTrue(self.call("/../server.py")["status"].startswith("404"))


if __name__ == "__main__":
    unittest.main()
