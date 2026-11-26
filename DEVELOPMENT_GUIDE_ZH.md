# 活動管理系統開發指南

2026-11-27：依使用者要求撤回新增的 AI 匯入查核。保留統一匯入、錄音步驟、線索採用、中文數字／區間及正式命名修正；原有 AI 轉錄、線索擷取與撰寫功能仍保留。既有資料庫與除錯 log 不清除。

## 線索採用補齊（2026-11-27）

採用項目正式命名：新建標題依線索類型、計數範圍與單位產生，如「活動參與人數（約30–40人）」、
「活動攝影人力（1人）」、「工作人員總人時（2人時）」、「講師：姓名」。不再把活動名稱加上
「採用線索」當作項目名稱；舊的人數轉紀錄入口共用此命名。啟動時僅修正待審、來源為clue、
且標題完全符合舊自動命名格式的項目，留下變更紀錄；手動命名及已確認項目保留。
16 項線索與11項後端語系測試通過，包含舊名修正、重啟不重複修改，以及保留自訂／確認標題。

數字擷取修正：舊版線索本就使用 AI，與新增的匯入查核無關。實際保存回應顯示 AI 將
30至40人取中間值35，及將一名攝影師正確轉為1；舊驗證器因原文沒有35／只認阿拉伯數字而兩條皆丟棄。
現在支援有明確量詞的中文整數；辨識到區間時存 value=null、value_text=30–40，保留範圍，
不採平均或端點。區間採用保存在備註及引用，不改寫既有單一數字，也不納入單值統計或矛盾比較。
14 項線索測試、11 項前端語系及既有矛盾測試通過；真實回應已在本機唯讀重播驗證，未重新呼叫 API。
舊擷取結果需重啟後重新擷取，才會產生先前被丟棄的線索。

沿用既有 SROI 紀錄、附件連結及活動欄位來源追溯，沒有新增另一套資料表。
線索卡可查看原文／錄音時間位置、預覽採用，再確認帶入。日期帶入活動日期；辦理形式
追加到活動備註（目前沒有獨立形式欄位）；人名／單位須確認角色，可建立利害關係人或連結既有項目。
連結預設只補原文來源，勾選後才帶入欄位；預覽顯示既有值與新值。人數、活動時數及人力數值
也可採用；工作人員時數須選每人工時或總人時。場次／問卷回覆數保留為觀察，不直接充當參與人數。
新建／連結／更新 SROI 項目均為待審核；來源快照保留檔案、版本、原文、時間位置。
採用後可開啟目的地；重新擷取同版本相同線索保留其 ID 與採用關係，不重複建立。
`POST /api/clues/{id}/preview` 不寫入；`/adopt` 須帶 fingerprint、confirmed:true，來源或目的地
在預覽後變動會拒絕寫入。舊的人數 `/record` 仍保留，補上來源版本檢查。
需要重啟 Python 並重新整理網頁。現有線索即可使用採用入口，不必重新呼叫 AI 擷取。

錄音步驟顯示修正（2026-11-26）：詳細頁不再只有確認後才顯示第三步。
無逐字稿顯示第一步、有待審逐字稿顯示第二步並突出「校對逐字稿」、確認後顯示第三步。
重新編輯時仍進入第二步。`tests/browser_audio_steps.cjs` 使用合成錄音與模擬轉錄，
已驗證轉錄、儲存待審、確認、重開及手機畫面；10 項轉錄測試與 11 項前端語系測試通過。

## 統一匯入入口（2026-11-26）

活動右上角與「上傳資料」頁共用「匯入資料」入口，移除並列的 Excel／媒體按鈕。
先選檔案，再依格式預選用途並顯示相容選項；仍可手動改成問卷、簽到或文件等用途。
Excel 沿用原有解析，XLSX 問卷沿用題型確認流程，文件／照片仍保留自動整理選項。
CSV 問卷維持儲存後手動整理，沒有新增 CSV 自動問卷匯入能力。
瀏覽器已驗證實際 Excel 解析、問卷設定、文件儲存、用途切換、中英文與手機版；
既有文件自動擷取／欄位帶入瀏覽器流程及 11 項前端語系測試通過。重新整理網頁即可載入此介面修改。

## 最新接續基準（2026-11-20）

本節優先於下方舊版進度與 A/B/C 分工說明；開發依目前功能需求進行，不必遵循舊檔案責任限制。
詳細契約以 PROJECT_SPEC.md 最新更新段落及 IMPACT_WORKFLOW_SPEC.md 為準。

