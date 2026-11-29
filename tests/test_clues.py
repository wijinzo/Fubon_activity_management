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
        self.assertEqual(keep[0]["verified"], 0)  # the year 2026 is not in the source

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


# Synthetic wording cases. Each row: type, quote, span, model value, model value_text, expected outcome.
# ('ok', value, value_text): the program read the same value itself (verified).
# ('check',): kept for a person to check (the program cannot read this wording); never compared.
# ('drop',): the program read the wording and it contradicts the model, or the source has no such value.
WORDING_CASES = [
    ('participant_count', '大概三四十人', '三四十人', 35, '', ('ok', None, '30–40')),
    ('participant_count', '三、四十個人', '三、四十個人', None, '', ('ok', None, '30–40')),
    ('participant_count', '二三十位同學', '二三十位', None, '', ('ok', None, '20–30')),
    ('participant_count', '合成講座約30至40人', '30至40人', None, '', ('ok', None, '30–40')),
    ('participant_count', '人數30-40', '30-40', None, '', ('ok', None, '30–40')),
    ('participant_count', '大概三四十人', '三四十人', 90, '', ('drop',)),
    ('participant_count', '四十幾個人', '四十幾個人', 40, '', ('ok', 40, '')),
    ('participant_count', '四十幾個人', '四十幾個人', 45, '', ('check',)),
    ('participant_count', '幾十個人', '幾十個人', 30, '', ('check',)),
    ('participant_count', '近百人參加', '近百人', 100, '', ('ok', 100, '')),
    ('participant_count', '共1,200人', '1,200人', 1200, '', ('ok', 1200, '')),
    ('participant_count', '兩百五十人', '兩百五十人', 250, '', ('ok', 250, '')),
    ('participant_count', '大約兩百五', '兩百五', 250, '', ('check',)),
    ('participant_count', '大家一起來，有76個人參加', '', 76, '', ('ok', 76, '')),
    ('sessions', '辦了三堂課', '三堂', 3, '', ('ok', 3, '')),
    ('sessions', '共三次', '三次', 3, '', ('ok', 3, '')),
    ('sessions', '共三次', '三次', 4, '', ('drop',)),
    ('duration_hours', '九十分鐘', '九十分鐘', 1.5, '', ('ok', 1.5, '')),
    ('duration_hours', '90分鐘', '90分鐘', 90, '', ('drop',)),
    ('duration_hours', '20分鐘', '20分鐘', 0.33, '', ('ok', 0.33, '')),
    ('duration_hours', '一個半小時', '一個半小時', 1.5, '', ('ok', 1.5, '')),
    ('duration_hours', '半小時', '半小時', 0.5, '', ('ok', 0.5, '')),
    ('duration_hours', '兩小時半', '兩小時半', 2.5, '', ('ok', 2.5, '')),
    ('duration_hours', '每場2小時', '', 3, '', ('drop',)),
    ('duration_hours', '上午九點到十二點', '上午九點到十二點', 3, '', ('check',)),
    ('duration_hours', '活動兩天', '兩天', 16, '', ('check',)),
    ('staff_hours', '兩個人各三小時', '兩個人各三小時', 6, '', ('check',)),
    ('staff_hours', '兩個人各三小時', '三小時', 6, '', ('drop',)),
    ('staff_count', '現場有一名攝影師', '一名', 1, '', ('ok', 1, '')),
    ('staff_count', '現場有一名攝影師', '不在原文', 1, '', ('ok', 1, '')),   # span not in quote: quote is read
    ('date', '2026年十一月二十日', '2026年十一月二十日', None, '2026-11-20', ('ok', None, '2026-11-20')),
    ('date', '二〇二六年十一月二十日', '', None, '2026-11-20', ('ok', None, '2026-11-20')),
    ('date', '115年11月20日', '115年11月20日', None, '2026-11-20', ('ok', None, '2026-11-20')),
    ('date', '114年11月20日', '114年11月20日', None, '2026-11-20', ('check',)),
    ('date', '11/20活動', '11/20', None, '2026-11-20', ('check',)),
    ('date', '11/21活動', '11/21', None, '2026-11-20', ('drop',)),
]


class ClueWordingTests(unittest.TestCase):
    def test_wording_cases(self):
        for kind, quote, span, value, text, expected in WORDING_CASES:
            with self.subTest(kind=kind, quote=quote, span=span, value=value):
                kept = clues.verify([{'type': kind, 'measure': 'attendance', 'value': value, 'value_text': text, 'approx': False,
                                      'quote': quote, 'span': span, 'segment': 0, 'note': ''}], [(quote, 'synthetic', None, None)])
                if expected[0] == 'drop':
                    self.assertEqual(kept, [])
                    continue
                self.assertEqual(len(kept), 1)
                self.assertEqual(kept[0]['verified'], int(expected[0] == 'ok'))
                if expected[0] == 'ok':
                    self.assertEqual((kept[0]['value'], kept[0]['value_text']), expected[1:])

    def test_ranges_and_estimates_are_marked_approximate(self):
        quote = '大概三四十人'
        kept = clues.verify([{'type': 'participant_count', 'measure': 'attendance', 'value': None, 'value_text': '', 'approx': False,
                              'quote': quote, 'span': '三四十人', 'segment': 0, 'note': ''}], [(quote, 's', None, None)])
        self.assertTrue(kept[0]['approx'])
        self.assertFalse(clues.read_amount('大家來參加', 'participant_count'))   # no number at all
        self.assertFalse(clues.read_amount('有76人來參加', 'participant_count')['approx'])

    def test_year_stated(self):
        self.assertTrue(clues.year_stated('2026年11月20日', 2026))
        self.assertTrue(clues.year_stated('民國115年11月20日', 2026))
        self.assertTrue(clues.year_stated('二〇二六年', 2026))
        self.assertFalse(clues.year_stated('11月20日', 2026))
        self.assertFalse(clues.year_stated('114年11月20日', 2026))

    def test_old_database_gains_columns_and_keeps_rows_verified(self):
        import sqlite3
        db = sqlite3.connect(':memory:')
        db.execute("""CREATE TABLE clues (id TEXT PRIMARY KEY, activity_id TEXT NOT NULL, file_id TEXT NOT NULL, revision INTEGER NOT NULL,
          type TEXT NOT NULL, measure TEXT NOT NULL, value REAL, value_text TEXT NOT NULL, approx INTEGER NOT NULL,
          quote TEXT NOT NULL, note TEXT NOT NULL, location TEXT NOT NULL, start REAL, end REAL, record_id TEXT, created_at TEXT NOT NULL)""")
        db.execute("INSERT INTO clues VALUES ('clu_1','a','f',1,'sessions','none',2,'',0,'2場','','x',NULL,NULL,NULL,'t')")
        clues.init_db(db); clues.init_db(db)   # idempotent
        self.assertEqual(db.execute('SELECT span, verified, check_reason FROM clues').fetchone(), ('', 1, ''))


