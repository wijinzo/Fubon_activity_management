"""PowerPoint, Word and Excel downloads: valid zipped XML holding the slide table and the records."""
import io
import unittest
import zipfile
from xml.etree import ElementTree as ET

try:
    from tests import test_app
except ImportError:  # unittest discover -s tests
    import test_app


class OfficeExportTests(test_app.AppTests):
    """Runs only the tests below, reusing AppTests' temporary database and request helper."""

    def setUp(self):
        super().setUp()
        self.aid = self.new_activity()
        for fields in ({"participant_group": "國小學生", "participant_count": 45, "session_count": 2},
                       {"participant_group": "國中學生", "participant_count": 38}):
            r = self.call(f"/api/activities/{self.aid}/records", "POST", self.record(category="outputs", fields=fields))["json"]
        for record in r["records"]:
            self.call(f"/api/records/{record['id']}/confirm", "POST")

    def download(self, kind):
        response = self.call(f"/api/activities/{self.aid}/export?format={kind}")
        self.assertEqual(response["status"], "200 OK")
        archive = zipfile.ZipFile(io.BytesIO(response["body"]))
        for name in archive.namelist():
            if name.endswith((".xml", ".rels")):
                ET.fromstring(archive.read(name))  # every part is well-formed XML
        return archive, dict(response["headers"])

    def text(self, archive, prefix):
        return "".join(archive.read(n).decode() for n in archive.namelist() if n.startswith(prefix))

    def test_powerpoint_has_one_slide_with_the_four_columns(self):
        archive, headers = self.download("pptx")
        self.assertIn("presentationml", headers["Content-Type"])
        self.assertIn("filename*=UTF-8''", headers["Content-Disposition"])
        slide = archive.read("ppt/slides/slide1.xml").decode()
        for heading in ("利害關係人", "投入", "產出", "衝擊"):
            self.assertIn(heading, slide)
        self.assertIn("83人次", slide)

    def test_word_report_and_excel_workbook(self):
        archive, _ = self.download("docx")
        self.assertIn("83人次", self.text(archive, "word/document.xml"))
        archive, _ = self.download("xlsx")
        workbook = archive.read("xl/workbook.xml").decode()
        for sheet in ("簡報表", "利害關係人", "投入", "產出", "衝擊", "觀察紀錄"):
            self.assertIn(f'name="{sheet}"', workbook)
        outputs = archive.read("xl/worksheets/sheet4.xml").decode()
        self.assertIn("<v>45</v>", outputs)
        self.assertIn("已確認", outputs)

    def test_unknown_format_is_refused(self):
        self.assertNotEqual(self.call(f"/api/activities/{self.aid}/export?format=pdf")["status"], "200 OK")


# Do not re-run every inherited AppTests test under this class.
for name in [n for n in dir(test_app.AppTests) if n.startswith("test_")]:
    if name not in OfficeExportTests.__dict__:
        setattr(OfficeExportTests, name, None)
