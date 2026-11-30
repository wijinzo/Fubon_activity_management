"""Worksheets without template headers: the model may suggest the structure, the program reads and checks values."""
import base64
from pathlib import Path
import unittest
from unittest.mock import patch

import impact_ai
import server
import sheet_mapping

try:
    from tests import test_app
    from tests.test_survey import make_xlsx
except ImportError:  # unittest discover -s tests
    import test_app
    from test_survey import make_xlsx

# Synthetic sheet: same meaning as the outputs template, different wording, plus a names column.
HEADER = ["場次", "日期", "參加人數", "服務對象", "學校", "帶隊老師"]
ROWS = [["電影營 Day1", "2026/10/24", 30, "高中生", "甲高中", "王小明"],
        ["電影營 Day2", "2026/10/25", 28, "高中生", "甲高中", "李大華"],
        ["電影營 Day3", "2026/10/26", 25, "國中生", "乙國中", "陳美玲"],
        ["電影營 Day4", "2026/10/27", 31, "國中生", "乙國中", "林志強"],
        ["電影營 Day5", "2026/10/28", 27, "家長", "丙社區", "張文華"]]
MAPPING = {"0": "activity_name", "1": "activity_date", "2": "participant_count", "3": "participant_group", "4": "organization_name"}


class PreviewTests(unittest.TestCase):
    def test_names_and_contacts_are_masked_but_headers_and_numbers_remain(self):
        rows = [(1, dict(enumerate(HEADER + ["電話"])))] + [(i, dict(enumerate(r + ["0912-345-678"]))) for i, r in enumerate(ROWS, 2)]
        text = sheet_mapping.masked_preview("產出", rows, impact_ai.Masker())
        self.assertNotIn("王小明", text)
        self.assertNotIn("0912", text)
        self.assertIn("參加人數", text)
        self.assertIn("C: 30", text)
        self.assertIn("[姓名]", text)
        self.assertIn("C：5 格有值，數字 100%（整數，25–31）", text)

    def test_check_drops_a_count_column_holding_text(self):
        rows = [(1, dict(enumerate(HEADER)))] + [(i, dict(enumerate(r))) for i, r in enumerate(ROWS, 2)]
        result = sheet_mapping.check(rows, "outputs", 1, {3: "participant_count", 4: "organization_name"})
        self.assertEqual([(c["letter"], c["status"]) for c in result["columns"]], [("D", "dropped"), ("E", "ok")])
        self.assertEqual(result["usable"], {4: "organization_name"})
        with self.assertRaises(ValueError):
            sheet_mapping.check(rows, "outputs", 1, {2: "participant_count", 3: "participant_count"})


