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

    def adoption_clues(self):
        text = '活動日期為2026年11月19日。\n講師Velisa分享影像。\n合作單位是政大研創中心。\n本次採實體辦理。\n講師投入2小時。'
        items = [('date', '2026-11-19', None), ('person', 'Velisa', None),
                 ('organization', '政大研創中心', None), ('mode', 'onsite', None), ('staff_hours', '', 2)]
        self.fake.content = lambda _: {'clues': [{'type': kind, 'value_text': value, 'value': number,
            'measure': 'none', 'approx': False, 'quote': text.splitlines()[i], 'segment': i, 'note': ''}
            for i, (kind, value, number) in enumerate(items)]}
        uploaded = self.call(f'/api/activities/{self.aid}/files', 'POST', {
            'name': 'adoption.txt', 'purpose': 'document', 'content': base64.b64encode(text.encode()).decode()})['json']
        file = next(f for f in uploaded['files'] if f['name'] == 'adoption.txt')
        self.call(f"/api/files/{file['id']}/preparation", 'PATCH', {'purpose': 'document',
            'revision': file['preparation']['revision'], 'review_status': 'confirmed', 'payload': {'text': text}})
        result = self.call(f"/api/files/{file['id']}/clues", 'POST', {})['json']['activity']
        return file['id'], {c['type']: c for c in result['clues']}

    def preview_adoption(self, clue, **options):
        response = self.call(f"/api/clues/{clue['id']}/preview", 'POST', options)
        self.assertEqual(response['status'], '200 OK', response)
        return response['json']

    def commit_adoption(self, clue, preview, **options):
        return self.call(f"/api/clues/{clue['id']}/adopt", 'POST', {
            **options, 'confirmed': True, 'fingerprint': preview['fingerprint']})

    def test_activity_date_preview_confirmation_and_source(self):
        fid, items = self.adoption_clues(); clue = items['date']
        before = self.call(f'/api/activities/{self.aid}')['json']
        preview = self.preview_adoption(clue, target='activity')
        self.assertEqual(self.call(f'/api/activities/{self.aid}')['json']['activity_date'], before['activity_date'])
        denied = self.call(f"/api/clues/{clue['id']}/adopt", 'POST', {'target': 'activity', 'fingerprint': preview['fingerprint']})
        self.assertTrue(denied['status'].startswith('409'))
        response = self.commit_adoption(clue, preview, target='activity')
        self.assertEqual(response['status'], '200 OK', response)
        activity = response['json']
        self.assertEqual(activity['activity_date'], '2026-11-19')
        source = activity['field_sources']['activity_date']
        self.assertEqual((source['file_id'], source['quote']), (fid, clue['quote']))
        adopted = next(c for c in activity['clues'] if c['id'] == clue['id'])
        self.assertEqual(adopted['adoption']['kind'], 'activity')
        self.assertTrue(self.commit_adoption(clue, preview, target='activity')['status'].startswith('409'))

    def test_mode_appends_to_existing_notes_without_creating_records(self):
        _, items = self.adoption_clues(); clue = items['mode']
        before = self.call(f'/api/activities/{self.aid}')['json']
        preview = self.preview_adoption(clue, target='activity')
        response = self.commit_adoption(clue, preview, target='activity')['json']
        self.assertIn(before['notes'], response['notes'])
        self.assertIn('實體', response['notes'])
        self.assertEqual(len(response['records']), len(before['records']))

    def test_person_requires_role_and_creates_pending_record(self):
        _, items = self.adoption_clues(); clue = items['person']
        self.assertTrue(self.call(f"/api/clues/{clue['id']}/preview", 'POST', {'target': 'new'})['status'].startswith('400'))
        preview = self.preview_adoption(clue, target='new', role='講師')
        response = self.commit_adoption(clue, preview, target='new', role='講師')['json']
        record = next(r for r in response['records'] if r['source'].get('clue_id') == clue['id'])
        self.assertEqual((record['category'], record['review_status']), ('stakeholders', 'pending_review'))
        self.assertIn('Velisa', record['title'])
        self.assertEqual(record['source']['clue_links'][0]['quote'], clue['quote'])
        self.assertIn(clue['file_id'], record['evidence_ids'])

    def test_link_keeps_existing_values_and_reextraction_keeps_adoption(self):
        fid, items = self.adoption_clues(); clue = items['organization']
        created = self.call(f'/api/activities/{self.aid}/records', 'POST', {'category': 'stakeholders',
            'title': '政大研創中心', 'fields': {'organization_name': '原本名稱', 'personnel_role': '場地提供者'}})['json']
        record = next(r for r in created['records'] if r['title'] == '政大研創中心')
        options = {'target': 'link', 'record_id': record['id']}
        preview = self.preview_adoption(clue, **options)
        self.assertEqual(preview['changes'], [])
        response = self.commit_adoption(clue, preview, **options)['json']
        linked = next(r for r in response['records'] if r['id'] == record['id'])
        self.assertEqual(linked['fields'], record['fields'])
        self.assertEqual(linked['source']['clue_links'][0]['quote'], clue['quote'])
        extracted = self.call(f'/api/files/{fid}/clues', 'POST', {})['json']['activity']
        again = next(c for c in extracted['clues'] if c['type'] == 'organization')
        self.assertEqual((again['id'], again['record_id']), (clue['id'], record['id']))

    def test_destination_changes_and_cross_activity_targets_are_rejected(self):
        _, items = self.adoption_clues(); clue = items['organization']
        response = self.call(f'/api/activities/{self.aid}/records', 'POST', {'category': 'stakeholders',
            'title': '待更新單位', 'fields': {'organization_name': '舊單位', 'personnel_role': '合作'}})['json']
        record = next(r for r in response['records'] if r['title'] == '待更新單位')
        options = {'target': 'update', 'record_id': record['id'], 'role': '合作單位'}
        preview = self.preview_adoption(clue, **options)
        self.call(f"/api/records/{record['id']}", 'PATCH', {'title': record['title'], 'fields': {**record['fields'], 'organization_name': '另一人已修改'}})
        self.assertTrue(self.commit_adoption(clue, preview, **options)['status'].startswith('409'))
        invalid = self.call(f"/api/clues/{clue['id']}/preview", 'POST', {'target': 'link', 'record_id': 'rec_0000'})
        self.assertTrue(invalid['status'].startswith('400'))

    def test_source_revision_changes_and_ambiguous_hours_are_rejected(self):
        fid, items = self.adoption_clues(); clue = items['person']
        preview = self.preview_adoption(clue, target='new', role='講師')
        self.assertTrue(self.call(f"/api/clues/{items['staff_hours']['id']}/preview", 'POST', {'target': 'new'})['status'].startswith('400'))
        hours = self.preview_adoption(items['staff_hours'], target='new', hours_field='total_person_hours')
        self.assertEqual(hours['changes'][0]['field'], 'total_person_hours')
        current = self.call(f'/api/files/{fid}/preparation')['json']['preparation']
        self.call(f'/api/files/{fid}/preparation', 'PATCH', {'purpose': 'document', 'revision': current['revision'],
            'review_status': 'pending_review', 'payload': {'text': '來源已有變更'}})
        self.assertTrue(self.commit_adoption(clue, preview, target='new', role='講師')['status'].startswith('409'))

    def test_count_clue_legacy_route_rejects_old_revision(self):
        fid = self.document()
        clue = self.call(f'/api/files/{fid}/clues', 'POST', {})['json']['activity']['clues'][0]
        p = self.call(f'/api/files/{fid}/preparation')['json']['preparation']
        self.call(f'/api/files/{fid}/preparation', 'PATCH', {'purpose': 'document', 'revision': p['revision'],
            'review_status': 'pending_review', 'payload': {'text': TEXT}})
        self.assertTrue(self.call(f"/api/clues/{clue['id']}/record", 'POST', {})['status'].startswith('409'))

    def test_activity_changed_after_preview_and_missing_year_are_rejected(self):
        _, items = self.adoption_clues(); clue = items['date']
        preview = self.preview_adoption(clue, target='activity')
        activity = self.call(f'/api/activities/{self.aid}')['json']
        self.call(f'/api/activities/{self.aid}', 'PATCH', {**activity, 'activity_date': '2026-12-01'})
        self.assertTrue(self.commit_adoption(clue, preview, target='activity')['status'].startswith('409'))
        self.assertEqual(self.call(f'/api/activities/{self.aid}')['json']['activity_date'], '2026-12-01')
        import server
        with server.connect() as db:
            db.execute('UPDATE clues SET quote=? WHERE id=?', ('活動日期為11月19日', clue['id']))
        denied = self.call(f"/api/clues/{clue['id']}/preview", 'POST', {'target': 'activity'})
        self.assertTrue(denied['status'].startswith('400'))

    def test_existing_update_preserves_unrelated_fields_and_returns_to_review(self):
        _, items = self.adoption_clues(); clue = items['organization']
        made = self.call(f'/api/activities/{self.aid}/records', 'POST', {'category': 'stakeholders',
            'title': '合作單位項目', 'fields': {'organization_name': '舊名稱', 'personnel_role': '合作', 'notes': '原有備註'}})['json']
        record = next(r for r in made['records'] if r['title'] == '合作單位項目')
        self.call(f"/api/records/{record['id']}/confirm", 'POST', {})
        options = {'target': 'update', 'record_id': record['id'], 'role': '合作單位'}
        preview = self.preview_adoption(clue, **options)
        response = self.commit_adoption(clue, preview, **options)['json']
        result = next(r for r in response['records'] if r['id'] == record['id'])
        self.assertEqual(result['fields']['organization_name'], '政大研創中心')
        self.assertEqual(result['fields']['notes'], '原有備註')
        self.assertEqual(result['review_status'], 'pending_review')

    def test_verify_rules(self):
        parts = [("日期是10月24日", "f › 1", None, None)]
        keep = clues.verify([{"type": "date", "value": None, "value_text": "2026-10-24", "quote": "10月24日", "segment": 0, "measure": "none"},
                             {"type": "date", "value": None, "value_text": "2026-10-25", "quote": "10月24日", "segment": 0, "measure": "none"},
                             {"type": "person", "value": None, "value_text": "[姓名]", "quote": "日期是", "segment": 0, "measure": "none"},
                             {"type": "sessions", "value": 2, "value_text": "", "quote": "日期", "segment": 9, "measure": "none"}], parts)
        self.assertEqual([k["value_text"] for k in keep], ["2026-10-24"])

    def test_ranges_and_chinese_counts_preserve_source_numbers(self):
        parts = [('合成講座的參與人數約為30至40人。', 'synthetic', 0, 5),
                 ('現場有一名攝影師進行合成活動拍攝。', 'synthetic', 5, 10)]
        items = [{'type': 'participant_count', 'value': 35, 'value_text': 'null', 'measure': 'attendance',
                  'approx': True, 'quote': parts[0][0], 'segment': 0},
                 {'type': 'staff_count', 'value': 1, 'value_text': 'null', 'measure': 'none',
                  'approx': False, 'quote': parts[1][0], 'segment': 1}]
        verified = clues.verify(items, parts)
        self.assertEqual(len(verified), 2)
        self.assertEqual((verified[0]['value'], verified[0]['value_text']), (None, '30–40'))
        self.assertEqual(verified[1]['value'], 1)
        self.assertEqual(clues.quoted_range('約三十至四十人'), (30, 40))
        self.assertEqual(clues.quoted_range('約30人至40人'), (30, 40))
        self.assertEqual(clues._numbers('二十五人、一百零二名、兩位攝影師'), {25, 102, 2})
        self.assertEqual(clues.verify([{**items[1], 'value': 2}], parts), [])
        self.assertEqual(clues.verify([{**items[0], 'value': 90}], parts), [])

    def test_range_adoption_never_stores_a_scalar_count(self):
        text = '合成活動約30至40人。'
        self.fake.content = lambda _: {'clues': [{'type': 'participant_count', 'measure': 'attendance',
            'value': 35, 'value_text': '', 'approx': True, 'quote': text, 'segment': 0, 'note': ''}]}
        uploaded = self.call(f'/api/activities/{self.aid}/files', 'POST', {
            'name': 'synthetic-range.txt', 'purpose': 'document', 'content': base64.b64encode(text.encode()).decode()})['json']
        file = next(f for f in uploaded['files'] if f['name'] == 'synthetic-range.txt')
        self.call(f"/api/files/{file['id']}/preparation", 'PATCH', {'purpose': 'document',
            'revision': file['preparation']['revision'], 'review_status': 'confirmed', 'payload': {'text': text}})
        clue = self.call(f"/api/files/{file['id']}/clues", 'POST', {})['json']['activity']['clues'][0]
        self.assertIsNone(clue['value'])
        preview = self.preview_adoption(clue, target='new')
        self.assertNotIn('participant_count', [c['field'] for c in preview['changes']])
        adopted = self.commit_adoption(clue, preview, target='new')['json']
        record = next(r for r in adopted['records'] if r['source'].get('clue_id') == clue['id'])
        self.assertIsNone(record['fields'].get('participant_count'))
        self.assertIn('30至40', record['fields']['notes'])
        self.assertEqual(record['title'], '活動參與人數（約30–40人）')

    def test_generated_titles_describe_the_fact_and_units(self):
        self.assertEqual(clues.record_title({'type': 'staff_count', 'value': 1, 'quote': '一名攝影師'}), '活動攝影人力（1人）')
        self.assertEqual(clues.record_title({'type': 'person', 'value': None, 'value_text': '合成人名'}, role='講師'), '講師：合成人名')
        self.assertEqual(clues.record_title({'type': 'staff_hours', 'value': 2}, hours_field='total_person_hours'), '工作人員總人時（2人時）')
        self.assertEqual(clues.record_title({'type': 'participant_count', 'value': 10, 'measure': 'responses'}), '問卷回覆數（10份）')

    def test_startup_repairs_only_exact_pending_generated_titles_once(self):
        import server
        _, items = self.adoption_clues(); clue = items['staff_hours']
        options = {'target': 'new', 'hours_field': 'total_person_hours'}
        preview = self.preview_adoption(clue, **options)
        activity = self.commit_adoption(clue, preview, **options)['json']
        record = next(r for r in activity['records'] if r['source'].get('clue_id') == clue['id'])
        old_title = f"{activity['activity_name']} — 採用線索 — 2"
        with server.connect() as db:
            db.execute('UPDATE records SET title=? WHERE id=?', (old_title, record['id']))
        server.init_db()
        after = self.call(f'/api/activities/{self.aid}')['json']
        fixed = next(r for r in after['records'] if r['id'] == record['id'])
        self.assertEqual(fixed['title'], '工作人員總人時（2人時）')
        changes = len(after['change_log'])
        server.init_db()
        self.assertEqual(len(self.call(f'/api/activities/{self.aid}')['json']['change_log']), changes)
        with server.connect() as db:
            db.execute('UPDATE records SET title=? WHERE id=?', ('使用者命名的投入項目', record['id']))
        server.init_db()
        current = self.call(f'/api/activities/{self.aid}')['json']
        self.assertEqual(next(r for r in current['records'] if r['id'] == record['id'])['title'], '使用者命名的投入項目')
        with server.connect() as db:
            db.execute("UPDATE records SET title=?,review_status='confirmed' WHERE id=?", (old_title, record['id']))
        server.init_db()
        current = self.call(f'/api/activities/{self.aid}')['json']
        self.assertEqual(next(r for r in current['records'] if r['id'] == record['id'])['title'], old_title)


if __name__ == "__main__":
    unittest.main()
