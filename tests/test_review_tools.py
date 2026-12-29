import unittest
from unittest.mock import patch
import test_app
import server
import review_tools
import impact_ai


class ReviewTests(unittest.TestCase):
    setUp = test_app.AppTests.setUp
    tearDown = test_app.AppTests.tearDown
    call = test_app.AppTests.call
    new_activity = test_app.AppTests.new_activity
    record = test_app.AppTests.record

    def test_duplicates(self):
        base = '/api/activities/'+self.new_activity()
        for _ in range(2):
            data = self.call(base+'/records','POST',self.record(fields={'participant_count':30}))['json']
        ids = [r['id'] for r in data['records']]
        self.assertTrue(self.call(base+'/confirm','POST',{'record_ids':ids})['status'].startswith('409'))
        self.assertIsNone(self.call(base)['json']['summary']['participant_attendances'])
        self.call('/api/records/'+ids[0]+'/confirm','POST')
        self.assertTrue(self.call('/api/records/'+ids[1]+'/confirm','POST')['status'].startswith('409'))
        self.call('/api/records/'+ids[1]+'/keep-separate','POST')
        self.assertEqual(self.call('/api/records/'+ids[1]+'/confirm','POST')['json']['summary']['participant_attendances'],60)

    def test_links_and_changes(self):
        base='/api/activities/'+self.new_activity()
        self.call(base+'/records','POST',self.record())
        data=self.call(base+'/records','POST',{'category':'impact','title':'Change','fields':{'evaluation_notes':'More confidence'}})['json']
        rid=next(r['id'] for r in data['records'] if r['category']=='impact')
        peer=next(r['id'] for r in data['records'] if r['category']=='outputs')
        args={'outcome':rid,'ids':[peer]}
        saved=self.call(base+'/evidence-set','POST',args)['json']
        self.assertEqual(saved['evidence_sets'][rid],{'ids':[peer],'changed':[]})
        self.assertTrue(self.call('/api/activities/'+self.new_activity()+'/evidence-set','POST',args)['status'].startswith('404'))
        self.call(base+'/exclude','POST',{'record_ids':[peer]})
        self.assertIn(peer,self.call(base)['json']['evidence_sets'][rid]['changed'])

    def test_item_isolation_and_consent(self):
        base='/api/activities/'+self.new_activity()
        for n in (30,40):
            data=self.call(base+'/records','POST',self.record(fields={'participant_count':n},source={'kind':'manual','original_values':{'0':'Registered '+str(n)}}))['json']
        ids=[r['id'] for r in data['records']]
        items=self.call(base+'/claim-preview','POST',{'rows':ids})['json']['items']
        self.assertEqual(len(items),2)
        args=[dict(i,outcome=i['id'],consent=True) for i in items]
        result={'finding':'narrower','quote':'Registered','question':'Does this refer to attendance?'}
        with patch.object(impact_ai,'call_model',side_effect=[({**result,'quote':'invented'}, {}, 'fake'),(result,{},'fake')]) as model:
            self.assertTrue(self.call(base+'/claim-review','POST',{**args[0],'consent':False})['status'].startswith('409'))
            first,second=[self.call(base+'/claim-review','POST',a)['json'] for a in args]
            self.assertEqual(first,{'finding':'abstain'})
            self.assertEqual(second,result)
            self.call('/api/ai-settings','PATCH',{'mode':'offline'})
            self.assertTrue(self.call(base+'/claim-review','POST',args[0])['status'].startswith('409'))
            self.assertEqual(model.call_count,2)
        self.assertEqual(self.call(base)['json']['summary']['pending_count'],2)

        stored = self.call(base)['json']['records']
        for record, expected in zip(stored,[first,second]):
            self.assertEqual(record['import_check']['results'][0]['finding'],expected['finding'])

    def test_import_decision(self):
        base='/api/activities/'+self.new_activity()
        source={'kind':'manual','original_values':{'A':'實到 30 人'},'import_numbers':{'participant_count':30}}
        for n in [30,35]:
            data=self.call(base+'/records','POST',self.record(fields={'participant_count':n},source=source))['json']
        flagged=[r for r in data['records'] if r.get('import_check')]
        self.assertEqual(len(flagged),1)
        row=flagged[0]
        self.assertEqual(row['fields']['participant_count'],35)
        args=dict(outcome=row['id'],version=row['import_check']['version'],resolved=True)
        self.call(base+'/import-decision','POST',args)
        server.init_db()
        def current():
            return next(r for r in self.call(base)['json']['records'] if r['id']==row['id'])
        self.assertTrue(current()['import_check']['resolved'])
        self.assertEqual(current()['review_status'],'pending_review')
        self.call('/api/records/'+row['id']+'/confirm','POST')
        self.assertTrue(current()['import_check']['resolved'])
        self.call('/api/records/'+row['id'],'PATCH',{'title':'Edited','fields':{'participant_count':40}})
        self.assertFalse(current()['import_check']['resolved'])
        self.assertTrue(self.call(base+'/import-decision','POST',args)['status'].startswith('409'))

    def test_skip_oversized(self):
        units=[dict(key='record:'+str(i),text='電影學習'*n,review_status='confirmed',purpose='text',title='Note') for i,n in enumerate([500,4])]
        with patch.object(impact_ai.impact_workflow,'sources',return_value=units):
            result=impact_ai.build_context(None,None,{'records':[]},{'name':'電影學習'},budget=300,names=[])
        self.assertEqual([v['key'] for v in result['labels'].values()],['record:1'])


    def test_claim_review_from_prepared_source(self):
        import test_impact_workflow
        t = test_impact_workflow.ImpactWorkflowTests()
        t.setUp()
        try:
            t.prepare(t.upload())
            sources = t.sources()
            rid = t.draft(sources)['json']['record_id']
            src = sources[0]
            base = '/api/activities/'+t.aid
            args = dict(outcome=rid, claim='Some participants described greater willingness to speak.',
                        key=src['key'],fingerprint=src['fingerprint'],passage=src['text'])
            preview = t.call(base+'/claim-preview','POST',args)['json']
            self.assertIn('passage',preview)
            with patch.object(impact_ai,'call_model',return_value=(
                    {'finding':'narrower','quote':'A participant','question':'How many participants reported this?'},{},'fake')):
                result = t.call(base+'/claim-review','POST',dict(args,consent=True,preview=preview))
                self.assertEqual(result['json']['finding'],'narrower')
                changed=t.call(base+'/claim-review','POST',dict(args,consent=True,preview=preview,fingerprint='old'))
                self.assertTrue(changed['status'].startswith('409'))
        finally:
            t.tearDown()

    def test_usage_grouped_by_activity(self):
        aid=self.new_activity()
        review_tools.log_calls(server,'/api/activities/'+aid+'/claim-review',
                               [('OpenAI','synthetic',{'total_tokens':13,'prompt_tokens':8,'completion_tokens':5})])
        settings=self.call('/api/ai-settings')['json']
        self.assertEqual(settings['totals'][0]['incoming'],8)
        self.assertEqual(settings['totals'][0]['outgoing'],5)
        self.assertEqual(settings['events'][0]['tokens'],13)