class GuessTests(unittest.TestCase):
    @staticmethod
    def rows(header, data):
        return [(1, dict(enumerate(header))), *[(i, dict(enumerate(row))) for i, row in enumerate(data, 2)]]

    def test_generic_headers_summaries_and_schedules_remain_unclassified(self):
        cases = [
            ('活動總表', ['項目', '數值', '計算口徑'], [['實到人數', 28, '依出席狀態計算'], ['活動時數', 2, '單場']]),
            ('執行流程', ['時段', '工作項目', '負責人', '執行重點'], [['19:00–19:10', '報到', '工作人員', '引導入座']]),
            ('其他表', ['項目', '數量'], [['工作安排', 2]]),
            ('人員名單', ['姓名', '單位', '人數'], [['合成人名', '甲單位', 1]]),
            ('人力表', ['工作人數', '備註'], [[2, '尚未說明角色與工時']]),
        ]
        for name, header, data in cases:
            with self.subTest(name=name):
                self.assertIsNone(sheet_mapping.guess_mapping(self.rows(header, data), name))

    def test_financial_quantities_are_supported_without_treating_money_as_quantity(self):
        rows = self.rows(['品項', '數量', '預算單價', '實際支出'], [['桌遊租借', 5, 100, 500]])
        self.assertEqual(sheet_mapping.guess_mapping(rows, '收支報表')['columns'], {'0': 'resource_item', '1': 'resource_quantity'})
        money_only = self.rows(['項目', '預算金額', '實際支出'], [['活動費', 100, 80]])
        self.assertIsNone(sheet_mapping.guess_mapping(money_only, '收支報表'))

    def test_materials_and_personnel_still_have_meaningful_suggestions(self):
        cases = [
            ('物資清單', ['項目', '數量'], [['桌牌', 5]], 'resources'),
            ('一般資料', ['品項', '數量'], [['桌牌', 5]], 'resources'),
            ('一般資料', ['物資名稱'], [['桌牌']], 'resources'),
            ('人力投入', ['職稱', '人數', '工時'], [['帶領者', 5, 2]], 'personnel'),
            ('人力投入', ['總人時'], [[10]], 'personnel'),
            ('活動產出', ['參加人數'], [[28]], 'outputs'),
        ]
        for name, header, data, kind in cases:
            with self.subTest(name=name, header=header):
                self.assertEqual(sheet_mapping.guess_mapping(self.rows(header, data), name)['kind'], kind)

    def test_invalid_or_empty_numeric_cells_cannot_establish_a_kind(self):
        for header, data in [(['參加人數'], [['未提供']]), (['參加人數'], [['']]),
                             (['品項', '數量'], [['桌牌', '待確認']])]:
            with self.subTest(header=header, data=data):
                self.assertIsNone(sheet_mapping.guess_mapping(self.rows(header, data)))

    def test_common_wording_gives_a_starting_suggestion(self):
        rows = [(1, {0: "活動報表"}), (2, dict(enumerate(HEADER)))] + [(i, dict(enumerate(r))) for i, r in enumerate(ROWS, 3)]
        guess = sheet_mapping.guess_mapping(rows)
        self.assertEqual((guess["kind"], guess["header_row"]), ("outputs", 2))
        self.assertEqual(guess["columns"], {"0": "activity_name", "1": "activity_date", "2": "participant_count",
                                            "3": "participant_group", "4": "organization_name"})

    def test_a_names_column_alone_is_not_enough(self):
        rows = [(1, {0: "姓名", 1: "備註"})] + [(i, {0: f"人{i}", 1: "x"}) for i in range(2, 8)]
        self.assertIsNone(sheet_mapping.guess_mapping(rows))


