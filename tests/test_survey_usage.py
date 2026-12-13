"""Which questionnaire content goes into the slide table (survey_usage.py): chosen on the 報告 tab.

Synthetic questionnaire only (no real names). No network or paid service is used.
"""
import unittest

try:
    from tests import test_sheet_review
except ImportError:  # unittest discover -s tests
    import test_sheet_review

HEADER = ["時間戳記", "整體滿意度", "講師表現", "場地安排", "想說的話"]
LEVELS = ["非常滿意", "滿意", "普通", "滿意", "非常滿意"]


class SurveyUsageTests(test_sheet_review.ReviewFlowTests):
    """Runs only the tests below, reusing ReviewFlowTests' temporary database and upload helpers."""

    def setUp(self):
        super().setUp()
        rows = [[46319.5 + i / 100, level, level, "普通", f"note {i}"] for i, level in enumerate(LEVELS)]
        fid = self.upload({"R": [HEADER] + rows})
        sheet = self.call(f"/api/files/{fid}/survey")["json"]["sheets"][0]
        body = self.config(sheet)
        for column in body["columns"]:
            if column["type"] == "rating":
                column["positive"] = ["非常滿意", "滿意"]
        activity = self.call(f"/api/files/{fid}/survey", "POST", body)["json"]
        ids = [r["id"] for r in activity["records"]]
        self.call(f"/api/activities/{self.aid}/confirm", "POST", {"record_ids": ids})

    def slide(self):
        return self.call(f"/api/activities/{self.aid}/slide")["json"]["cells"]

    def ratings(self, cells):
        return {c["text"].split("（")[1].split("）")[0]: c for c in cells["outputs"]["survey_choices"] if c["kind"] == "rating"}

    def test_outputs_starts_with_the_representative_question_only(self):
        cells = self.slide()
        self.assertIn("課後問卷（整體滿意度）", cells["outputs"]["text"])
        self.assertNotIn("講師表現", cells["outputs"]["text"])
        self.assertEqual({k: v["selected"] for k, v in self.ratings(cells).items()},
                         {"整體滿意度": True, "講師表現": False, "場地安排": False})
        self.assertNotIn("課後問卷", cells["impact"]["text"])  # ratings are impact evidence, not impact lines

    def test_choosing_ratings_replaces_the_default(self):
        ratings = self.ratings(self.slide())
        chosen, other = ratings["講師表現"]["id"], [ratings["整體滿意度"]["id"], ratings["場地安排"]["id"]]
        self.call(f"/api/activities/{self.aid}/survey-usage", "POST", {"record_ids": [chosen], "adopted": True})
        self.call(f"/api/activities/{self.aid}/survey-usage", "POST", {"record_ids": other, "adopted": False})
        text = self.slide()["outputs"]["text"]
        self.assertIn("課後問卷（講師表現）", text)
        self.assertNotIn("整體滿意度", text)

    def test_inferred_records_can_be_left_out_and_unconfirmed_ones_cannot_be_chosen(self):
        cells = self.slide()
        respondents = next(c for c in cells["stakeholders"]["survey_choices"] if "問卷填答者" in c["text"])
        self.assertTrue(respondents["selected"])
        self.assertIn("問卷填答者", cells["stakeholders"]["text"])
        self.call(f"/api/activities/{self.aid}/survey-usage", "POST", {"record_ids": [respondents["id"]], "adopted": False})
        self.assertNotIn("問卷填答者", self.slide()["stakeholders"]["text"])
        self.call(f"/api/records/{respondents['id']}/reopen", "POST")
        refused = self.call(f"/api/activities/{self.aid}/survey-usage", "POST", {"record_ids": [respondents["id"]], "adopted": True})
        self.assertTrue(refused["status"].startswith("400"))


for name in dir(test_sheet_review.ReviewFlowTests):
    if name.startswith("test_"):
        setattr(SurveyUsageTests, name, None)

if __name__ == "__main__":
    unittest.main()
