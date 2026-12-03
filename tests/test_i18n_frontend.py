"""Frontend text catalog (static/i18n.js) and writing-desk URL parsing (static/impact.js).

Uses node (if installed) to evaluate the catalog exactly as the browser does; otherwise those tests are skipped.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"
SCRIPTS = ["app.js", "workspace.js", "impact.js", "audio.js", "attendance.js", "photo.js", "upload_usage.js", "document.js", "document_report.js", "sheet_mapping.js"]
NODE = shutil.which("node")
GLOSSARY = {"label.stakeholders": "利害關係人", "label.inputs": "投入", "label.outputs": "產出", "label.impact": "衝擊",
            "label.observations": "觀察紀錄", "shell.activities": "活動", "shell.projects": "專案", "label.evidence": "上傳資料",
            "label.data": "SROI 資料", "label.review": "審核", "label.report": "報告", "label.overview": "總覽",
            "label.pending_review": "待審核", "label.excluded": "已排除", "label.questionnaire": "問卷"}
MAINLAND = ["數據", "保存", "設置", "視頻", "默認", "信息", "文件夾", "上傳文件", "用戶", "軟件", "鏈接", "質量"]


def run_node(code):
    return subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, timeout=30).stdout


CATALOG_JS = f"""
const vm=require('vm'),fs=require('fs');
const ctx={{localStorage:{{getItem:()=>null,setItem(){{}}}},document:{{documentElement:{{}},querySelectorAll:()=>[]}},console}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / 'i18n.js'))},'utf8')+';this.M=MESSAGES;',ctx);
"""


@unittest.skipUnless(NODE, "node is not installed")
class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.messages = json.loads(run_node(CATALOG_JS + "process.stdout.write(JSON.stringify(ctx.M));"))
        cls.sources = {name: (STATIC / name).read_text(encoding="utf-8") for name in SCRIPTS}
        cls.html = (STATIC / "index.html").read_text(encoding="utf-8")
        cls.catalog_text = (STATIC / "i18n.js").read_text(encoding="utf-8")

    def texts(self, entry):
        en, zh = entry
        return ([en["one"], en["other"]] if isinstance(en, dict) else [en]), zh

    def test_every_key_has_english_and_traditional_chinese(self):
        self.assertGreater(len(self.messages), 500)
        for key, entry in self.messages.items():
            self.assertEqual(len(entry), 2, key)
            english, chinese = self.texts(entry)
            for text in english + [chinese]:
                self.assertIsInstance(text, str, key)
                self.assertTrue(text.strip(), key)

    def test_no_duplicate_keys_in_source(self):
        keys = re.findall(r"^\s*'([^']+)':\s*\[", self.catalog_text, re.M)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(set(keys), set(self.messages))

    def test_placeholders_match(self):
        for key, entry in self.messages.items():
            english, chinese = self.texts(entry)
            wanted = set(re.findall(r"\{(\w+)\}", chinese))
            for text in english:
                self.assertEqual(set(re.findall(r"\{(\w+)\}", text)) - {"n"}, wanted - {"n"}, key)

    def test_every_referenced_key_exists(self):
        used = set()
        for name, text in self.sources.items():
            used |= set(re.findall(r"\bt\('([^']+)'", text))
        used |= set(re.findall(r'data-i18n(?:-aria|-title)?="([^"]+)"', self.html))
        missing = sorted(k for k in used if k not in self.messages and not k.endswith("."))
        self.assertEqual(missing, [])

    def test_no_unused_keys(self):
        # label.* keys are looked up dynamically by label(key); every other key must appear literally in the UI code.
        code = "\n".join(self.sources.values()) + self.html + self.catalog_text.split("const MESSAGES", 1)[1].split("\n};", 1)[1]
        unused = sorted(k for k in self.messages if not k.startswith("label.") and f"'{k}'" not in code and f'"{k}"' not in code)
        self.assertEqual(unused, [])

    def test_glossary_and_taiwan_wording(self):
        for key, word in GLOSSARY.items():
            self.assertEqual(self.messages[key][1], word, key)
        for key, entry in self.messages.items():
            for term in MAINLAND:
                self.assertNotIn(term, entry[1], f"{key}: {term}")

    def test_no_hard_coded_english_in_markup(self):
        # Text nodes between tags in template literals should be catalog lookups, not English words.
        pattern = re.compile(r">([A-Z][a-z]+(?: [a-z]+){1,})<")
        for name, text in self.sources.items():
            self.assertEqual(pattern.findall(text), [], name)

    def test_translate_with_params_plurals_and_language(self):
        out = run_node(CATALOG_JS + """
ctx.M['x.test']=[{one:'{n} record',other:'{n} records'},'{n} 筆紀錄'];
const r=[];r.push(vm.runInContext("t('x.test',{n:1})",ctx));vm.runInContext("uiLang='en'",ctx);
r.push(vm.runInContext("t('x.test',{n:1})",ctx),vm.runInContext("t('x.test',{n:3})",ctx),vm.runInContext("t('label.impact')",ctx),vm.runInContext("withLang('/api/activities/a/report?download=1')",ctx));
process.stdout.write(JSON.stringify(r));""")
        self.assertEqual(json.loads(out), ["1 筆紀錄", "1 record", "3 records", "Impact", "/api/activities/a/report?download=1&lang=en"])

    def test_stored_language_choice_is_read_safely(self):
        out = run_node(f"""
const vm=require('vm'),fs=require('fs'),src=fs.readFileSync({json.dumps(str(STATIC / 'i18n.js'))},'utf8')+';this.L=uiLang;';
const a={{localStorage:{{getItem:()=>'en'}},console}},b={{localStorage:{{getItem(){{throw new Error('blocked')}}}},console}};
vm.createContext(a);vm.runInContext(src,a);vm.createContext(b);vm.runInContext(src,b);process.stdout.write(a.L+' '+b.L);""")
        self.assertEqual(out, "en zh-TW")


@unittest.skipUnless(NODE, "node is not installed")
class DeskUrlTests(unittest.TestCase):
    def test_impact_hash_target(self):
        source = (STATIC / "impact.js").read_text(encoding="utf-8")
        function = re.search(r"function impactHashTarget\(.*?\n}\n", source, re.S).group(0)
        cases = ["#activity/act_1/impact/draft/rec_9", "#activity/act_1/impact/new", "#activity/act_1/impact",
                 "#activity/act_1/overview", "#project/prj_1", "#activity/act_1/impact/draft/"]
        out = run_node(f"{function}\nprocess.stdout.write(JSON.stringify({json.dumps(cases)}.map(h=>impactHashTarget(h))));")
        self.assertEqual(json.loads(out), [{"activityId": "act_1", "key": "rec_9"}, {"activityId": "act_1", "key": "new"}, None, None, None, None])

    def test_desk_routes_and_guard_are_wired(self):
        source = (STATIC / "impact.js").read_text(encoding="utf-8")
        self.assertIn("window.removeEventListener('hashchange',route)", source)
        self.assertIn("data-impact-row", source)
        self.assertNotIn('data-impact="open"', source)  # rows open drafts; no separate Open draft button


if __name__ == "__main__":
    unittest.main()
