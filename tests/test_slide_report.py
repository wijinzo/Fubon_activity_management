"""Slide table: generated from confirmed records, editable per cell, reset, standalone download."""
import unittest

import test_app
import slide_report


def sample(category, fields, title="Synthetic", **source):
    return {"category": category, "title": title, "fields": fields, "source": source, "review_status": "confirmed"}


class SlideSummaryRuleTests(unittest.TestCase):
    def test_participants_keep_their_schools_without_duplicate_survey_population(self):
        activity = {"records": [
            sample("stakeholders", {"participant_group": "高中生", "organization_name": "XX高中"}),
            sample("stakeholders", {"participant_group": "高中生", "organization_name": "XX高中"}),
            sample("stakeholders", {"participant_group": "教師", "organization_name": "OO高中"}),
            sample("stakeholders", {"participant_group": "活動參加者（問卷填答者）"}, survey={"responses": 20}),
        ]}
        text = slide_report.stakeholders(activity)
        self.assertIn("高中生\nXX高中", text)
        self.assertIn("教師\nOO高中", text)
        self.assertEqual(text.count("XX高中"), 1)
        self.assertNotIn("問卷填答", text)

    def test_inputs_aggregate_stages_keep_units_and_do_not_export_notes(self):
        activity = {"records": [
            sample("inputs", {"personnel_type": "internal", "personnel_count": 2, "total_person_hours": 6, "contribution_stage": "before", "notes": "PRIVATE_NOTES"}),
            sample("inputs", {"personnel_type": "internal", "personnel_count": 3, "total_person_hours": 9, "contribution_stage": "during"}),
            sample("inputs", {"resource_item": "教材", "resource_quantity": 2, "resource_unit": "本"}),
            sample("inputs", {"resource_item": "教材", "resource_quantity": 3, "resource_unit": "本"}),
            sample("inputs", {"resource_item": "教材", "resource_quantity": 4, "resource_unit": "份"}),
            sample("inputs", {"resource_item": "道具", "resource_quantity": 0, "resource_unit": "個"}),
        ]}
        text = slide_report.inputs(activity)
        self.assertIn("內部人力5人次", text)
        self.assertIn("15人時", text)
        self.assertIn("教材 5本", text)
        self.assertIn("教材 4份", text)
        self.assertIn("道具 0個", text)
        self.assertNotIn("PRIVATE_NOTES", text)
        activity["records"][0]["source"]["people_keys"] = ["same_person"]
        activity["records"][1]["source"]["people_keys"] = ["same_person"]
        self.assertIn("內部人力1人，", slide_report.inputs(activity))

    def test_outputs_leave_out_hours_and_record_count_is_not_sessions(self):
        rows = [sample("outputs", {"participant_count": n, "activity_duration_hours": 2}, activity_name="工作坊", activity_date="2026-11-18") for n in (20, 5)]
        text = slide_report.outputs({"records": rows})
        self.assertIn("工作坊\n- 共25人次參與。", text)
        self.assertNotIn("小時", text)
        self.assertNotIn("辦理2場", text)

    def test_outputs_list_sessions_and_deliverables_in_one_sentence(self):
        rows = [sample("outputs", {"session_count": 4, "participant_count": 112}, activity_name="影像營隊"),
                sample("outputs", {"output_item": "影像成果", "output_quantity": 36, "output_unit": "件"}, activity_name="影像營隊"),
                sample("outputs", {"output_item": "新世代青春觀點獎", "output_quantity": None, "output_unit": ""}, activity_name="影展")]
        text = slide_report.outputs({"records": rows})
        self.assertIn("1.影像營隊\n- 辦理4場，共112人次參與，產出36件影像成果。", text)
        self.assertIn("2.影展\n- 產出新世代青春觀點獎。", text)
        self.assertNotIn("＿", text)

    def test_survey_placeholder_is_not_an_achievement_and_custom_metrics_are_not_summed(self):
        activity = {"records": [sample("outputs", {"participant_count": None, "activity_duration_hours": None}, title="SURVEY_PLACEHOLDER", survey={"responses": 30})]}
        self.assertNotIn("SURVEY_PLACEHOLDER", slide_report.outputs(activity))
        activity["records"] = [sample("outputs", {"participant_count": 1, "custom_metric": n}, activity_name="活動") for n in (3, 4)]
        activity["custom_fields"] = [{"category": "outputs", "field_type": "number", "key": "custom_metric", "label": "作品數"}]
        self.assertIn("作品數：3、4", slide_report.outputs(activity))

    def test_confirmed_impact_keeps_limitations_and_pending_stays_out(self):
        result = sample("impact", {"evaluation_notes": "參與者自述有收穫[1]。", "limitations": "僅為當下回饋。"}, title="成果", kind="ai")
        pending = {**sample("impact", {"evaluation_notes": "PRIVATE_PENDING"}), "review_status": "pending_review"}
        text = slide_report.impact({"records": [result, result, pending]})
        self.assertEqual(text.count("1.成果"), 1)
        self.assertNotIn("2.成果", text)
        self.assertIn("僅為當下回饋", text)
        self.assertNotIn("PRIVATE_PENDING", text)

    def test_every_confirmed_impact_goes_in_but_merged_drafts_do_not(self):
        final = {**sample("impact", {"evaluation_notes": "FINAL_TEXT"}, title="最終"), "ai_draft": {"kind": "final"}}
        kept = sample("impact", {"evaluation_notes": "KEPT_DRAFT"}, title="另一個主題")
        merged = {**sample("impact", {"evaluation_notes": "MERGED_DRAFT"}), "review_status": "integrated"}
        text = slide_report.impact({"records": [kept, merged, final]})
        self.assertTrue(text.startswith("1.最終"))
        self.assertIn("2.另一個主題", text)
        self.assertNotIn("MERGED_DRAFT", text)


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
        self.assertIn("外部講師1人次，共計3人時", cells["inputs"]["text"])
        self.assertIn("共40人次參與。", cells["outputs"]["text"])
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
