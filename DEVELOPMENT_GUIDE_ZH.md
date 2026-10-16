# 活動管理系統開發指南

目前已加入 Overview、Data、Evidence、Review、Report 五個工作區。最新行為與接口請先看 [WORKSPACE_SPEC.md](WORKSPACE_SPEC.md)；以下保留原本的開發分工與資料契約。新版 UI 位於 `static/workspace.js`、`static/workspace.css`，摘要與審核提示位於 `workspace.py`。A、C 的函式接口不變，媒體 AI 仍待 C 串接。更新後請重新啟動 Python，系統會新增所需資料欄位與資料表。

這個專案以一場活動為一個工作頁，將資料整理為 Stakeholders、Inputs、Outputs、Impact，再經人工確認後輸出報告。介面及報告使用英文，JSON 欄位也使用英文；原始資料的語言不變。

A 負責 Excel 轉換與報告，B 負責系統，C 負責圖片與影音辨識。**先讓每人完成一條可驗證的資料路徑，再擴充功能。** 這是目前的實作框架，不代表已確認的客戶最終需求。

## 1 啟動專案

安裝 Python 3.10 或更新版本。在終端機切換到 `activity-demo` 資料夾後執行：

```powershell
python server.py
```

用瀏覽器開啟 http://127.0.0.1:8765 。若 Windows 找不到 `python`，可試 `py -3 server.py`。本機也可執行 `.\start-demo.ps1`；若腳本被執行原則擋住，改用 Python 指令，不必修改系統設定。

- 目前只使用 Python 內建套件，不需要 npm 或 API key。
- 修改 HTML、CSS、JavaScript 後重新整理；修改 Python 後重新啟動服務。
- 若連接埠已被使用，可執行 `python server.py --port 8766`，並開啟對應網址。
- 此服務僅供本機開發，尚無登入、權限與正式部署功能，不要對外公開。

## 2 分工與檔案位置

| 負責人 | 主要檔案 | 工作與交付物 |
|---|---|---|
| A | `adapters/a_excel_report.py` | Excel 欄位對照、`parse_excel`、報告 `render_report`、轉換測試 |
| B | `server.py`、`static/` | 上傳、介面、資料儲存、驗證、接口整合 |
| C | `adapters/c_media.py` | `extract_media`、AI 回傳格式檢查、辨識測試 |
| 三人一起 | `tests/` 與瀏覽器 | 端到端驗證、錯誤案例、交付前核對 |

其他檔案：

- `static/app.js`：頁面互動、欄位名稱與表單設定。
- `static/style.css`：版面及配色，主色 `#0095b8`、輔色 `#00a29d`。
- `localization.py`：報告及部分後端訊息的英文欄位名稱。
- `data/activity.db`：SQLite 資料庫；`data/uploads/`：原始檔案。不要提交到 Git。
- `tests/test_app.py`：現有自動化測試。

前後端已分開放在不同檔案，但由同一個 Python 程式提供服務。A、C 的「接口」目前是 Python 函式，不是兩台額外的 API 伺服器，也沒有使用 MCP。

## 3 資料如何流動

```text
上傳檔案 → B 儲存原始檔
               ├─ Excel → A.parse_excel
               └─ 圖片／影音 → C.extract_media
                           ↓
                 records + warnings
                           ↓
            B 驗證並存入資料庫 → 畫面顯示待確認
                           ↓
                     人工編輯／確認
                           ↓
          A.render_report → 預覽／下載 HTML 報告
```

已完成：活動管理、檔案儲存、手動紀錄、確認、HTML 報告及 JSON 匯出。

已完成：依約定的人力投入、資本投入與活動產出表頭解析本機 `.xlsx`。尚未完成：Gemini／媒體辨識。範例活動是合成資料，不是上傳檔案的分析結果。

## 4 活動與紀錄的差別

一場活動可以有多份檔案、多筆紀錄。每筆紀錄只屬於一個類別，四個類別不是四張必須由 A、C 另外建立的資料表。

目前已有三張資料表：

| 資料表 | 儲存內容 |
|---|---|
| `activities` | 活動名稱、專案、日期、備註及系統識別資訊 |
| `records` | 所屬活動、類別、名稱、欄位 JSON、來源 JSON、確認狀態 |
| `files` | 所屬活動、檔名、儲存位置、大小及處理狀態 |

A、C 不直接操作資料庫，也不產生活動或紀錄 ID；這些由 B 的後端處理。現在的欄位是工作用約定，之後仍需對照實際 Excel 和公司要求調整。

## 5 共同欄位

活動辨識資訊放在活動本身，不重複塞進每筆紀錄：

| 欄位 | 格式 |
|---|---|
| `activity_name` | 必填文字 |
| `project_name` | 文字，未填為空字串 |
| `activity_date` | YYYY-MM-DD，未填為空字串 |
| `notes` | 文字，未填為空字串 |
| `id` | 後端產生，不由 A、C 填寫 |

