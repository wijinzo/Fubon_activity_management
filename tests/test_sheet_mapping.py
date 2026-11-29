"""Worksheets without template headers: the model may suggest the structure, the program reads and checks values."""
import base64
from pathlib import Path
import unittest
from unittest.mock import patch

import impact_ai
import server
import sheet_mapping

try:
    from tests import test_app
    from tests.test_survey import make_xlsx
except ImportError:  # unittest discover -s tests
    import test_app
    from test_survey import make_xlsx

# Synthetic sheet: same meaning as the outputs template, different wording, plus a names column.
HEADER = ["場次", "日期", "參加人數", "服務對象", "學校", "帶隊老師"]
ROWS = [["電影營 Day1", "2026/10/24", 30, "高中生", "甲高中", "王小明"],
        ["電影營 Day2", "2026/10/25", 28, "高中生", "甲高中", "李大華"],
        ["電影營 Day3", "2026/10/26", 25, "國中生", "乙國中", "陳美玲"],
        ["電影營 Day4", "2026/10/27", 31, "國中生", "乙國中", "林志強"],
        ["電影營 Day5", "2026/10/28", 27, "家長", "丙社區", "張文華"]]
MAPPING = {"0": "activity_name", "1": "activity_date", "2": "participant_count", "3": "participant_group", "4": "organization_name"}


class PreviewTests(unittest.TestCase):
    def test_names_and_contacts_are_masked_but_headers_and_numbers_remain(self):
        rows = [(1, dict(enumerate(HEADER + ["電話"])))] + [(i, dict(enumerate(r + ["0912-345-678"]))) for i, r in enumerate(ROWS, 2)]
        text = sheet_mapping.masked_preview("產出", rows, impact_ai.Masker())
        self.assertNotIn("王小明", text)
        self.assertNotIn("0912", text)
        self.assertIn("參加人數", text)
        self.assertIn("C: 30", text)
        self.assertIn("[姓名]", text)
        self.assertIn("C：5 格有值，數字 100%（整數，25–31）", text)

    def test_check_drops_a_count_column_holding_text(self):
        rows = [(1, dict(enumerate(HEADER)))] + [(i, dict(enumerate(r))) for i, r in enumerate(ROWS, 2)]
        result = sheet_mapping.check(rows, "outputs", 1, {3: "participant_count", 4: "organization_name"})
        self.assertEqual([(c["letter"], c["status"]) for c in result["columns"]], [("D", "dropped"), ("E", "ok")])
        self.assertEqual(result["usable"], {4: "organization_name"})
        with self.assertRaises(ValueError):
            sheet_mapping.check(rows, "outputs", 1, {2: "participant_count", 3: "participant_count"})


class GuessTests(unittest.TestCase):
    def test_common_wording_gives_a_starting_suggestion(self):
        rows = [(1, {0: "活動報表"}), (2, dict(enumerate(HEADER)))] + [(i, dict(enumerate(r))) for i, r in enumerate(ROWS, 3)]
        guess = sheet_mapping.guess_mapping(rows)
        self.assertEqual((guess["kind"], guess["header_row"]), ("outputs", 2))
        self.assertEqual(guess["columns"], {"0": "activity_name", "1": "activity_date", "2": "participant_count",
                                            "3": "participant_group", "4": "organization_name"})

    def test_a_names_column_alone_is_not_enough(self):
        rows = [(1, {0: "姓名", 1: "備註"})] + [(i, {0: f"人{i}", 1: "x"}) for i in range(2, 8)]
        self.assertIsNone(sheet_mapping.guess_mapping(rows))