- 已串接 AI Impact 草擬與整合、照片描述、圖片／PDF 簽到表辨識、Groq 音檔轉錄及企劃文件擷取；
  舊版「AI 未串接」「文件只存佐證」描述不代表目前狀態。問卷可重新開啟設定並原地重算，不需先刪除。
- 文件擷取完成後，日期、時間、地點直接填入活動的空白欄位，不用逐欄按「帶入」。
  已有內容不自動覆蓋；有差異時提示使用者確認。
- 日期期間或多個活動日期取最早一天，例如「2026 年 8 月 4 日至 8 月 7 日」→ `2026-08-04`。
  完整期間、原文及頁碼仍保留；缺少年份不自行猜測。
- 自動帶入仍標示「來源待核對」，不代表活動已實際執行；預計人數、投入及成效只能作規劃參考，
  不能直接當成實際成果。
- 使用者回報的最近驗證：文件自動帶入、保留既有值、來源追溯及最早日期已測過；最近一次完整回歸
  為 162 項、略過 1 項。其後最早日期修改另通過文件測試與瀏覽器測試。這是先前測試紀錄，
  並非每次讀取或更新本文件時重新執行的結果。
- 修改後需重啟 Python、重新整理網頁；舊文件不會因更新程式就重新擷取，需另行操作。
- 每次接手先用 Git 確認分支、commit 與工作目錄狀態，不把摘要中的名稱或數量當成即時狀態。
  保留未提交與未追蹤檔案，不直接清除；提交時逐一確認哪些測試需要納入。
- 只在使用者要求時提交；不擅自 push。真實問卷、上傳資料、資料庫及 API 金鑰不得提交到 Git。

以下為歷史開發紀錄；其中的未完成清單、測試數量、介面名稱與分工可能已過時。

## Evidence 抽屜、檔案刪除與來源樹（2026-11-06）

- Evidence：點檔案列會開啟側邊抽屜（檔案資訊、用途、準備／審核狀態、處理說明與警告、問卷欄位統計、
  相關紀錄與各操作）。檔案可永久刪除；刪除前會列出受影響的內容：由此檔匯入的紀錄（依分類計數）、
  佐證連結、原表審查的列決定／欄設定／已處理項目、準備內容，以及引用此檔的 Impact 草稿
  （`GET /api/files/{id}/deletion`、`DELETE /api/files/{id}`）。引用此檔的草稿不會被刪除，但會變成
  「來源已變更」，回到待審核，且在處理引用前無法確認。
- 上傳用途「Supporting evidence only」改名為「Other」（儲存值仍為 `evidence`）。
- 用途「Questionnaire responses」上傳 `.xlsx` 時改走 Sonia 的 Questionnaire setup；`.csv` 維持手動準備。
- 問卷 Setup：答案拆開後的項目若在多位填答者間重複出現，即建議為複選（或不拆時為單選），標題不必寫「複選」。
  每欄自動判斷分隔符號（`,` `、` `;` `；` `/` 換行，括號內不拆），可在畫面上修改。只有逗號仍不會判定為複選。
- 匯入時計算每欄統計並儲存（`survey_column_stats`），顯示於抽屜；名稱／片名清單類文字題列出常見項目，標示「約略統計」。
- Impact 來源新增：每則開放題回答（定位到儲存格）、各檔案／分類的程式計算摘要、問卷欄位統計；每個來源都有
  `group`，供撰寫區的可收合三態勾選樹（檔案 › 分類 › 題目 › 來源）。指紋規則不變。
- 測試：`tests/test_evidence_integration.py`。詳見 PROJECT_SPEC.md §7 與 IMPACT_WORKFLOW_SPEC.md。

## 合併更新（2026-11-06）

已整合 Sonia 的問卷 Setup、原表審查，以及既有 Projects、共用自訂欄位與 Impact
工作區。Excel 匯入可指定問卷；匯入前須確認題型並完成必要的原表審查。
排除列不會重新計算已匯入的統計，重新匯入前須先刪除舊問卷紀錄。
AI／RAG 仍未串接，合併後接口以 PROJECT_SPEC.md 與 IMPACT_WORKFLOW_SPEC.md 為準。

## Evidence / Impact 更新（2026-11-05）