紀錄的 `fields` 使用以下名稱；不需要每筆都填全部欄位。

| 類別 | 預設欄位 |
|---|---|
| `stakeholders` | `personnel_type`、`personnel_role`、`participant_group`、`organization_name` |
| `inputs` | `contribution_stage`、`personnel_type`、`personnel_role`、`personnel_count`、`working_hours`、`total_person_hours`、`resource_item`、`resource_quantity`、`resource_unit` |
| `outputs` | `participant_group`、`organization_name`、`participant_count`、`activity_duration_hours` |
| `impact` | `evaluation_method`、`quantitative_results`、`evaluation_notes`、`evidence_reference` |
| `observations` | `content_description`，另存圖片描述或逐字稿，不是第五個報告類別 |

格式規則：

- 欄位名稱用英文小寫與底線；值可以保留中文。
- `personnel_count`、`participant_count` 是非負整數；工時、時數、人時與物資數量是非負數值。
- 其他預設欄位以文字為主；`quantitative_results` 目前是文字摘要，不是巢狀統計物件。
- 未知的紀錄欄位用 `null`，不要用 `0` 代替。活動基本資料未填則使用空字串。
- 每筆 `fields` 需有 1 至 40 個欄位，只接受文字、有限數值、布林值或 `null`，不接受陣列或巢狀物件。
- 建議約定值：`personnel_type` 用 `internal/external`；`contribution_stage` 用 `before/during/after`；`evaluation_method` 用 `questionnaire/interview/other`。目前後端未限制為這些值。
- 新增欄位前先與 B 對齊名稱、型別、類別；B 同步調整表單、標籤及驗證。
- 不要將同一人數放在兩個類別後重複加總；問卷「評估方式」不等於「評估結果」。

## 6 A 和 C 的接口

函式簽名固定如下：

```python
# A: adapters/a_excel_report.py
def parse_excel(file_path, context):
    ...

def render_report(activity, records):
    ...  # return an HTML string

# C: adapters/c_media.py
def extract_media(file_path, context):
    ...
```

兩個擷取函式的 `file_path` 都是已儲存檔案的 `pathlib.Path`；`context` 是後端傳入的 Python dict：

```json
{
  "activity_id": "act_...",
  "file_id": "file_...",
  "file_name": "source.xlsx"
}
```

兩者都回傳 Python dict，而不是 `json.dumps(...)` 後的字串。以下以 JSON 展示格式，數值僅供示範：

```json
{
  "records": [
    {
      "category": "outputs",
      "title": "Student participation",
      "fields": {
        "participant_group": "High school students",
        "participant_count": 20,
        "activity_duration_hours": null
      },
      "source": {
        "kind": "excel",
        "file_id": "file_...",
        "label": "Attendance, row 2",
        "sheet_name": "Attendance",
        "row_number": 2
      }
    }
  ],
  "warnings": []
}
```

`file_id` 必須使用當次 `context["file_id"]`，不可自行產生。沒有可擷取紀錄時回傳 `{"records": [], "warnings": ["原因"]}`。Python 的空值是 `None`，轉成 JSON 後才是 `null`。

C 的一般描述使用同一結構，但設為：

```json
{
  "category": "observations",
  "title": "Image description",
  "fields": {
    "content_description": "Several people are seated around a table."
  },
  "source": {
    "kind": "image",
    "file_id": "file_...",
    "label": "Photo 1"
  }
}
```

以上也只是格式示例。音訊、影片可用 `kind: audio/video`；有實際時間位置時，再加入 `start_seconds`、`end_seconds`。不要猜測學校、總參與人數、成效或來源位置。

B 會將擷取結果統一存為 `pending_review`。批次中任一紀錄不合法，整批擷取紀錄不匯入，原始檔仍保留。A、C 不要自行寫入 `confirmed`。

## 7 各自怎麼開始

### A 的第一個交付

1. 選一份已授權的 Excel，將整份活頁簿視為一個分析範圍，列出「工作表／原始欄位 → 類別 → JSON key → 型別」對照，並保留每列原始活動名稱、日期、工作表與列號。
2. 完成該格式的解析；處理空白、合併儲存格、數字及文字差異，保留工作表與列位置。
3. 若活頁簿含多場活動，不要全部塞入目前活動。現有 context 沒有活動名稱或列篩選設定，需先與 B 增加明確的選取流程。
4. 交付測試檔、預期輸出、測試結果及支援範圍，再擴充其他表格格式。
5. 延伸現有報告模板；仍只包含已確認的四類紀錄，對所有插入 HTML 的外部文字做跳脫。

### C 的第一個交付

