import unittest
import uuid
import test_app
import server


class TopicSettingsTests(unittest.TestCase):
    setUp = test_app.AppTests.setUp
    tearDown = test_app.AppTests.tearDown
    call = test_app.AppTests.call
    new_project = test_app.AppTests.new_project

    def endpoint(self, project=None):
        body = {'activity_name':'Synthetic settings', 'project_id':project or ''}
        aid = self.call('/api/activities','POST',body)['json']['id']
        return '/api/activities/'+aid+'/topic-settings'

    def test_project_only_shares_library_and_checks_versions(self):
        pid=self.new_project()['id']
        first,second,other=self.endpoint(pid),self.endpoint(pid),self.endpoint(self.new_project()['id'])
        base=self.call(first)['json']
        shared={'id':'project:'+str(uuid.uuid4()),'name':'Public speaking','query':'confidence'}
        local={'selected':[shared['id']],'hidden':['builtin:視野拓展'],'picked':['f:_none|c:observations|q:notes'],
               'include_unconfirmed':True,'draft':{'name':'Working title'},'custom':[]}
        payload=dict(base,local=local,shared=[shared])
        self.assertEqual(self.call(first,'PATCH',payload)['status'],'200 OK')
        server.init_db()
        self.assertEqual(self.call(first)['json']['local'],local)
        self.assertEqual(self.call(first,'PATCH',base)['status'][:3],'409')
        sibling=self.call(second)['json']
        self.assertEqual(sibling['shared'],[shared])
        self.assertEqual(sibling['local'],{})
        self.assertEqual(self.call(other)['json']['shared'],[])
        self.assertEqual(self.call(second,'PATCH',dict(sibling,shared=[]))['status'],'200 OK')
        self.assertEqual(self.call(first)['json']['shared'],[])

    def test_unassigned_and_invalid_selections(self):
        url=self.endpoint()
        base=self.call(url)['json']
        for body in (dict(base,shared=[{'id':'project:'+str(uuid.uuid4()),'name':'draft'}]),
                     dict(base,local={'selected':['unknown']}),
                     dict(base,local={'selected':['builtin:能力提升'],'hidden':['builtin:能力提升']})):
            self.assertEqual(self.call(url,'PATCH',body)['status'][:3],'400')
        self.assertEqual(self.call(url)['json'],base)
