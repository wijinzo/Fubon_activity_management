"""Synthetic regressions for Projects/Impact and Sonia questionnaire integration."""
import unittest

import test_survey


class MergeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_survey.QuestionnaireUploadTests()
        self.fixture.setUp()

    def tearDown(self):
        self.fixture.tearDown()

    def test_excel_purpose_keeps_preparation_and_questionnaire_setup(self):
        fixture = self.fixture
        project = fixture.call('/api/projects', 'POST', {
            'name': 'Synthetic project',
            'fields': [{'category': 'outputs', 'label': 'Extra count', 'field_type': 'number'}],
        })['json']
        fixture.call(f'/api/activities/{fixture.aid}', 'PATCH', {
            'activity_name': 'Synthetic survey', 'project_id': project['id'],
        })
        result, _ = fixture.upload([
            ['Q1 rating', 'Q2 comment'], [5, 'First response, thank you'], [4, 'Second response, thank you'],
        ], purpose='excel', file_type='questionnaire')
        activity = result['json']
        file = activity['files'][0]
        self.assertEqual(file['status'], 'needs_setup')
        self.assertEqual(file['preparation']['purpose'], 'excel')
        self.assertEqual(activity['project']['id'], project['id'])
        self.assertEqual(activity['custom_fields'][0]['label'], 'Extra count')
        sheet = fixture.call(f"/api/files/{file['id']}/survey")['json']['sheets'][0]
        activity = fixture.call(f"/api/files/{file['id']}/survey", 'POST', {
            'sheet_name': sheet['name'], **test_survey.confirmed_config(sheet),
        })['json']
        self.assertTrue(activity['records'])
        self.assertTrue(all(r['review_status'] == 'pending_review' for r in activity['records']))
        sources = fixture.call(f'/api/activities/{fixture.aid}/impact-sources')['json']['sources']
        self.assertTrue(any('First response' in source['text'] for source in sources))


if __name__ == '__main__':
    unittest.main()
