"""Synthetic photo preparation tests. Network/model calls are mocked."""
import base64
import json
import unittest
from unittest import mock

import impact_ai
import test_survey


class PhotoTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_survey.QuestionnaireUploadTests();self.fixture.setUp()
        self.call,self.aid=self.fixture.call,self.fixture.aid
        response=self.call(f'/api/activities/{self.aid}/files','POST',{'name':'activity.png','purpose':'photo',
            'content':base64.b64encode(b'synthetic image').decode()})
        self.file=response['json']['files'][0];self.url=f"/api/files/{self.file['id']}"
        self.content={'description':'講者正在使用投影片介紹運動文化。','visible_text':'亞洲運動文化的多樣\n姓','readable_text':'亞洲運動文化的多樣性','limitations':'照片無法確認完整出席人數。','people':{'visible_count':18,'whole_group_visible':False,'missing':'few','reasons':['cut_off','staff_included']},'context_match':'none'}

    def tearDown(self):self.fixture.tearDown()

    def process(self,**extra):
        return self.call(self.url+'/process','POST',{'consent':True,'revision':1,**extra})

    def test_photo_is_pending_evidence_not_report_or_impact(self):
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',return_value=(self.content,{},'synthetic-model')) as model:
            result=self.process()
        self.assertTrue(result['status'].startswith('200'),result)
        activity=result['json']['activity'];prep=activity['files'][0]['preparation']
        self.assertEqual(prep['review_status'],'pending_review')
        self.assertEqual(prep['revision'],2)
        self.assertIn(self.content['description'],prep['payload']['text'])
        self.assertIn(self.content['readable_text'],prep['payload']['text'])
        self.assertNotIn(self.content['visible_text'],prep['payload']['text'])
        self.assertEqual(prep['payload']['photo_extraction']['raw_visible_text'],self.content['visible_text'])
        self.assertEqual(prep['payload']['photo_extraction']['people'],self.content['people'])
        self.assertNotIn('18',prep['payload']['text'])  # the count is a system hint, never part of the text
        self.assertEqual(activity['records'],[])
        self.assertIn('data:image/png;base64,',str(model.call_args))
        self.assertEqual(prep['processing_status'],'photo_described')

    def test_note_context_is_sent_as_text_and_its_use_is_recorded(self):
        content={**self.content,'context_match':'unrelated'}
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',return_value=(content,{},'m')) as model:
            result=self.process(context='下午分組討論剪輯作品')
        self.assertTrue(result['status'].startswith('200'),result)
        self.assertIn('下午分組討論剪輯作品',str(model.call_args))
        extraction=result['json']['activity']['files'][0]['preparation']['payload']['photo_extraction']
        self.assertEqual((extraction['context_match'],extraction['context']),('unrelated','下午分組討論剪輯作品'))
        with mock.patch('env_config.enabled',return_value=True):
            self.assertTrue(self.process(revision=2,overwrite=True,context='x'*1501)['status'].startswith('400'))

    def test_missing_key_consent_revision_and_overwrite(self):
        with mock.patch('env_config.enabled',return_value=False):self.assertFalse(self.process()['json']['available'])
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',return_value=(self.content,{},'model')) as model:
            self.assertTrue(self.process(consent=False)['status'].startswith('400'))
            self.assertTrue(self.process(revision=0)['status'].startswith('409'))
            model.assert_not_called()
            self.process()
            self.assertTrue(self.process(revision=2)['status'].startswith('409'))
            self.assertTrue(self.process(revision=2,overwrite=True)['status'].startswith('200'))

    def test_invalid_model_or_network_failure_does_not_replace_source(self):
        bad_people=[{**self.content,'people':p} for p in ({'visible_count':-1,'whole_group_visible':False,'missing':'few','reasons':[]},{'visible_count':3,'whole_group_visible':False,'missing':'half','reasons':[]},
                    {'visible_count':3,'whole_group_visible':'no','missing':'none','reasons':[]},{'visible_count':3,'whole_group_visible':True,'missing':'none','reasons':['guess']})]
        for content in (*bad_people, {}, {'description':'','visible_text':'','readable_text':'','limitations':''}, {'description':'x'*8001,'visible_text':'','readable_text':'','limitations':''}):
            with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',return_value=(content,{},'model')):
                self.assertTrue(self.process()['status'].startswith('502'))
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',side_effect=impact_ai.AIError('ai.err.unreadable',502)):
            self.assertTrue(self.process()['status'].startswith('502'))
        self.assertEqual(self.call(self.url+'/preparation')['json']['preparation']['revision'],1)

    def test_review_edits_keep_server_owned_provenance_and_become_source(self):
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',return_value=(self.content,{},'actual-model')):self.process()
        response=self.call(self.url+'/preparation','PATCH',{'purpose':'photo','revision':2,'review_status':'confirmed',
            'payload':{'text':'人工修正的活動描述。','location':'現場照片','photo_extraction':{'model':'forged'}}})
        self.assertTrue(response['status'].startswith('200'),response)
        prep=response['json']['files'][0]['preparation']
        self.assertEqual(prep['payload']['photo_extraction']['model'],'actual-model')
        self.assertEqual(prep['review_status'],'confirmed')
        sources=self.call(f'/api/activities/{self.aid}/impact-sources')['json']
        self.assertIn('人工修正的活動描述。',json.dumps(sources,ensure_ascii=False))