1. 先做單張圖片，再做短音訊或短影片。
2. 使用合成、公開或已獲准素材建立人工核對基準。
3. 呼叫服務後，檢查回傳是否能解析、欄位型別是否正確、描述是否有素材依據，再轉為共同格式。
4. 為無法辨識、逾時、服務錯誤與不合法 JSON 寫測試，避免失敗時產生假資料。
5. API key 放在伺服器環境變數，不放前端或 Git。現有程式不會自動載入 `.env`，若要使用必須另行實作。

Gemini 的實際 SDK、模型和額度由 C 串接時查官方文件決定。現在尚無外部呼叫。新增第三方套件時，與 B 一起記錄依賴版本和安裝步驟。

### B 的第一個交付

先用測試函式回傳固定且明確標為測試的合法紀錄，驗證「上傳 → 顯示 → 編輯 → 確認 → 報告」。再分別換入 A、C 的實作，不需要等兩人都完成才整合。

接上真實功能後，要同步更新上傳視窗、檔案狀態與警告，避免仍顯示「尚未串接」。

## 8 協作與整合

建議建立一個共用 Git repository，每人使用自己的分支，例如 `feature/excel`、`feature/ui`、`feature/media`。這是協作建議，目前資料夾尚未初始化 Git。

每次提交一個可驗證的小改動，附上：

- 修改了什麼、如何執行與測試。
- 測試輸入和預期輸出，資料須可合法分享。
- 新增套件、環境變數與已知限制。

A、C 主要修改自己的 adapter；`server.py`、共用欄位及狀態由 B 整合。需要變更接口時，先一起修改這份約定和測試，不要各自更名。系統驗證由三人一起做，B 負責合併，不代表驗證只由 B 負責。

不要分享整份 `data/`、個人資料、API key 或本機設定。現有 `.gitignore` 已忽略 `data/`、`.env`、`.venv/` 與 Python 快取。

## 9 驗證清單

在專案資料夾執行：

```powershell
python -m unittest discover -s tests -v
```

現有測試使用暫存資料庫，不操作你的活動資料。它們驗證系統與接口行為，**不代表 Excel 或 AI 的辨識準確率已通過測試**。

三人共同驗收：

- 上傳後的值、類別與來源能對回原始資料。
- 未知值保持空白；數字 0 不會被當成未知。
- 新紀錄為待確認，修改後需再確認。
- 報告只納入已確認的四類紀錄；observations 不自動成為 impact。
- 解析失敗顯示錯誤，原始檔可下載，沒有部分匯入或假資料。
- 重開服務後資料仍存在；JSON 匯出保留原始欄位與來源。
- C 另外比對人工基準，記錄錯誤類型、處理時間與費用；A 另外比對欄位和值。

## 10 目前整合時要注意的限制

- 一次上傳一個檔案，上限 12 MB。前端接受 Excel、圖片、音訊、影片副檔名，不代表 adapter 已支援所有格式。
- 解析與 AI 呼叫目前會在上傳請求中同步執行；慢速呼叫會卡住本機服務。先使用小檔並設定服務呼叫逾時，長影音另行設計背景工作。
- 沒有自動去重；重複上傳可能產生重複紀錄。
- 目前空的 `records` 一律顯示 `awaiting_adapter`。真實解析器上線後，B 應區分「尚未串接」與「解析完成但沒有可用紀錄」。
- 修改既有紀錄時只能更新名稱與欄位，API 不會改變類別或來源。
- 尚未做 SROI 金額計算、財務代理值、因果推論或 RAG；先完成目前的上傳與報告流程。

## 11 B 使用的 HTTP API

A、C 通常不必呼叫這些路由，由 B 的前端負責。POST／PATCH 使用 `application/json`。

| 方法與路由 | 用途 |
|---|---|
| `GET /api/activities` | 活動列表 |
| `POST /api/activities` | 建立活動 |
| `GET /api/activities/{id}` | 活動、紀錄與檔案 |
| `PATCH /api/activities/{id}` | 儲存活動資訊；傳入完整基本欄位，省略的欄位會變空白 |
| `POST /api/activities/{id}/files` | 上傳 `{"name": "...", "content": "base64..."}`，不是 multipart |
| `POST /api/activities/{id}/records` | 新增紀錄 |
| `PATCH /api/records/{id}` | 更新名稱或 fields；fields 是整包替換 |
| `POST /api/records/{id}/confirm` | 確認紀錄，傳入 `{}` |
| `GET /api/files/{id}` | 下載原始檔 |
| `GET /api/activities/{id}/report` | 預覽 HTML；加 `?download=1` 下載 |
| `GET /api/activities/{id}/export` | 匯出 JSON |
| `POST /api/demo` | 建立或取回合成範例，傳入 `{}` |

活動與紀錄變更成功通常回傳整個活動物件。API 錯誤回傳 `{"error": "..."}`；上傳後也要檢查 `files[].status`，因為 adapter 失敗時，上傳本身仍可能成功。
