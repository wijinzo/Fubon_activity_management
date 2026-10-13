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

    def test_mock_upload_does_not_invent_data(self):
        aid = self.new_activity()
        payload = {"name": "sample.xlsx", "content": base64.b64encode(b"test fixture, not a real workbook").decode()}
        result = self.call(f"/api/activities/{aid}/files", "POST", payload)["json"]
        self.assertEqual(result["records"], [])
        self.assertEqual(result["files"][0]["status"], "awaiting_adapter")
        original = self.call("/api/files/" + result["files"][0]["id"])
        self.assertEqual(original["body"], b"test fixture, not a real workbook")
        for name in ("../sample.xlsx", "script.html", "a\\b.xlsx"):
            self.assertTrue(self.call(f"/api/activities/{aid}/files", "POST", {**payload,"name":name})["status"].startswith("400"))

    def test_adapter_contract_and_atomic_failure(self):
        aid = self.new_activity()
        payload = {"name": "sample.png", "content": base64.b64encode(b"test").decode()}
        def adapter(path, context):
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
        from localization import display_text
        self.assertEqual(display_text("原始中文資料", True), "原始中文資料")
        for removed in ("展示版本", "展示原型", "welcome-panel", "guidance", "how-button"):
            self.assertNotIn(removed, page + script)
        for action in ("upload-excel", "upload-media", "add-record", "confirm"):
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