class SheetMappingFlowTests(test_app.AppTests):
    def setUp(self):
        super().setUp()
        self.aid = self.new_activity()

    def upload(self, sheets=None, name="data.xlsx", content=None, **extra):
        if content is None:
            path = Path(self.tmp.name) / "source.xlsx"
            make_xlsx(path, sheets or {"場次統計": [HEADER] + ROWS})
            content = path.read_bytes()
        activity = self.call(f"/api/activities/{self.aid}/files", "POST",
                             {"name": name, "content": base64.b64encode(content).decode(), "purpose": "excel", **extra})["json"]
        return activity, activity["files"][0]

    def mapping(self, fid, **body):
        return self.call(f"/api/files/{fid}/sheet-mapping", "POST",
                         {"sheet_name": "場次統計", "kind": "outputs", "header_row": 1, "columns": MAPPING, **body})

    def test_unrecognized_sheet_waits_then_imports_and_is_remembered(self):
        activity, file = self.upload()
        self.assertEqual(file["status"], "needs_mapping")
        self.assertEqual(file["sheet_mapping"], {"pending": 1, "imported": 0})
        self.assertEqual(activity["records"], [])
        state = self.call(f"/api/files/{file['id']}/sheet-mapping")["json"]
        self.assertEqual((state["sheets"][0]["name"], state["sheets"][0]["guess_header_row"]), ("場次統計", 1))

        result = self.mapping(file["id"])["json"]
        outputs = [r for r in result["activity"]["records"] if r["category"] == "outputs"]
        self.assertEqual(sorted(r["fields"]["participant_count"] for r in outputs), [25, 27, 28, 30, 31])
        self.assertEqual(outputs[0]["source"]["sheet_mapping"], "manual")
        self.assertEqual(outputs[0]["source"]["activity_date"], "2026-10-24")
        self.assertTrue(all(r["review_status"] == "pending_review" for r in result["activity"]["records"]))
        self.assertTrue(result["remembered"])
        self.assertTrue(self.mapping(file["id"])["status"].startswith("409"))  # undo first

        # The same layout uploaded again is imported automatically, still pending review.
        changed = [list(row) for row in ROWS]
        changed[0][2] += 1
        activity, second = self.upload(sheets={'場次統計': [HEADER] + changed})
        self.assertEqual(second["status"], "needs_review")
        self.assertIn("excel.warn.remembered_mapping", [i["code"] for i in second["warning_items"]])
        self.assertEqual(sum(r["source"].get("file_id") == second["id"] for r in activity["records"] if r["category"] == "outputs"), 5)

    def test_undo_removes_unconfirmed_records_only(self):
        _, file = self.upload()
        activity = self.mapping(file["id"])["json"]["activity"]
        record = next(r for r in activity["records"] if r["category"] == "outputs")
        self.call(f"/api/records/{record['id']}/confirm", "POST")
        undo = lambda: self.call(f"/api/files/{file['id']}/sheet-mapping/undo", "POST", {"sheet_name": "場次統計"})
        self.assertTrue(undo()["status"].startswith("409"))
        self.call(f"/api/records/{record['id']}/reopen", "POST")
        state = undo()["json"]
        self.assertEqual((state["sheets"][0]["status"], state["sheets"][0]["records"]), ("pending", 0))

    def test_rows_excluded_in_workbook_view_are_left_out(self):
        _, file = self.upload()
        with server.connect() as db:
            db.execute("INSERT INTO sheet_row_decisions VALUES (?,?,?,?,?,?,?)", (file["id"], "場次統計", 3, "exclude", "測試資料", "", "now"))
        check = self.call(f"/api/files/{file['id']}/sheet-mapping/check", "POST",
                          {"sheet_name": "場次統計", "kind": "outputs", "header_row": 1, "columns": MAPPING})["json"]
        self.assertEqual((check["rows"], check["excluded"]), (4, 1))
        outputs = [r for r in self.mapping(file["id"])["json"]["activity"]["records"] if r["category"] == "outputs"]
        self.assertEqual(sorted(r["source"]["row_number"] for r in outputs), [2, 4, 5, 6])

    def test_consent_at_upload_lets_the_model_read_without_a_second_question(self):
        _, file = self.upload(ai_assist=True)
        state = self.call(f"/api/files/{file['id']}/sheet-mapping")["json"]
        self.assertTrue(state["sheets"][0]["ai_consent"])
        self.assertEqual(state["sheets"][0]["guess"]["kind"], "outputs")
        fake = lambda messages, schema, timeout=None: ({"sheets": [{"sheet": "場次統計", "kind": "outputs", "header_row": 1, "reason": "",
                                                                   "columns": [{"column": "C", "target": "participant_count", "reason": ""}]}]}, {}, "m")
        with patch.object(impact_ai, "call_model", fake):
            r = self.call(f"/api/files/{file['id']}/sheet-mapping/propose", "POST", {"sheets": ["場次統計"]})
        self.assertEqual(r["status"], "200 OK")
        _, other = self.upload(sheets={'場次統計': [HEADER] + ROWS + [['新增場次', '2026/10/29', 20, '學生', '甲高中', '合成人名']]})  # a different file, without consent
        self.assertTrue(self.call(f"/api/files/{other['id']}/sheet-mapping/propose", "POST", {"sheets": ["場次統計"]})["status"].startswith("400"))

    def test_skip_a_sheet(self):
        _, file = self.upload()
        r = self.call(f"/api/files/{file['id']}/sheet-mapping/skip", "POST", {"sheet_name": "場次統計"})["json"]
        self.assertEqual(r["sheets"][0]["status"], "skipped")
        self.assertEqual(r["activity"]["files"][0]["status"], "no_records")
        self.assertEqual(r["activity"]["files"][0]["sheet_mapping"]["pending"], 0)
        r = self.call(f"/api/files/{file['id']}/sheet-mapping/skip", "POST", {"sheet_name": "場次統計", "skip": False})["json"]
        self.assertEqual(r["sheets"][0]["status"], "pending")

    def test_summary_waits_and_model_receives_rows_and_can_abstain(self):
        _, file = self.upload(sheets={'活動總表': [['項目', '數值', '計算口徑'], ['實到人數', 28, '依出席狀態計算']]})
        url = f"/api/files/{file['id']}/sheet-mapping"
        state = self.call(url)['json']
        self.assertIsNone(state['sheets'][0]['guess'])
        sent = []
        def fake(messages, schema, timeout=None):
            sent.extend(messages)
            return {'sheets': [{'sheet': '活動總表', 'kind': 'other', 'header_row': 1, 'columns': [],
                               'reason': '每列是一個摘要指標，不是物資投入明細。'}]}, {}, 'synthetic-model'
        with patch.object(impact_ai, 'call_model', fake):
            response = self.call(url + '/propose', 'POST', {'sheets': ['活動總表'], 'confirm_send': True})
        self.assertEqual(response['status'], '200 OK', response)
        self.assertIn('一列實際代表什麼', sent[0]['content'])
        self.assertIn('工作項目不是物資品項', sent[0]['content'])
        self.assertIn('第 2 列', sent[1]['content'])
        self.assertIn('B: 28', sent[1]['content'])
        self.assertEqual(response['json']['sheets'][0]['proposal']['kind'], 'other')
        self.assertEqual(response['json']['sheets'][0]['records'], 0)
        self.assertEqual(self.call(f'/api/activities/{self.aid}')['json']['records'], [])
        self.assertEqual(self.call(f'/api/files/{file["id"]}')['status'], '200 OK')

    def test_wrong_summary_proposal_cannot_be_imported_even_when_numbers_parse(self):
        table = [['項目', '數值', '計算口徑'], ['活動時數', 2, '學習時數'],
                 ['報名筆數', 35, '含取消'], ['出席人數', 28, '依出席狀態'], ['預算', 3610, '金額']]
        _, file = self.upload(sheets={'活動總表': table})
        url = f"/api/files/{file['id']}/sheet-mapping"
        # Reproduce the wrong AI answer from the screenshot; numerical validation alone would pass.
        fake = lambda *args, **kwargs: ({'sheets': [{'sheet': '活動總表', 'kind': 'outputs', 'header_row': 1,
            'columns': [{'column': 'A', 'target': 'evaluation_method', 'reason': ''},
                        {'column': 'B', 'target': 'activity_duration_hours', 'reason': ''}], 'reason': '有活動時數'}]}, {}, 'synthetic-model')
        with patch.object(impact_ai, 'call_model', fake):
            state = self.call(url + '/propose', 'POST', {'sheets': ['活動總表'], 'confirm_send': True})['json']
        self.assertEqual(state['sheets'][0]['proposal']['kind'], 'other')
        self.assertEqual(state['sheets'][0]['proposal']['blocked_reason'], 'map.summary_layout')
        mapping = {'sheet_name': '活動總表', 'kind': 'outputs', 'header_row': 1,
                   'columns': {'0': 'evaluation_method', '1': 'activity_duration_hours'}}
        check = self.call(url + '/check', 'POST', mapping)['json']
        self.assertFalse(check['ready'])
        denied = self.call(url, 'POST', mapping)
        self.assertTrue(denied['status'].startswith('400'))
        self.assertEqual(denied['json']['code'], 'map.summary_layout')
        self.assertEqual(self.call(f'/api/activities/{self.aid}')['json']['records'], [])
        # A saved wrong answer is withheld on a later GET without another model call.
        again = self.call(url)['json']['sheets'][0]['proposal']
        self.assertEqual(again['kind'], 'other')

    def test_summary_cannot_reuse_an_old_wrong_mapping_memory(self):
        rows = [(1, {0: '項目', 1: '數值'}), (2, {0: '出席人數', 1: 28}), (3, {0: '預算', 1: 3610})]
        with server.connect() as db:
            self.assertTrue(sheet_mapping.remember(db, rows, 1, 'resources', {0: 'resource_item', 1: 'resource_quantity'}, server.now()))
        activity, file = self.upload(sheets={'活動總表': [['項目', '數值'], ['出席人數', 28], ['預算', 3610]]})
        self.assertEqual(file['status'], 'needs_mapping')
        self.assertEqual(activity['records'], [])

    def test_model_reusing_one_column_for_multiple_fields_is_withheld(self):
        _, file = self.upload()
        fake = lambda *args, **kwargs: ({'sheets': [{'sheet': '場次統計', 'kind': 'outputs', 'header_row': 1,
            'columns': [{'column': 'C', 'target': 'participant_count', 'reason': ''},
                        {'column': 'C', 'target': 'activity_duration_hours', 'reason': ''}], 'reason': ''}]}, {}, 'synthetic-model')
        with patch.object(impact_ai, 'call_model', fake):
            response = self.call(f"/api/files/{file['id']}/sheet-mapping/propose", 'POST', {'sheets': ['場次統計'], 'confirm_send': True})
        proposal = response['json']['sheets'][0]['proposal']
        self.assertEqual((proposal['kind'], proposal['columns']), ('other', {}))

    def test_unreadable_cells_are_listed_by_row(self):
        rows = [(1, dict(enumerate(HEADER)))] + [(i, dict(enumerate(r))) for i, r in enumerate(ROWS, 2)]
        rows[3][1][2] = "約25"
        result = sheet_mapping.check(rows, "outputs", 1, {2: "participant_count", 3: "participant_group"})
        self.assertEqual(result["columns"][0]["bad_rows"], [4])

    def test_nothing_usable_is_refused(self):
        _, file = self.upload()
        r = self.mapping(file["id"], columns={"3": "participant_count"})  # text in a count column → dropped
        self.assertTrue(r["status"].startswith("400"))

    def test_csv_table(self):
        content = ("\n".join(",".join(map(str, row)) for row in [HEADER] + ROWS)).encode("utf-8-sig")
        _, file = self.upload(name="data.csv", content=content)
        self.assertEqual(file["status"], "needs_mapping")
        sheet = self.call(f"/api/files/{file['id']}/sheet-mapping")["json"]["sheets"][0]["name"]
        result = self.call(f"/api/files/{file['id']}/sheet-mapping", "POST",
                           {"sheet_name": sheet, "kind": "outputs", "header_row": 1, "columns": MAPPING})["json"]
        self.assertEqual(result["records"], 10)  # 5 outputs + 5 stakeholders

    def test_model_suggestion_is_masked_checked_and_needs_consent(self):
        _, file = self.upload()
        url = f"/api/files/{file['id']}/sheet-mapping/propose"
        self.assertTrue(self.call(url, "POST", {"sheets": ["場次統計"]})["status"].startswith("400"))
        sent = {}

        def fake(messages, schema, timeout=None):
            sent["text"] = messages[1]["content"]
            return ({"sheets": [{"sheet": "場次統計", "kind": "outputs", "header_row": 1, "reason": "有參加人數與服務對象",
                                 "columns": [{"column": "C", "target": "participant_count", "reason": "參加人數"},
                                             {"column": "D", "target": "participant_group", "reason": "服務對象"},
                                             {"column": "E", "target": "participant_count", "reason": "重複"},
                                             {"column": "F", "target": "people_names", "reason": "不屬於產出"}]}]},
                    {}, "test-model")
        with patch.object(impact_ai, "call_model", fake):
            state = self.call(url, "POST", {"sheets": ["場次統計"], "confirm_send": True})["json"]
        self.assertNotIn("王小明", sent["text"])
        proposal = state["sheets"][0]["proposal"]
        # A field is used once, and a target the kind does not have becomes "ignore".
        self.assertEqual(proposal["columns"], {"2": "participant_count", "3": "participant_group", "4": "ignore", "5": "ignore"})
        self.assertTrue(proposal["check"]["ready"])
        self.assertEqual(state["sheets"][0]["records"], 0)  # nothing imported until a person confirms

    def test_stakeholder_and_outcome_mapping_preserve_original_and_pending_status(self):
        _, file = self.upload({'關係名單': [['對象群體', '相關單位', '參與角色'], ['高中生', '合成學校', '參與者']],
                               '成效整理': [['觀察方式', '觀察原文'], ['訪談', '參與者表示更願意交流']]})
        fid = file['id']
        for name, kind, columns, expected in [
            ('關係名單', 'stakeholders', {'0':'participant_group','1':'organization_name','2':'personnel_role'}, '高中生'),
            ('成效整理', 'impact', {'0':'evaluation_method','1':'evaluation_notes'}, '參與者表示更願意交流'),
        ]:
            body = {'sheet_name':name, 'kind':kind, 'header_row':1, 'columns':columns}
            preview = self.call(f'/api/files/{fid}/sheet-mapping/check','POST',body)['json']
            self.assertTrue(preview['ready'], preview)
            self.assertEqual(preview['record_count'], 1)
            result = self.call(f'/api/files/{fid}/sheet-mapping','POST',body)['json']
            records = [r for r in result['activity']['records'] if r['category']==kind]
            self.assertEqual(len(records), 1)
            record = records[0]
            self.assertEqual(record['review_status'], 'pending_review')
            self.assertIn(expected, str(record['fields']))
            self.assertEqual(record['source']['sheet_name'], name)
            self.assertEqual(record['source']['row_number'], 2)
            self.assertEqual(record['source']['sheet_mapping'], 'manual')
        with self.assertRaises(ValueError):
            sheet_mapping.check([(1,{0:'狀態'}),(2,{0:'出席'})], 'impact',1,{0:'attendance_status'})
        # Evaluation methods alone cannot become an outcome.
        self.assertFalse(sheet_mapping.check([(1,{0:'方式'}),(2,{0:'問卷'})], 'impact',1,{0:'evaluation_method'})['ready'])
        self.assertFalse(sheet_mapping.check([(1,{0:'結果',1:'方式'}),(2,{1:'問卷'})], 'impact',1,{0:'evaluation_notes',1:'evaluation_method'})['ready'])

    def test_attendance_blank_requires_confirmation_and_memory_never_reuses_row_decisions(self):
        sheets={'出席明細': [['場次別','狀態','群體'], ['合成場次','出席','學生'], ['合成場次','','學生'],
                         ['合成場次','缺席','學生'], ['合成場次','取消','學生']]}
        _, file=self.upload(sheets)
        fid=file['id'];url=f'/api/files/{fid}/sheet-mapping'
        body={'sheet_name':'出席明細','kind':'attendance','header_row':1,
              'columns':{'0':'activity_name','1':'attendance_status','2':'participant_group'}}
        check=self.call(url+'/check','POST',body)['json']
        self.assertFalse(check['ready']);self.assertEqual(check['unknown_rows'],[{'row':3,'value':''}])
        self.assertTrue(self.call(url,'POST',body)['status'].startswith('400'))
        body['attendance_states']={'3':'present'}
        check=self.call(url+'/check','POST',body)['json']
        self.assertTrue(check['ready']);self.assertEqual(check['record_count'],1)
        self.assertEqual(check['record_preview'][0]['fields']['participant_count'],2)
        result=self.call(url,'POST',body)['json']
        self.assertEqual(result['records'],1)
        record=result['activity']['records'][0]
        self.assertEqual(record['category'],'outputs')
        self.assertEqual(record['fields']['participant_count'],2)
        self.assertEqual(record['source']['attendance_rows'],{'present':[2,3],'absent':[4],'exclude':[5]})
        self.assertEqual(record['review_status'],'pending_review')
        sheets['出席明細'][1][0]='另一場合成活動'
        again, second=self.upload(sheets)
        self.assertFalse(any(r['source'].get('file_id')==second['id'] for r in again['records']))
        self.assertEqual(second['sheet_mapping']['pending'],1)

    def test_attendance_all_absent_remains_zero_and_all_blank_can_be_reviewed(self):
        rows=[(1,{0:'狀態'}),(2,{0:'缺席'})]
        records=sheet_mapping.typed_records(rows,'attendance',1,{0:'attendance_status'},
                    {'file_id':'synthetic'},'出席')
        self.assertEqual(records[0]['fields']['participant_count'],0)
        blank=[(1,{0:'狀態',1:'群體'}),(2,{1:'學生'})]
        checked=sheet_mapping.check(blank,'attendance',1,{0:'attendance_status'}, {'2':'present'})
        self.assertTrue(checked['ready'])
        self.assertFalse(sheet_mapping.check(blank,'attendance',1,{0:'attendance_status'})['ready'])
        with self.assertRaises(ValueError):
            sheet_mapping.check(rows,'attendance',1,{0:'attendance_status'}, {'999':'present'})

    def test_survey_route_keeps_same_file_and_other_sheets_pending(self):
        _, file=self.upload({'回覆整理':[['題目甲','題目乙'],['很好','希望再參加']], '其他':[['代碼','內容'],['A','原文']]})
        fid=file['id'];url=f'/api/files/{fid}/sheet-mapping'
        result=self.call(url+'/route','POST',{'sheet_name':'回覆整理','kind':'survey'})['json']
        self.assertEqual(len(result['activity']['files']),1)
        self.assertEqual(result['activity']['files'][0]['id'],fid)
        self.assertEqual(result['activity']['records'],[])
        entries={s['sheet_name']:s for s in result['activity']['files'][0]['worksheets']}
        self.assertEqual(entries['回覆整理']['status'],'needs_setup')
        self.assertEqual(entries['其他']['status'],'needs_mapping')
        setup=self.call(f'/api/files/{fid}/survey')['json']
        self.assertIn('回覆整理',[s['name'] for s in setup['sheets']])

    def test_budget_item_quantities_import_without_money_or_total_becoming_quantity(self):
        _,file=self.upload({'收支報表':[['合成收支報表'],['2026/12/03'],[],
            ['項目','數量','預算單價（元）','預算金額（元）','模擬支出單價（元）','模擬支出（元）','備註'],
            ['桌遊借用及耗材',1,1500,1500,1300,1300,'器材維護'],['活動文具',5,80,400,65,325,'每桌一組'],
            ['合計',1900,1625]]})
        state=self.call(f"/api/files/{file['id']}/sheet-mapping")['json']['sheets'][0]
        self.assertEqual(state['guess']['kind'],'resources')
        self.assertEqual(state['guess']['header_row'],4)
        with server.connect() as db:
            import json
            db.execute("UPDATE sheet_mappings SET payload_json=? WHERE file_id=?", (json.dumps({'proposal':{'kind':'other','columns':{},'reason':'舊判讀'}}), file['id']))
        old=self.call(f"/api/files/{file['id']}/sheet-mapping")['json']['sheets'][0]
        self.assertEqual(old['proposal']['kind'],'other')
        self.assertEqual(old['guess']['kind'],'resources')
        checked=self.call(f"/api/files/{file['id']}/sheet-mapping/check",'POST',{
            'sheet_name':'收支報表','kind':'resources','header_row':4,
            'columns':{'0':'resource_item','1':'resource_quantity','6':'notes'}})['json']
        self.assertEqual(checked['record_count'],2)
        self.assertEqual(checked['skipped_rows'],[7])

        result=self.call(f"/api/files/{file['id']}/sheet-mapping",'POST',{
            'sheet_name':'收支報表','kind':'resources','header_row':4,
            'columns':{'0':'resource_item','1':'resource_quantity','6':'notes'}})['json']
        records=result['activity']['records']
        self.assertEqual(len(records),2)
        self.assertEqual([r['fields']['resource_quantity'] for r in records],[1,5])
        self.assertTrue(all(r['category']=='inputs' for r in records))
        self.assertEqual(records[0]['source']['original_values']['3'],1500)

    def test_missing_attendance_column_is_not_a_list_of_blank_attendance_values(self):
        rows=[(5,{0:'姓名',1:'報名狀態'}),(6,{0:'合成人名',1:'正取'}),(7,{0:'另一人名',1:'候補'})]
        checked=sheet_mapping.check(rows,'attendance',5,{})
        self.assertFalse(checked['ready'])
        self.assertEqual(checked['blocked_reason'],'map.attendance_column_missing')
        self.assertEqual(checked['unknown_rows'],[])
        checked=sheet_mapping.check(rows,'attendance',5,{1:'attendance_status'})
        self.assertEqual(checked['blocked_reason'],'map.attendance_registration')
        self.assertEqual(checked['unknown_rows'],[])
        self.assertIsNone(sheet_mapping.workflow_hint(rows,'報名名冊'))
        _,file=self.upload({'報名名冊':[['姓名','報名狀態'],['合成人名','正取']]})
        with server.connect() as db:
            import json
            db.execute('UPDATE sheet_mappings SET payload_json=? WHERE file_id=?',
              (json.dumps({'proposal':{'kind':'attendance','header_row':1,'columns':{},'reason':'舊錯誤建議'}}),file['id']))
        state=self.call(f"/api/files/{file['id']}/sheet-mapping")['json']
        self.assertEqual(state['sheets'][0]['proposal']['kind'],'other')
        self.assertEqual(state['sheets'][0]['proposal']['blocked_reason'],'map.attendance_column_missing')

    def test_upload_automatically_routes_explicit_attendance_but_not_registration(self):
        activity,file=self.upload({'報名名冊':[['姓名','報名狀態'],['合成人名','正取']],
            '到場紀錄':[['姓名','出席狀態','群體'],['合成人名','出席','學生'],['另一人名','','學生']]})
        self.assertEqual(activity['records'],[])
        entries={s['sheet_name']:s for s in file['worksheets']}
        self.assertEqual(entries['到場紀錄']['kind'],'attendance')
        self.assertEqual(entries['報名名冊']['kind'],'data')
        state=self.call(f"/api/files/{file['id']}/sheet-mapping")['json']
        attendance=next(s for s in state['sheets'] if s['name']=='到場紀錄')
        self.assertEqual(attendance['route'],'attendance')
        self.assertEqual(attendance['proposal']['columns']['1'],'attendance_status')
        self.assertEqual(attendance['proposal']['source'],'program')
        # Existing pending files can be recognized without upload, AI, or record creation.
        with server.connect() as db:
            db.execute("UPDATE sheet_mappings SET payload_json='{}' WHERE file_id=? AND sheet_name='到場紀錄'",(file['id'],))
            db.execute("UPDATE workbook_entries SET kind='data' WHERE file_id=?",(file['id'],))
        with patch.object(impact_ai,'call_model',side_effect=AssertionError('No model call')):
            state=self.call(f"/api/files/{file['id']}/sheet-mapping/recognize",'POST',{})['json']
        self.assertEqual(state['activity']['records'],[])
        self.assertEqual(next(s for s in state['sheets'] if s['name']=='到場紀錄')['route'],'attendance')

    def test_ai_cannot_turn_registration_into_missing_attendance(self):
        _,file=self.upload({'報名名冊':[['姓名','報名狀態'],['合成人名','正取']]})
        for columns in [[],[{'column':'B','target':'attendance_status','reason':'狀態'}]]:
            fake=({'sheets':[{'sheet':'報名名冊','kind':'attendance','header_row':1,'columns':columns,'reason':'名冊'}]}, {}, 'mock')
            with patch.object(impact_ai,'call_model',return_value=fake):
                result=self.call(f"/api/files/{file['id']}/sheet-mapping/propose",'POST',{'sheets':['報名名冊'],'confirm_send':True})['json']
            self.assertEqual(result['sheets'][0]['proposal']['kind'],'other')
            self.assertEqual(result['sheets'][0]['records'],0)

    def test_signature_sheet_routes_for_review_without_inventing_attendance(self):
        _,file=self.upload({'簽到退表':[['姓名','簽到','簽退'],['合成人名','',''],['另一人名','✓','']]})
        state=self.call(f"/api/files/{file['id']}/sheet-mapping")['json']['sheets'][0]
        self.assertEqual(state['route'],'attendance')
        proposal=state['proposal']
        check=self.call(f"/api/files/{file['id']}/sheet-mapping/check",'POST',{
            'sheet_name':'簽到退表','kind':'attendance','header_row':proposal['header_row'],'columns':proposal['columns']})['json']
        self.assertFalse(check['ready'])
        self.assertEqual(check['attendance_counts'],{'unknown':2})
        self.assertEqual([r['value'] for r in check['unknown_rows']],['','✓'])
        self.assertEqual(state['records'],0)

    def test_feedback_routes_to_existing_question_setup_without_reupload(self):
        activity,file=self.upload({'回饋明細':[['姓名','這次活動是否有幫助？','未來有什麼建議？'],['合成人名','有','希望再參加']]})
        self.assertEqual(activity['records'],[])
        self.assertEqual(file['worksheets'][0]['kind'],'survey')
        self.assertEqual(file['worksheets'][0]['status'],'needs_setup')
        state=self.call(f"/api/files/{file['id']}/sheet-mapping")['json']['sheets'][0]
        self.assertEqual(state['route'],'survey')
        self.assertEqual(state['status'],'routed')
        setup=self.call(f"/api/files/{file['id']}/survey")['json']
        self.assertEqual(setup['sheets'][0]['name'],'回饋明細')


for name in [n for n in dir(test_app.AppTests) if n.startswith("test_")]:
    if name not in SheetMappingFlowTests.__dict__:
        setattr(SheetMappingFlowTests, name, None)