下方舊版 A/B/C 分工已過時，開發改以功能需求為準。新增 Evidence 準備內容與
Data → Impact 編輯／證據查核工作區，包含實際儲存、引用快照、版本檢查與確認／退回。
AI 辨識、OCR、轉錄、embedding、RAG 與自動生成只有預留接口，沒有實際呼叫。
問卷目前可手動輸入題目／回答；簽到表可手動校對每列並計算人數，不會假裝已完成辨識。
完整接口與限制見 [IMPACT_WORKFLOW_SPEC.md](IMPACT_WORKFLOW_SPEC.md)。無新增套件或金鑰，
重啟後端並重新整理瀏覽器即可使用；啟動只新增資料表，不刪除既有資料。

依 `main` 分支 commit `bfd6dc7`（2026-10-16）的程式內容整理。完整規格見 [PROJECT_SPEC.md](PROJECT_SPEC.md)；兩者不一致時以程式為準，並回報後同步修正文件。

這個系統把一個分析範圍（一個工作區）的資料整理成 Stakeholders、Inputs、Outputs、Impact 四類，經人工審核後輸出報告。介面、報告標籤與 JSON 欄位使用英文，原始資料保留原文。這是目前的實作約定，不代表客戶最終需求。

## 1 啟動

需要 Python 3.10 以上，不需要安裝任何套件或 npm。API key 是選用的：沒有 key 時，除了 AI 撰寫 Impact（`OPENAI_API_KEY`）和音檔轉錄（`GROQ_API_KEY`）以外，其他功能都能用。key 放在專案根目錄的 `.env`（已被 git 忽略，每行一個 `KEY=value`，建議 `chmod 600`），或放在環境變數；由 `env_config.py` 讀取。在專案根目錄（有 `server.py` 的資料夾）執行：

```sh
python server.py
```

開啟 http://127.0.0.1:8765 。連接埠被占用時用 `python server.py --port 8766`。Windows 上找不到 `python` 可試 `py -3 server.py` 或 `.\start-demo.ps1`。

- 改 Python 要重啟服務；重啟時會自動補上新的資料表與欄位，不會刪除既有資料。
- 改 HTML／CSS／JS 重新整理瀏覽器即可。
- 資料存在 `data/activity.db` 與 `data/uploads/`，已被 `.gitignore` 忽略。可用環境變數 `FIELDNOTE_DATA_DIR` 指定其他資料夾。
- 只接受本機連線，沒有登入功能，不要對外開放。

## 2 目前完成的功能

| 區塊 | 狀態 |
|---|---|
| 工作區列表、建立、編輯、搜尋、狀態篩選 | 完成 |
| Projects：專案底下多個活動、專案共用自訂欄位（文字／數字）、簡單彙總、專案 JSON 匯出 | 完成 |
| Overview：全部／僅已確認切換、分類數量、審核進度、欄位完整度、出席人次與人時、兩張圖表 | 完成 |
| Data：分類分頁、表格直接編輯、詳細抽屜、自訂欄位、搜尋／篩選／排序、分組檢視、每頁 50 筆、批次確認／退回／編輯／排除／刪除 | 完成 |
| Evidence：原始檔下載、圖片影音預覽、紀錄與檔案連結、人工描述、Excel 原始表格預覽與手動欄位對應 | 完成 |
| Review：待審、缺欄位、可能重複、人時衝突、影音待審、Impact 缺佐證等佇列 | 完成 |
| Report：摘要卡、兩張圖表、四欄報告、資料限制說明、HTML 下載、列印成 PDF；JSON 匯出 | 完成 |
| Excel 自動解析（三種表頭格式，見 §5） | 完成（A） |
| 圖片／音訊／影片辨識 | 未完成，`extract_media` 只回傳空結果（C） |
| PDF／DOCX／TXT／CSV | 只存成佐證，不解析 |

## 3 檔案與分工

| 負責人 | 檔案 | 內容 |
|---|---|---|
| B | `server.py` | API、驗證、資料庫、上傳分派、Excel 預覽與手動對應 |
| B | `workspace.py` | 摘要數字與審核提示（缺欄位、重複、衝突、缺佐證） |
| B | `static/app.js`、`static/workspace.js`、CSS、`index.html` | 介面；`app.js` 是基礎頁面與欄位標籤，`workspace.js` 是五個工作區分頁 |
| B | `localization.py` | 後端與報告用的英文欄位名稱 |
| A | `adapters/a_excel_report.py` | `parse_excel`、`render_report`，以及 B 的預覽／對應功能共用的 `_read_sheets`、`_number` |
| C | `adapters/c_media.py` | `extract_media` |
| 全體 | `tests/test_app.py` | 自動化測試 |

UI 改版後，審核、佐證、手動對應、摘要都屬於 B 的範圍。A 若要改 `_read_sheets` 或 `_number` 的行為，要先和 B 確認，因為 `server.py` 直接呼叫它們。

