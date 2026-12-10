"""Workbook review: colours, row exclusions, duplicate groups, name-like columns, anonymize, identical sheets, migration.

All data is synthetic (no real names). No network or paid service is used.
"""
import base64
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from xml.sax.saxutils import escape
import zipfile

import server
import sheet_review
from adapters import survey

STYLES = ('<?xml version="1.0"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FFFCE5CD"/></patternFill></fill>'
          '<fill><patternFill patternType="solid"><fgColor theme="4" tint="0.5"/></patternFill></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/></patternFill></fill></fills>'
          '<cellXfs count="4"><xf fillId="0"/><xf fillId="2"/><xf fillId="3"/><xf fillId="4"/></cellXfs></styleSheet>')


def make_xlsx(path, sheets, styles=None):
    """sheets = {name: [[cell, ...], ...]}; styles = {name: {row_number: style_index}} applied to every cell of the row."""
    styles = styles or {}

    def cell(ref, value, s):
        attr = f' s="{s}"' if s else ""
        if value is None:
            return f'<c r="{ref}"{attr}/>' if s else ""
        if isinstance(value, (int, float)):
            return f'<c r="{ref}"{attr}><v>{value}</v></c>'
        return f'<c r="{ref}"{attr} t="inlineStr"><is><t>{escape(value)}</t></is></c>'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        archive.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                         + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1)) + "</sheets></workbook>")
        archive.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         + "".join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
        archive.writestr("xl/styles.xml", STYLES)
        for i, (name, rows) in enumerate(sheets.items(), 1):
            body = "".join(
                f'<row r="{r}">' + "".join(cell(f"{survey.column_letter(c)}{r}", v, styles.get(name, {}).get(r)) for c, v in enumerate(row)) + "</row>"
                for r, row in enumerate(rows, 1))
            archive.writestr(f"xl/worksheets/sheet{i}.xml", f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>')


HEADER = ["時間戳記", "姓名", "Email", "整體滿意度", "想說的話"]
ROWS = [
    [46319.50, "Alpha Test", "a1@example.test", "非常滿意", "good, 謝謝！"],
    [46319.51, "Beta Test", "b1@example.test", "滿意", "fine, 謝謝！"],
    [46319.52, "Gamma Test", "a1@example.test", "普通", "ok, 謝謝！"],   # same e-mail as row 2, different name
    [46319.53, "Delta Test", "d1@example.test", "滿意", "nice, 謝謝！"],
    [46319.54, "Beta Test", "b2@example.test", "非常滿意", "again, 謝謝！"],  # same name as row 3
    [46319.55, "Eps Test", "e1@example.test", "滿意", "thanks, 謝謝！"],
]


class ReaderTests(unittest.TestCase):
    def test_fill_colours_rgb_theme_and_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.xlsx"
            make_xlsx(path, {"S": [["a", "b"], [1, 2], [3, 4], [5, 6]]}, {"S": {2: 1, 3: 2, 4: 3}})
            fills = sheet_review.read_fills(path)["S"]
        self.assertEqual(fills[2], {0: "#FCE5CD", 1: "#FCE5CD"})
        self.assertEqual(fills[3][0], "theme:4")
        self.assertEqual(fills[4][1], "#D9D9D9")
        self.assertNotIn(1, fills)

    def test_duplicate_groups_merge_across_identity_columns(self):
        rows = [(r, {c: v for c, v in enumerate(row)}) for r, row in enumerate([HEADER] + ROWS, 1)]
        groups = sheet_review.duplicate_groups(rows[1:], [1, 2])
        self.assertEqual([g["rows"] for g in groups], [[2, 4], [3, 6]])
        self.assertEqual(groups[0]["columns"], [2])

    def test_name_heuristic(self):
        self.assertTrue(sheet_review.looks_like_names(["王小明", "李大華", "Amy Lee", "陳Kevin", "張三豐"]))
        self.assertFalse(sheet_review.looks_like_names(["good", "fine"]))  # too few values
        self.assertFalse(sheet_review.looks_like_names(["非常滿意，謝謝老師", "很棒的課程內容", "x", "y", "z"]))

    def test_identical_sheets(self):
        rows = lambda data: [(r, {c: v for c, v in enumerate(row) if v is not None}) for r, row in enumerate(data, 1)]
        copy = [h[1:] for h in [HEADER] + ROWS]
        sheets = {"Form": rows(copy), "Full": rows([HEADER] + ROWS)}
        analysis = sheet_review.analyze(sheets, {}, sheet_review.empty_state())
        same = [i for i in analysis["checklist"] if i["kind"] == "identical_sheets"]
        self.assertEqual([(i["sheet"], i["other_sheet"], i["blocking"]) for i in same], [("Form", "Full", False)])


class ReviewFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous = server.DATA
        server.DATA = Path(self.tmp.name)
        server.init_db()
        self.aid = self.call("/api/activities", "POST", {"activity_name": "Synthetic review"})["json"]["id"]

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

    def upload(self, sheets, styles=None):
        path = Path(self.tmp.name) / "source.xlsx"
        make_xlsx(path, sheets, styles)
        body = {"name": "s.xlsx", "content": base64.b64encode(path.read_bytes()).decode(), "file_type": "questionnaire"}
        return self.call(f"/api/activities/{self.aid}/files", "POST", body)["json"]["files"][0]["id"]

    def config(self, sheet):
        columns = []
        for c in sheet["columns"]:
            item = {"column": c["column"], "type": c["type"]}
            if c["type"] == "rating":
                item.update(scale=c["scale"], positive=c["positive"], confirmed=True)
            columns.append(item)
        return {"sheet_name": sheet["name"], "columns": columns}

    def db_dump(self):
        with closing(sqlite3.connect(server.DATA / "activity.db")) as db, db:
            return json.dumps([list(r) for t in ("records", "sheet_row_decisions", "sheet_column_settings", "sheet_resolutions", "files")
                               for r in db.execute(f"SELECT * FROM {t}")], ensure_ascii=False)

    def test_duplicates_block_import_until_decided_and_exclusions_apply(self):
        fid = self.upload({"R": [HEADER] + ROWS}, {"R": {4: 1}})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        self.assertEqual(sheet["blocking"], 2)
        kinds = sorted(i["kind"] for i in sheet["checklist"])
        self.assertEqual(kinds, ["coloured_row", "duplicate", "duplicate"])
        self.assertTrue(self.call(f"/api/files/{fid}/survey", "POST", self.config(sheet))["status"].startswith("400"))
        # Rows 2/4: person excludes row 4. Rows 3/6: person says they are different people.
        bad = self.call(f"/api/files/{fid}/rows", "POST", {"sheet_name": "R", "row_numbers": [4], "action": "exclude", "reason": "bogus"})
        self.assertTrue(bad["status"].startswith("400"))
        view = self.call(f"/api/files/{fid}/rows", "POST", {"sheet_name": "R", "row_numbers": [4], "action": "exclude", "reason": "重複作答", "note": "earlier"})["json"]
        self.assertEqual(view["sheets"][0]["decisions"]["4"]["reason"], "重複作答")
        self.assertEqual(view["sheets"][0]["fills"]["4"]["0"], "#FCE5CD")
        key = next(i["key"] for i in view["checklist"] if i["kind"] == "duplicate" and i["rows"] == [3, 6])
        self.call(f"/api/files/{fid}/resolutions", "POST", {"sheet_name": "R", "key": key, "value": True})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        self.assertEqual(sheet["blocking"], 0)
        activity = self.call(f"/api/files/{fid}/survey", "POST", self.config(sheet))["json"]
        rating = next(r for r in activity["records"] if r["category"] == "impact")
        self.assertEqual(rating["source"]["survey"]["responses"], 5)  # only the excluded row is left out; no auto-dedupe
        self.assertEqual(rating["source"]["survey"]["excluded_rows"], [{"row_number": 4, "reason": "重複作答", "note": "earlier"}])
        self.assertNotIn("Beta Test", self.db_dump())

    def test_a_repeated_questionnaire_offers_the_earlier_settings(self):
        rows = [[46319.5 + i / 100, f"P{i} Test", f"p{i}@example.test", level, f"note {i}"]
                for i, level in enumerate(["非常滿意", "滿意", "普通", "滿意"])]
        fid = self.upload({"R": [HEADER] + rows})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        self.assertIsNone(sheet["earlier_config"])
        body = self.config(sheet)
        rating = next(c for c in body["columns"] if c["type"] == "rating")
        rating["positive"] = ["非常滿意"]
        self.assertEqual(self.call(f"/api/files/{fid}/survey", "POST", body)["status"], "200 OK")
        self.aid = self.call(f"/api/activities/{self.aid}/duplicate", "POST", {"activity_name": "Second session"})["json"]["id"]
        fid2 = self.upload({"R": [HEADER] + [r[:3] + [r[3], r[4] + " again"] for r in rows]})
        earlier = self.call(f"/api/files/{fid2}/survey")["json"]["sheets"][0]["earlier_config"]
        self.assertEqual(earlier["activity_name"], "Synthetic review")
        reused = next(c for c in earlier["columns"] if c["column"] == rating["column"])
        self.assertEqual((reused["positive"], reused["confirmed"]), (["非常滿意"], True))

    def test_ignore_resolves_any_item_and_can_be_undone(self):
        fid = self.upload({"R": [HEADER] + ROWS}, {"R": {4: 1}})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        self.assertEqual(sheet["blocking"], 2)
        for item in [i for i in sheet["checklist"] if i["kind"] == "duplicate"]:
            view = self.call(f"/api/files/{fid}/resolutions", "POST", {"sheet_name": "R", "key": item["key"], "value": True, "resolution": "ignored"})["json"]
        ignored = [i for i in view["checklist"] if i["kind"] == "duplicate"]
        self.assertTrue(all(i["ignored"] and i["resolved"] and i["marked"] for i in ignored))
        self.assertEqual(self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]["blocking"], 0)
        # Ignored duplicates keep every row (no auto-dedupe).
        activity = self.call(f"/api/files/{fid}/survey", "POST", self.config(sheet))["json"]
        rating = next(r for r in activity["records"] if r["category"] == "impact")
        self.assertEqual(rating["source"]["survey"]["responses"], len(ROWS))
        # Undo brings the item back as blocking.
        self.call(f"/api/files/{fid}/resolutions", "POST", {"sheet_name": "R", "key": ignored[0]["key"], "value": False})
        self.assertEqual(self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]["blocking"], 1)
        # Without "ignored", a name-column item still cannot be resolved through this endpoint.
        bad = self.call(f"/api/files/{fid}/resolutions", "POST", {"sheet_name": "R", "key": "name:1", "value": True})
        self.assertTrue(bad["status"].startswith("400"))

    def test_restore_brings_row_back_and_original_file_unchanged(self):
        fid = self.upload({"R": [HEADER] + ROWS})
        stored = next(server.DATA.glob("uploads/*.xlsx")).read_bytes()
        self.call(f"/api/files/{fid}/rows", "POST", {"sheet_name": "R", "row_numbers": [4, 5], "action": "exclude", "reason": "測試資料"})
        view = self.call(f"/api/files/{fid}/rows", "POST", {"sheet_name": "R", "row_numbers": [4], "action": "restore"})["json"]
        self.assertEqual(list(view["sheets"][0]["decisions"]), ["5"])
        self.assertEqual(next(server.DATA.glob("uploads/*.xlsx")).read_bytes(), stored)

    def test_name_like_column_blocks_until_resolved_and_anonymize_masks(self):
        header = ["時間戳記", "填寫者", "整體滿意度"]
        people = ["Alpha One", "Bravo Two", "Charlie Three", "Delta Four", "Echo Five", "Foxtrot Six"]
        rows = [header] + [[46319.5 + i / 100, p, "滿意"] for i, p in enumerate(people)]
        fid = self.upload({"R": rows})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        item = next(i for i in sheet["checklist"] if i["kind"] == "name_column")
        self.assertEqual((item["column"], item["blocking"], item["resolved"]), (1, True, False))
        self.assertTrue(self.call(f"/api/files/{fid}/survey", "POST", self.config(sheet))["status"].startswith("400"))
        view = self.call(f"/api/files/{fid}/columns", "POST", {"sheet_name": "R", "column": 1, "setting": "anonymize", "value": True})["json"]
        values = [r["values"].get("1") for r in view["sheets"][0]["rows"]]
        self.assertEqual(values, ["填寫者", "row2", "row3", "row4", "row5", "row6", "row7"])
        self.assertNotIn("Alpha One", json.dumps(view))
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        column = next(c for c in sheet["columns"] if c["column"] == 1)
        self.assertEqual((column["type"], column["identity"]), ("metadata", True))
        bad = self.config(sheet)
        bad["columns"][1]["type"] = "text"
        self.assertTrue(self.call(f"/api/files/{fid}/survey", "POST", bad)["status"].startswith("400"))
        self.assertTrue(self.call(f"/api/files/{fid}/survey", "POST", self.config(sheet))["status"].startswith("200"))
        dump = self.db_dump()
        self.assertFalse(any(p in dump for p in people))
        # Toggle off restores the original display (read live from the file).
        view = self.call(f"/api/files/{fid}/columns", "POST", {"sheet_name": "R", "column": 1, "setting": "anonymize", "value": False})["json"]
        self.assertEqual(view["sheets"][0]["rows"][1]["values"]["1"], "Alpha One")

    def test_not_a_name_resolves_and_mapping_stores_masked_values(self):
        rows = [["時間戳記", "填寫者"]] + [[46319.5, p] for p in ["Ab Cd", "Ef Gh", "Ij Kl", "Mn Op", "Qr St"]]
        fid = self.upload({"R": rows})
        self.call(f"/api/files/{fid}/columns", "POST", {"sheet_name": "R", "column": 1, "setting": "not_name", "value": True})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        self.assertEqual(sheet["blocking"], 0)
        self.call(f"/api/files/{fid}/columns", "POST", {"sheet_name": "R", "column": 1, "setting": "anonymize", "value": True})
        self.call(f"/api/files/{fid}/map", "POST", {"sheet_name": "R", "category": "stakeholders", "row_numbers": [2], "mapping": {"participant_group": 1}})
        dump = self.db_dump()
        self.assertIn("row2", dump)
        self.assertNotIn("Ab Cd", dump)


class MigrationTests(unittest.TestCase):
    def test_old_database_gets_new_tables_and_keeps_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous = server.DATA
            server.DATA = Path(tmp)
            try:
                with closing(sqlite3.connect(Path(tmp) / "activity.db")) as db, db:
                    db.execute("CREATE TABLE activities (id TEXT PRIMARY KEY, activity_name TEXT NOT NULL, project_name TEXT NOT NULL, activity_date TEXT NOT NULL, notes TEXT NOT NULL, is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
                    db.execute("INSERT INTO activities VALUES ('act_1','Old','','','',0,'t','t')")
                server.init_db()
                server.init_db()  # idempotent
                with closing(sqlite3.connect(Path(tmp) / "activity.db")) as db, db:
                    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    self.assertTrue({"sheet_row_decisions", "sheet_column_settings", "sheet_resolutions"} <= tables)
                    self.assertEqual(db.execute("SELECT activity_name FROM activities").fetchall(), [("Old",)])
            finally:
                server.DATA = previous


if __name__ == "__main__":
    unittest.main()
