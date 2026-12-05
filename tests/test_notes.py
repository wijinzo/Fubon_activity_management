"""Observation notes: AI tidy-up (masked, nothing stored) and clues from a confirmed note. Model calls are mocked."""
import unittest
from unittest import mock

import impact_ai
import test_app


class NoteTests(unittest.TestCase):
    setUp, tearDown, call, new_activity = (test_app.AppTests.setUp, test_app.AppTests.tearDown,
                                           test_app.AppTests.call, test_app.AppTests.new_activity)

    def note(self, aid, text, confirm=True):
        record = self.call(f"/api/activities/{aid}/records", "POST", {"category": "observations", "title": "觀察：x",
                           "fields": {"content_description": text}, "source": {"kind": "manual", "note": True, "label": "人工紀錄"}})["json"]["records"][-1]
        if confirm:
            self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": [record["id"]]})
        return record

    def test_polish_rewrites_each_paragraph_masked_and_validated(self):
        aid = self.new_activity()
        reply = {"rewrites": [{"n": 2, "text": "聯絡窗口為 ⟦1⟧。〔待補：參加人數？〕"},
                              {"n": 2, "text": "repeated paragraph"},
                              {"n": 3, "text": "成果發表"},  # same as the original: not a rewrite
                              {"n": 9, "text": "out of range"},
                              {"n": 1, "text": "學生分組討論。"}], "gaps": ["參加人數？"]}
        with mock.patch.object(impact_ai, "ai_enabled", return_value=True), \
                mock.patch.object(impact_ai, "call_model", return_value=(reply, {}, "m")) as model:
            result = self.call(f"/api/activities/{aid}/note-polish", "POST",
                               {"paragraphs": ["分組\n討論", "窗口 test@example.com", "成果發表"]})["json"]
        self.assertNotIn("test@example.com", str(model.call_args))
        self.assertEqual(result["rewrites"], [{"index": 0, "text": "學生分組討論。"},
                                              {"index": 1, "text": "聯絡窗口為 test@example.com。〔待補：參加人數？〕"}])
        self.assertEqual(result["gaps"], ["參加人數？"])
        self.assertFalse(any(r["category"] == "observations" for r in self.call(f"/api/activities/{aid}")["json"]["records"]))
        bad = self.call(f"/api/activities/{aid}/note-polish", "POST", {"paragraphs": ["a", "  "]})
        self.assertTrue(bad["status"].startswith("400"))

    def test_clues_from_note_count_until_edited_and_adopt_without_file(self):
        aid = self.new_activity()
        note = self.note(aid, "今天來了32位學生。\n王小明老師分享剪輯。")
        reply = {"clues": [{"type": "participant_count", "measure": "attendance", "value": 32, "value_text": "", "approx": False,
                            "quote": "今天來了32位學生。", "span": "32位", "segment": 0, "note": ""}]}
        with mock.patch.object(impact_ai, "call_model", return_value=(reply, {}, "m")):
            result = self.call(f"/api/records/{note['id']}/clues", "POST", {})
        self.assertTrue(result["status"].startswith("200"), result)
        clues = [c for c in result["json"]["activity"]["clues"] if c["file_id"] == note["id"]]
        self.assertEqual(len(clues), 1)
        adopted = self.call(f"/api/clues/{clues[0]['id']}/record", "POST", {})
        self.assertTrue(adopted["status"].startswith("200"), adopted)
        record = [r for r in adopted["json"]["records"] if r["source"].get("clue_id") == clues[0]["id"]][0]
        self.assertEqual(record["fields"]["participant_count"], 32)
        self.assertEqual(record["source"]["note_id"], note["id"])
        self.assertNotIn("file_id", record["source"])
        self.assertEqual(record["evidence_ids"], [])
        # Editing the note hides its clues until they are extracted again.
        self.call(f"/api/records/{note['id']}", "PATCH", {"fields": {"content_description": "改寫"}})
        self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": [note["id"]]})
        self.assertFalse([c for c in self.call(f"/api/activities/{aid}")["json"]["clues"] if c["file_id"] == note["id"]])

    def test_only_confirmed_manual_notes(self):
        aid = self.new_activity()
        pending = self.note(aid, "來了10人。", confirm=False)
        self.assertTrue(self.call(f"/api/records/{pending['id']}/clues", "POST", {})["status"].startswith("400"))
        other = self.call(f"/api/activities/{aid}/records", "POST", {"category": "observations", "title": "x",
                          "fields": {"content_description": "來了10人。"}})["json"]["records"][-1]
        self.assertTrue(self.call(f"/api/records/{other['id']}/clues", "POST", {})["status"].startswith("400"))


if __name__ == "__main__":
    unittest.main()
