"""Synthetic format fixtures and mocked AI/converter calls; no paid requests."""
import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

import file_formats
import impact_ai
import server
import test_survey
import test_app


def presentation(texts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('ppt/presentation.xml', '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst>'+''.join(f'<p:sldId id="{i+1}" r:id="r{i}"/>' for i in range(len(texts)))+'</p:sldIdLst></p:presentation>')
        archive.writestr('ppt/_rels/presentation.xml.rels', '<Relationships>'+''.join(f'<Relationship Id="r{i}" Type="example/slide" Target="slides/slide{len(texts)-i}.xml"/>' for i in range(len(texts)))+'</Relationships>')
        for i,text in enumerate(texts):
            from xml.sax.saxutils import escape
            archive.writestr(f'ppt/slides/slide{len(texts)-i}.xml','<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>'+escape(text)+'</a:t></a:r></a:p></p:sld>')
    return buffer.getvalue()


class ExtendedFormatTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_survey.QuestionnaireUploadTests();self.fixture.setUp()
        self.call=lambda *args,**kwargs:test_app.AppTests.call(self,*args,**kwargs)
        self.aid=self.fixture.aid

    def tearDown(self):
        self.fixture.tearDown()

    def upload(self,name,content,purpose='document'):
        response=self.call(f'/api/activities/{self.aid}/files','POST',{'name':name,'purpose':purpose,'content':base64.b64encode(content).decode()})
        self.assertTrue(response['status'].startswith('200'),response)
        return next(f for f in response['json']['files'] if f['name']==name)

    def test_pptx_preview_order_escaping_and_original_download(self):
        original=presentation(['第一張 <script>alert(1)</script>','第二張'])
        file=self.upload('synthetic.pptx',original)
        result=self.call(f"/api/files/{file['id']}/view")
        self.assertTrue(result['status'].startswith('200'),result)
        text=result['body'].decode()
        self.assertLess(text.index('第一張'),text.index('第二張'))
        self.assertIn('&lt;script&gt;',text);self.assertNotIn('<script>',text)
        self.assertEqual(self.call(f"/api/files/{file['id']}")['body'],original)

    def test_pptx_extracts_each_slide_and_retains_original_slide_numbers(self):
        file=self.upload('synthetic.pptx',presentation(['第一張受眾為學生','','第三張合作單位為學校']))
        results=[({'items':[],'report_items':[{'category':'stakeholders','title':text,'nature':'planned','fields':fields,'scope':{},'quote':text}]},{},'fake')
                 for text,fields in [('第一張受眾為學生',{'audience':'學生'}),('第三張合作單位為學校',{'organization_name':'學校'})]]
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',side_effect=results) as model:
            response=self.call(f"/api/files/{file['id']}/process",'POST',{'consent':True,'revision':1})
        self.assertTrue(response['status'].startswith('200'),response)
        candidates=response['json']['activity']['document_candidates']
        self.assertEqual([i['page'] for i in candidates],[1,3]);self.assertEqual(model.call_count,2)
        self.assertEqual(response['json']['activity']['records'],[])

    def test_pptx_rejects_quote_from_another_slide_atomically(self):
        file=self.upload('synthetic.pptx',presentation(['第一張','第二張']))
        result=({'items':[{'field':'goal','value':'第二張','quote':'第二張'}]},{},'fake')
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',side_effect=[result,({'items':[],'report_items':[]},{},'fake')]):
            response=self.call(f"/api/files/{file['id']}/process",'POST',{'consent':True,'revision':1})
        self.assertTrue(response['status'].startswith('502'),response)
        self.assertEqual(self.call(f"/api/files/{file['id']}/preparation")['json']['preparation']['revision'],1)

    def test_pptx_skips_cross_slide_quotes_and_keeps_valid_items(self):
        file=self.upload('synthetic.pptx',presentation(['第一張目標','第二張受眾學生']))
        results=[({'items':[{'field':'goal','value':'第一張目標','quote':'第一張目標'},
                            {'field':'goal','value':'第二張受眾學生','quote':'第二張受眾學生'}],
                   'report_items':[{'category':'stakeholders','title':'錯頁','nature':'planned',
                                    'fields':{'audience':'學生'},'scope':{},'quote':'第二張受眾學生'}]},{},'fake'),
                 ({'items':[],'report_items':[{'category':'stakeholders','title':'學生','nature':'planned',
                                             'fields':{'audience':'學生'},'scope':{},'quote':'第二張受眾學生'}]},{},'fake')]
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(impact_ai,'call_model',side_effect=results):
            response=self.call(f"/api/files/{file['id']}/process",'POST',{'consent':True,'revision':1})
        self.assertTrue(response['status'].startswith('200'),response)
        self.assertEqual(len(response['json']['skipped']),2)
        prep=response['json']['activity']['files'][0]['preparation']['payload']
        self.assertEqual([(i['value'],i['page']) for i in prep['proposal_items']],[('第一張目標',1)])
        self.assertEqual([(i['title'],i['page']) for i in prep['report_items']],[('學生',2)])

    def test_pptx_limits_and_malformed_archives_fail_cleanly(self):
        for original in (presentation(['slide']*11), b'invalid zip'):
            with tempfile.TemporaryDirectory(dir=self.fixture.tmp.name) as directory:
                path=Path(directory)/'test.pptx';path.write_bytes(original)
                with self.assertRaises(server.RequestError):file_formats.presentation_pages(path,server)

    def test_jpeg_accepts_photo_document_and_attendance(self):
        for purpose in ('photo','document','attendance'):
            original=b'synthetic jpeg '+purpose.encode()
            file=self.upload(purpose+'.JPEG',original,purpose)
            self.assertEqual(self.call(f"/api/files/{file['id']}/view")['body'],original)

    def test_heic_preview_converts_without_replacing_original(self):
        file=self.upload('synthetic.HEIC',b'synthetic original heic','photo')
        png=b'\x89PNG\r\n\x1a\nsynthetic'
        with mock.patch.object(file_formats,'image_content',return_value=(png,'image/png')):
            result=self.call(f"/api/files/{file['id']}/view")
        self.assertTrue(result['status'].startswith('200'),result);self.assertEqual(result['body'],png)
        self.assertEqual(self.call(f"/api/files/{file['id']}")['body'],b'synthetic original heic')

    def test_heic_photo_uses_converted_png_for_ai(self):
        file=self.upload('synthetic.heic',b'original','photo')
        content={'description':'合成照片','visible_text':'','readable_text':'','limitations':'',
                 'people':{'visible_count':None,'whole_group_visible':False,'missing':'many','reasons':['unclear']},
                 'context_match':'none'}
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(file_formats,'image_content',return_value=(b'png','image/png')),mock.patch.object(impact_ai,'call_model',return_value=(content,{},'fake')) as model:
            result=self.call(f"/api/files/{file['id']}/process",'POST',{'revision':1,'consent':True})
        self.assertTrue(result['status'].startswith('200'),result)
        self.assertIn('data:image/png;base64,',str(model.call_args))

    def test_heic_missing_converter_is_actionable(self):
        with tempfile.TemporaryDirectory(dir=self.fixture.tmp.name) as directory:
            path=Path(directory)/'test.heic';path.write_bytes(b'original')
            with mock.patch('env_config.get',return_value=None),mock.patch('shutil.which',return_value=None),mock.patch.object(server,'DATA',Path(directory)):
                with self.assertRaises(server.RequestError) as error:file_formats.image_content(path,server)
        self.assertEqual(error.exception.code,'format.heic_tool')

    def test_heic_converter_output_and_cleanup(self):
        with tempfile.TemporaryDirectory(dir=self.fixture.tmp.name) as directory:
            path=Path(directory)/'test.heic';path.write_bytes(b'original')
            def convert(args,**kwargs):
                Path(args[-1]).write_bytes(b'\x89PNG\r\n\x1a\nsynthetic')
                return mock.Mock(returncode=0)
            with mock.patch('env_config.get',return_value=__file__),mock.patch('subprocess.run',side_effect=convert):
                data,mime=file_formats.image_content(path,server)
            self.assertEqual(mime,'image/png');self.assertTrue(data.startswith(b'\x89PNG'))
            self.assertEqual(list(Path(directory).iterdir()),[path])

    def test_multi_image_heic_uses_declared_primary_not_first_output(self):
        with tempfile.TemporaryDirectory(dir=self.fixture.tmp.name) as directory:
            path=Path(directory)/'test.heic';path.write_bytes(b'original')
            def convert(args,**kwargs):
                target=Path(args[-1])
                target.with_name('image-1.png').write_bytes(b'\x89PNG\r\n\x1a\nfirst')
                target.with_name('image-2.png').write_bytes(b'\x89PNG\r\n\x1a\nprimary')
                return mock.Mock(returncode=0)
            with mock.patch('env_config.get',return_value=__file__),mock.patch('subprocess.run',side_effect=convert),mock.patch.object(file_formats,'primary_image_index',return_value=2):
                data,mime=file_formats.image_content(path,server)
            self.assertTrue(data.endswith(b'primary'))
