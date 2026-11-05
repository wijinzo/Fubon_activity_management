import io
import json
import unittest
import unittest.mock
import urllib.error

from adapters import ai_impact


def fake_opener(content, captured, finish_reason="stop", refusal=None):
    def opener(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data)
        message = {"role": "assistant", "content": json.dumps(content, ensure_ascii=False), "refusal": refusal}
        return io.BytesIO(json.dumps({"model": "gpt-4o-mini-test", "choices": [{"message": message, "finish_reason": finish_reason}]}).encode())
    return opener


class AIImpactTests(unittest.TestCase):
    activity = {"activity_name": "影迷新世代講座", "activity_date": "2026-10-24"}
    records = [
        {"id": "rec_1", "category": "impact", "title": "課程收穫", "review_status": "confirmed",
         "fields": {"evaluation_method": "questionnaire", "quantitative_results": "正向 96.7%（n=92）"}},
        {"id": "rec_2", "category": "outputs", "title": "活動產出", "review_status": "confirmed",
         "fields": {"participant_count": 131, "activity_duration_hours": None}},
        {"id": "rec_3", "category": "impact", "title": "Pending", "review_status": "pending_review",
         "fields": {"evaluation_notes": "not confirmed"}},
        {"id": "rec_4", "category": "observations", "title": "Comments", "review_status": "confirmed",
         "fields": {"content_description": "private text"}},
    ]

    def test_sends_only_confirmed_report_records_and_builds_pending_drafts(self):
        captured = {}
        content = {"claims": [
            {"heading": "青少年能力提升", "explanation": "96.7% 參與者認為有收穫，131 位同學參與。",
             "supporting_record_ids": ["rec_1", "rec_2", "rec_999"], "limitations": "僅為活動後自評"},
            {"heading": "無依據", "explanation": "沒有引用。", "supporting_record_ids": ["rec_999"], "limitations": ""},
        ]}
        result = ai_impact.draft_impact(self.activity, self.records, api_key="sk-test", opener=fake_opener(content, captured))
        self.assertEqual(captured["url"], ai_impact.API_URL)
        self.assertEqual(captured["headers"]["Authorization"], "Bearer sk-test")
        self.assertEqual(captured["body"]["model"], "gpt-4o-mini")
        self.assertEqual(captured["body"]["response_format"]["json_schema"]["strict"], True)
        sent = captured["body"]["messages"][1]["content"]
        self.assertIn("rec_1", sent)
        self.assertNotIn("rec_3", sent)
        self.assertNotIn("private text", sent)
        self.assertEqual(len(result["records"]), 1)
        draft = result["records"][0]
        self.assertEqual(draft["category"], "impact")
        self.assertEqual(draft["source"]["kind"], "ai")
        self.assertEqual(draft["source"]["supporting_record_ids"], ["rec_1", "rec_2"])
        self.assertNotIn("review_status", draft)
        self.assertIn("證據限制：僅為活動後自評", draft["fields"]["evaluation_notes"])
        self.assertTrue(any("無依據" in w for w in result["warnings"]))
        self.assertFalse(any("not found in the records" in w for w in result["warnings"]))

    def test_flags_invented_numbers(self):
        content = {"claims": [{"heading": "成長", "explanation": "參與率提升 45%。", "supporting_record_ids": ["rec_1"], "limitations": ""}]}
        result = ai_impact.draft_impact(self.activity, self.records, api_key="sk-test", opener=fake_opener(content, {}))
        self.assertTrue(any("45" in w and "not found" in w for w in result["warnings"]))

    def test_errors_without_key_refusal_truncation_and_http_failure(self):
        with unittest.mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ai_impact.AIDraftError):
                ai_impact.draft_impact(self.activity, self.records)
        with self.assertRaisesRegex(ai_impact.AIDraftError, "declined"):
            ai_impact.draft_impact(self.activity, self.records, api_key="k", opener=fake_opener({}, {}, refusal="no"))
        with self.assertRaisesRegex(ai_impact.AIDraftError, "cut off"):
            ai_impact.draft_impact(self.activity, self.records, api_key="k", opener=fake_opener({}, {}, finish_reason="length"))

        def failing(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error": {"message": "Incorrect API key"}}'))
        with self.assertRaisesRegex(ai_impact.AIDraftError, "HTTP 401. Incorrect API key"):
            ai_impact.draft_impact(self.activity, self.records, api_key="k", opener=failing)

    def test_no_confirmed_records_skips_the_call(self):
        def never(request, timeout):
            raise AssertionError("API must not be called")
        result = ai_impact.draft_impact(self.activity, [self.records[2]], api_key="k", opener=never)
        self.assertEqual(result["records"], [])


if __name__ == "__main__":
    unittest.main()
