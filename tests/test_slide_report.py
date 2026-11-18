"""Slide table: generated from confirmed records, editable per cell, reset, standalone download."""
import unittest

import test_app


class SlideReportTests(unittest.TestCase):
    # Reuse the app test harness (temp data dir, WSGI calls) without re-running its tests.
    setUp, tearDown, call, new_activity = (test_app.AppTests.setUp, test_app.AppTests.tearDown,
                                           test_app.AppTests.call, test_app.AppTests.new_activity)

    def add(self, aid, category, title, fields):
        record = self.call(f"/api/activities/{aid}/records", "POST", {"category": category, "title": title, "fields": fields})["json"]
        return record["records"][-1]["id"] if "records" in record else record["id"]

    def test_generated_cells_edit_reset_and_download(self):
        aid = self.new_activity()
        ids = [
            self.add(aid, "stakeholders", "Test - 利害關係人 - 參加者", {"participant_group": "高中職學生"}),
            self.add(aid, "stakeholders", "Test - 利害關係人 - 講師 - 王小明 (2026-10-13)", {"personnel_role": "講師（工作坊）", "organization_name": "合成大學"}),
            self.add(aid, "inputs", "Test - 人力投入 - 講師", {"personnel_role": "講師（工作坊）", "personnel_type": "external", "personnel_count": 1, "working_hours": 3, "total_person_hours": 3}),
            self.add(aid, "outputs", "Test - 工作坊", {"participant_group": "學生", "participant_count": 40, "activity_duration_hours": 3}),
        ]
        self.add(aid, "outputs", "Pending output", {"participant_count": 999})  # pending: never on the slide
        self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": ids})
        slide = self.call(f"/api/activities/{aid}/slide")["json"]
        cells = slide["cells"]
        self.assertEqual(slide["order"], ["stakeholders", "inputs", "outputs", "impact"])
        self.assertIn("1.高中職學生", cells["stakeholders"]["text"])
        self.assertIn("講師\n王小明", cells["stakeholders"]["text"])
        self.assertIn("合作單位\n合成大學", cells["stakeholders"]["text"])
        self.assertIn("外部講師1人，共計3小時", cells["inputs"]["text"])
        self.assertIn("共40人次參與，共計3小時", cells["outputs"]["text"])
        self.assertNotIn("999", cells["outputs"]["text"])
        self.assertTrue(cells["inputs"]["missing"])  # no non-financial resources → ＿
        self.assertTrue(cells["impact"]["missing"])  # no confirmed impact yet
        # Edit wins until reset; the generated text stays available.
        edited = self.call(f"/api/activities/{aid}/slide", "PATCH", {"cell": "impact", "text": "1.青少年能力提升\n說明"})["json"]["cells"]["impact"]
        self.assertEqual((edited["text"], edited["edited"], edited["missing"]), ("1.青少年能力提升\n說明", True, False))
        page = self.call(f"/api/activities/{aid}/slide?download=1")
        self.assertIn("attachment", page["headers"]["Content-Disposition"])
        self.assertIn("1.青少年能力提升\n說明", page["body"].decode())
        reset = self.call(f"/api/activities/{aid}/slide", "PATCH", {"cell": "impact", "text": None})["json"]["cells"]["impact"]
        self.assertFalse(reset["edited"])
        self.assertEqual(reset["text"], reset["generated"])
        # Bad input is refused; text is escaped in the download.
        self.assertTrue(self.call(f"/api/activities/{aid}/slide", "PATCH", {"cell": "other", "text": "x"})["status"].startswith("400"))
        self.call(f"/api/activities/{aid}/slide", "PATCH", {"cell": "outputs", "text": "<script>x</script>"})
        self.assertNotIn("<script>x", self.call(f"/api/activities/{aid}/slide?download=1")["body"].decode())


if __name__ == "__main__":
    unittest.main()
