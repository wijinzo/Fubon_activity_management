"""Disposable browser fixture server. Stops and cleans its own temporary data on exit."""
import sys
import tempfile
from pathlib import Path
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from workbook_fixture import make_workbook
from test_survey import make_xlsx
from test_attendance_pdf import make_pdf


if __name__ == "__main__":
    root = server.ROOT / ".test-runs"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as directory:
        server.DATA = Path(directory)
        server.init_db()
        summary_path = Path(directory) / 'synthetic-summary.xlsx'
        make_xlsx(summary_path, {'活動總表': [['項目', '數值', '計算口徑'], ['活動時數', 2, '小時'],
            ['報名筆數', 35, '含取消'], ['出席人數', 28, '依出席狀態'], ['預算', 3610, '金額']]})
        horizontal_path = Path(directory) / 'synthetic-horizontal.xlsx'
        make_xlsx(horizontal_path, {'場次統計': [['場次', '日期', '參加人數', '服務對象'],
            ['合成工作坊', '2026/12/03', 28, '學生']]})
        mapping_path = Path(directory) / 'synthetic-mapping.xlsx'
        make_xlsx(mapping_path, {
            '關係名單': [['群體稱呼','相關組織','參與角色'],['學生','合成學校','參與者']],
            '成效整理': [['觀察方式','觀察原文'],['訪談','參與者表示更願意交流']],
            '出席明細': [['場次別','狀態','群體'],['合成工作坊','出席','學生'],['合成工作坊','','學生']],
            '回覆整理': [['題目甲','題目乙'],['很好','希望再參加']],
            '報名名冊': [['姓名','報名狀態'],['合成人名','正取']],
            '回饋明細': [['姓名','這次活動是否有幫助？','未來有什麼建議？'],['合成人名','有','希望再參加']],
            '收支報表': [['合成工作坊｜收支報表'],['2026/12/03'],[],[],
                ['項目','數量','預算單價（元）','預算金額（元）','模擬支出單價（元）','模擬支出（元）','備註'],
                ['桌遊借用及耗材',1,1500,1500,1300,1300,'器材維護'],
                ['活動文具',5,80,400,65,325,'每桌一組'],['合計',1900,1625]],
        })
        control = {"running": True}
        def application(environ, start_response):
            if environ.get('PATH_INFO') == '/__test_pdf':
                start_response('200 OK', [('Content-Type','application/pdf')])
                return [make_pdf(['Synthetic PDF preview'])]
            if environ.get('PATH_INFO') == '/__test_mapping':
                start_response('200 OK', [('Content-Type', 'application/octet-stream')])
                return [mapping_path.read_bytes()]
            if environ.get('PATH_INFO') == '/__test_summary':
                start_response('200 OK', [('Content-Type', 'application/octet-stream')])
                return [summary_path.read_bytes()]
            if environ.get('PATH_INFO') == '/__test_horizontal':
                start_response('200 OK', [('Content-Type', 'application/octet-stream')])
                return [horizontal_path.read_bytes()]
            if environ.get("PATH_INFO") == "/__test_workbook":
                start_response("200 OK", [("Content-Type", "application/octet-stream")])
                return [make_workbook(extra_columns=[("Unmapped detail", "Retain original"), ("Empty field", ""), ("Zero field", 0)])]
            if environ.get("PATH_INFO") == "/__test_stop":
                control["running"] = False
                start_response("200 OK", [("Content-Type", "text/plain")])
                return [b"Stopped"]
            return server.application(environ, start_response)
        try:
            with make_server("127.0.0.1", 8777, application) as httpd:
                print("Browser fixture ready: http://127.0.0.1:8777", flush=True)
                while control["running"]:
                    httpd.handle_request()
        except KeyboardInterrupt:
            pass