class SheetMappingFlowTests(test_app.AppTests):
    def setUp(self):
        super().setUp()
        self.aid = self.new_activity()

    def upload(self, sheets=None, name="data.xlsx", content=None, **extra):
        if content is None:
            path = Path(self.tmp.name) / "source.xlsx"
            make_xlsx(path, sheets or {"場次統計": [HEADER] + ROWS})
            content = path.read_bytes()
        activity = self.call(f"/api/activities/{self.aid}/files", "POST",
                             {"name": name, "content": base64.b64encode(content).decode(), "purpose": "excel", **extra})["json"]
        return activity, activity["files"][0]

    def mapping(self, fid, **body):
        return self.call(f"/api/files/{fid}/sheet-mapping", "POST",
                         {"sheet_name": "場次統計", "kind": "outputs", "header_row": 1, "columns": MAPPING, **body})

    def test_unrecognized_sheet_waits_then_imports_and_is_remembered(self):
        activity, file = self.upload()
        self.assertEqual(file["status"], "needs_mapping")
        self.assertEqual(file["sheet_mapping"], {"pending": 1, "imported": 0})
        self.assertEqual(activity["records"], [])
        state = self.call(f"/api/files/{file['id']}/sheet-mapping")["json"]
        self.assertEqual((state["sheets"][0]["name"], state["sheets"][0]["guess_header_row"]), ("場次統計", 1))

        result = self.mapping(file["id"])["json"]
        outputs = [r for r in result["activity"]["records"] if r["category"] == "outputs"]
        self.assertEqual(sorted(r["fields"]["participant_count"] for r in outputs), [25, 27, 28, 30, 31])
        self.assertEqual(outputs[0]["source"]["sheet_mapping"], "manual")
        self.assertEqual(outputs[0]["source"]["activity_date"], "2026-10-24")
        self.assertTrue(all(r["review_status"] == "pending_review" for r in result["activity"]["records"]))
        self.assertTrue(result["remembered"])
        self.assertTrue(self.mapping(file["id"])["status"].startswith("409"))  # undo first

        # The same layout uploaded again is imported automatically, still pending review.
        activity, second = self.upload()
        self.assertEqual(second["status"], "needs_review")
        self.assertIn("excel.warn.remembered_mapping", [i["code"] for i in second["warning_items"]])
        self.assertEqual(sum(r["source"].get("file_id") == second["id"] for r in activity["records"] if r["category"] == "outputs"), 5)

    def test_undo_removes_unconfirmed_records_only(self):
        _, file = self.upload()
        activity = self.mapping(file["id"])["json"]["activity"]
        record = next(r for r in activity["records"] if r["category"] == "outputs")
        self.call(f"/api/records/{record['id']}/confirm", "POST")
        undo = lambda: self.call(f"/api/files/{file['id']}/sheet-mapping/undo", "POST", {"sheet_name": "場次統計"})
        self.assertTrue(undo()["status"].startswith("409"))
        self.call(f"/api/records/{record['id']}/reopen", "POST")
        state = undo()["json"]
        self.assertEqual((state["sheets"][0]["status"], state["sheets"][0]["records"]), ("pending", 0))

    def test_rows_excluded_in_workbook_view_are_left_out(self):
        _, file = self.upload()
        with server.connect() as db:
            db.execute("INSERT INTO sheet_row_decisions VALUES (?,?,?,?,?,?,?)", (file["id"], "場次統計", 3, "exclude", "測試資料", "", "now"))
        check = self.call(f"/api/files/{file['id']}/sheet-mapping/check", "POST",
                          {"sheet_name": "場次統計", "kind": "outputs", "header_row": 1, "columns": MAPPING})["json"]
        self.assertEqual((check["rows"], check["excluded"]), (4, 1))
        outputs = [r for r in self.mapping(file["id"])["json"]["activity"]["records"] if r["category"] == "outputs"]
        self.assertEqual(sorted(r["source"]["row_number"] for r in outputs), [2, 4, 5, 6])

    def test_consent_at_upload_lets_the_model_read_without_a_second_question(self):
        _, file = self.upload(ai_assist=True)
        state = self.call(f"/api/files/{file['id']}/sheet-mapping")["json"]
        self.assertTrue(state["sheets"][0]["ai_consent"])
        self.assertEqual(state["sheets"][0]["guess"]["kind"], "outputs")
        fake = lambda messages, schema, timeout=None: ({"sheets": [{"sheet": "場次統計", "kind": "outputs", "header_row": 1, "reason": "",
                                                                   "columns": [{"column": "C", "target": "participant_count", "reason": ""}]}]}, {}, "m")
        with patch.object(impact_ai, "call_model", fake):
            r = self.call(f"/api/files/{file['id']}/sheet-mapping/propose", "POST", {"sheets": ["場次統計"]})
        self.assertEqual(r["status"], "200 OK")
        _, other = self.upload()  # no consent: still needs the explicit confirmation
        self.assertTrue(self.call(f"/api/files/{other['id']}/sheet-mapping/propose", "POST", {"sheets": ["場次統計"]})["status"].startswith("400"))

    def test_skip_a_sheet(self):
        _, file = self.upload()
        r = self.call(f"/api/files/{file['id']}/sheet-mapping/skip", "POST", {"sheet_name": "場次統計"})["json"]
        self.assertEqual(r["sheets"][0]["status"], "skipped")
        self.assertEqual(r["activity"]["files"][0]["status"], "no_records")
        self.assertEqual(r["activity"]["files"][0]["sheet_mapping"]["pending"], 0)
        r = self.call(f"/api/files/{file['id']}/sheet-mapping/skip", "POST", {"sheet_name": "場次統計", "skip": False})["json"]
        self.assertEqual(r["sheets"][0]["status"], "pending")

    def test_unreadable_cells_are_listed_by_row(self):
        rows = [(1, dict(enumerate(HEADER)))] + [(i, dict(enumerate(r))) for i, r in enumerate(ROWS, 2)]
        rows[3][1][2] = "約25"
        result = sheet_mapping.check(rows, "outputs", 1, {2: "participant_count", 3: "participant_group"})
        self.assertEqual(result["columns"][0]["bad_rows"], [4])

    def test_nothing_usable_is_refused(self):
        _, file = self.upload()
        r = self.mapping(file["id"], columns={"3": "participant_count"})  # text in a count column → dropped
        self.assertTrue(r["status"].startswith("400"))

    def test_csv_table(self):
        content = ("\n".join(",".join(map(str, row)) for row in [HEADER] + ROWS)).encode("utf-8-sig")
        _, file = self.upload(name="data.csv", content=content)
        self.assertEqual(file["status"], "needs_mapping")
        sheet = self.call(f"/api/files/{file['id']}/sheet-mapping")["json"]["sheets"][0]["name"]
        result = self.call(f"/api/files/{file['id']}/sheet-mapping", "POST",
                           {"sheet_name": sheet, "kind": "outputs", "header_row": 1, "columns": MAPPING})["json"]
        self.assertEqual(result["records"], 10)  # 5 outputs + 5 stakeholders

    def test_model_suggestion_is_masked_checked_and_needs_consent(self):
        _, file = self.upload()
        url = f"/api/files/{file['id']}/sheet-mapping/propose"
        self.assertTrue(self.call(url, "POST", {"sheets": ["場次統計"]})["status"].startswith("400"))
        sent = {}

        def fake(messages, schema, timeout=None):
            sent["text"] = messages[1]["content"]
            return ({"sheets": [{"sheet": "場次統計", "kind": "outputs", "header_row": 1, "reason": "有參加人數與服務對象",
                                 "columns": [{"column": "C", "target": "participant_count", "reason": "參加人數"},
                                             {"column": "D", "target": "participant_group", "reason": "服務對象"},
                                             {"column": "E", "target": "participant_count", "reason": "重複"},
                                             {"column": "F", "target": "people_names", "reason": "不屬於產出"}]}]},
                    {}, "test-model")
        with patch.object(impact_ai, "call_model", fake):
            state = self.call(url, "POST", {"sheets": ["場次統計"], "confirm_send": True})["json"]
        self.assertNotIn("王小明", sent["text"])
        proposal = state["sheets"][0]["proposal"]
        # A field is used once, and a target the kind does not have becomes "ignore".
        self.assertEqual(proposal["columns"], {"2": "participant_count", "3": "participant_group", "4": "ignore", "5": "ignore"})
        self.assertTrue(proposal["check"]["ready"])
        self.assertEqual(state["sheets"][0]["records"], 0)  # nothing imported until a person confirms


for name in [n for n in dir(test_app.AppTests) if n.startswith("test_")]:
    if name not in SheetMappingFlowTests.__dict__:
        setattr(SheetMappingFlowTests, name, None)
