"""Contract tests use synthetic content and temporary SQLite; no paid API calls."""
import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server


class ImpactWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.root = server.ROOT / '.test-runs'
        self.root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=self.root)
        self.previous = server.DATA
        server.DATA = Path(self.temp.name)
        server.init_db()
        self.aid = self.call('/api/activities', 'POST', {'activity_name': 'Synthetic evidence test'})['json']['id']

    def tearDown(self):
        server.DATA = self.previous
        self.temp.cleanup()

    def call(self, path, method='GET', body=None):
        raw = json.dumps(body or {}).encode()
        env = dict(REQUEST_METHOD=method, PATH_INFO=path, QUERY_STRING='', HTTP_HOST='127.0.0.1:8765', CONTENT_TYPE='application/json', CONTENT_LENGTH=str(len(raw)))
        env['wsgi.input'] = io.BytesIO(raw)
        result = {}
        data = b''.join(server.application(env, lambda status, headers: result.update(status=status, headers=dict(headers))))
        result['body'] = data
        if 'application/json' in result['headers']['Content-Type']:
            result['json'] = json.loads(data)
        return result

    def upload(self, purpose='photo', name='synthetic.png', aid=None):
        response = self.call(f'/api/activities/{aid or self.aid}/files', 'POST', dict(name=name, purpose=purpose, content=base64.b64encode(b'synthetic fixture').decode()))
        self.assertEqual(response['status'], '200 OK')
        return response['json']['files'][0]

    def prepare(self, file, text='A participant reported greater willingness to speak.', status='confirmed', **payload):
        return self.call(f"/api/files/{file['id']}/preparation", 'PATCH', dict(purpose=file['preparation']['purpose'], revision=file['preparation']['revision'], review_status=status,
                         payload=dict(text=text, location='Page 1', **payload)))

    def sources(self):
        return self.call(f'/api/activities/{self.aid}/impact-sources')['json']['sources']

    def draft(self, sources, **changes):
        return self.call(f'/api/activities/{self.aid}/impact-drafts', 'POST', dict(version=0, title='Expression willingness', fields={'evaluation_method': 'questionnaire', 'evaluation_notes': 'Some participants described greater willingness to speak. [1]', 'limitations': 'Self-reported; no causal conclusion.'}, selected_sources=[dict(key=s['key'], fingerprint=s['fingerprint']) for s in sources], **changes))

    @patch("env_config.enabled", return_value=False)
    def test_upload_purpose_and_unavailable_interfaces_do_not_invent_results(self, _enabled):
        with patch.object(server.c_media, 'extract_media', side_effect=AssertionError('No model should run')):
            file = self.upload()
        self.assertEqual(file['preparation']['processing_status'], 'awaiting_integration')
        self.assertEqual(self.sources(), [])
        for action in ('process', 'index'):
            result = self.call(f"/api/files/{file['id']}/{action}", 'POST')['json']
            self.assertFalse(result['available'])
        result = self.call(f'/api/activities/{self.aid}/impact-generate', 'POST', {'action':'draft','confirmed':True})
        self.assertEqual(result['json']['code'], 'ai.err.not_configured')
        bad = self.call(f'/api/activities/{self.aid}/files', 'POST', dict(name='x.mp3', purpose='photo', content='YQ=='))
        self.assertTrue(bad['status'].startswith('400'))
        self.assertEqual(len(self.call(f'/api/activities/{self.aid}')['json']['files']), 1)

    def test_draft_sources_persistence_confirmation_and_report(self):
        file = self.upload()
        prepared = self.prepare(file)['json']
        self.assertEqual(prepared['files'][0]['preparation']['review_status'], 'confirmed')
        response = self.draft(self.sources())
        self.assertEqual(response['status'], '200 OK')
        rid = response['json']['record_id']
        record = response['json']['activity']['records'][0]
        self.assertEqual(record['review_status'], 'pending_review')
        self.assertEqual(record['citations'][0]['text'], self.sources()[0]['text'])
        self.assertNotIn('Expression willingness', self.call(f'/api/activities/{self.aid}/report')['body'].decode())
        self.assertEqual(self.call(f'/api/records/{rid}/confirm', 'POST')['status'], '200 OK')
        report = self.call(f'/api/activities/{self.aid}/report')['body'].decode()
        self.assertIn('Expression willingness', report)
        self.assertIn('synthetic.png', report)
        server.init_db()
        restored = self.call(f'/api/activities/{self.aid}')['json']['records'][0]
        self.assertEqual(restored['draft_version'], 1)
        self.assertEqual(restored['citations'], record['citations'])

    def test_source_edit_invalidates_report_and_requires_explicit_refresh(self):
        file = self.upload()
        prepared = self.prepare(file)['json']['files'][0]
        response = self.draft(self.sources())['json']
        rid = response['record_id']
        old = response['activity']['records'][0]['citations'][0]
        self.call(f'/api/records/{rid}/confirm', 'POST')
        result = self.prepare(prepared, text='Updated observation.')['json']
        record = result['records'][0]
        self.assertTrue(record['citations_stale'])
        self.assertEqual(record['review_status'], 'pending_review')
        self.assertEqual(record['citations'][0]['text'], old['text'])
        self.assertTrue(self.call(f'/api/records/{rid}/confirm', 'POST')['status'].startswith('400'))
        self.assertNotIn('Expression willingness', self.call(f'/api/activities/{self.aid}/report')['body'].decode())
        invalid = self.call(f'/api/records/{rid}/impact-draft', 'PATCH', dict(version=1, fields=record['fields'], selected_sources=[old]))
        self.assertTrue(invalid['status'].startswith('409'))
        current = self.sources()[0]
        saved = self.call(f'/api/records/{rid}/impact-draft', 'PATCH', dict(version=1, fields=record['fields'], selected_sources=[current]))
        self.assertEqual(saved['status'], '200 OK')
        self.assertEqual(saved['json']['activity']['records'][0]['draft_version'], 2)

    def test_scope_unconfirmed_sources_and_optimistic_versions(self):
        file = self.upload()
        self.prepare(file, status='pending_review')
        source = self.sources()[0]
        response = self.draft([source])['json']
        rid = response['record_id']
        self.assertTrue(self.call(f'/api/records/{rid}/confirm', 'POST')['status'].startswith('400'))
        stale = self.prepare(file)
        self.assertTrue(stale['status'].startswith('409'))
        bad = self.call(f'/api/records/{rid}/impact-draft', 'PATCH', dict(version=0, fields={'evaluation_notes': 'overwrite'}))
        self.assertTrue(bad['status'].startswith('409'))
        other = self.call('/api/activities', 'POST', dict(activity_name='Other scope'))['json']['id']
        foreign = self.call(f'/api/activities/{other}/impact-drafts', 'POST', dict(version=0, title='Wrong scope', fields={'evaluation_notes': 'No'}, selected_sources=[source]))
        self.assertTrue(foreign['status'].startswith('409'))
        self.assertTrue(self.call('/api/files/file_deadbeef/process', 'POST')['status'].startswith('404'))

    def test_attendance_rules_and_uncertainty_gate(self):
        file = self.upload('attendance')
        rows = [dict(name='Student A', signature='present'), dict(name='Student B', signature='blank'),
                dict(name='', signature='blank'), dict(name='', signature='present'),
                dict(name='Unreadable', signature='present', name_unclear=True)]
        response = self.prepare(file, text='', status='pending_review', attendance_rows=rows)
        self.assertEqual(response['status'], '200 OK')
        p = response['json']['files'][0]['preparation']
        self.assertEqual(p['attendance_summary'], dict(present=1, absent=1, ignored=1, needs_review=2))
        file = response['json']['files'][0]
        self.assertTrue(self.prepare(file, text='', attendance_rows=rows)['status'].startswith('400'))
        rows = rows[:3]
        confirmed = self.prepare(file, text='', attendance_rows=rows)
        self.assertEqual(confirmed['status'], '200 OK')
        self.assertEqual(self.sources()[0]['purpose'], 'attendance')
        self.assertEqual(confirmed['json']['records'], [], 'Attendance must not be silently counted in Outputs')

    def test_survey_units_and_record_source_changes(self):
        file = self.upload('survey', 'responses.csv')
        self.prepare(file, text='', survey_rows=[dict(question='What changed?', answer='I spoke more.', response_ref='R001')])
        source = self.sources()[0]
        self.assertIn('Question: What changed?', source['text'])
        self.assertIn('Answer: I spoke more.', source['text'])
        r = self.call(f'/api/activities/{self.aid}/records', 'POST', dict(category='observations', title='Staff note', fields={'content_description': 'Observed a presentation.'}))['json']['records'][0]
        self.call(f"/api/records/{r['id']}/confirm", 'POST')
        source = next(s for s in self.sources() if s['key'] == 'record:' + r['id'])
        draft = self.draft([source])['json']['record_id']
        self.call(f'/api/records/{draft}/confirm', 'POST')
        self.call(f"/api/records/{r['id']}", 'DELETE')
        activity = self.call(f'/api/activities/{self.aid}')['json']
        record = next(r for r in activity['records'] if r['id'] == draft)
        self.assertTrue(record['citations_stale'])
        self.assertEqual(record['review_status'], 'pending_review')

    def test_validation_and_html_escaping(self):
        file = self.upload()
        self.assertTrue(self.prepare(file, text='', status='confirmed')['status'].startswith('400'))
        self.assertTrue(self.prepare(file, attendance_rows=[dict(name='X', signature='present')])['status'].startswith('400'))
        self.prepare(file, text='<script>alert(1)</script>')
        rid = self.draft(self.sources())['json']['record_id']
        self.call(f'/api/records/{rid}/confirm', 'POST')
        report = self.call(f'/api/activities/{self.aid}/report')['body'].decode()
        self.assertNotIn('<script>alert(1)</script>', report)
        self.assertIn('&lt;script&gt;', report)

    def test_ordinary_record_edit_also_protects_draft_version(self):
        file = self.upload()
        self.prepare(file)
        rid = self.draft(self.sources())['json']['record_id']
        changed = self.call(f'/api/records/{rid}', 'PATCH', {'title': 'Changed in ordinary Data editor'})
        self.assertEqual(changed['json']['records'][0]['draft_version'], 2)
        conflict = self.call(f'/api/records/{rid}/impact-draft', 'PATCH', dict(version=1, fields={'evaluation_notes': 'Old form content'}))
        self.assertTrue(conflict['status'].startswith('409'))


if __name__ == '__main__':
    unittest.main()
