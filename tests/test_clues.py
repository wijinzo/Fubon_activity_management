"""Clues from confirmed transcripts / documents: program verification, revisions, conflicts, record conversion."""
import base64
import unittest

import clues
import test_impact_ai
from test_impact_ai import FakeOpenAI


TEXT = "今天線上會議大概有76個人參加，還有同學陸陸續續上線。\n講師林志文導演介紹電影。\n活動共辦理2場，每場2小時。"


def answer(body):
    return {"clues": [
        {"type": "participant_count", "measure": "online", "value": 76, "value_text": "", "approx": True,
         "quote": "今天線上會議大概有76個人參加", "segment": 0, "note": ""},
        {"type": "person", "measure": "none", "value": None, "value_text": "林志文", "approx": False,
         "quote": "講師林志文導演介紹電影", "segment": 1, "note": ""},
        {"type": "sessions", "measure": "none", "value": 2, "value_text": "", "approx": False,
         "quote": "活動共辦理2場", "segment": 2, "note": ""},
        # dropped by the program: quote not in the segment / number not in the quote
        {"type": "participant_count", "measure": "attendance", "value": 90, "value_text": "", "approx": False,
         "quote": "共有90人出席", "segment": 0, "note": ""},
        {"type": "duration_hours", "measure": "none", "value": 3, "value_text": "", "approx": False,
         "quote": "每場2小時", "segment": 2, "note": ""},
    ]}


class ClueTests(unittest.TestCase):
    # Same harness as the AI tests (temp data, fake OpenAI, key set) without re-running those tests.
    tearDown = test_impact_ai.ImpactAITests.tearDown

    def setUp(self):
        test_impact_ai.ImpactAITests.setUp(self)
        self.fake.content = answer

    def document(self):
        body = {"name": "notes.txt", "content": base64.b64encode(TEXT.encode()).decode(), "purpose": "document"}
        fid = self.call(f"/api/activities/{self.aid}/files", "POST", body)["json"]["files"][0]["id"]
        self.revision = (self.call(f"/api/files/{fid}/preparation")["json"]["preparation"] or {}).get("revision", 0)
        prep = self.call(f"/api/files/{fid}/preparation", "PATCH", {"purpose": "document", "payload": {"text": TEXT}, "revision": self.revision, "review_status": "confirmed"})
        self.assertEqual(prep["status"], "200 OK", prep.get("json"))
        return fid

    def test_extract_verify_compare_and_convert(self):
        fid = self.document()
        result = self.call(f"/api/files/{fid}/clues", "POST", {})["json"]
        self.assertEqual((result["found"], result["kept"]), (5, 3))
        kept = {c["type"]: c for c in result["activity"]["clues"]}
        self.assertEqual(set(kept), {"participant_count", "person", "sessions"})
        self.assertEqual((kept["participant_count"]["value"], kept["participant_count"]["approx"]), (76, 1))
        self.assertEqual(kept["participant_count"]["location"], "notes.txt › 1")
        self.assertNotIn("林志文", self.fake.requests[-1]["body"]["messages"][0]["content"])  # rules only in system text
        # A record lecturer "林治文" next to the clue "林志文" → name conflict.
        self.call(f"/api/activities/{self.aid}/records", "POST", {"category": "stakeholders", "title": "X - 講師 - 林治文", "fields": {"personnel_role": "講師"}})
        rules = {c["rule"] for c in self.call(f"/api/activities/{self.aid}")["json"]["conflicts"]}
        self.assertIn("similar_name", rules)
        # Turn the attendance clue into a pending Outputs record that keeps the quote.
        activity = self.call(f"/api/clues/{kept['participant_count']['id']}/record", "POST", {})["json"]
        made = [r for r in activity["records"] if r["source"].get("kind") == "clue"]
        self.assertEqual((made[0]["fields"]["participant_count"], made[0]["review_status"]), (76, "pending_review"))
        self.assertIn("今天線上會議大概有76個人參加", made[0]["fields"]["notes"])
        self.assertTrue(self.call(f"/api/clues/{kept['participant_count']['id']}/record", "POST", {})["status"].startswith("400"))
        # Editing the content (new revision) hides the clues until the next extraction.
        self.call(f"/api/files/{fid}/preparation", "PATCH", {"purpose": "document", "payload": {"text": TEXT + "\n補充"}, "revision": self.revision + 1, "review_status": "confirmed"})
        self.assertEqual(self.call(f"/api/activities/{self.aid}")["json"]["clues"], [])

    def test_needs_confirmed_content(self):
        body = {"name": "draft.txt", "content": base64.b64encode(TEXT.encode()).decode(), "purpose": "document"}
        fid = self.call(f"/api/activities/{self.aid}/files", "POST", body)["json"]["files"][0]["id"]
        self.assertTrue(self.call(f"/api/files/{fid}/clues", "POST", {})["status"].startswith("400"))
        self.assertEqual(self.fake.requests, [])

    def test_verify_rules(self):
        parts = [("日期是10月24日", "f › 1", None, None)]
        keep = clues.verify([{"type": "date", "value": None, "value_text": "2026-10-24", "quote": "10月24日", "segment": 0, "measure": "none"},
                             {"type": "date", "value": None, "value_text": "2026-10-25", "quote": "10月24日", "segment": 0, "measure": "none"},
                             {"type": "person", "value": None, "value_text": "[姓名]", "quote": "日期是", "segment": 0, "measure": "none"},
                             {"type": "sessions", "value": 2, "value_text": "", "quote": "日期", "segment": 9, "measure": "none"}], parts)
        self.assertEqual([k["value_text"] for k in keep], ["2026-10-24"])


if __name__ == "__main__":
    unittest.main()