class UnverifiedClueTests(unittest.TestCase):
    tearDown = test_impact_ai.ImpactAITests.tearDown

    def setUp(self):
        test_impact_ai.ImpactAITests.setUp(self)

    def test_unverified_values_are_shown_but_never_compared(self):
        text = '合成活動大約兩百五人參加。\n另一場有250人參加。'
        self.fake.content = lambda _: {'clues': [
            {'type': 'participant_count', 'measure': 'attendance', 'value': 250, 'value_text': '', 'approx': True,
             'quote': '合成活動大約兩百五人參加', 'span': '兩百五', 'segment': 0, 'note': ''}]}
        uploaded = self.call(f'/api/activities/{self.aid}/files', 'POST', {
            'name': 'synthetic-unverified.txt', 'purpose': 'document', 'content': base64.b64encode(text.encode()).decode()})['json']
        file = next(f for f in uploaded['files'] if f['name'] == 'synthetic-unverified.txt')
        self.call(f"/api/files/{file['id']}/preparation", 'PATCH', {'purpose': 'document',
            'revision': file['preparation']['revision'], 'review_status': 'confirmed', 'payload': {'text': text}})
        activity = self.call(f"/api/files/{file['id']}/clues", 'POST', {})['json']['activity']
        clue = activity['clues'][0]
        self.assertEqual((clue['verified'], clue['span'], clue['value']), (0, '兩百五', 250))
        self.call(f'/api/activities/{self.aid}/records', 'POST', {'category': 'outputs', 'title': '合成出席',
                                                                 'fields': {'participant_group': '出席者', 'participant_count': 40}})
        conflicts = self.call(f'/api/activities/{self.aid}')['json']['conflicts']
        self.assertFalse([c for c in conflicts if any(i['ref'].get('clue_id') == clue['id'] for i in c['items'])])


# Synthetic cue-word cases: (type, measure, value_text, quote, expected check_reason). '' = left to the model.
# Clients need not use any wording: a quote without listed words, or with unlisted wording, is never flagged.
CUE_CASES = [
    ('participant_count', 'attendance', '', '今天大概來了30位', ''),
    ('participant_count', 'attendance', '', '有30人報名', 'measure:報名'),
    ('participant_count', 'registration', '', '當天到場30人', 'measure:到場'),
    ('participant_count', 'attendance', '', '線上同時在線76人', 'measure:線上'),
    ('participant_count', 'online', '', '線上會議大概有76個人參加', ''),
    ('participant_count', 'attendance', '', '報名50人，實際出席30人', ''),     # both words: the model decides
    ('participant_count', 'attendance', '', '大約30個人', ''),                 # no cue word at all
    ('participant_count', 'attendance', '', '擠了滿滿30個人', ''),             # wording not in the lists
    ('participant_count', 'attendance', '', '志工有5位', 'role:志工'),
    ('participant_count', 'attendance', '', '講師和30位學員', ''),             # participants are also named
    ('staff_count', 'none', '', '現場有一名攝影師', ''),
    ('staff_count', 'none', '', '30位學員', 'role:學員'),
    ('staff_hours', 'none', '', '每人幫忙3小時', ''),                          # no cue word
    ('mode', 'none', 'online', '我們用Meet開會', ''),
    ('mode', 'none', 'online', '在教室上課', 'mode:教室'),
    ('mode', 'none', 'onsite', '大家線上參加', 'mode:線上'),
]


class ClueCueWordTests(unittest.TestCase):
    def test_cue_cases(self):
        for kind, measure, text, quote, expected in CUE_CASES:
            with self.subTest(kind=kind, measure=measure, quote=quote):
                self.assertEqual(clues.cue_conflict({'type': kind, 'measure': measure, 'value_text': text}, quote), expected)

    def test_contradiction_keeps_the_clue_for_review(self):
        quote = '有30人報名'
        kept = clues.verify([{'type': 'participant_count', 'measure': 'attendance', 'value': 30, 'value_text': '', 'approx': False,
                              'quote': quote, 'span': '30人', 'segment': 0, 'note': ''}], [(quote, 's', None, None)])
        self.assertEqual((kept[0]['value'], kept[0]['verified'], kept[0]['check_reason']), (30, 0, 'measure:報名'))
        quote = '11/20活動'
        kept = clues.verify([{'type': 'date', 'measure': 'none', 'value': None, 'value_text': '2026-11-20', 'approx': False,
                              'quote': quote, 'span': '11/20', 'segment': 0, 'note': ''}], [(quote, 's', None, None)])
        self.assertEqual(kept[0]['check_reason'], 'year')
