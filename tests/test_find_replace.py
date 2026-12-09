"""Find and replace across an activity's records (find_replace.py)."""
import unittest

import test_app


class FindReplaceTests(unittest.TestCase):
    setUp, tearDown, call, new_activity = (test_app.AppTests.setUp, test_app.AppTests.tearDown,
                                           test_app.AppTests.call, test_app.AppTests.new_activity)

    def add(self, aid, category, title, fields):
        return self.call(f"/api/activities/{aid}/records", "POST", {"category": category, "title": title, "fields": fields})["json"]["records"][-1]

    def test_preview_then_replace_only_chosen_text_fields(self):
        aid = self.new_activity()
        a = self.add(aid, "stakeholders", "合成高中 講座", {"organization_name": "合成高中", "participant_group": "高中生"})
        b = self.add(aid, "outputs", "工作坊", {"organization_name": "合成高中附設國中", "participant_count": 12})
        self.call(f"/api/activities/{aid}/confirm", "POST", {"record_ids": [a["id"]]})
        url = f"/api/activities/{aid}/replace"
        preview = self.call(url, "POST", {"find": "合成高中", "replace": "示範高中"})["json"]["matches"]
        keys = sorted(m["key"] for m in preview)
        self.assertEqual(keys, sorted([f"{a['id']}:title", f"{a['id']}:organization_name", f"{b['id']}:organization_name"]))
        # Nothing changes on preview.
        records = {r["id"]: r for r in self.call(f"/api/activities/{aid}")["json"]["records"]}
        self.assertEqual(records[a["id"]]["fields"]["organization_name"], "合成高中")
        result = self.call(url, "POST", {"find": "合成高中", "replace": "示範高中", "confirmed": True,
                                         "keys": [f"{a['id']}:organization_name", f"{b['id']}:organization_name"]})["json"]
        self.assertEqual((result["replaced"], result["records"]), (2, 2))
        records = {r["id"]: r for r in result["activity"]["records"]}
        self.assertEqual(records[a["id"]]["fields"]["organization_name"], "示範高中")
        self.assertEqual(records[a["id"]]["title"], "合成高中 講座")  # not ticked
        self.assertEqual(records[b["id"]]["fields"]["organization_name"], "示範高中附設國中")
        self.assertEqual(records[b["id"]]["fields"]["participant_count"], 12)
        self.assertEqual(records[a["id"]]["review_status"], "pending_review")
        history = [e for e in result["activity"]["change_log"] if e["action"] == "replaced"]
        self.assertEqual(len(history), 2)

    def test_case_numbers_excluded_records_and_stale_preview(self):
        aid = self.new_activity()
        a = self.add(aid, "stakeholders", "Velisa", {"organization_name": "NCCU lab"})
        c = self.add(aid, "stakeholders", "排除", {"organization_name": "nccu"})
        self.call(f"/api/activities/{aid}/exclude", "POST", {"record_ids": [c["id"]]})
        url = f"/api/activities/{aid}/replace"
        self.assertEqual(len(self.call(url, "POST", {"find": "nccu", "replace": "政大"})["json"]["matches"]), 1)
        self.assertEqual(self.call(url, "POST", {"find": "nccu", "replace": "政大", "match_case": True})["json"]["matches"], [])
        self.assertEqual(self.call(url, "POST", {"find": "12", "replace": "13"})["json"]["matches"], [])
        self.assertTrue(self.call(url, "POST", {"find": " ", "replace": "x"})["status"].startswith("400"))
        stale = self.call(url, "POST", {"find": "NCCU", "replace": "政大", "confirmed": True, "keys": [f"{a['id']}:title"]})
        self.assertTrue(stale["status"].startswith("409"), stale)


if __name__ == "__main__":
    unittest.main()
