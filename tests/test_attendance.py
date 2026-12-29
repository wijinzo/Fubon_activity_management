"""Synthetic attendance evidence; no real images or network. Sign-in cells are judged in the browser."""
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

    def test_manual_counts(self):
        data = table()
        data['sessions'][0]['count'] = 0
        data['sessions'][1]['count'] = 12
        data['rows'][0]['cells'][0]['state'] = 'unclear'
        data['unique_count'] = 12
        prep = self.save(data)['json']['files'][0]['preparation']
        stats = prep['participation_summary']
        self.assertEqual(stats['participant_attendances'],12)
        self.assertEqual(stats['unique_participants'],12)
        self.assertEqual(stats['needs_review'],0)
        records = self.call(self.url+'/attendance-export','POST',{'revision':2})['json']['records']
        self.assertEqual(sorted(r['fields']['participant_count'] for r in records),[0,12])

    def test_edit_summary_only(self):
        data=table()
        data.update(total_count=7,unique_count=5)
        stats=self.save(data)['json']['files'][0]['preparation']['participation_summary']
        self.assertEqual([s['present'] for s in stats['sessions']],[2,1])
        self.assertEqual((stats['participant_attendances'],stats['unique_participants']),(7,5))
        out=self.call(self.url+'/attendance-export','POST',{'revision':2})['json']['records']
        self.assertEqual([r['fields']['participant_count'] for r in out],[7])

    def test_publish_update_without_checkboxes(self):
        data=table()
        data.update(columns_verified=False, identities_verified=False,estimate_unique=True)
        data['rows'][0]['cells'][0]['state']='unclear'
        def publish(revision):
            return self.call(self.url+'/preparation','PATCH',dict(purpose='attendance',revision=revision,
                review_status='confirmed',publish_attendance=True,payload={'attendance_table':data}))
        initial=publish(1)['json']
        ids={r['id'] for r in initial['records']}
        self.assertEqual(len(ids),2)
        stats=initial['files'][0]['preparation']['participation_summary']
        self.assertTrue(stats['unique_needs_review'])
        self.assertEqual(stats['needs_review'],1)
        self.assertTrue(publish(1)['status'].startswith('409'))
        data['rows'][0]['cells'][0]['state']='present'
        data['unique_count']=2
        updated=publish(2)['json']
        self.assertEqual({r['id'] for r in updated['records']},ids)
        self.assertEqual(sorted(r['fields']['participant_count'] for r in updated['records']),[1,2])
        self.assertTrue(all(r['review_status']=='pending_review' for r in updated['records']))
        data['total_count']=5
        changed=publish(3)['json']
        active=[r for r in changed['records'] if r['review_status']!='excluded']
        self.assertEqual([r['fields']['participant_count'] for r in active],[5])
        del data['total_count']
        again=publish(4)['json']
        self.assertEqual({r['id'] for r in again['records'] if r['review_status']!='excluded'},ids)

    def test_no_grid_manual_publish(self):
        data=table()
        data.update(rows=[],columns_verified=False,total_count=9,unique_count=6)
        result=self.call(self.url+'/preparation','PATCH',dict(purpose='attendance',revision=1,
            review_status='confirmed',publish_attendance=True,payload={'attendance_table':data}))
        self.assertEqual(result['json']['records'][0]['fields']['participant_count'],9)

    def test_invalid_counts(self):
        for count in [-1, 1.5, True, 10000001]:
            data = table()
            data['sessions'][0]['count'] = count
            self.assertTrue(self.save(data)['status'].startswith('400'))
        for unique in [1,4]:
            data = table()
            data['unique_count'] = unique
            self.assertTrue(self.save(data)['status'].startswith('400'))

    def test_continuation_pages_and_reordered_names(self):
        data = table()
        data.update(identity_basis='row',identities_verified=True,
                    page_layout={'2':{'start':2,'roster':1}})
        data['sessions'] += [{'label':'Day three'},{'label':'Day four'}]
        first,second=data['rows']
        later=copy.deepcopy(data['rows'])
        for r in (first,second):
            r['cells'] += [{'state':'not_applicable'} for _ in range(2)]
        for row in later:
            row['cells'] = [{'state':'not_applicable'} for _ in range(2)] + row['cells']
            for cell in row['cells']:
                cell['page']=2
        data['rows'] += later
        import server
        stats=attendance.summary(attendance.validate(data,server))
        self.assertEqual((stats['participant_attendances'],stats['unique_participants']),(6,2))
        partial=copy.deepcopy(data)
        partial['rows'].pop()
        with self.assertRaises(server.RequestError):
            attendance.validate(partial,server)
        data['page_layout']['2']['roster']=2
        self.assertEqual(attendance.summary(attendance.validate(data,server))['unique_participants'],4)
        data['identity_basis']='identifier'
        data['rows'][2:]=reversed(later)
        self.assertEqual(attendance.summary(attendance.validate(data,server))['unique_participants'],2)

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

    def test_sign_in_sheets_are_never_sent_to_ai(self):
        with mock.patch('env_config.enabled', return_value=True), mock.patch.object(impact_ai, 'call_model') as model:
            result = self.call(self.url + '/process', 'POST', {'revision': 1, 'consent': True, 'overwrite': True})
        self.assertTrue(result['status'].startswith('200'), result)
        self.assertFalse(result['json']['available'])
        model.assert_not_called()
        self.assertEqual(self.call(self.url + '/preparation')['json']['preparation']['revision'], 1)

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
