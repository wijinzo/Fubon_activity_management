"""Synthetic vector PDFs and mocked vision calls; Poppler integration when installed."""
import base64
import copy
import json
import shutil
import unittest
from unittest import mock

import attendance
import attendance_pdf
import impact_ai
import server
import test_attendance
from test_attendance import table


def make_pdf(labels):
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'', b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    kids = []
    for label in labels:
        number = len(objects) + 1
        kids.append(f'{number} 0 R')
        stream = f'BT /F1 24 Tf 50 740 Td ({label}) Tj ET\n50 550 500 120 re S\n50 610 m 550 610 l S\n280 550 m 280 670 l S'.encode()
        objects += [f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {number+1} 0 R >>'.encode(),
                    b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    objects[1] = f'<< /Type /Pages /Count {len(labels)} /Kids [{" ".join(kids)}] >>'.encode()
    result = b'%PDF-1.4\n';offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(result));result += f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
    start = len(result)
    result += f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode()
    result += b''.join(f'{n:010d} 00000 n \n'.encode() for n in offsets[1:])
    return result + f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF'.encode()


class PdfTests(unittest.TestCase):
    def setUp(self):
        self.helper = test_attendance.AttendanceTests();self.helper.setUp()
        self.call,self.aid = self.helper.call,self.helper.aid
        uploaded = self.call(f'/api/activities/{self.aid}/files','POST',{'name':'sign-in.pdf','purpose':'attendance',
            'content':base64.b64encode(make_pdf(['Page one','Page two'])).decode()})['json']['files']
        self.file = next(f for f in uploaded if f['name'] == 'sign-in.pdf')
        self.url = f"/api/files/{self.file['id']}"

    def tearDown(self):
        self.helper.tearDown()

    def process(self):
        return self.call(self.url+'/process','POST',{'revision':1,'consent':True})

    def test_merges_sessions_retains_pages_and_does_not_merge_people(self):
        first, second = table(),table()
        second['sessions'] = [{'label':'Other date','date':'2026-08-06'}]
        for row in second['rows']:row['cells'] = row['cells'][:1]
        merged = attendance.merge_pages([(1,first),(2,second)],server)
        self.assertEqual(len(merged['sessions']),3)
        self.assertEqual(len(merged['rows']),4)
        self.assertEqual(merged['rows'][2]['cells'][2]['page'],2)
        self.assertEqual(merged['rows'][0]['cells'][2]['state'],'not_applicable')
        self.assertIsNone(attendance.summary(merged)['unique_participants'])

    def test_pdf_api_multiple_pages_atomic_failure_and_exact_duplicate_skip(self):
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(attendance_pdf,'page_count',return_value=3),\
             mock.patch.object(attendance_pdf,'render',side_effect=[b'page A',b'page B',b'page A']),\
             mock.patch.object(impact_ai,'call_model',side_effect=[(table(),{},'fake'),(table(),{},'fake')]) as model:
            response = self.process()
        self.assertTrue(response['status'].startswith('200'),response)
        prep = next(f for f in response['json']['activity']['files'] if f['id']==self.file['id'])['preparation']
        self.assertEqual(model.call_count,2)
        self.assertEqual(prep['payload']['attendance_extraction']['duplicate_pages'],[{'page':3,'duplicate_of':1}])
        self.assertEqual(len(prep['payload']['attendance_table']['rows']),4)
        self.assertEqual(prep['review_status'],'pending_review')
        self.assertEqual(prep['payload']['attendance_table']['rows'][2]['cells'][0]['page'],2)
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(attendance_pdf,'page_count',return_value=2),\
             mock.patch.object(attendance_pdf,'render',side_effect=[b'one',b'two']),\
             mock.patch.object(impact_ai,'call_model',side_effect=[(table(),{},'fake'),impact_ai.AIError('ai.err.unreadable',502)]):
            failure=self.call(self.url+'/process','POST',{'revision':2,'consent':True,'overwrite':True})
        self.assertTrue(failure['status'].startswith('502'))
        self.assertEqual(self.call(self.url+'/preparation')['json']['preparation']['revision'],2)

    def test_skipped_no_table_page_is_disclosed(self):
        with mock.patch('env_config.enabled',return_value=True),mock.patch.object(attendance_pdf,'page_count',return_value=2),\
             mock.patch.object(attendance_pdf,'render',side_effect=[b'blank',b'table']),\
             mock.patch.object(impact_ai,'call_model',side_effect=[({'sessions':[],'rows':[]},{},'fake'),(table(),{},'fake')]):
            result=self.process()
        prep = next(f for f in result['json']['activity']['files'] if f['id']==self.file['id'])['preparation']
        self.assertEqual(prep['payload']['attendance_extraction']['skipped_pages'],[1])

    @unittest.skipUnless(shutil.which('pdfinfo') and shutil.which('pdftoppm'),'Poppler not installed')
    def test_real_pdf_render_preview_and_page_limits(self):
        with server.connect() as db:
            self.assertEqual(attendance.pdf_preview(db,self.file['id'],None,server),{'page_count':2})
            content,mime,_=attendance.pdf_preview(db,self.file['id'],2,server)
            self.assertTrue(content.startswith(b'\x89PNG'))
            self.assertEqual(mime,'image/png')
            with self.assertRaises(server.RequestError):attendance.pdf_preview(db,self.file['id'],3,server)
        path=server.DATA/'too-many.pdf';path.write_bytes(make_pdf(['page']*11))
        with self.assertRaises(server.RequestError):attendance_pdf.page_count(path,server)
        path.write_bytes(b'broken pdf')
        with self.assertRaises(server.RequestError):attendance_pdf.page_count(path,server)

    def test_missing_tools_and_encrypted_pdf_are_clear_errors(self):
        with mock.patch('env_config.get',return_value=None),mock.patch('shutil.which',return_value=None):
            with self.assertRaises(server.RequestError):attendance_pdf.page_count(server.DATA/'x.pdf',server)
        with mock.patch.object(attendance_pdf,'_tool',return_value='tool'),\
             mock.patch.object(attendance_pdf,'_run',return_value=b'Pages: 2\nEncrypted: yes\n'):
            with self.assertRaises(server.RequestError):attendance_pdf.page_count(server.DATA/'x.pdf',server)

    def test_local_tool_paths_work_without_inherited_path(self):
        tool = server.DATA / 'pdfinfo.exe'
        tool.write_bytes(b'test executable path only')
        (server.DATA / 'tool_paths.json').write_text(json.dumps({'pdfinfo':str(tool)}),encoding='utf-8-sig')
        with mock.patch('env_config.get',return_value=None),mock.patch('shutil.which',return_value=None):
            self.assertEqual(attendance_pdf._tool('pdfinfo',server),str(tool))
