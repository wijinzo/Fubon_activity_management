"""Change history: every change keeps what changed (before / after), also for deleted records."""
import unittest

import test_app


class ChangeHistoryTests(unittest.TestCase):
    setUp, tearDown, call, new_activity = (test_app.AppTests.setUp, test_app.AppTests.tearDown,
                                           test_app.AppTests.call, test_app.AppTests.new_activity)

    def log(self, aid):
        return self.call(f"/api/activities/{aid}")["json"]["change_log"]

    def test_record_lifecycle_slide_and_activity(self):
        aid = self.new_activity()
        activity = self.call(f"/api/activities/{aid}/records", "POST", {"category": "outputs", "title": "工作坊",
                                                                        "fields": {"participant_group": "學生", "participant_count": 40}})["json"]
        rid = activity["records"][-1]["id"]
        created = activity["records"][-1]["history"][0]
        self.assertEqual((created["action"], created["details"]["after"]["fields"]["participant_count"]), ("created", 40))

        self.call(f"/api/records/{rid}", "PATCH", {"title": "工作坊（簽到）", "fields": {"participant_group": "學生", "participant_count": 38}})
        self.call(f"/api/records/{rid}/confirm", "POST", {})
        edited = next(e for e in self.log(aid) if e["action"] == "edited")
        self.assertIn({"field": "participant_count", "before": 40, "after": 38}, edited["details"]["changes"])
        self.assertIn({"field": "title", "before": "工作坊", "after": "工作坊（簽到）"}, edited["details"]["changes"])
        confirmed = next(e for e in self.log(aid) if e["action"] == "confirmed")
        self.assertEqual(confirmed["details"]["changes"], [{"field": "status", "before": "pending_review", "after": "confirmed"}])

        # Deleted records stay readable in the activity's change history.
        self.call(f"/api/records/{rid}", "DELETE")
        deleted = next(e for e in self.log(aid) if e["action"] == "deleted")
        self.assertEqual((deleted["label"], deleted["details"]["before"]["fields"]["participant_count"]), ("工作坊（簽到）", 38))

        self.call(f"/api/activities/{aid}/slide", "PATCH", {"cell": "impact", "text": "1.成果"})
        slide = next(e for e in self.log(aid) if e["action"] == "slide_edited")
        self.assertEqual((slide["entity"], slide["details"]["changes"][0]["after"]), ("slide", "1.成果"))

        self.call(f"/api/activities/{aid}", "PATCH", {"activity_name": "新名稱", "project_name": "Project", "activity_date": "2026-10-13"})
        renamed = next(e for e in self.log(aid) if e["action"] == "activity_edited")
        self.assertIn({"field": "activity_name", "before": "Test activity", "after": "新名稱"}, renamed["details"]["changes"])

    def test_batch_changes_keep_each_record(self):
        aid = self.new_activity()
        ids = []
        for count in (10, 20):
            ids.append(self.call(f"/api/activities/{aid}/records", "POST", {"category": "outputs", "title": f"場次{count}",
                                                                           "fields": {"participant_count": count}})["json"]["records"][-1]["id"])
        self.call(f"/api/activities/{aid}/batch-edit", "POST", {"record_ids": ids, "fields": {"participant_group": "學生"}})
        self.call(f"/api/activities/{aid}/delete-records", "POST", {"record_ids": ids})
        log = self.log(aid)
        batch = [e for e in log if e["action"] == "batch-edit"]
        self.assertEqual(len(batch), 2)
        self.assertEqual(batch[0]["details"]["changes"], [{"field": "participant_group", "before": None, "after": "學生"}])
        removed = sorted(e["label"] for e in log if e["action"] == "delete-records")
        self.assertEqual(removed, ["場次10", "場次20"])


if __name__ == "__main__":
    unittest.main()


class TrashTests(unittest.TestCase):
    setUp, tearDown, call, new_activity = (test_app.AppTests.setUp, test_app.AppTests.tearDown,
                                           test_app.AppTests.call, test_app.AppTests.new_activity)

    def test_trash_restore_and_permanent_delete(self):
        aid = self.new_activity()
        self.call(f"/api/activities/{aid}/records", "POST", {"category": "outputs", "title": "場次", "fields": {"participant_count": 5}})
        self.assertTrue(self.call(f"/api/activities/{aid}", "DELETE")["status"].startswith("400"))  # must be in the trash first
        self.call(f"/api/activities/{aid}/trash", "POST", {})
        self.assertEqual(self.call("/api/activities")["json"], [])
        trash = self.call("/api/activities?trash=1")["json"]
        self.assertEqual([a["id"] for a in trash["activities"]], [aid])
        restored = self.call(f"/api/activities/{aid}/restore", "POST", {})["json"]
        self.assertEqual(restored["deleted_at"], "")
        self.assertEqual([e["action"] for e in restored["change_log"][:2]], ["activity_restored", "activity_trashed"])
        self.assertEqual(len(restored["records"]), 1)  # nothing lost
        self.call(f"/api/activities/{aid}/trash", "POST", {})
        self.assertEqual(self.call(f"/api/activities/{aid}", "DELETE")["json"], {"deleted": aid})
        self.assertTrue(self.call(f"/api/activities/{aid}")["status"].startswith("404"))
        log = self.call("/api/activities?trash=1")["json"]["deletions"]
        self.assertEqual((log[0]["activity_id"], log[0]["summary"]["records"]), (aid, 1))