## 4 資料流程

```text
上傳檔案 → 儲存原始檔
   ├─ .xlsx / .xls        → A.parse_excel
   ├─ 圖片 / 音訊 / 影片   → C.extract_media（目前回傳空結果）
   └─ PDF / DOCX / TXT / CSV → 只儲存
              ↓
   records + warnings → 檢查格式與 file_id → 全部存為 pending_review
              ↓                          （任一筆不合法就整批不匯入）
   Evidence 頁：無法自動解析的 Excel 可手動選列與欄位對應
              ↓
   Data / Review 頁：編輯、連結佐證、確認、排除
              ↓
   A.render_report → 只含已確認的四類紀錄
```

紀錄狀態：`pending_review`、`confirmed`、`excluded`。編輯、批次編輯、改佐證連結都會退回 `pending_review`。Impact 紀錄必須連結佐證檔或填 `evidence_reference` 才能確認。被排除的紀錄仍保存，但不計入摘要與報告。

檔案狀態：`needs_review`、`no_records`（Excel 沒抓到資料）、`saved`（文件）、`awaiting_adapter`（影音）、`error`。

## 5 Excel 目前支援的格式

`parse_excel` 會掃描每個工作表前 10 列找表頭，完全符合下列其中一種才會匯入：

| 格式 | 必要表頭 | 產生 |
|---|---|---|
| 人力投入 | 人力類別、人員名稱、人數、工時 | `inputs`（人時 = 人數 × 工時） |
| 資本投入 | 數量，以及以「製造資本」開頭的欄位 | `inputs`（物資與數量） |
| 活動產出 | 活動時數、參與人數、參與對象（所屬單位/學校 可省略） | `stakeholders`、`outputs`；有「量化評估結果」或「評估特殊事項」時另產生 `impact` |
| 問卷回覆 | 上傳時選「Questionnaire responses」，或自動偵測（時間戳記＋評分欄） | 需先在 Questionnaire setup 由人確認題型才匯入；彙總紀錄、開放題保留來源、推估值與建議另行標示。重複作答不再自動刪除，只列為待處理，由人在 workbook view 排除列（附原因）；可對欄位「匿名化」（顯示為 row{N}）（見 PROJECT_SPEC §7） |

- 整份活頁簿就是一個分析範圍，所有可辨識的列都會匯入，並保留每列的活動名稱、日期、工作表、列號與原始儲存格值。活動名稱空白時沿用上一列。
- 名稱含「選項」或「list」的工作表會略過；其他無法辨識的工作表會列在警告裡。
- 只有評估方式、沒有結果的列不會產生 Impact。
- 不支援 `.xls`，請另存成 `.xlsx`。
- 其他格式的表格可以在 Evidence 頁用手動對應匯入。

## 6 欄位約定

| 類別 | 欄位 |
|---|---|
| `stakeholders` | `personnel_type`、`personnel_role`、`participant_group`、`organization_name` |
| `inputs` | `contribution_stage`、`personnel_type`、`personnel_role`、`personnel_count`、`working_hours`、`total_person_hours`、`resource_item`、`resource_quantity`、`resource_unit`、`notes` |
| `outputs` | `participant_group`、`organization_name`、`participant_count`、`activity_duration_hours` |
| `impact` | `evaluation_method`、`quantitative_results`、`evaluation_notes`、`evidence_reference` |
| `observations` | `content_description`，只在工作區顯示，不進報告 |

- 欄位名稱用英文小寫加底線，值可以是中文。每筆 1 到 40 個欄位，只能放文字、數字、布林值或 `null`。
- `personnel_count`、`participant_count` 是非負整數；工時、人時、數量、活動時數是非負數。
- 未知用 `null`，不要填 0。出席人次不等於不重複人數，紀錄筆數也不等於場次數。
- 單位不同的物資數量不加總。出席人次只算在 Outputs，人時只算在 Inputs。
- 新增欄位要先和 B 對齊，B 需要同步改表單標籤、`localization.py` 和 `workspace.py` 的提示規則。

## 7 接下來的工作

### C：媒體辨識（目前最大缺口）

