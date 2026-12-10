"""Backend bilingual messages (zh-TW / en): catalog completeness, request language, stored keys, report."""
import base64
import io
import json
from pathlib import Path
import re
import string
import tempfile
import unittest

import localization
from localization import FIELD_LABELS, MESSAGES, VALUE_LABELS, decode_messages, localize_text, normalize_lang, t, use_lang
import server

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ["server.py", "workspace.py", "sheet_review.py", "impact_workflow.py", "impact_ai.py", "localization.py",
           *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "adapters").glob("*.py"))]
# Calls whose first string literal must be a catalog key (wired adapters only; ai_impact.py is standalone).
KEYED_CALL = re.compile(r"\b(t|RequestError|AIError|SurveyConfigError|TranscriptionError)\(\s*(?:t\(\s*)?\"([^\"\\]*)\"\s*([,)])")


def placeholders(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class CatalogTests(unittest.TestCase):
    def test_every_message_has_both_languages_with_matching_placeholders(self):
        for key, entry in MESSAGES.items():
            self.assertEqual(set(entry), {"en", "zh-TW"}, key)
            self.assertTrue(entry["en"].strip() and entry["zh-TW"].strip(), key)
            self.assertEqual(placeholders(entry["en"]), placeholders(entry["zh-TW"]), key)
        for table in (FIELD_LABELS, VALUE_LABELS):
            for key, entry in table.items():
                self.assertTrue(entry["en"].strip() and entry["zh-TW"].strip(), key)

    def test_zh_tw_uses_taiwan_wording(self):
        mainland = ("文件", "数据", "數據", "保存", "設置", "默认", "默認", "信息", "視頻", "視圖")
        for key, entry in MESSAGES.items():
            for word in mainland:
                self.assertNotIn(word, entry["zh-TW"], f"{key}: {word}")

    def test_every_key_used_in_backend_source_exists(self):
        used = set()
        for name in BACKEND:
            if name.endswith("ai_impact.py"):
                continue
            source = (ROOT / name).read_text(encoding="utf-8")
            for function, literal, _ in KEYED_CALL.findall(source):
                if name == "localization.py" and function == "t":
                    continue
                self.assertRegex(literal, r"^[a-z][a-z_]*(\.[a-z0-9_]+)+$", f"{name}: {function}(\"{literal}\") is not a catalog key")
                self.assertIn(literal, MESSAGES, f"{name}: {literal}")
                used.add(literal)
        self.assertGreater(len(used), 150)

    def test_normalize_lang(self):
        for value in ("zh-TW", "zh", "zh-Hant", "zh_hant_tw", "ZH-tw", "", None, "fr", "ja"):
            self.assertEqual(normalize_lang(value), "zh-TW", value)
        for value in ("en", "en-US", "EN-gb", "english"):
            self.assertEqual(normalize_lang(value), "en", value)

    def test_t_formats_params_and_defaults_to_zh_tw(self):
        self.assertEqual(t("err.required", label="X"), "X為必填。")
        self.assertEqual(t("err.required", "en", label="X"), "X is required.")
        with use_lang("en"):
            message = t("err.required", label=t("err.required"))
            self.assertEqual(localization.field_label("participant_count"), "Participant count")
        self.assertEqual(localization.field_label("participant_count"), "參與人數")
        self.assertEqual(message.key, "err.required")
        self.assertEqual(localization.get_lang(), "zh-TW")

    def test_stored_messages_are_language_neutral(self):
        stored = localization.encode_messages([t("excel.warn.non_numeric", label=t("excel.label_at_row", header="人數", row=3)),
                                               "Free adapter text"])
        self.assertNotIn("已留空", stored)
        self.assertIn("excel.warn.non_numeric", stored)
        zh = decode_messages(stored, "zh-TW")
        en = decode_messages(stored, "en")
        self.assertEqual(zh[0], {"code": "excel.warn.non_numeric", "message": "第 3 列的人數有非數字的值，已留空。"})
        self.assertEqual(en[0]["message"], "A non-numeric value in 人數 at row 3 was left blank.")
        self.assertEqual(en[1], {"code": None, "message": "Free adapter text"})

    def test_legacy_text_is_translated_and_unknown_text_passes_through(self):
        self.assertEqual(localize_text("Processing failed. The original file is saved; no partial records were imported.", "zh-TW"),
                         "處理失敗。原始檔已保留，未匯入不完整的紀錄。")
        self.assertEqual(localize_text("接口處理失敗。原始檔已保留，未匯入不完整的紀錄。", "en"),
                         "Processing failed. The original file is saved; no partial records were imported.")
        self.assertEqual(localize_text("模擬示範資料", "en"), "Synthetic sample data")
        self.assertEqual(localize_text("Sheet1, row 4", "zh-TW"), "Sheet1，第 4 列")
        self.assertEqual(localize_text("At row 2, 人數 is 2 but 投入人員 lists 3 names.", "zh-TW"), "第 2 列的人數為 2，但投入人員列出 3 個名字。")
        self.assertEqual(localize_text("Some user note", "zh-TW"), "Some user note")


class RequestLanguageTests(unittest.TestCase):
    def setUp(self):
        self.test_root = server.ROOT / ".test-runs"
        self.test_root.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=self.test_root)
        self.previous = server.DATA
        server.DATA = Path(self.tmp.name)
        server.init_db()

    def tearDown(self):
        server.DATA = self.previous
        self.tmp.cleanup()

    def call(self, path, method="GET", body=None, lang=None):
        raw = json.dumps(body or {}).encode()
        env = {"REQUEST_METHOD": method, "PATH_INFO": path.split("?")[0], "QUERY_STRING": path.partition("?")[2],
               "HTTP_HOST": "127.0.0.1:8765", "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)),
               "wsgi.input": io.BytesIO(raw)}
        if lang is not None:
            env["HTTP_X_LANG"] = lang
        captured = {}
        body = b"".join(server.application(env, lambda status, headers: captured.update(status=status, headers=dict(headers))))
        captured["body"] = body
        if "application/json" in captured["headers"]["Content-Type"]:
            captured["json"] = json.loads(body)
        return captured

    def test_language_from_header_query_or_default(self):
        default = self.call("/api/nothing")
        self.assertTrue(default["status"].startswith("404"))
        self.assertEqual(default["json"], {"error": "找不到這個頁面或功能，請回上一頁再試一次。", "code": "err.endpoint_not_found"})
        self.assertEqual(self.call("/api/nothing", lang="en")["json"]["error"], "This page or action does not exist. Go back and try again.")
        self.assertEqual(self.call("/api/nothing?lang=en")["json"]["error"], "This page or action does not exist. Go back and try again.")
        self.assertEqual(self.call("/api/nothing?lang=en", lang="zh-Hant")["json"]["error"], "找不到這個頁面或功能，請回上一頁再試一次。")  # header wins
        self.assertEqual(self.call("/api/nothing?lang=fr")["json"]["error"], "找不到這個頁面或功能，請回上一頁再試一次。")
        self.assertEqual(localization.get_lang(), "zh-TW")  # the request language does not leak
        missing = self.call("/api/activities", "POST", {}, lang="en")["json"]
        self.assertEqual((missing["error"], missing["code"]), ("Activity name is required.", "err.required"))
        self.assertEqual(self.call("/api/activities", "POST", {})["json"]["error"], "活動名稱為必填。")

    def test_review_hints_and_stored_file_warnings_follow_the_request(self):
        aid = self.call("/api/activities", "POST", {"activity_name": "Synthetic"})["json"]["id"]
        self.call(f"/api/activities/{aid}/records", "POST", {"category": "outputs", "title": "Output", "fields": {"participant_count": 3}})
        upload = {"name": "notes.txt", "content": base64.b64encode(b"synthetic").decode()}
        self.call(f"/api/activities/{aid}/files", "POST", upload)
        with server.connect() as db:
            stored = db.execute("SELECT warning FROM files").fetchone()[0]
        self.assertIn("file.document_saved", stored)
        zh, en = self.call(f"/api/activities/{aid}")["json"], self.call(f"/api/activities/{aid}", lang="en")["json"]
        self.assertEqual(zh["files"][0]["warning"], "已儲存為上傳資料，未自動擷取檔案內容。")
        self.assertEqual(en["files"][0]["warning"], "Saved as supporting evidence. No automatic document extraction was performed.")
        self.assertEqual(en["files"][0]["warning_items"][0]["code"], "file.document_saved")
        self.assertIn("未提供：參與對象", [i["message"] for i in zh["records"][0]["issues"]])
        self.assertIn("Not provided: Participant group", [i["message"] for i in en["records"][0]["issues"]])
        self.assertEqual((zh["records"][0]["source_label"], en["records"][0]["source_label"]), ("手動輸入", "Manual entry"))
        self.assertEqual(zh["records"][0]["source"]["label"], "Manual entry")  # stored value unchanged
        # Legacy stored text: known strings are translated, unknown text is shown as stored.
        with server.connect() as db:
            db.execute("UPDATE files SET warning=?", ("Processing failed. The original file is saved; no partial records were imported.",))
        self.assertEqual(self.call(f"/api/activities/{aid}")["json"]["files"][0]["warning"], "處理失敗。原始檔已保留，未匯入不完整的紀錄。")
        with server.connect() as db:
            db.execute("UPDATE files SET warning=?", ("Old note A. Old note B.",))
        self.assertEqual(self.call(f"/api/activities/{aid}")["json"]["files"][0]["warning"], "Old note A. Old note B.")

    def test_report_in_both_languages(self):
        aid = self.call("/api/activities", "POST", {"activity_name": "Synthetic report", "activity_date": "2026-10-13"})["json"]["id"]
        zh = self.call(f"/api/activities/{aid}/report")
        en = self.call(f"/api/activities/{aid}/report?lang=en")
        zh_html, en_html = zh["body"].decode(), en["body"].decode()
        self.assertIn('<html lang="zh-Hant-TW">', zh_html)
        self.assertIn("<h2>資料限制</h2>", zh_html)
        self.assertIn("<h2>利害關係人</h2>", zh_html)
        self.assertIn("日期：2026/10/13", zh_html)
        self.assertEqual(zh["headers"]["Content-Language"], "zh-Hant-TW")
        self.assertIn('<html lang="en">', en_html)
        self.assertIn("<h2>Data limitations</h2>", en_html)
        self.assertIn("Date: 2026-10-13", en_html)
        self.assertNotIn("資料限制", en_html)
        download = self.call(f"/api/activities/{aid}/report?download=1&lang=en")
        self.assertIn("attachment", download["headers"]["Content-Disposition"])
        self.assertIn('lang="en"', download["body"].decode())


if __name__ == "__main__":
    unittest.main()


class LegacyJoinedWarningTests(unittest.TestCase):
    def test_joined_legacy_warnings_translate_sentence_by_sentence(self):
        import localization
        stored = ("工作表1: 2 rows excluded by the reviewer were not imported (重複作答 2). "
                  "工作表1: 92 survey respondents is not an attendance count; enter participant counts and session hours from the attendance list.")
        self.assertEqual(localization.localize_text(stored, "zh-TW"),
                         "工作表1：審核者排除的 2 列未匯入（重複作答 2）。工作表1：92 位問卷填答者不等於出席人數；請依簽到表填入參與人數與場次時數。")
        self.assertEqual(localization.localize_text(stored, "en"), stored)
        self.assertEqual(localization.localize_text("Unknown text. Still unknown.", "zh-TW"), "Unknown text. Still unknown.")
