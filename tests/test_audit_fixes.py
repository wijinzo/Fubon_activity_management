"""Fixes from the December 2026 walk-through: adopted conflicts change the totals, repeated uploads, number limits,
and document scans that keep going when one item cannot be read."""
import base64
import unittest

try:
    from tests import test_app
except ImportError:  # unittest discover -s tests
    import test_app

import document_report
import server


class AuditFixTests(test_app.AppTests):
    """Runs only the tests below, reusing AppTests' temporary database and request helper."""

    def setUp(self):
        super().setUp()
        self.aid = self.new_activity()

    def test_adopting_a_value_excludes_the_other_record_and_undo_restores_it(self):
        for count in (131, 92):
            self.call(f"/api/activities/{self.aid}/records", "POST",
                      self.record(fields={"participant_group": "學生", "participant_count": count}))
        activity = self.call(f"/api/activities/{self.aid}")["json"]
        card = next(c for c in activity["conflicts"] if c["kind"] == "value")
        choice = next(i for i, item in enumerate(card["items"]) if item["value"] == "131")
        r = self.call(f"/api/activities/{self.aid}/conflicts", "PATCH", {"key": card["key"], "decision": "adopt", "choice": choice})
        self.assertEqual(r["status"], "200 OK", r["json"])
        activity = r["json"]
        status = {r["fields"]["participant_count"]: r["review_status"] for r in activity["records"]}
        self.assertEqual(status[92], "excluded")
        self.assertNotEqual(status[131], "excluded")
        saved = next(c for c in activity["conflicts"] if c["key"] == card["key"])
        self.assertEqual((saved["decision"]["decision"], saved["decision"]["choice"]), ("adopt", choice))
        activity = self.call(f"/api/activities/{self.aid}/conflicts", "PATCH", {"key": card["key"], "decision": None})["json"]
        self.assertEqual({r["review_status"] for r in activity["records"]}, {"pending_review"})

    def test_duplicating_an_activity_keeps_its_details_and_can_copy_inputs_as_pending(self):
        self.call(f"/api/activities/{self.aid}/records", "POST",
                  {"category": "inputs", "title": "講師", "fields": {"input_type": "人力", "item": "講師", "quantity": 2}})
        self.call(f"/api/activities/{self.aid}/records", "POST",
                  self.record(fields={"participant_group": "學生", "participant_count": 30}))
        r = self.call(f"/api/activities/{self.aid}/duplicate", "POST",
                      {"activity_name": "第二場", "activity_date": "2026-12-20", "copy_inputs": True})
        self.assertEqual(r["status"], "200 OK", r["json"])
        copy = r["json"]
        self.assertNotEqual(copy["id"], self.aid)
        self.assertEqual((copy["activity_name"], copy["activity_date"]), ("第二場", "2026-12-20"))
        self.assertEqual([(x["category"], x["review_status"]) for x in copy["records"]], [("inputs", "pending_review")])
        self.assertEqual(copy["records"][0]["fields"]["quantity"], 2)
        bare = self.call(f"/api/activities/{self.aid}/duplicate", "POST", {"activity_name": "第三場", "activity_date": "2026-12-27"})["json"]
        self.assertEqual(bare["records"], [])

    def test_the_same_image_uploaded_twice_is_kept_once(self):
        body = {"name": "簽到表.png", "content": base64.b64encode(b"synthetic image").decode(), "purpose": "photo"}
        first = self.call(f"/api/activities/{self.aid}/files", "POST", body)["json"]
        again = self.call(f"/api/activities/{self.aid}/files", "POST", {**body, "name": "簽到表 (1).png"})["json"]
        self.assertEqual(len(again["files"]), 1)
        self.assertEqual(again["upload_result"], {"file_id": first["files"][0]["id"], "duplicate": True, "restored_sheets": []})

    def test_an_impossible_count_is_refused(self):
        r = self.call(f"/api/activities/{self.aid}/records", "POST", self.record(fields={"participant_group": "學生", "participant_count": 99999999999}))
        self.assertNotEqual(r["status"], "200 OK")
        self.assertIn("10,000,000", r["json"]["error"])

    def test_an_amount_without_currency_is_kept_as_text_in_a_scan(self):
        item = {"category": "inputs", "title": "講師費", "nature": "planned", "quote": "講師費24,000元",
                "fields": {"financial_amount": 24000, "currency": None}, "scope": {}}
        with self.assertRaises(server.RequestError):
            document_report.validate_items([item], server)
        skipped = []
        broken = {**item, "fields": {"personnel_count": 5}}  # the number is not in the quote
        kept = document_report.validate_items([item, broken], server, skipped)
        self.assertEqual(len(kept), 1)
        self.assertNotIn("financial_amount", kept[0]["fields"])
        self.assertIn("24,000", kept[0]["fields"]["content_description"])
        self.assertEqual(len(skipped), 1)


# Do not re-run every inherited AppTests test under this class.
for name in [n for n in dir(test_app.AppTests) if n.startswith("test_")]:
    if name not in AuditFixTests.__dict__:
        setattr(AuditFixTests, name, None)