1. 先做單張圖片，函式簽名和回傳格式不變，描述放在 `observations`，`source.kind` 設為 `image`。
2. 用合成或已授權的素材，建立人工核對基準。
3. 外部服務的呼叫要和程式其他部分分開，測試時改用假的回應；要涵蓋逾時、服務錯誤、不合法 JSON。失敗時不要產生假資料。
4. API key 一律透過 `env_config.get()` 讀取（先讀環境變數，再讀被 git 忽略的 `.env`）。不要把 key 寫進 log 或傳到瀏覽器，前端只拿得到 `env_config.enabled()` 這類布林值。音檔轉錄已經用這個方式（`adapters/audio_transcribe.py`、`GROQ_API_KEY`）。
5. 使用哪個服務、SDK、模型，以及預算和隱私授權，要先和團隊確認。上傳是同步處理的，長影片需要另外設計背景工作。

### A：Excel 與報告

1. 拿到客戶實際的活頁簿後，確認三種表頭格式是否足夠。新格式要列出「工作表／原始欄位 → 類別 → 欄位 → 型別」對照表再實作。
2. 為每個支援的格式準備測試檔和預期輸出。
3. 報告格式等客戶確認後再調整。
4. 已完成：Excel 依專案自訂欄位名稱自動匯入，報告顯示設定名稱。缺少公版必要欄位或多出未對應欄位時，上傳後立即提醒檢查。欄位內容由使用者自行填寫，範例值不是固定選項。比對、型別與來源保留規則見 PROJECT_SPEC.md。

### B：系統

1. 補自動化測試：手動對應、預覽、佐證連結、批次編輯、排除、保留為獨立紀錄、`workspace.py` 的提示與摘要（目前都沒有測試）。
2. 接上 C 的媒體辨識之後，更新上傳提示與檔案狀態。
3. 待決定：重複上傳的去重、重新處理檔案、刪除工作區（刪除檔案已完成）。

### 全體：需要客戶確認

層級架構、必填欄位、人數與出席人次的定義、統計期間、誰負責審核、正式報告格式。確認之前，`workspace.py` 的提示規則都只是暫定。

## 8 協作

### 共用伺服器上的工作資料夾

大家共用同一個登入帳號（genai08），所以每人各有一個資料夾和分支（git worktree），避免互相覆蓋：

| 資料夾 | 分支 | 啟動伺服器 |
|---|---|---|
| `/workspace/users/genai08/Fubon-wijinzo` | `wijinzo` | `python server.py --port 8765` |
| `/workspace/users/genai08/Fubon-sonia` | `sonia` | `python server.py --port 8766` |
| `/workspace/users/genai08/Fubon-yeo` | `yeo` | `python server.py --port 8767` |
| `/workspace/users/genai08/Fubon` | `main` | 只用來檢視，不直接修改 |

- 在 VS Code 用 File → Open Folder 開啟自己的資料夾，不要開整個 `genai08`。使用 Claude Code 也要在自己的資料夾裡啟動。
- 每個資料夾的 `data/` 是分開的，同時執行時請用不同的 port。
- 不要在自己的資料夾裡切換到別人的分支。

### 日常流程

```sh
# 儲存並上傳
git add -A
git commit --author="名字 <email>" -m "改了什麼"
git push

# 取得 main 的最新內容
git fetch
git merge origin/main
```

- 一定要加 `--author`。帳號是共用的，伺服器上沒有設定作者，不加的話 commit 會失敗。
- 伺服器透過 repo 專用的 deploy key 連到 GitHub，不需要個人帳號；不要在這台機器上存個人 token。
- main 只透過 GitHub 上的 Pull Request 合併：先 push 自己的分支，再開 PR。

### 提交原則

- 每次提交一個可驗證的小改動。
- 提交時說明改了什麼、如何測試，以及新增的套件、環境變數和已知限制。
- A、C 主要改自己的 adapter；`server.py`、`static/`、`workspace.py`、共用欄位與狀態由 B 整合。要改接口時，先一起更新 `PROJECT_SPEC.md` 和測試。
- 不要提交 `data/`、個人資料、API key。

## 9 驗證

```sh
python -m unittest discover -s tests -v
```

測試使用暫存資料，不會動到 `data/`。請執行完整測試，涵蓋問卷／原表審查、Projects、自訂 Excel 欄位與 Impact 工作流程。通過只代表系統行為，不代表 Excel 或 AI 辨識準確率。

人工驗收清單：

- 上傳後的值、類別、來源能對回原始檔案。
- 空值保持空白，0 不會被當成未知。
- 新紀錄是待審；修改後需要重新確認。
- 報告只含已確認的四類紀錄；`observations` 和被排除的紀錄不會出現。
- 解析失敗時顯示錯誤，原始檔可以下載，沒有只匯入一部分的情況。
- 重啟服務後資料仍在；JSON 匯出包含全部紀錄與來源。
