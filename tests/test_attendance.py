"""Synthetic attendance evidence; model is mocked, no real images or network."""
import base64
import copy
import json
import os
import unittest
from unittest import mock

import attendance
import impact_ai
import test_survey


def table():
    return {'sessions': [{'label': '8/4', 'date': ''}, {'label': 'Day two', 'date': '2026-08-05'}],
            'columns_verified': True, 'identities_verified': False,
            'rows': [{'name': 'Synthetic Name', 'name_unclear': False, 'person_ref': 'P001', 'participant_group': 'Students',
                      'organization': 'Example school', 'cells': [{'state': 'present', 'bbox': [.1, .2, .4, .3]}, {'state': 'blank', 'bbox': []}]},
                     {'name': '', 'name_unclear': True, 'person_ref': 'P002', 'participant_group': 'Students',
                      'organization': 'Example school', 'cells': [{'state': 'present', 'bbox': []}, {'state': 'present', 'bbox': []}]}]}


class AttendanceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_survey.QuestionnaireUploadTests()
        self.fixture.setUp()
        self.call, self.aid = self.fixture.call, self.fixture.aid
        self.file = self.call(f'/api/activities/{self.aid}/files', 'POST', {'name': 'synthetic.png',
            'purpose': 'attendance', 'content': base64.b64encode(b'synthetic fixture').decode()})['json']['files'][0]
        self.url = f"/api/files/{self.file['id']}"

    def tearDown(self):
        self.fixture.tearDown()

    def save(self, data=None, revision=1, status='confirmed'):
        return self.call(self.url + '/preparation', 'PATCH', {'purpose': 'attendance', 'revision': revision,
            'review_status': status, 'payload': {'attendance_table': data if data is not None else table()}})

    def test_counts_not_names_and_no_invented_unique_or_year(self):
        r = self.save()
        self.assertTrue(r['status'].startswith('200'), r)
        prep = r['json']['files'][0]['preparation']
        stats = prep['participation_summary']
        self.assertEqual(stats['participant_attendances'], 3)
        self.assertIsNone(stats['unique_participants'])
        self.assertEqual(stats['sessions'][0]['date'], '')
        self.assertEqual(stats['sessions'][0]['present'], 2)
        self.assertEqual(r['json']['records'], [])
        sources = self.call(f'/api/activities/{self.aid}/impact-sources')['json']
        self.assertNotIn('Synthetic Name', json.dumps(sources))

    def test_explicit_unique_identity_verification(self):
        data = table();data['identities_verified'] = True
        self.assertEqual(self.save(data)['json']['files'][0]['preparation']['participation_summary']['unique_participants'], 2)
        data['rows'][1]['person_ref'] = 'P001'
        self.assertTrue(self.save(data, revision=2)['status'].startswith('400'))

    def test_unclear_and_unverified_columns_block_confirmation(self):
        data = table();data['rows'][0]['cells'][0]['state'] = 'unclear'
        self.assertTrue(self.save(data)['status'].startswith('400'))
        self.assertTrue(self.save(data, status='pending_review')['status'].startswith('200'))
        data = table();data['columns_verified'] = False
        self.assertTrue(self.save(data, revision=2)['status'].startswith('400'))

    def test_malformed_dates_boxes_and_misaligned_cells(self):
        for kind in ('date', 'bbox', 'cells'):
            data = table()
            if kind == 'date':data['sessions'][0]['date'] = '2026-02-30'
            elif kind == 'bbox':data['rows'][0]['cells'][0]['bbox'] = [0, 0, float('inf'), 1]
            else:data['rows'][0]['cells'].pop()
            self.assertTrue(self.save(data)['status'].startswith('400'), kind)

    def test_export_program_counts_privacy_duplicate_and_stale_guard(self):
        self.save()
        r = self.call(self.url + '/attendance-export', 'POST', {'revision': 2})
        self.assertTrue(r['status'].startswith('200'), r)
        records = r['json']['records']
        self.assertEqual(sorted(x['fields']['participant_count'] for x in records), [1, 2])
        self.assertTrue(all(x['review_status'] == 'pending_review' for x in records))
        self.assertNotIn('Synthetic Name', json.dumps(records))
        self.assertEqual(records[0]['fields']['organization_name'], 'Example school')
        self.assertTrue(self.call(self.url + '/attendance-export', 'POST', {'revision': 2})['status'].startswith('409'))
        ids = [r['id'] for r in records]
        self.assertTrue(self.call(f'/api/activities/{self.aid}/confirm', 'POST', {'record_ids': ids})['status'].startswith('200'))
        edited = table();edited['rows'][0]['cells'][0]['state'] = 'blank'
        result = self.save(edited, revision=2)
        self.assertTrue(all(x['review_status'] == 'pending_review' for x in result['json']['records']))
        self.assertTrue(self.call(f'/api/activities/{self.aid}/confirm', 'POST', {'record_ids': ids})['status'].startswith('400'))

    def test_model_output_saved_pending_only_and_failed_response_preserves_source(self):
        content = table();content.pop('columns_verified');content.pop('identities_verified')
        with mock.patch('env_config.enabled', return_value=True), mock.patch.object(impact_ai, 'call_model', return_value=(content, {}, 'synthetic-model')) as model:
            r = self.call(self.url + '/process', 'POST', {'revision': 1, 'consent': True})
            self.assertTrue(r['status'].startswith('200'), r)
            prep = r['json']['activity']['files'][0]['preparation']
            self.assertEqual(prep['review_status'], 'pending_review')
            self.assertFalse(prep['payload']['attendance_table']['columns_verified'])
            self.assertEqual(r['json']['activity']['records'], [])
            self.assertIn('data:image/png;base64,', str(model.call_args))
        with mock.patch('env_config.enabled', return_value=True), mock.patch.object(impact_ai, 'call_model', return_value=({'sessions': [], 'rows': []}, {}, 'synthetic')):
            result = self.call(self.url + '/process', 'POST', {'revision': 2, 'consent': True, 'overwrite': True})
            self.assertTrue(result['status'].startswith('400'), result)
        self.assertEqual(self.call(self.url + '/preparation')['json']['preparation']['revision'], 2)

    def test_recognition_requires_key_consent_revision_and_overwrite(self):
        with mock.patch('env_config.enabled', return_value=False):
            self.assertFalse(self.call(self.url+'/process', 'POST', {'revision': 1})['json']['available'])
        with mock.patch('env_config.enabled', return_value=True), mock.patch.object(impact_ai, 'call_model') as model:
            self.assertTrue(self.call(self.url+'/process', 'POST', {'revision': 1})['status'].startswith('400'))
            self.assertTrue(self.call(self.url+'/process', 'POST', {'revision': 0, 'consent': True})['status'].startswith('409'))
            self.save()
            self.assertTrue(self.call(self.url+'/process', 'POST', {'revision': 2, 'consent': True})['status'].startswith('409'))
            model.assert_not_called()

    def test_confirmed_zero_marks_remains_an_explicit_zero_output(self):
        data = table()
        for row in data['rows']:
            for cell in row['cells']:
                cell['state'] = 'blank'
        self.save(data)
        result = self.call(self.url + '/attendance-export', 'POST', {'revision': 2})
        self.assertEqual([r['fields']['participant_count'] for r in result['json']['records']], [0, 0])


if __name__ == '__main__':
    unittest.main()
