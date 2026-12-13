# Activity Manager Specification

## Branch integration (2026-12-10)

Conflicting behavior follows `wijinzo`: attendance cells are judged locally in the browser, and photos use
the readable-text, structured people and note-context response contract described below. Main's JPEG,
PPTX and HEIC/HEIF support remains: PPTX preview and extraction follow presentation slide order (1–10
slides), preserve blank-slide page positions and validate quotations per slide; layouts, pictures and
speaker notes are not analyzed. HEIC/HEIF originals stay unchanged and `file_formats.py` converts their
declared primary image locally to PNG for preview, document/photo processing and browser attendance
judgment. Attendance images are never sent to AI. HEIC conversion uses `FIELDNOTE_HEIF_CONVERT`, PATH
or ignored `data/tool_paths.json`; missing tools produce an actionable error.

The subsequent audit-flow integration retains `wijinzo`'s filename-based upload-purpose hints and
per-item scan recovery. HEIC/HEIF still default to Photo and PPTX to Document when no compatible
filename hint applies. PPTX quotations are checked against their own slide text: invalid items are
skipped with the scan warnings, valid items remain, and a scan with no valid items preserves the
previous preparation and returns an error.

> 整合工作區改版已撤回（2026-12-03），目前恢復改版前介面。保留 [整合需求 SPEC](SROI_WORKSPACE_SPEC.md) 供重新討論；不代表已完成。SROI 資料與投入統計表命名保留。


## PDF 簽到辨識格式錯誤排查（2026-11-30，實際根因待確認）

- 使用者回報PDF／掃描簽到表在辨識後顯示「簽到表格式無效」，並指出發生於新增Excel簽到辨識之後。目前不能宣稱已確認或修復原本失敗的根因。
- Git對照9d92cab（Excel欄位辨識加入前）與9f31ae7：attendance.py、attendance_pdf.py、impact_ai.py逐位元相同；本機這一輪排查前的PDF辨識核心也未更動。Excel後續使用sheet_structure，PDF使用attendance_table，模型參數獨立。
- 本機資料唯讀檢查：最新失敗檔與舊成功檔SHA-256相同；舊成功結果保留4個場次、56列，舊版及目前驗證皆接受。沒有修改實際檔案或已存辨識結果，也沒有重新呼叫真實AI。
- 新增交錯回歸：先呼叫Excel出席表propose，再辨識PDF，確認傳入模型的schema依序sheet_structure／attendance_table／attendance_table、PDF仍使用自己的模型設定，結果通過。這只能排查格式混用，不能替代當次失敗回傳的診斷。
- 原本所有格式錯誤共用一則提示，已拆成場次／列數限制、日期、各列簽到格數、簽到狀態、定位框、頁碼及同頁重複場次；AI結果錯誤會指出頁數與參與列／場次欄。整批失敗保留先前已存內容，不部分覆蓋。
- 僅放寬不影響事實的原圖定位框：像素座標、反向、零面積或非法框改成無定位框[]，保留名稱、場次及簽到狀態，提示有多少框無法使用；不轉換或補猜人數、日期、缺漏簽到格與狀態。人工儲存仍驗證定位框。無表格時明確告知未辨識出簽到表。
- 41項相關Python測試通過（簽到10、PDF9、前後端字典各11），均為合成資料與mock模型。當次失敗回傳未留存，尚需使用者自行重啟Python、重試同一PDF後提供新版完整錯誤，才能定位實際回歸；沒有啟動或重啟使用者服務。


## 上傳清單操作主次與單行待辦（2026-11-30）

- 檔名改為可鍵盤操作的連結樣式按鈕，hover／focus顯示底線與手形游標；點擊開啟詳細資訊。原本獨立的詳細資訊按鈕及檔名下的處理詳情收合入口移除，處理訊息保留在詳情中。
- 每個檔案／工作表右側固定為「編輯、依類型命名的預覽、⋯」。編輯使用明顯外框及淡底色，預覽是較輕的文字按鈕；Excel／CSV為查看工作表，圖片為查看圖片，文件為查看文件，錄音／影片為播放錄音／播放影片。
- 更多選單放下載原始檔與刪除…；工作表刪除仍為原本的刪表連同其SROI項目確認，檔案刪除也沿用原影響預覽。選單使用fixed定位避免表格捲動裁切，支援上下鍵、Home／End、Escape及Tab，關閉還原焦點；捲動時重新定位。
- 狀態欄改一行白話：還沒整理、需要確認表格、需要核對簽到表、需要設定／核對問卷、需要核對內容、已整理好、已使用或處理失敗。待辦狀態優先於已使用，附文字及箭頭可直接前往處理，不能只靠顏色區分。
- 原始審核狀態、引用數、使用數與活動資訊帶入等明細仍在詳細資訊／來源追溯中保留，不更動資料與統計。已整理好不等同已使用；未核對的內容不顯示成已確認成果。
- 驗證：11項前端字典測試及4套瀏覽器流程通過（操作主次與用途、分表刪除恢復、使用狀態與追溯、原檔預覽）；涵蓋可點檔名、單行待辦跳轉、鍵盤選單、手機選單邊界、取消刪除與類型預覽名稱。使用合成資料，未呼叫真實AI。
- 本次僅前端與文件／測試修改，重新整理即可，不需重啟Python。沒有啟動或重啟使用者服務，未提交或push。


## 原始檔預覽與下載分流（2026-11-30）

- 「查看原檔／開啟原始檔」統一經由共用前端`originalFileAction`；文件、簽到、照片、錄音／一般整理、來源列及紀錄附件均使用同一入口，不再誤接下載網址。Excel 保持開啟內建原表；工作表列保留指定工作表的定位。
- 新增 GET `/api/files/{id}/view`。PDF、圖片、影音、純文字與CSV回傳正確MIME及`Content-Disposition: inline`，保留原始位元內容。原有`/content`內嵌來源保持相容。
- Word等未支援預覽的格式，`/view`回傳中英文說明頁與明確的「下載原始檔」連結，不自動觸發下載或轉址；檔名HTML跳脫。`/api/files/{id}`的attachment下載行為不變。
- 52項相關Python測試及三套瀏覽器流程通過（原檔預覽、統一操作與用途切換、錄音步驟），使用合成檔案、不呼叫真實AI。實測文字新分頁、非預覽格式說明頁、Excel內建檢視與明確下載，查看過程未觸發下載事件。
- 需使用者自行重啟Python載入`/view`後，再重新整理網頁；沒有啟動或重啟使用者服務。


## 檔案操作統一與標題用途切換（2026-11-30）

- 所有一般檔案列與 Excel 工作表列，統一按「詳細資訊、編輯、查看原檔、刪除」排序。文件／照片／錄音／簽到的編輯入口一律稱「編輯」；Excel 編輯依工作表用途進入欄位對應、原表核對或問卷設定。刪除仍先顯示影響範圍。
- 多張工作表的 Excel 保留群組收合，外層稱「總表資訊」並提供下載。總表無論是否含問卷，一律不顯示問卷設定或整份檔案用途編輯；問卷設定僅由個別問卷工作表的「編輯」進入。
- 只有一張未刪工作表時直接顯示檔名與工作表資訊，不加收合父列；該表詳細資訊不再連到另一層總表。搜尋只符合一張、但原檔仍有多張時，保留真正的總表層級。
- 文件、簽到表、照片、錄音及一般整理編輯器的左上標題改為用途下拉，僅列符合副檔名的選項。舊內文用途選單隱藏。正在辨識或儲存時禁止切換；已存內容與未存修改分別提示，取消不改內容。
- 新增 POST `/api/files/{id}/preparation-purpose`，body包含purpose、revision、confirmed。使用BEGIN IMMEDIATE與版本檢查，將目前完整整理payload存入`file_preparation_modes(file_id,purpose,payload_json)`，還原目標用途最後已存內容或建立空稿；revision持續遞增，還原後待審。不刪原檔、不刪SROI紀錄，相關出席紀錄及過期引用退回待核對。
- 刪除檔案或永久刪除活動時清理其用途快照。新增PDF／純文字／CSV原檔內嵌查看；其他不能內嵌的格式沿用原檔下載。
- 驗證：124項相關Python測試中123通過、1略過；6套瀏覽器流程通過（統一操作／用途還原、分表刪除恢復、錄音步驟、類型分流、摘要防誤判、多檔匯入）。測試均使用合成資料，未呼叫真實AI。
- 本次新增後端端點與資料表，需使用者自行重啟Python後再重新整理。沒有啟動或重啟使用者的服務，未提交或push。


## Excel 對應第二階段與收支表修正（2026-11-29）

- 手動／AI 欄位建議新增利害關係人、成效／衝擊資料及出席明細。確認前顯示將建立的項目與數量；新紀錄仍待審，保留檔案、工作表、原列與對應來源。
- 利害關係人只採用明確對應的群體、單位、角色；成效保留結果／觀察原文。只有評估方法不能建立衝擊，內容真實性仍走既有審核流程。
- 出席表僅支援「一列一人、一欄明確狀態」，依場次、日期、群體及單位彙整出席人次。空白、打勾與未知文字須逐列確認；明確缺席可計為 0。取消／候補不計入。最多 500 列，不推估不重複人數。
- 出席狀態手動判定只保存在該來源；格式記憶不帶入前一檔案的逐列判定。新檔有未明狀態時退回待確認。
- 問卷可直接從工作表接至原有題型／量尺設定，沿用原檔，不必重新上傳；其他工作表用途不變。設定確認之前不建立問卷 SROI 項目。
- 收支表不再因有金額欄而整張拒絕。有品項與獨立數量欄時可對應資源投入；單價／預算／支出金額不當成數量，原值保留在來源。合計、小計淡化並排除。尚未新增專用財務金額欄位。
- 「表格開頭不對？」改用保留原始欄次的表格選擇欄名列；單選鈕不再被全域欄寬樣式拉開。已有 AI 判讀也可重新提出請求，程式建議可另行檢查，沒有自動覆蓋已匯入資料。
- 項目—數值摘要表與執行流程仍可保存原檔，但不硬套整欄 SROI 對應。多日期打勾式出席表仍使用原有簽到流程。
- 驗證：26 項欄位對應測試通過；三套瀏覽器流程通過（新類型／收支與桌機手機選表頭、摘要防誤判、分表刪除與重傳）。未呼叫真實 AI API。
- 完整回歸共 260 項，248 通過、1 略過、8 失敗及 3 錯誤；11 個未通過案例均在隔離的 GitHub HEAD 9f31ae7 副本以同一測試重現。涉及舊人數修正介面、舊自訂 Excel／原表測試、既有 prep.err.rows 錯誤及本機 HTTP 測試；不能宣稱完整回歸全過。完整結果在忽略的 .test-runs/full-regression.txt，基準比對在 .test-runs/github-baseline/baseline-results.txt。

> 2026-11-05 update: [IMPACT_WORKFLOW_SPEC.md](IMPACT_WORKFLOW_SPEC.md) defines the
> implemented Evidence preparation / Impact authoring extension and new API contracts.
> It takes precedence over the older scope/status notes below for this extension.
> The former A/B/C ownership split is historical, not a development constraint.

Integration baseline (2026-11-06): main's Projects/custom fields/Impact workspace and Sonia's questionnaire setup/workbook review. This is the current specification, supplemented by `IMPACT_WORKFLOW_SPEC.md`. It is an implementation agreement, not a confirmed client requirements document.

**Current** means implemented in this checkout. **Placeholder** means the entry point exists but returns no data. **Open decision** means not implemented or agreed; do not build it automatically.

Worksheet entries (2026-11-29): `workbook_entries.py` indexes original tabular sources in
`workbook_sources` (file/activity/content SHA-256/extension) and `workbook_entries` (file/sheet/order,
kind, deletion timestamp, restore snapshot). Startup backfills existing originals without reimporting
records. Excel sheets appear as separate Uploaded data rows under one original-file group, with
sheet-scoped status, usage counts, raw-view and mapping/questionnaire actions. Whole-file links remain
visible in original-file details; they are not arbitrarily assigned to every worksheet.

POST `/api/files/{id}/worksheets/removal-preview` accepts `sheet_name` and returns affected records,
impact drafts and a fingerprint. `/remove` requires the same fingerprint and `confirmed:true` in a
write transaction. It deletes only records whose source matches that file/sheet, their record-owned
links/drafts/decisions and that sheet's survey statistics. Other worksheets and the original remain;
dependent impact drafts return to pending review with a new version and history. Deleted sheets cannot
be remapped/imported until restored. Read-only views of the original retain all original worksheet bytes.

Reuploading identical bytes in the same activity and extension reuses the source, restores only deleted
entries and recreates their saved records pending review (with new record IDs), including stored source
and surviving evidence links. Survey statistics are restored only for that sheet. Existing live records,
manual changes, confirmation and consent are retained; no deleted entries means a no-op. The response
adds `upload_result:{file_id,duplicate,restored_sheets}` so the upload UI handles reuse without starting
extraction again. Concurrent matching uploads serialize; changed bytes create a separate source, even
when the filename matches. Different activities remain independent. Existing historical duplicate files
are preserved. Removing an original file also removes its index and restore snapshots. No AI is called.

Unified import entry (2026-11-26): the activity heading and Uploaded data toolbar both open
the same **Import data** dialog. Choose a file first; its extension suggests a purpose and
filters the available purpose choices. A compatible explicit purpose is retained on file replacement.
Excel uses the existing parser, XLSX questionnaires open setup before importing, and document/photo
automatic preparation options remain available. CSV questionnaire preparation remains manual.
Questionnaire-specific and row-mapping action names remain specific; the separate generic Excel
and media upload buttons are removed. Browser acceptance: `tests/browser_import_data.cjs`.

Questionnaire settings update (2026-11-20): previously imported sheets can be edited through the same Setup screen.
The button becomes "Update questionnaire settings"; no manual record/file deletion is required. An additive
`survey_settings(file_id,sheet_name,config_json,version)` table stores confirmed types, rating order/positive options,
and multiple-choice separators. GET survey returns saved configuration and version; legacy imports recover settings
from column statistics when available. POST with `update:true` and the current integer `settings_version` validates the
new configuration before recomputing that sheet only; stale concurrent settings return 409. Plain duplicate import
without explicit update is still rejected to prevent accidental duplication.

Generated records with the same category/column/rule/source-column identity keep their IDs, custom fields, file links
and history; generated values are recalculated and return to pending review. Results no longer produced by the new
configuration become excluded (retained with history), and can be reused if their configuration is restored. The original
workbook, other sheets/files and unrelated manual records are retained. This does not change the general deletion flow.
The setup explains that manual edits to generated fields need rechecking; custom fields remain. Statistics/configuration
are replaced for the sheet and a file event records the update. Existing citations whose source content changes become
stale and affected confirmed Impact drafts return to pending. File deletion also cleans its saved settings.

Questionnaire file-status presentation (2026-11-20): Uploaded data rows and file drawer badges distinguish pending
questionnaire setup, imported, and explicit import exceptions. Persisted column statistics with `invalid > 0` produce
one actionable item per affected column, with a link to the original worksheet/column. Legacy invalid-rating warnings
are used only if no detailed statistic is available. Informational warnings (excluded rows, respondents ≠ attendance)
and generic pending record review do not create file-level "needs review" badges. CSV/manual preparations retain their
separate content-review state. This is a display distinction, not auto-approval: stored file status, record confirmation,
AI interpretations, Impact drafts and reporting eligibility remain unchanged.

Planning documents (2026-11-20): purpose `document` supports automatic preparation after upload (optional checkbox),
or extraction from an existing file. PDF/images use the OpenAI vision API, one page per request (PDF up to 10 pages,
existing Poppler setup). DOCX main-body text is read via stdlib ZIP/XML; UTF-8/UTF-16 TXT is decoded locally. Empty,
unreadable, encrypted, oversized or unsupported content fails without overwriting the prior preparation. Text is limited
to 50,000 characters, DOCX main XML to 8MB, extracted items to 100 and the preparation to 500k serialized characters.
Uses `OPENAI_API_KEY`, optional `OPENAI_DOCUMENT_MODEL` (default `gpt-4.1-mini`). Content is sent only on an authorized
auto-upload or explicit Extract action. Existing edits require overwrite consent. PDF preview routes:
`GET /files/{id}/document-pages` and `GET /files/{id}/document-pages/{page}`.

`proposal_items` store field, editable value, source quote and page. Fields: goal, target_group, planned_participants,
planned_date, planned_time, location, planned_resources, planned_activities, expected_outcomes, other. Text-source quotes are checked against
decoded source text; PDF/image quotes require visual review. Numeric planned counts/dates must occur in their quote.
`proposal_extraction` retains model/time, page count, source text and quote-check mode; clients cannot forge it.
The editor shows source, values, quotes and PDF page links, progress and failure feedback. All generation starts pending.
Confirmation makes it usable as **planning reference only**: prepared text repeats the planning/non-actual marker,
does not create report records, and is excluded from actual-count clue extraction. Saving items rebuilds that labelled
text on the server. No actual Inputs/Outputs or achieved Impact are inferred. Raw requests are not added to AI-run logs.

Planning field application (2026-11-20): document use-location details list each extracted item and its destination.
Extraction automatically fills empty activity_date/activity_time/location fields without per-field Apply actions.
Time/location require a unique explicit candidate; dates follow the earliest-day rule below.
Dates select the earliest valid stated day across ranges or multiple extracted date items; abbreviated endpoints
use the year/month explicitly supplied in the same date expression. For example, “2026 年 8 月 4 日至 8 月 7 日”
becomes `2026-08-04`. The full period, original quotation and page remain in the source snapshot.
Missing years, invalid dates, conflicting non-date candidates and overlong values stay unfilled.
Existing values are never overwritten automatically; differences are shown beside the source. Automatic metadata has
an automatic:true source snapshot and remains labelled pending source review until its preparation is confirmed.
Confirmation refreshes provenance for unchanged automatic values; it never implies actual attendance or achieved Impact.
Confirmed planned_date/planned_time/location items can also be explicitly applied to activity_date/activity_time/location
through a preview with editable destination value and existing value. Destination dates require a full valid ISO date; range previews select the earliest date and missing years are not guessed. Times and locations preserve human-reviewed text (up to 160 characters).
POST /files/{id}/document-apply requires confirmed:true, current preparation revision, item_index, value, and
previous_value for optimistic replacement checks. Pending sources, stale revisions/values and unsupported targets fail.
Activity metadata uses additive activity_time/location columns and field_sources_json for file/revision/item/quote/page
snapshots. The overview and file drawer link the applied field back to its saved quotation; changed preparations are
identified when viewing that snapshot. Manual activity edits clear attribution for changed values. This does not create
actual Inputs/Outputs or achieved Impact, and does not alter the planning source. Other extracted items remain labelled
planning references to the relevant category, rather than an undifferentiated Impact destination. Existing documents
can be manually supplemented or regenerated to extract time/location; existing stored items stay supported.
Restart Python and refresh the browser after updating. Existing documents are not automatically re-extracted
when code changes; use an explicit extraction action to regenerate them.

Archive wording/layout (2026-11-20): the archive **destination** is labelled 「封存區」 / Archive and appears below
Projects in the left navigation, with a storage-box icon and correct active navigation state. The list heading has a
separate red 「封存活動」 / Archive activities button immediately left of New activity. It enters inline checkbox selection
mode in the existing activity table, with selected count, select-all-visible, archive-selected and cancel actions.
Clicking a row or using Space/Enter selects it rather than navigating; search/filter changes retain selected IDs and
select-all affects only visible rows. Confirmation lists all selected names; calls archive each selected activity.
Successful selections are removed even on a later partial failure; failed selections can be retried. No activity is
archived just by entering selection mode; cancel clears the selection without changing data. No dropdown picker is used.
Actions say 「移至封存」 / 「還原至活動」 and the archive explains that unused activities/data are kept and restorable.
The existing `#trash`, `/trash`, restore endpoints and `deleted_at` storage remain unchanged. Permanent deletion is
still a separately labelled explicit action; archive operations retain the original data.

Count adjudication (2026-11-20, revised 2026-11-27): participant-count conflicts offer a 「修正人數」 action with
`reject` (none of these is right; count remains unknown) and `manual` decisions. Both require a basis note. Manual
decisions answer three questions with no default: what was counted (`measure`: `attended`, `online`, `registered`,
`responses`), how repeat visits count (`repeat`: `each`, `once`) and the span (`span`: `whole`, `session`; a session
requires a complete date). They also take a nonnegative integer, an `approx` flag and a scope. All candidate **Output
records** are excluded as whole records (including other fields); originals/values remain, so review individual records
instead if their other fields must remain in the report. Source clues are not rewritten and their rejected IDs are
excluded from new count-conflict comparisons. A separate pending `manual_count` Output stores the reviewed number, basis
and scope; it must be confirmed through normal review before reporting. The number goes to exactly one field:
`participant_count` (attended/online counted each time), `unique_participant_count` (attended/online counted once),
`registration_count` or `response_count`. Only exact `participant_count` values join attendance totals; unique,
registration, response and approximate counts are reported on their own line naming what was counted (approximate
values prefixed 「約」), and registrations/responses are marked as not participation. Decisions saved with the former
single definition map as `attendances` → attended/each/whole, `unique_people` → attended/once/whole, `session` →
attended/each/session. Reject-only leaves counts unknown, never fabricates zero.

An additive `conflict_overrides` table stores the original conflict, candidate snapshots and replacement record ID.
Resolved cards remain visible, link to the replacement record and can be undone. Undo removes the untouched replacement
and restores candidates to **pending review**; it refuses to overwrite subsequently edited/deleted candidates or replacement
records. Old "both" explanations are not parsed into numbers. Existing manually edited slide text remains user-owned;
reset/review that output cell if a count change should update a custom slide. No AI calls are involved.

Search input update (2026-11-20): activity, record, evidence and Impact source searches defer filtering while an IME
composition is active, applying the committed text on `compositionend`. Record/evidence refresh preserves focus and
the selection range; composing phonetic text must not replace the input node. Browser regression: `tests/browser_search.cjs`.

Uploaded data update (2026-11-20): the Chinese UI calls Evidence 「上傳資料」 (English navigation: Uploaded data),
without changing storage keys, purposes or URLs. File details show prepared-content location and editable text preview,
possible downstream fields, and actual source/citation/file-link relationships. Possible destinations are navigation,
not a claim of automatic report population. Source-record field buttons open/highlight the field; Impact citations open
the draft. A record-level attachment without field provenance is explicitly labelled as such, with no fabricated field
attribution. These links reflect current activity records/citation snapshots, including excluded or stale review status.

## 1 Scope

Workflow: one workspace → upload files or enter records → review → confirmed four-category HTML report.

| Capability | Status |
|---|---|
| Workspace creation, editing, search and status filter | Current |
| Projects: group activities, project-level shared custom fields, simple cross-activity summary, project JSON export | Current |
| Original file storage, download and inline media preview | Current |
| Manual records, inline editing, batch edit, confirm, return to review, exclude, delete | Current |
| Review hints: missing fields, duplicates, person-hour conflicts, missing impact evidence, media review | Current |
| Evidence links between records and uploaded files | Current |
| Per-record review history | Current |
| Automatic `.xlsx` extraction for three header layouts | Current, owned by A |
| Raw `.xlsx` preview and manual row/column mapping | Current, owned by B |
| Workbook view with cell colours, per-row exclusions, column anonymization and 待處理 checklist before questionnaire import | Current, owned by B (`sheet_review.py`) |
| HTML report with summaries and charts; JSON export | Current |
| Image, audio and video extraction | Placeholder owned by C (legacy upload dispatch) |
| Audio transcription in Evidence preparation (Groq Whisper, needs `GROQ_API_KEY`) | Current, see §7 Audio transcription |
| Document (`.pdf`, `.docx`, `.txt`, `.csv`) extraction | Not implemented; saved as evidence only |
| AI-assisted Impact drafting per topic and integration into final impacts (OpenAI, needs `OPENAI_API_KEY`) | Current, see IMPACT_WORKFLOW_SPEC.md *AI-assisted Impact drafting and integration* |
| SROI valuation, causal analysis, MCP | Out of scope |
| Login, public hosting, multi-user service, background jobs, server-side PDF/Word | Open decision |

## 2 Runtime and files

- Python 3.10+, standard library only (WSGI + SQLite). No pip or npm dependencies. API keys are optional (`OPENAI_API_KEY` for AI Impact drafting, `GROQ_API_KEY` for audio transcription), read by `env_config.py`.
- `python server.py --port <port>`; each person uses their own port (wijinzo 8765, Sonia 8766, Yeo 8767); the shared testing server is on 8770. Default `--port` is 8765. If the port is already in use the server prints a one-line error and exits with status 1. The server binds to loopback only.
- Data defaults to `data/`; set `FIELDNOTE_DATA_DIR` to use another directory. `env_config.py` reads environment variables first, then a git-ignored `.env` (or `FIELDNOTE_ENV_FILE`).
- Restart Python after backend changes; startup applies additive database upgrades. Refresh the browser after frontend changes.

| File | Purpose | Owner |
|---|---|---|
| `server.py` | HTTP routing, validation, persistence, upload dispatch, mapping API | B |
| `workspace.py` | Read-only summaries and review hints added to every activity response | B |
| `impact_ai.py` | AI-assisted Impact drafting: source selection, masking, BM25 retrieval, OpenAI call, verification, integration, example library | B |
| `sheet_review.py` | Workbook review: cell fill colours, name-like columns, duplicate groups, identical sheets, checklist (read-only) | B |
| `localization.py` | Backend text catalog (`en` / `zh-TW`): messages, field/value labels, request language, number/date formatting, legacy-text translation (§10 Interface language) | B |
| `static/i18n.js` | Frontend text catalog (`en` / `zh-TW`), `t()`, number/date formatting, language of static markup (§10 Interface language) | B |
| `static/app.js` | Base UI: activity list, forms, modal, labels, language switch | B |
| `static/workspace.js`, `static/workspace.css` | Overview / Data / Evidence / Review / Report workspace | B |
| `static/style.css`, `static/zh.css`, `static/index.html` | Layout, colors (`#0095b8`, `#00a29d`), CJK font fallback | B |
| `adapters/a_excel_report.py` | `parse_excel`, `render_report`, workbook reader used by B's preview/mapping | A |
| `adapters/c_media.py` | `extract_media` | C |
| `tests/test_app.py` | Automated tests | All |

A and C return data to B. They do not persist records, assign IDs or run separate servers. B's mapping and preview routes call A's internal helpers `_read_sheets` and `_number`; A must coordinate with B before changing them.

## 3 Data model

One workspace is one analysis scope. A workbook may contain several source activities; all recognized rows are imported and keep their source activity name and date. File names and workspace titles never filter rows.

| Table | Columns |
|---|---|
| `activities` | `id, activity_name, project_name, activity_date, notes, is_demo, created_at, updated_at, organization_name, reporting_period` |
| `records` | `id, activity_id, category, title, fields_json, source_json, review_status, updated_at` |
| `files` | `id, activity_id, name, kind, size, stored_name, status, warning, created_at` |
| `evidence_links` | `record_id, file_id` |
| `review_events` | `id, activity_id, record_id, action, created_at` |
| `review_decisions` | `record_id, kind` (currently only `duplicate`) |
| `projects` | `id, name, description, created_at, updated_at` |
| `project_fields` | `id, project_id, category, key, label, field_type, position` (unique `project_id, key`) |
| `sheet_row_decisions` | `file_id, sheet_name, row_number, decision` (`excluded`), `reason` (`重複作答`/`無效作答`/`測試資料`/`其他`), `note, updated_at`. Restoring deletes the row |
| `sheet_column_settings` | `file_id, sheet_name, column_index, setting` (`anonymize` or `not_name`), `updated_at` |
| `sheet_resolutions` | `file_id, sheet_name, item_key, resolution` (`not_same_person` for a duplicate group, `acknowledged` for coloured rows and identical sheets, `ignored` for any item the person chose to ignore — a duplicate group keeps all rows, a name-like column stays masked; identical sheets use sheet `""`), `updated_at` |
| `survey_column_stats` | `file_id, sheet_name, stats_json, updated_at` (primary key `file_id, sheet_name`): program-computed column statistics stored when a questionnaire sheet is imported; replaced on re-import |

The three `sheet_*` tables store decisions only, never cell values (`survey_column_stats` stores aggregate counts and frequent items, never identity-column values); they are created with `CREATE TABLE IF NOT EXISTS` on startup, so existing databases are upgraded in place. There is no user concept, so decisions carry a timestamp but not a person.

IDs use `act_`, `rec_`, `file_` and `prj_` prefixes and are generated by B. `organization_name`, `reporting_period` and `project_id` are added to `activities` by `ALTER TABLE` on startup if missing.

A project groups many activities and holds settings they share (currently the shared fields in §4). An activity belongs to at most one project (`project_id`, `""` = none). Existing free-text `project_name` values were not migrated: an activity without `project_id` keeps its text. When `project_id` is set, `project_name` always mirrors the project name, including after a rename. The project is also the intended scope boundary for future AI writing help (read only that project's activities); no AI is implemented.

Activity response (`GET /api/activities/{id}`) contains the activity columns, `records`, `files` (without `stored_name`), `summary`, `project` (`{id, name}` or null), `custom_fields` (the project's shared fields) and `field_labels` (`{key: label}` for those fields). Each record contains `fields`, `source`, `evidence_ids`, `history`, `dismissed_issue_kinds` and `issues`. Each file also contains `survey_stats` (`[{sheet_name, columns, updated_at}]`, empty unless a questionnaire sheet was imported) and `preparation` (see IMPACT_WORKFLOW_SPEC.md).

### Activity metadata

| Field | Validation |
|---|---|
| `activity_name` | Required, ≤ 160 characters |
| `project_name` | ≤ 160 characters, default `""`; overwritten with the project name when `project_id` is set |
| `project_id` | Optional; an existing `prj_` ID or `""`. Omitted on PATCH = unchanged |
| `activity_date` | `YYYY-MM-DD` or `""` |
| `notes` | ≤ 4,000 characters |
| `organization_name` | ≤ 160 characters; saved only when present in the body |
| `reporting_period` | Free text ≤ 160 characters; saved only when present in the body |

Whitespace is trimmed. Missing metadata is `""`, not null.

## 4 Record categories and fields

| Category | Fields |
|---|---|
| `stakeholders` | `personnel_type`, `personnel_role`, `participant_group`, `organization_name` |
| `inputs` | `contribution_stage`, `personnel_type`, `personnel_role`, `personnel_count`, `working_hours`, `total_person_hours`, `resource_item`, `resource_quantity`, `resource_unit`, `notes` |
| `outputs` | `participant_group`, `organization_name`, `participant_count`, `activity_duration_hours` |
| `impact` | `evaluation_method`, `quantitative_results`, `evaluation_notes`, `evidence_reference` |
| `observations` | `content_description` (workspace only, never a report column) |

Validation (`validate_record` in `server.py`):

| Item | Rule |
|---|---|
| `category` | One of the five names above |
| `title` | Required, ≤ 180 characters |
| `fields` | Object with 1–40 keys matching `[a-z][a-z0-9_]{0,59}` |
| Values | String ≤ 10,000 characters, finite number, boolean or null |
| `personnel_count`, `participant_count` | Non-negative integer or null |
| `working_hours`, `total_person_hours`, `resource_quantity`, `activity_duration_hours` | Non-negative number or null |
| `source` | Object; `json.dumps(source)` ≤ 100,000 characters. A `file_id` must belong to the same workspace |

Meaning rules:

- Attendance belongs to Outputs; person-hours belong to Inputs. Stakeholder records never own attendance totals.
- `participant_count` is attendances, not unique people. Record count is not session count.
- Resource quantities with different units are not summed.
- Unknown is `null`; genuine zero stays zero.
- Impact needs evaluation results or notes. An evaluation method alone is not impact.
- Suggested values `internal/external`, `before/during/after`, `questionnaire/interview/other` are display conventions, not enforced enums.
- New built-in fields require coordination with B (labels in `static/i18n.js` and `localization.py`, form definitions in `static/app.js`, hints in `workspace.py`).

### Project shared fields

Users define extra record fields on a project before importing, so they match the extra columns in their Excel worksheets. Every activity in the project shows them in record forms, data tables and the mapping form.

| Item | Rule |
|---|---|
| `key` | Generated by the server as `custom_` + 8 hex characters; never changes |
| `label` | Required, ≤ 160 characters, unique per project and category (case-insensitive). Use the exact Excel column header |
| `category` | One of the five categories; fixed after creation |
| `field_type` | `text` or `number`; fixed after creation. `number` values must be non-negative finite numbers or null (record create, PATCH, batch edit and mapping) |
| Count | ≤ 40 per project |

Saving the list (`PATCH /projects/{id}` with `fields`) replaces it in order: items with `key` keep it and may change only `label`; items without `key` are new; omitted keys are removed from the project. Removing a field never deletes values already stored in records. Shared fields get no review hints and are not part of summaries.

Person-hours: for `inputs`, when a manual entry, a single edit or a batch edit changes `personnel_count` or `working_hours`, `total_person_hours` is recalculated as count × hours, or null if either factor is missing. Imported Excel values are not recalculated on import.

## 5 Record and file states

Record `review_status`:

```text
manual / imported          → pending_review
confirm                    → confirmed   (impact requires evidence, see below)
edit / batch edit          → pending_review, duplicate decision cleared
change evidence links      → pending_review
return to review           → pending_review
exclude                    → excluded    (kept, omitted from summaries, hints and reports)
integrate (AI step 5)      → integrated  (effective status of an Impact draft used by a final impact; kept, omitted from summaries and reports)
delete                     → removed; original file and history event kept
delete source file         → records imported from it removed (see §7 File deletion)
```

Restoring an excluded record means returning it to review. An `impact` record can be confirmed only if it has at least one evidence link or a non-empty `evidence_reference`.

Every action writes a `review_events` row: `created`, `imported`, `edited`, `confirmed`, `confirm`, `returned_to_review`, `reopen`, `exclude`, `batch-edit`, `delete-records`, `deleted`, `evidence_updated`, `kept_separate`. History identifies the local workspace, not a person.

File `status`:

| Status | Meaning |
|---|---|
| `processing` | Internal state during synchronous processing |
| `needs_review` | Adapter returned records, rows were mapped manually, or a questionnaire was imported |
| `needs_setup` | Questionnaire responses waiting for Questionnaire setup; no records yet |
| `needs_mapping` | A data table (.xlsx or .csv) whose worksheets do not use the template headers; no records until columns are mapped |
| `no_records` | Excel processed, no records extracted (also `.xls`) |
| `saved` | Document saved as evidence; no extraction attempted |
| `awaiting_adapter` | Media saved; C's extractor returned no records |
| `error` | Adapter or import failed; original kept, no partial records |

## 6 Review hints and summaries (`workspace.py`)

Hints are provisional presentation rules, not client requirements. They are computed for every non-excluded record:

| Kind | Rule |
|---|---|
| `missing` | Suggested field empty. Suggested fields: stakeholders `participant_group, organization_name`; inputs `resource_item, resource_quantity, resource_unit` when `resource_item` is set, otherwise `personnel_type, personnel_count, working_hours`; outputs `participant_group, organization_name, participant_count` (hours are not asked for; client 2026-12-04); impact `evaluation_method, quantitative_results`; observations `content_description` |
| `duplicate` | Same category, identical fields, same source activity name and date. Never merged automatically. "Keep separate" dismisses it until the record is edited |
| `evidence` | Impact record without evidence link or `evidence_reference` |
| `ai` | Source kind is `image`, `audio` or `video` |
| `conflict` | `total_person_hours` ≠ `personnel_count × working_hours` |
| `inferred` | `source.inferred` lists values the importer derived (e.g. date from submission timestamps, activity name carried down, lecturer name from a list) |
| `suggestion` | `source.suggestion` holds a keyword-based interpretation; it is not a result |

`summary` contains counts (record, confirmed, pending, excluded, missing-field, attention), `field_coverage` (populated suggested fields / suggested fields, %), confirmed and all-active totals of attendances and person-hours, organization count, stakeholder-group count, and per-category totals. Confirmed totals use only confirmed records in the four report categories.

## 7 Upload and extraction

```text
Save original → choose handler by extension → call handler
  → check result shape and file_id → insert records as pending_review (savepoint)
  → set file status and warning → return the activity
```

- Body: `{"name": "...", "content": "<base64>"}`; JSON only, no multipart. File ≤ 12 MiB; request ≤ 18 MiB.
- File names may not contain `/`, `\` or control characters.
- Extensions: Excel `.xlsx .xls` → `parse_excel`; media `.png .jpg .jpeg .webp .mp3 .wav .m4a .mp4 .mov` → `extract_media`; document `.pdf .txt .docx .csv` → saved only.
- If any returned record is invalid or references another file, the whole batch is rolled back, status becomes `error`, and the warning is generic. HTTP is still 200; check `files[].status`.
- Repeated uploads are not deduplicated; the duplicate hint is the only safeguard.
- Upload `purpose` (Evidence upload dialog) is described in IMPACT_WORKFLOW_SPEC.md. Purpose `survey` with an `.xlsx` file uses the questionnaire flow below (status `needs_setup`, no manual preparation is created); a `.csv` survey keeps the manual preparation.

### File deletion

`GET /files/{id}/deletion` returns what deleting the file affects: `records` and `records_by_category` (records whose `source.file_id` is the file), `evidence_links` and `linked_records` (other records linking to it), `row_decisions`, `column_settings`, `resolutions`, `survey_statistics`, `preparation` (`{review_status, revision}` or null) and `impact_drafts` (`[{id, title}]` whose citations reference the file). The Evidence drawer shows this before asking for confirmation.

`DELETE /files/{id}` is a hard delete in one transaction: the imported records with their evidence links, review decisions and drafts; evidence links from other records (those records return to `pending_review` with an `evidence_updated` event, which also advances an Impact draft version); the `sheet_*` rows, `survey_column_stats` and `file_preparations` row; the file row. The stored original is removed after the commit. Impact drafts that cited the file are not deleted: their citation snapshots are kept, the cited sources disappear so the citations become stale, confirmed ones are returned to `pending_review`, and confirmation stays blocked until the citations are removed or replaced. To use the file again, upload it again.

### Audio transcription

### Activity photo descriptions — 2026-11-20

Purpose `photo` uploads offer a checked-by-default "automatically describe after upload" option with a visible
OpenAI upload notice; other purposes do not trigger it. After the original upload is saved, the photo review editor
opens and invokes `POST /files/{id}/process` with `consent:true`, current revision and explicit overwrite when applicable.
Existing photos have a manual Generate / Regenerate button. The editor shows processing feedback and disables editing
and saving during generation; failures preserve the uploaded photo and previous saved preparation and allow manual text.

The backend accepts JPG/PNG/WebP photo preparations, uses `OPENAI_PHOTO_MODEL` (default `gpt-4.1-mini`) and
`OPENAI_API_KEY`, and validates a strict description / visible_text / readable_text / limitations response before writing.
`visible_text` is the raw transcription; `readable_text` is the same text with obvious recognition errors, layout line
breaks and punctuation corrected, without adding, removing or rewording content, numbers, dates or names, and with
`〔?〕` after uncertain words (2026-12-05). The draft uses `readable_text` (falling back to `visible_text`); the raw text
is kept as `photo_extraction.raw_visible_text` and shown collapsed in the editor for comparison.
People visible in the photo come back only as structured `people` (`visible_count` integer 0–1000 or null,
`whole_group_visible`, `missing` ∈ `none, few, many`, `reasons` ⊂ `cut_off, occluded, crowd, staff_included, unclear`), stored in
`photo_extraction.people` and never written into the text. The photo editor and file details show it as a labelled field 照片人數 [N] with a hint line: an incomplete
count (not the whole group, or any reason) is amber with 「這張照片人數不完整（…），建議不要當作實際出席人數」, or red with
「這張照片只拍到部分的人（…），人數差距大，不建議當作實際出席人數」 when `missing` is `many` (older results without `missing`
count as a small gap); complete is green, adopted blue, unknown grey; a complete one says the
number can be adopted. Clicking the number (after a confirmation that repeats the warning when incomplete) creates one
pending Outputs record: `participant_count` = the count, `notes`, source `{kind: "photo_count", file_id, file_name, label,
approx, people}`. A photo with an active adopted record shows 已採用 with a link instead of the button. No person
identification, full-attendance count, satisfaction, learning gains, Impact conclusions or SROI are inferred. The caption,
legible relevant text and limitations become editable preparation text with server-owned `photo_extraction` model/time
metadata. It always starts pending; a human can save a draft or confirm it as source evidence for Impact writing.
No automatic report records or Impact conclusions are created. Only the model identifier is logged in the event;
the image/request body is not written into AI-run logs. UI closure during processing does not reopen an unrelated modal.

### Attendance participation statistics

Attendance evidence has a flexible `payload.attendance_table` in the existing preparation row; no new database is required.
It contains `sessions` (1–20 `{label,date}` objects, full date optional), `rows` (up to 500 participants with source-only
`name`, `name_unclear` (kept for compatibility; local judging always leaves them empty), optional `person_ref`,
`participant_group`, `organization`, and aligned `cells`),
`columns_verified` and `identities_verified`. Each cell contains `state` (`present`, `blank`, `unclear`, or
`not_applicable` when this session is absent from its source page), normalized image coordinates
`bbox: [left,top,right,bottom]` (or `[]`), and a 1-based `page` (defaults to 1). Legacy `attendance_rows` remain supported;
the new editor converts them to one unverified session when opened. New tables and legacy rows cannot be mixed.

**Sign-in sheets are never sent to an AI service** (signatures are handwritten names). `POST /files/{id}/process` for
purpose `attendance` only answers `available: false` (「簽到表在瀏覽器中判斷簽到格」). Instead the editor judges sign-in
cells locally in the browser (`static/attendance.js`, no libraries, no network, nothing read as text):
It runs by itself when the editor opens with no rows: **every page** (an image, or each PDF page rendered by the
server, one after another with 「正在判斷第 n / N 頁」) is judged; **重新自動判斷** judges all pages again (asking first
when saved or hand-edited results would be replaced). Per page:
1. The shown image (JPG/PNG/WebP, or the current PDF page rendered by the server) is drawn on a canvas at ≤1,600px,
   a dark mask is made (Otsu threshold capped at 170), tilt is estimated (−4°…4°, step 0.25°, sharpest row
   projection) and the page straightened, then ruled lines are found: dark runs (gaps ≤2px) at least 20% of the page
   long and thin enough to be a line, not text. Horizontal lines must cover ≥60% of the table width. No ruled grid →
   a message to use a straighter image or manual entry.
2. Sign-in columns are picked without reading text, below the header rows (default 1): a column is a candidate when
   ≥5% of used rows have ink and either the ink's vertical extent varies between rows (handwriting; printed text
   repeats it) or it is under 90% filled. Of the candidates, the contiguous run ending at the rightmost one is kept;
   leading columns more than 35% wider/narrower than the last one, and a leading column filled on every row while the
   others have gaps (a handwritten name column), are dropped. No candidate → the rightmost non-empty column.
3. Each chosen cell's ink share (margins trimmed so ruled lines don't count) gives <0.6% `blank`, ≥2% `present`,
   in between `unclear` (待確認). Rows with no ink in any column are unused form lines and are skipped. Each row gets
   empty name fields, the cell `bbox` (normalised, in straightened-page coordinates) and `page`.
The grid is drawn over the straightened image with the chosen columns in green and header rows in grey. Clicking a
column selects only that column; Ctrl/⌘/Shift-click adds or removes one (several dates). Any change of columns or
header rows re-judges the page at once. The result is shown right beside the image: 「N 人簽到」 (all pages) for one session, or
total attendances with a count per session, plus how many cells are still 待確認 (not counted). It follows hand edits
of cells. After judging, the row list collapses. Re-judging asks first only when that page holds saved results not
judged in this editor or cells changed by hand since.
All pages add up: each page's rows are kept side by side (people are never merged across pages); sessions are matched
by column order, and a page with fewer sign-in columns gets `not_applicable` cells for the rest. The result beside the
image shows the total of all pages and, for a PDF, the count per page (「第1頁 12 人・第2頁 9 人」). Pages where no table
or sign-in column is found are listed; there the person clicks the sign-in column or enters rows by hand. Clicking
columns re-judges only the page shown. Judging resets column verification; sessions get default labels to rename.
The table is saved through the normal preparation PATCH, so all existing validation, review and export rules
apply. Works best on straight scans or photos of ruled tables; skewed photos beyond ±4°, unruled sheets and very faint
ticks give more 待確認 cells or no grid. Group/school columns are filled by hand.
PDF pages are rendered with Poppler `pdfinfo` and `pdftoppm` (PATH or `FIELDNOTE_PDFINFO` / `FIELDNOTE_PDFTOPPM`
executable paths, or ignored `data/tool_paths.json` with absolute paths). Up to 10 pages per file, 1800px maximum
rendered side and 40s conversion timeout; damaged/password-protected PDFs are rejected. CSV/XLSX stay manual.
Older tables saved from the former AI recognition keep their `attendance_extraction` metadata and remain editable.

The editor leads with program-computed per-session counts, accumulated attendances and unresolved-cell counts.
PDF originals can be previewed by page via `GET /files/{id}/attendance-pages` (page count) and
`GET /files/{id}/attendance-pages/{page}` (PNG); selecting a recognized cell switches to its original PDF page.
It supports adding/removing sessions and participants, adjusting dates/groups/organizations, filtering unresolved rows,
and highlighting the judged source cell. Names are never read or shown: the editor lists rows by number (plus PDF
page) instead of a name column.
Unique people remain unknown unless the person explicitly verifies distinct nonblank row identifiers; duplicate/missing
identifiers and unresolved cells prevent a definitive unique count. This is within one file, with no cross-file deduplication.
An empty sign-in cell means no mark recorded, not independently verified absence. No attendance rate or Impact is inferred.

`POST /files/{id}/attendance-export` with the current `revision` requires a confirmed preparation, verified columns and
resolved cells. It creates **pending Outputs**, grouped by session × participant group/organization, with source file,
session and revision and an evidence link. No participant names or signatures are copied. Existing derived records block
repeated export (delete/review those records before recreating). Source edits return derived confirmed records to pending;
confirmation of stale derived records is blocked. Output records retain the normal separate review step before reporting.
Computed attendance summaries, without participant names, are available to the Impact evidence context. Optional group/school
information stays in the Outputs; separate Stakeholder records and attendance-rate calculations are not generated.

### Audio transcription

`POST /files/{id}/process` transcribes an `audio`-purpose file through Groq's OpenAI-compatible Whisper endpoint
(`adapters/audio_transcribe.py`, `urllib` only) when `GROQ_API_KEY` is configured (`env_config`: environment or `.env`;
`GROQ_MODEL` defaults to `whisper-large-v3-turbo`). Without a key, or for other purposes, the route returns the
existing `available:false` response. The result is stored in the file preparation as `transcript_segments`
(`[{start,end,text}]`, seconds), joined `text` and `transcription` provenance, with review status `pending_review`;
people edit segments and confirm in the Evidence editor (`static/audio.js`). Re-running needs the current revision and
`overwrite:true`. Each segment (or consecutive segments up to 300 characters) becomes an Impact source
`audio:<file_id>:<start>-<end>`. Full contract, limits and prompt rules: IMPACT_WORKFLOW_SPEC.md *Audio transcription*.
The recording is sent to Groq; transcripts need human proofreading.

Audio UI (2026-11-19): the editor separates three stages: start transcription, review transcript,
and use extracted data. Empty files show the player and Start transcription / Paste a transcript,
without a blank editor. Optional vocabulary, download and transcription provenance are collapsed.
Review preserves timestamp playback, segment editing, revision checks, save-for-later and explicit
transcript confirmation. Confirmation opens the evidence drawer with the extraction/adoption step;
existing clue verification and explicit adoption rules are unchanged. API failure leaves manual
entry available. No extraction result is automatically adopted as a confirmed SROI item.

### Adapter contract

```python
parse_excel(file_path, context)   -> {"records": [...], "warnings": [...]}
extract_media(file_path, context) -> {"records": [...], "warnings": [...]}
render_report(activity, records)  -> str  # complete HTML document
```

`file_path` is a `pathlib.Path` to the stored copy. `context` is `{"activity_id", "file_id", "file_name", "custom_fields"}`; use `file_name` for the original name. `custom_fields` is the activity's project shared-field list (`category, key, label, field_type, position`), `[]` without a project. The parser matches worksheet headers to those labels, ignoring whitespace and letter case, and stores values under stable custom keys in the configured category. Return a dict, not a JSON string.

Record shape:

```json
{
  "category": "outputs",
  "title": "Workshop - 活動產出 (2026-09-01)",
  "fields": {"participant_group": "High school students", "participant_count": 20},
  "source": {"kind": "excel", "file_id": "file_...", "label": "Outputs, row 2",
             "sheet_name": "Outputs", "row_number": 2,
             "activity_name": "Workshop", "activity_date": "2026-09-01",
             "original_values": {"0": "Workshop", "1": 20}}
}
```

Values are illustrative. Adapter obligations:

- Every record uses `context["file_id"]`. Do not return IDs, timestamps or review status.
- Missing values are null or omitted; limitations go in `warnings`.
- No synthetic fallback data. Expected no-result cases return `records: []` with a warning; failures raise.
- Media records use `source.kind` `image`, `audio` or `video`, real `start_seconds`/`end_seconds` only when known. Descriptions go to `observations`; visible activity is not impact evidence. Human-written descriptions use `source.kind = "manual"`.

### A: supported Excel layouts (current)

`parse_excel` reads every worksheet of an `.xlsx` and looks for a header row within the first 10 rows. Exactly one layout must match:

| Layout | Required headers | Produces |
|---|---|---|
| Personnel input | `人力類別`, `人員名稱`, `人數`, `工時` | `inputs`: `contribution_stage` (`投入區間`), `personnel_type`, `personnel_role`, `personnel_count`, `working_hours`, `total_person_hours`, `notes` (`備註`) |
| Capital input | `數量` and a header starting with `製造資本` | `inputs`: `contribution_stage`, `resource_item`, `resource_quantity`, `notes` |
| Activity output | `活動時數`, `參與人數`, `參與對象` (`所屬單位/學校` optional) | `stakeholders` (group/organization), `outputs` (group, organization, count, duration), `impact` only when `量化評估結果` or `評估特殊事項` is present (method from `成效評估方式`) |

Other behavior:

- Header variants are accepted when the canonical header is absent: `人員類別` → `人力類別`, `人員類型` → `人員名稱`, `小記` → `小計`.
- `活動名稱` is carried down from the previous row when blank; `活動日期` is converted from Excel serial dates and from `YYYY/M/D` (also `-` or `.`) text to `YYYY-MM-DD`.
- Rows whose only populated cell is `小計` (a formula copied down) are not data and are skipped.
- A blank `活動名稱` filled from the row above is recorded in `source.inferred.activity_name`; lecturer stakeholder records carry `source.inferred.title`.
- Personnel total uses count × hours; if `小計` differs, a warning is added and the calculated value is kept.
- `投入區間`, `人力類別` and `成效評估方式` values are mapped to `before/during/after`, `internal/external` and `questionnaire/interview/other` when they match exactly (`活動前期`/`活動籌備期`, `活動期間`, `活動後期`; `內部人力`/`內部支援人力`, `外部人力`/`外部支援人力`).
- `投入人員` (a list of people's names) is removed from `original_values` and never copied into fields. A plain list (separated by `、 , ， ; ； /`, no digits) is checked against `人數` (warning when they differ) and stored as `source.people_keys`: pseudonymous keys (SHA-256 of activity ID + name, 12 hex) used only to count distinct people. Text with digits (e.g. `4位攝影`) is a description and gets no keys.
- Rows whose `人員名稱` contains `講師` also produce one `stakeholders` record per distinct listed lecturer (title `<activity> - 講師 - <name as written>`, `personnel_type`, `personnel_role`). Lecturer names are public in client reports; other personnel names are not stored.
- When a workbook has both input and output rows, output activities whose series (activity name without a trailing `Day N`/`第N天`, separators unified) has no input row are listed in a warning so out-of-scope rows can be excluded.
- Sheets with no recognized header are listed in a warning, except sheets whose name contains `選項`, `列表`, `清單` or `list`.
- Populated cells without a header produce a warning. Non-numeric, negative or non-integer counts become null with a warning.
- `.xls` returns no records with a warning to resave as `.xlsx`.
- `source.original_values` holds the raw row keyed by zero-based column index (without name-list columns).

#### Questionnaire responses (`adapters/survey.py`)

Questionnaire sheets are never imported without a person confirming the question types.

- **Upload as questionnaire.** `POST /activities/{id}/files` with `"file_type": "questionnaire"` (`.xlsx` only) saves the file with status `needs_setup` and creates no records. No timestamp column or known scale is required.
- **Auto-detected.** A normal Excel upload still runs `parse_excel`. A sheet that matches none of the three layouts but has a `時間戳記`/`Timestamp` header and a column of a known scale (`非常有收穫 … 完全沒收穫`, `非常滿意 … 非常不滿意`, `非常同意 … 非常不同意`, ≥ 80 % of answers) is not imported. It is listed in a warning and in `survey_sheets`. With no other records the file status becomes `needs_setup`. A sheet whose header names are a subset of a survey sheet's headers (a form export copy) is skipped with its own warning.
- **Proposal.** `GET /files/{id}/survey` returns for every sheet with a header row (first row with ≥ 2 text cells in the first 10 rows, preferring one with a timestamp header): `header_row`, `responses` and per column `column`, `letter`, `header`, suggested `type`, `reason`, `answered`, `distinct`, top `options` (none for identity columns, 3 samples for text), `separator` and `separator_name` (detected per column, `,` when nothing splits; used for the options of multiple choice), and for rating `scale` (best first) and `positive`. The setup screen shows the reason and the detected separator; for multiple choice the person can choose another separator.
- **Suggested types** (`rating`, `single`, `multiple`, `text`, `metadata`, `excluded`):
  - timestamp or identity header → `metadata`;
  - known scale, or only small whole numbers 0–10 → `rating` (top two options suggested as positive);
  - `複選`/`multiple` in the header → `multiple`. Commas in answers never make a question multiple choice;
  - choice by repetition (≥ 5 answers): each candidate separator `,` `、` `;` `；` `/` and line break is tried, never splitting inside `()` `（）` `[]` `【】` `「」`; the separator whose pieces recur most (share of selections that belong to a piece chosen by ≥ 2 respondents; ties → fewer distinct pieces) is chosen. `multiple` when that share is ≥ 75 %, at most 30 pieces recur and the split explains the answers better than whole answers (share gain ≥ 10 points or more distinct whole answers than pieces). Otherwise `single` when whole answers recur the same way. The header does not need `複選`; recurrence, not the presence of a separator, decides;
  - ≤ 12 distinct answers and ≤ half of answers → `single`;
  - otherwise `text`;
  - no answers → `excluded`.
- **Confirmation.** `POST /files/{id}/survey` with `sheet_name` and `columns: [{column, type, scale?, positive?, confirmed?, separator?}]`. `separator` (one of the six above) applies to multiple choice; omitted, the proposal's detected separator is used and stored in `source.choice.separator`. Rating needs 2–20 distinct options best first, a non-empty `positive` subset and `confirmed: true`. In the setup screen, ticking the confirmation of one rating question offers to apply the same order and positive options to every other unconfirmed rating question with exactly the same set of options (listed by column); accepting marks them confirmed, and each can still be opened and changed before import. Identity columns (`名字 姓名 帳號 email 電子郵件 電話 手機` in the header, plus anonymized columns and unresolved name-like columns) may only be `metadata` or `excluded`. The import is rejected while the sheet has unresolved required checklist items (see Workbook review). The proposal per sheet also carries `checklist`, `blocking` (open required items) and `excluded_rows` (count). Unlisted columns are `excluded`. A sheet with existing survey records from the same file is rejected. Records are inserted atomically as `pending_review`; the file becomes `needs_review`.

Aggregation: no response is dropped automatically. Rows a person excluded in the workbook review are left out, listed in `source.survey.excluded_rows` (`row_number, reason, note`) and summarised in the file warning; all other data rows are respondents. Identity values are never stored. Respondents are numbered `R001…` in sheet order.

| Content | Records |
|---|---|
| Facts | `impact` per rating column: distribution in the confirmed order, positive share of the confirmed positive options, `evaluation_method` questionnaire, `evidence_reference` `<file> › <sheet>`. `observations` per single/multiple-choice column with counts. `observations` per text column with every answer in `source.responses` (`respondent_id`, `row_number`, `column`, `cell`, `text`) and readable lines in `content_description` (cut at 10,000 characters; the full list stays in the source, split into parts above 90,000 characters) |
| Multiple choice | Each percentage = respondents choosing the option ÷ respondents who answered (`n`); totals can exceed 100 % and the text says so. Options chosen by only one respondent are grouped as `其他`, counted as distinct respondents |
| Respondents and speakers | `stakeholders` for respondents; for rating headers `… [<session>─<speaker>]`, a speaker `stakeholders` and `inputs` record (`contribution_stage` during, `personnel_count` 1 for a person); one `outputs` record per sheet with null counts (respondents are not attendance; warning) |
| Inferences | `source.inferred` (`{name: explanation}`): `activity_date` from the most common submission date, `activity_name` from 「…」 in a header, speaker, personnel count and contribution stage of speaker records |
| Source columns | Records inferred from question headers (speaker stakeholders and inputs, the outputs record) keep `source.survey.from_columns` (`[{column, column_letter, question}]`), so the Data drawer can jump to those columns (existing imports need a re-import). Question records keep `source.survey.column`. |
| Suggestions | `source.suggestion` (`{proposed_category, rule, note}`) on the observation of a question matching `接下來/想做什麼/打算` (stated intention) or `好奇/沒注意到` (keyword count of answers not starting with `沒有/無/否/no/none`). No impact record is created from them |

**Column statistics** are computed at import for every column of the sheet from the kept rows and stored in `survey_column_stats`: `column, letter, header, type, responses, answered, identity`; rating `distribution` (confirmed order), `invalid`, `positive {options, count, share}`; single/multiple `options` (respondents per option, as in the records) and `separator`; text `average_length` and, when answers look like name/title lists (≥ 30 % of answers split by the best separator, items ≤ 30 characters on average), `list_items {label: "約略統計", approximate: true, separator, items: [{value, count}]}` with the ≤ 10 most frequent items given by ≥ 2 respondents (none-answers left out). Identity columns report only `answered`. They appear in the Evidence drawer and as Impact source units.

Survey records carry `source.survey` (`responses`, `excluded`, `excluded_rows`, `column`, `column_letter`, `question`, `answered`, `rule`) and `source.file_name`, and no `row_number`/`original_values`. The workbook is only read. Timestamps assume the 1900 date system.

Custom-field integration:

- Matching custom columns are added to the record for that source row and category. If no such record exists, nonblank custom values create a pending record in the configured category. A sheet with only matching custom headers may be imported without a fixed template, with a review warning.
- Text fields accept user-entered text, not a fixed list of permitted values. Examples supplied by the user are sample input, not predefined dropdown options. Numeric fields accept non-negative finite numbers, including zero; blanks stay null. Invalid custom numbers or ambiguous duplicate headers reject the import atomically.
- Missing fixed-template headers and additional columns not matched to fixed/custom fields produce warnings. Missing-header checks are specific to personnel, resources or outputs, not a single mandatory union of every category's columns. Original cells remain available. Known custom columns do not count as unexpected extras.
- Excel uploads with warnings immediately open a check dialog with links to original data/mapping and imported records. Closing the dialog does not confirm records. Existing records are not automatically reprocessed or backfilled.
- Import stores custom label snapshots in `source.custom_field_labels`. Report labels prefer current `activity.field_labels`, then snapshots. Historical fields with neither use `Unconfigured custom field`; their values remain visible without exposing internal keys. Preview and download use the same renderer.

### Column mapping for non-template tables (`sheet_mapping.py`) — 2026-11-27

2026-11-29 safeguards: key/value summaries (e.g. 項目 / 數值 / 計算口徑) require row-level interpretation
and cannot use whole-column import. Pending saved AI suggestions are withheld on read for these layouts;
validation/import and remembered mappings also enforce this guard. Duplicate AI assignments to one column
produce an abstention rather than a last-wins mapping. Program guesses do not preselect a non-template table's
type; a person chooses a type before matching suggestions can populate columns. AI proposals remain explicitly
pending confirmation. Keep-original actions retain the source without creating records. Row-level import remains
unimplemented; existing imported records are not rewritten by these safeguards.

The data-table upload purpose (`excel`) accepts `.xlsx`, `.xls` (still refused with a warning) and `.csv`; a CSV is read
as one worksheet named after the file (UTF-8, CP950 or Big5). Template-shaped sheets import as before. Any other sheet
that is not a questionnaire or option list is listed in `unrecognized_sheets`, stored in `sheet_mappings` as `pending`,
and the file shows **對應欄位**; with no other records the file status is `needs_mapping`.

- **Customer screen (result first, 2026-11-28):** the dialog 「確認表格內容」 asks 「我們這樣讀你的表格，對嗎？」 and shows
  the customer's own rows under plain meanings (「參加人數」, with 「你的欄名：…」 below), unreadable cells as
  「（看不懂：…）」, unused columns on one line, and 「對，匯入 N 列」 / 「有地方要改」 / 「這張不用匯入」. 「有地方要改」 turns
  each column title into a choice; the header row is only asked through 「表格開頭不對？」. The kind is shown as
  「看起來是活動成果」 with a switch to 人力／物資. If nothing suggests a kind, the customer picks one of three cards. AI
  kinds `survey`/`attendance`/`other` show advice with 「這張不用匯入」 / 「我要自己設定」.
- **Where the suggestion comes from:** the upload dialog for 活動資料表 has a checked box 「表格不是標準格式時，請 AI 協助
  判讀（姓名、電話會先遮起來）」 (`ai_assist`). Its value is stored per sheet (`ai_consent`); when set and AI is configured,
  the dialog calls `propose` for those sheets before showing them, with no second confirmation. Without consent the
  customer can still press 「請 AI 幫忙讀這張表」, which shows the masked text first. Without AI, `guess_mapping` suggests
  header row, kind and columns from common header wording (`HINTS`), only when at least one main field matches.
- **Skip:** `POST .../sheet-mapping/skip` (`skip: false` to undo) marks a sheet `skipped`; a file whose sheets are all
  skipped and has no records becomes `no_records`. `check` also returns `bad_rows` per column for the preview.
- The person chooses what the sheet records (`personnel`, `resources`, `outputs`), the header row and, per column, a
  target field or 「不匯入」. Targets are field keys mapped to the template headers (`TARGETS`), and the confirmed mapping
  is imported by the normal `parse_excel` (with `sheet_mappings` / `only_sheets` in its context), so every template rule
  (lecturer split, subtotal check, carried-down activity names, stakeholder rows) applies. Records start
  `pending_review` with `source.sheet_mapping` = `manual`, `ai` or `memory`.
- Program checks (`check`): a field can be used by one column; count fields must be whole numbers, hour/quantity fields
  numbers and the date a date. A column where more than 20 % of values fail is not imported (「不匯入」); fewer failures
  stay blank with the normal per-cell warning. Import requires at least one main field (`CORE_TARGETS`) and data rows.
- **AI suggestion (optional):** `POST .../sheet-mapping/preview` returns the exact text that would be sent: the first
  25 non-empty rows and per-column summaries (count, numeric share, range). Columns of mostly distinct person names are
  replaced by `[姓名]`; questionnaire identity names, e-mail, phone, ID and long numbers are masked as for Impact AI.
  `POST .../sheet-mapping/propose` requires `confirm_send: true`, sends this text with a strict JSON schema and stores
  only structure: kind (`survey`/`attendance`/`other` are advice only), header row, per-column target and a reason. The
  model never returns values. Targets the kind lacks or repeated targets become 「不匯入」; the program check runs on the
  proposal; nothing is imported until the person presses 匯入. Runs are logged in `impact_ai_runs` (`sheet_mapping`).
- **Memory:** an imported mapping is stored in `sheet_mapping_memory` by its set of normalized header texts (rows with
  repeated header names are not remembered). A later upload of a sheet with the same header set is imported with that
  mapping automatically (still pending review) and the file warns `excel.warn.remembered_mapping`.
- **Undo:** `POST .../sheet-mapping/undo` removes the sheet's records when none is confirmed and returns the sheet to
  `pending`. A sheet cannot be imported twice; undo first to change its mapping.
- API: `GET /api/files/{id}/sheet-mapping` (sheets with first 40 rows, guessed header row, proposal, confirmed mapping,
  record counts), `POST .../check`, `POST .../sheet-mapping` (import), `.../preview`, `.../propose`, `.../undo`.

### B: raw preview and manual mapping

- `GET /api/files/{id}/preview` returns every sheet of an `.xlsx` with row numbers, raw values, display values (dates formatted) and whether each row is already referenced by a record from that file. Each sheet also has `max_row`, `max_column`, `fills` (`{row: {column: colour}}`, column `-1` = whole-row style), `decisions`, `header_row`, `anonymized`, `not_name`, `name_like`, `identity_columns`, `timestamp_column`, `duplicate_groups`, `coloured_rows` and `blocking`; the response has the file-wide `checklist` and the exclusion `reasons`. Anonymized columns are returned as `row{N}` below the header row.
- `POST /api/files/{id}/map` with `sheet_name`, `category`, `row_numbers` (1–500 distinct integers) and `mapping` (`field_key → column index`, ≤ 40). Blank cells become null; numeric fields, including number shared fields, must parse or the whole request fails. A row cannot be mapped twice into the same category while a record from it exists (including excluded). Records are created as `pending_review` with `source.mapping` and `source.original_values`; file status becomes `needs_review`.
- Mapping does not infer merged cells, units or activity associations. Users must deselect header and total rows. Anonymized columns are mapped and stored as `row{N}`.

- Original Data renders blank cells as empty and preserves genuine zero. The rest of the interface uses `null` for empty field values. Record detail and field editing provide original-source links: navigation selects the source worksheet/page, scrolls to and highlights the row, and highlights the source cell when an explicit mapping or unique known header identifies it. Calculated person-hours highlight their count/hour inputs. If a column is not identifiable, only the row is highlighted. This does not edit the workbook or retrofit source mappings.
- Numeric values in record details act as source links, replacing repeated per-field buttons. Closing Original with X or Escape returns to the previous record detail or field editor, retaining drawer scroll and unsaved field input. Closing the record keeps its table row highlighted as the last viewed record; selection checkboxes are independent of this highlight.

### B: workbook review (`sheet_review.py`)

The workbook view shows every row (1 … last row, 100 per page, "Go to row") and every column (A … last column) of each worksheet with Excel row numbers, column letters and cell background colours. Values are read live from the original file on each request, are shown in full (including names, by client decision), and are never stored or sent elsewhere. The original file is never modified.

- **Colours.** Cell `s` → `styles.xml` `cellXfs[s].fillId` → `fills` `patternFill` `fgColor` (else `bgColor`). RGB becomes `#RRGGBB`; theme and indexed colours are returned as `theme:N` / `indexed:N` (not rendered); `none`/`gray125` patterns are no fill. Rows with `customFormat` styles also count.
- **Row decisions.** `POST /files/{id}/rows` `{sheet_name, row_numbers, action: "exclude"|"restore", reason?, note?}` (reason one of `重複作答 無效作答 測試資料 其他`, note ≤ 500). Default is keep. Questionnaire import leaves excluded rows out; nothing else uses them yet.
- **匿名化.** `POST /files/{id}/columns` `{sheet_name, column, setting: "anonymize"|"not_name", value: bool}`. An anonymized column shows `row{N}` (N = Excel row number) below the header in the view, setup and anything stored, and is treated as an identity column (metadata only, used for duplicate hints). Turning it off shows the original values again.
- **Name-like columns.** A column whose header is not an identity header, with ≥ 5 answers, ≥ 70 % matching `^([一-鿿]{2,4}|[A-Za-z][A-Za-z.'-]*( [A-Za-z][A-Za-z.'-]*){0,2}|[一-鿿]{1,3}[A-Za-z]{1,10})$` and ≥ 80 % distinct, is a hint only. It counts as an identity column until marked `not_name`.
- **Checklist (待處理).** Each item has `kind, key, sheet, blocking, resolved, marked, message` and `row`/`rows`/`column` to jump to. `POST /files/{id}/resolutions` `{sheet_name, key, value: bool}` marks or unmarks an item.

| Kind | Rule | Blocks import |
|---|---|---|
| `identical_sheets` | Every answered column (header + values of data rows) of one sheet appears unchanged in another; importing both counts answers twice. Resolved by acknowledging (sheet `""`) | No |
| `duplicate` | Rows sharing a non-empty normalised (whitespace removed, lower-case) value in any identity column (header, heuristic or anonymized), merged transitively; shows rows and submission times. Resolved when at most one row of the group is kept or it is marked "not the same person" | Yes |
| `coloured_row` | A row with any filled cell, with its most common colour. Colour does not mean duplicate. Resolved by acknowledging or deciding the row | No |
| `name_column` | Name-like column not recognised by its header. Resolved by anonymizing or marking "not a name" | Yes |

All three routes return the refreshed preview payload. Question types, rating scales, inferred values and attendance are not part of this checklist.

## 7a Change history

Every change is kept in `review_events` (columns `details_json`, `entity`, `label` added by migration): what changed
(`changes: [{field, before, after}]`, long text shortened to 2,000 characters), or a snapshot of what was created or
deleted, plus the name at the time so deleted things stay readable. Logged: SROI item create / import / edit /
batch edit / confirm / return to review / exclude / delete (also when a file deletion removes imported records),
evidence links, Impact draft saves (fields and citations), integration of drafts into final impacts, file upload and
deletion, transcript / prepared-content saves, workbook row exclusions and restores, column settings, checklist
decisions, questionnaire import, clue extraction, slide-table edits and resets, data-conflict decisions and undos,
activity edits. The server has one shared login, so who made a change is not recorded. Shown in each record / file
drawer (「修改紀錄」) and in Review › Change history (latest 500 events, filter by kind, including deleted items).
The Data tab is labelled 「SROI 項目」 / "SROI items" so it is not read as raw data.

**Trash.** 「移到垃圾桶」 on an activity sets `activities.deleted_at`; the activity leaves the lists but keeps all its
content and change history, and can be restored (`POST /api/activities/{id}/trash|restore`, both logged). The Trash
page (`#trash`, `GET /api/activities?trash=1`) lists trashed activities; 「永久刪除」 (`DELETE /api/activities/{id}`,
only for trashed activities) removes originals, records, preparations, drafts, clues, slide edits, conflict decisions,
AI run logs and change history, and keeps one line (name, counts, time) in `activity_deletions`, shown on the Trash page.

## 7b Data conflicts and clues

**Conflicts** (`conflicts.py`, computed on every activity read as `activity.conflicts`, `summary.open_conflicts`):
program rules only. `value`: the same field has different values in records of the same activity / date / group
(participant count, hours, people) that describe the same row: the same named people (names on one and not the
other differ) and every other field filled in on both (school, notes, personnel type...) equal; a blank field is
unknown, not different. When all such records are different rows of one worksheet, the card is kind `row`
("possible duplicate entry": separate entries or a typing mistake?); both rows still count until a person decides.
Across files or sources (SROI sheet, questionnaire, attendance, clues) it stays kind `value`.
Conflicts about the same field that share the same value of the same item (e.g. a recording's 76 compared with the
records' total and with the questionnaire responses) are merged into one card (`rule: merged`, messages joined,
each value shown once). When every former card was decided, the merged card shows all their adopted values
(`decision.choices`); undo clears the merged and former decisions. Rows of
one group that differ elsewhere are different rows, not a conflict. Each row gets one card listing every differing
count (`fields`, e.g. people · hours · person-hours); decisions made on the former per-field cards are reused
when they all agree (`legacy_keys`; an old adoption is asked again) and undo clears them. Or a clue differs from the records (attendance, hours, dates), or clues disagree
on online / on site. `logic`: questionnaire responses > attendance; person-hours ≠ people × hours; a lecturer's hours >
the activity's hours; questionnaire answered before the activity date; activity dates outside a parseable reporting
period (two dates, or a year). `name`: two lecturer / organization names that differ in one character. A clue
marked approximate within 10% of the records is `approx` (information, not open). The program never picks a value.
Review › Data conflicts shows the values side by side with their sources; a person adopts one, edits the record, or
marks both right with a note (editable later). When every value on a `value` card is a record of the same Data
category, adopting one excludes the other records (stored in `conflict_overrides`, so totals count the adopted value
once; Undo returns them to pending review). When a value comes from a clue or document, adopting only records the
choice (the toast says the data were not changed and points to Edit data).
Decisions (`conflict_decisions`) are keyed by the conflict's content (rule + item references + values): changed data
produce a new open conflict, fixed data make it disappear; every decision can be undone.
`PATCH /api/activities/{id}/conflicts` body `{key, decision: "adopt"|"both"|null, choice, note}`.

**Clues** (`clues.py`, table `clues`): facts quoted from confirmed transcripts and prepared documents (not
questionnaires, attendance sheets or open answers). `POST /api/files/{id}/clues` (also run automatically when the
content is confirmed) sends the masked segments to the model for: participant counts with their measure
(registration / attendance / online / responses), dates (YYYY-MM-DD only when the year is stated), sessions, hours,
staff counts and hours, online / on site, person and organization names. A clue is kept only when its quote is in
its segment and, for names, the name is in the quote. For amounts and dates the model also returns `span`, the
wording in the quote that states it (e.g. 九十分鐘, 三四十人, 115年11月20日); the program reads the span itself
(the quote when the span is missing or not in the quote) with a small closed grammar: Arabic and Chinese numerals,
two-number ranges, adjacent Chinese digits (三四十 → 30–40), 半, minutes → hours, 幾/多 (at least), ROC years.
A reading that matches is verified; a reading that contradicts the model drops the clue; wording outside the grammar
(e.g. 兩百五, 九點到十二點, a computed total) is kept with `verified=0`. Dates need month and day in the source;
a year not written in the source (or a wrong ROC year) makes the date `verified=0`. Unverified clues are shown with
a "Check value" badge and their source wording, are never used in data conflicts, and a date with an unstated year
cannot be adopted. The program never guesses a missing value. Columns `span` and `verified` are added to existing
databases at start-up (old rows count as verified). A small table of everyday cue words (報名, 出席/到場/來了,
線上/視訊, 問卷, 工作人員/志工/講師, 現場/實體) is a safety net for clear contradictions only: when the quote has
words of another measure, role or format and none of the model's choice, the clue is kept with `verified=0` and
`check_reason` (`measure:<word>`, `role:<word>`, `mode:<word>`; also `value`, `year`). Quotes without listed words
or with other wording are left to the model; clients need not use any wording. The audio preparation dialog shows
an optional, collapsed recording tip with example sentences. Clues belong to one preparation revision and are
hidden when the content changes or is un-confirmed. The Evidence drawer lists them; a registration / attendance /
online count can become a pending Outputs record (`POST /api/clues/{id}/record`) that keeps the quote. Each
extraction is logged in `impact_ai_runs` (kind `clues`). The slide table marks cells touched by open conflicts.

Clue adoption extension (2026-11-27): every current clue has View source and a preview-based Adopt action.
POST `/api/clues/{id}/preview` is read-only; `/adopt` requires `confirmed:true` plus the returned fingerprint.
The fingerprint includes the confirmed source revision and destination state; changed/stale/foreign/excluded
destinations are rejected before mutation. Date adoption uses the existing activity date/source mechanism and
requires a stated year; format adoption appends to activity notes, since no separate format column exists.
Person/organization adoption requires an explicit role when creating/updating stakeholders. Existing-item
selection defaults to source-only linking; field replacement is opt-in and shown before confirmation.
Personnel hours require selecting per-person versus total hours; sessions/response counts remain observations.
New/linked/updated records are pending review and retain file, revision, quotation and timestamp snapshots
under `source.clue_links`, plus the existing evidence link. Activity values retain `field_sources` snapshots.
Source drawers and destination buttons expose both directions. Re-extracting unchanged clues at the same
revision retains IDs and record links; changed preparations invalidate adoption requests. The legacy count
conversion endpoint remains supported and now checks source freshness. No new table or model call is needed.
Tests: `tests/test_clues.py`, `tests/browser_clue_adoption.cjs`, `tests/browser_clue_server.py` (synthetic only).

## 8 Report and export

**Slide table** (`slide_report.py`, Report tab, top): the client's one-slide summary of one activity — one table, four
cells 利害關係人 / 投入 / 產出 / 衝擊 with numbered plain text, in Traditional Chinese whatever the UI language.
Each cell is generated from confirmed records only. The 2026-11-18 reconciliation uses this common format:

- Stakeholders: participant groups with their own distinct schools/organizations, named lecturers and partners.
  Survey-respondent placeholders are omitted when explicit participant groups are available.
- Inputs: personnel totals across stages; internal, external, lecturers/teams and unclassified kept separate.
  Counts are person-times unless every record carries identity keys for distinct people. Totals use person-hours;
  incomplete count/hour totals remain `＿`. Resources with the same item and unit are summed; unlike units stay separate.
- Outputs: one sentence per source activity, without hours or dates (client request 2026-12-04): `辦理N場` (sum of
  explicit `session_count` only), `共N人次參與` (attendance rows; a missing count stays `＿`), and `產出…` listing each
  result (`output_quantity` + `output_unit` + `output_item`, e.g. 36件影像成果, or an award name without a quantity).
  Result-only and session-only rows are not attendance rows. Records, question columns and dates do not establish session counts.
  Empty survey-generated output placeholders are omitted. Confirmed questionnaire positive rates and n are retained.
  Numeric custom Outputs metrics are listed by their configured labels, never blindly summed.
- Impact: confirmed final impacts, or confirmed narrative records when no final exists; retain limitations,
  remove display citation markers and exact duplicates. Original citations remain in records and detailed reports.

Raw notes, arbitrary custom text and row-by-row field labels stay in the detailed report. The old local
`report_layout.py`/`static/report.js` implementation is archived, not installed as a second report system.
Missing values are written as `＿` and listed above the table. A person can edit any
cell; edits are stored in `slide_edits(activity_id, cell, text, updated_at)` and win until "Reset to generated
text". `GET /api/activities/{id}/slide` → cells with `text`, `generated`, `edited`, `missing`; `PATCH` body
`{cell, text|null}`; `?download=1` returns a standalone escaped HTML table. "Copy table" puts an inline-styled
HTML table on the clipboard for PowerPoint/Word. The detailed report below is the appendix.

`render_report` (A) receives the full activity and its records and returns one HTML document:

- Header with activity name, project, date, organization and reporting period; synthetic samples are labelled.
- Summary cards: participant attendances and personnel hours (confirmed only), confirmed record count, pending review count.
- Two bar charts: attendances by organization (outputs), person-hours by personnel type (inputs).
- Four columns in order: Stakeholders (利害關係人), Inputs (投入), Outputs (產出), Impact (衝擊). Only `confirmed` records; observations and excluded records never appear. Each entry shows labelled fields, source label, person-hour calculation and linked evidence file names.
- Each column starts with a summary in the shape of the client's SROI slide: Stakeholders — participant groups, personnel roles with counts, organizations; Inputs — groups Internal personnel, External lecturers (`personnel_role` contains `講師`), Other external personnel, Unclassified, and each resource item, with distinct-people count (only when every record in the group has `people_keys`), person-times (人次, sum of `personnel_count`), person-hours and roles; Outputs — per activity series: distinct dates (when more than one), attendances and hours. Hours count a session once: records with the same activity name and date and the same duration (several participant groups) count once and say so; when the same activity and date have different durations, or the date is missing, those hours are left out and flagged (⚠) instead of guessed. Inferred values are labelled: distinct people (from 投入人員 names) and series grouping of several activity names.
- Empty Impact column states that no evaluation evidence was provided.
- Data limitations section and list of source and evidence files.
- All external text is escaped. Preview and download use the same renderer. Print styles target A4 landscape.

Shared fields use current project labels, then saved source labels; unconfigured historical fields retain their values under a generic label without exposing internal keys.

The report does not contain AI narratives, monetary valuation or SROI ratios. Download is HTML (`?download=1`); PDF is via browser print. JSON export (`/export`) contains the whole activity response, including pending, excluded and observation records.

## 9 HTTP API

All routes are under `/api`. POST/PATCH require `Content-Type: application/json` and a JSON object body. Mutations return the refreshed activity (project routes return the refreshed project). Errors return `{"error": "..."}`. Requests are rejected unless `Host` is `127.0.0.1` or `localhost`; non-GET requests with a foreign `Origin` are rejected.

| Method | Route | Behavior |
|---|---|---|
| GET | `/activities` | List, most recently updated first, with `record_count`, `pending_count`, `confirmed_count`, `field_coverage`, `file_count`, `attention_count`, `project`; `?project_id=` filters (`""` = no project) |
| POST | `/activities` | Create |
| GET | `/activities/{id}` | Full activity |
| PATCH | `/activities/{id}` | Update metadata; send all base fields (omitted optional ones become `""`) |
| POST | `/activities/{id}/records` | Create one record |
| POST | `/activities/{id}/files` | Upload and extract; optional `file_type` `auto` (default) or `questionnaire` |
| POST | `/activities/{id}/confirm` | Bulk confirm `{"record_ids": [...]}` (1–500, same workspace) |
| POST | `/activities/{id}/reopen` | Bulk return to review |
| POST | `/activities/{id}/exclude` | Bulk exclude |
| POST | `/activities/{id}/delete-records` | Bulk permanent delete |
| POST | `/activities/{id}/batch-edit` | `record_ids` + `fields` merged into each record; atomic validation; resets review |
| GET | `/activities/{id}/report` | HTML report; `?download=1` for attachment |
| GET | `/activities/{id}/export` | JSON attachment |
| PATCH | `/records/{id}` | Update title and/or fields (fields replaced as a whole); category and source unchanged |
| DELETE | `/records/{id}` | Permanent delete |
| POST | `/records/{id}/confirm` | Confirm |
| POST | `/records/{id}/reopen` | Return to review |
| POST | `/records/{id}/evidence` | `{"file_ids": [...]}` (≤ 100, same workspace); replaces links |
| POST | `/records/{id}/keep-separate` | Dismiss duplicate hint |
| GET | `/files/{id}` | Download original |
| GET | `/files/{id}/deletion` | What deleting the file would affect (counts and draft titles) |
| DELETE | `/files/{id}` | Hard delete of the file and what was imported from it (§7 File deletion) |
| GET | `/files/{id}/content` | Inline image/audio/video only |
| POST | `/files/{id}/process` | Audio transcription for `audio` purpose when configured, otherwise `available:false` (§7 Audio transcription) |
| GET | `/files/{id}/preview` | Raw `.xlsx` preview and workbook review |
| POST | `/files/{id}/rows` | Exclude or restore worksheet rows |
| POST | `/files/{id}/columns` | Anonymize / not-a-name column setting |
| POST | `/files/{id}/resolutions` | Mark or unmark a checklist item |
| POST | `/files/{id}/map` | Manual mapping |
| GET | `/files/{id}/survey` | Questionnaire setup proposal per sheet |
| POST | `/files/{id}/survey` | Import one sheet with confirmed question types |
| POST | `/activities/{id}/impact-generate` | AI drafting: `action` `preview` (no network), `draft` (one topic, `confirmed:true`), `verify`, `integrate` (`record_ids`, `confirmed:true`); 503 without `OPENAI_API_KEY` |
| GET | `/impact-topics` | Built-in topics, `ai_enabled`, model, budget |
| POST | `/impact-topics/expand` | `{name}` → suggested search words (sends only the topic text) |
| GET/POST | `/impact-examples` | Style example library; POST `{heading, explanation, tags}` or `{record_id}` of a confirmed impact |
| DELETE | `/impact-examples/{id}` | Remove an example |
| POST | `/demo` | Create or return the synthetic sample (`{}`) |
| GET | `/projects` | List with `activity_count`, `record_count`, `pending_count`, `field_count`, `last_activity_at` |
| POST | `/projects` | Create `{name, description, fields?}` |
| GET | `/projects/{id}` | Project, `fields`, `activities` (list rows), `summary` |
| PATCH | `/projects/{id}` | `name`, `description` (send both) and optionally the full `fields` list; renames linked activities' `project_name` |
| POST | `/projects/{id}/delete` | Only when no activity belongs to it |
| GET | `/projects/{id}/export` | JSON attachment: project plus every activity response in it |

Project `summary`: `activity_count`, `record_count`, `confirmed_count`, `pending_count`, confirmed and all-active attendances and person-hours (sums of the activity summaries), and `organization_count` (distinct organizations across confirmed records).

There are no routes for deleting workspaces, reprocessing a file, or background jobs.

## 10 User interface

Bilingual UI (Traditional Chinese for Taiwan by default, English), single page, hash navigation.

### Unsaved work (drafts in the browser)

Leaving in the middle of work never needs a restart. Drafts stay in the user's browser only (never sent to the server):
- **Any dialog** (`static/app.js`): typed fields (text, number, date and similar inputs, text areas, editable text) are
  kept in `localStorage` (`fieldnote-form:<activity>:<key>`) half a second after typing and at once when the dialog
  closes or the page is left. The key is a hash of the dialog title, the text it shows (file/record names) and its
  starting values, taken shortly after it opens, so a draft only comes back in the same dialog for the same item and
  starting content. Reopening it shows 「這個視窗有 … 未儲存的修改」 with **還原** / **捨棄**; restoring fills the
  fields and sends `input` events so each editor takes them up. Selects, checkboxes and radios are not kept, because
  changing them can trigger actions (switching purpose, loading a sheet). A successful submit removes the draft;
  drafts older than 14 days are dropped. Dialogs marked `data-no-draft` keep their own drafts (記錄觀察).
- **記錄觀察**: its own IndexedDB draft including photos and an open AI review (see Observation notes).
- **撰寫衝擊** (writing desk): an edited or new Impact is kept (`fieldnote-desk:<activity>:<id|new>`: title, fields,
  chosen citations, version) after every change and when leaving the desk or the page; leaving no longer asks to
  discard. Opening the same Impact again asks to restore it; a draft made on an older saved version is dropped.
  Saving removes it.

### Interface language

- A switch at the bottom of the sidebar (中文 / English) changes the language immediately. The choice is kept in `localStorage` (`activity-manager-lang`; unreadable storage falls back to 中文). Switching re-renders the current page from the server and keeps unsaved text: the Impact writing desk keeps its in-memory draft, and other page inputs (by id) and unsaved project shared-field rows are restored. Dialogs make the sidebar inert, so the switch is not reachable while one is open.
- Frontend text lives in one catalog, `static/i18n.js` (`key: [English, 中文]`, `t(key, params)`, plural `{one, other}` for English). Backend text lives in one catalog, `localization.py` (`t(key, lang, **params)`). Code uses keys, never inline strings; `tests/test_i18n_frontend.py` and `tests/test_i18n_backend.py` check completeness, placeholders and unused/missing keys.
- The browser sends `X-Lang: zh-TW|en` with every API call; links that cannot send headers (report iframe, report download, JSON exports) add `?lang=`. The header wins over the query; default `zh-TW`. Error JSON is `{error, code}` (`code` = catalog key). Review hints, file warnings, queue/checklist texts, `records[].source_label` and the HTML report (`<html lang>`, labels, dates `YYYY/MM/DD` in 中文) follow the request language.
- Stored data stays language-neutral where practical: `files.warning` stores catalog keys and parameters; `source.label`, `source.inferred`, suggestion notes and AI draft warnings are stored in canonical English and translated when read. Legacy stored warnings are translated when they match known messages (including several joined messages); unknown text is shown as stored. Record titles, survey content, impact source units (fingerprinted for citations) and stored survey statistics text are user/source data and are not translated. Stored questionnaire exclusion reasons remain 重複作答/無效作答/測試資料/其他 (displayed through `reason_labels`).
- AI prompts and AI-written impact text are always Traditional Chinese, whatever the UI language.
- Not translated: proper nouns and format names (Excel, AI, OpenAI, Groq, Whisper, BM25, RAG, OCR, KOL, SDG, PDF, JSON, CSV, HTML, URL), model and file names, internal keys, enum and DB values (only their labels), developer docs, code comments, test names.
- Glossary (zh-TW): Stakeholders 利害關係人 · Inputs 投入 · Outputs 產出 · Impact 衝擊 · Observations 觀察紀錄 · Activity 活動 · Project 專案 · Evidence 佐證資料 · Data 資料 · Review 審核 · Report 報告 · Overview 總覽 · record 紀錄 · draft 草稿 · citation 引用 · source 來源 · confirm 確認 · pending review 待審核 · excluded 已排除 · questionnaire 問卷 · workbook view 工作表檢視 · upload 上傳 · transcript 逐字稿 · topic 主題 · integrate 整合 · example library 範例庫.

### Pages

| Page | Behavior |
|---|---|
| Activities | Start page. Search, status filter, project filter, organization, period, file/record counts, update date |
| Projects | Project list; project page with summary cards, shared-field editor (add, reorder, rename, remove), its activities, JSON export, new activity in project |
| Overview | All-active / confirmed-only switch, category counts, review progress, field coverage, attendance and person-hour summaries, two charts |
| Data | Category tabs (`#activity/{id}/data/{category}` selects one), editable cells, detail drawer (source file bar with open / workbook view / original row / download at the top), configurable columns, search/filter/sort, table or grouped view, 50 rows per page, select page, confirm / return / edit selected / exclude / delete |
| Evidence | Uploads (Excel upload asks for the file type; evidence upload asks for the purpose, with `Other` for files that are only supporting evidence) with status and warnings; clicking a file row opens a side drawer like the Data detail drawer (the same source file bar at the top: open original, workbook view, download; then file details, purpose, preparation and review status, processing warnings, questionnaire column statistics, related records, and actions: open original, Questionnaire setup, workbook view, prepared content, download, delete with a confirmation listing what is affected); media preview, linked records, human descriptions, workbook view (all rows and columns with colours, keep/exclude per row, 匿名化 per column, 待處理 checklist) and manual mapping, Questionnaire setup (worksheet, checklist with link to the workbook view, suggested type per column, rating order and positive options with a confirmation tick) |
| Review | Queues for pending, missing fields, duplicates, conflicts, media, inferred values, suggestions and missing evidence |
| Report | Embedded report preview, HTML download, print |

Select page selects only the visible filtered page; changing search, filter or page clears selection. Grouped view closes a group once its last pending record is confirmed.

## 11 Tests

Run `python -m unittest discover -s tests -v` from the project root. Tests use a temporary data directory. `tests/test_app.py` (17 tests) covers CRUD and persistence, invalid input, record deletion, bulk-action ownership, media placeholder without fabricated data, whole-workbook Excel import with option-list skipping, renamed sheets and late headers, header variants, survey setup, report columns and pending exclusion, atomic import failure, English UI text, host/origin checks with HTML escaping, project CRUD and activity linking, shared-field validation (create, PATCH, batch edit, mapping), project summary and export, and `custom_fields` in the adapter context.

`tests/test_survey.py` (13 tests, synthetic data, generated `.xlsx`) covers type proposals without timestamp or known scale, commas not implying multiple choice, rating confirmation and identity-column rules, the user's positive options, multiple-choice `其他` and percentages, open-answer provenance without identity values, suggestions instead of impact, inference hints, session hours, questionnaire upload → setup → import (original file unchanged, double import rejected), auto-detected survey sheets and the AI payload (no AI records, observations, names, e-mails or phone numbers). `tests/test_ai_impact.py` (4 tests) mocks the API. `tests/test_sheet_review.py` (9 tests, synthetic `.xlsx` with `styles.xml`) covers fill colours, duplicate groups across identity columns, the name heuristic, identical sheets, import blocked until duplicates and name-like columns are resolved, exclusions applied without automatic deduplication, restore, anonymize as `row{N}` with no originals stored, masked mapping, and upgrading an old database.

`tests/test_evidence_integration.py` (10 tests, synthetic) covers choice detection by repetition (a checkbox column without `複選`, parentheses, commas alone, few respondents, single by repetition), the separator in the confirmed config, column statistics including `約略統計`, the survey purpose upload flow, stored statistics, grouped Impact source units (cells, summaries, statistics, unchanged fingerprints) and file deletion (impact listing, removal, stale drafts blocked from confirmation). One further test checks column J of the real `Response.xlsx` read-only (types and counts only) and is skipped unless the file is present or `FIELDNOTE_RESPONSE_XLSX` points to it.

`tests/test_audio_transcribe.py` (10 tests, synthetic bytes, mocked HTTP, no network) covers the hand-built multipart body, prompt building and length, punctuation normalisation, Groq error handling without leaking the key, no key → unavailable, saving for review with provenance, overwrite/revision checks, segment validation in PATCH, segment source units and stale citations after re-transcription.

`tests/test_impact_ai.py` (17 tests, synthetic workbook, mocked OpenAI opener, no network) covers masking (full and given names, patterns, missing original warning), whole vs retrieval mode, program statistics always sent, tree exclusion, unconfirmed sources, every verification flag, inline labels, style examples never citable, drafts saved with valid citations/fingerprints and stale after a source change, regeneration with draft versions, one request per topic, send confirmation, integration (pending finals, integrated drafts excluded from summary and report, release on deletion), `ai_enabled` without leaking the key, custom topic expansion and the example library.

`tests/test_merge_integration.py` verifies that an upload with both an Excel preparation purpose and questionnaire file type retains project fields, waits for setup, imports pending records and exposes the imported answer text as Impact sources. Browser checks for the merge use synthetic data and cover Projects, questionnaire setup, row exclusion and retained source-cell navigation. Passing tests do not establish extraction accuracy on client workbooks.

## 12 Open decisions

These need agreement before implementation:

- Custom-field automatic header matching and report labels are implemented. Future changes to matching rules or required template columns need agreement with the client.
- Activity types inside a project with different field sets (not implemented; one field set per project).

- Client confirmation of hierarchy, required fields, person/attendance definitions, aggregation periods, review responsibilities and the formal report format.
- C's media extraction: service, SDK, model, privacy approval, cost, timeouts. Calls run synchronously in the upload request today; long media needs a background design.
- Document extraction for PDF/DOCX/CSV.
- Deduplication and file reprocessing; workspace deletion (file deletion is implemented as a hard delete).
- Authentication, per-reviewer history, hosting.
- Whether Excel layouts beyond the three above and the feedback survey must be supported automatically or through manual mapping.
- Outputs results (works, awards: `output_item`/`output_quantity`/`output_unit`, labelled 成果項目（作品、獎項等）) are entered manually or adopted from documents; the Excel import does not map them yet. Participant group and partner organization are entered manually today.
- Survey keyword suggestions (intention, discovery) are tuned on one form; they stay suggestions until the client agrees on impact indicators.
- Questionnaire configurations are not saved for reuse; each import is configured again. CSV questionnaires are not parsed.

If code and this document differ, report the mismatch before changing a shared contract, then update this file in the same change.

## Related-record navigation (2026-12-03)

Uploaded-file and worksheet details show an SROI items link with a small arrow beside Related records. It closes the detail drawer and opens the current activity’s SROI items tab with category, search, status and pagination reset to the default active-record view. Individual related-record titles continue to open their details.

## Document data for reports (2026-12-03)

This section extends the planning-only document behavior above. The document scan reads each page once for both
existing planning metadata and `report_items` for **stakeholders, inputs and outputs**. It does not create Impact
prose or confirm report records. Existing documents are not automatically rescanned after code updates.

- `report_items`: up to 100 items. Each has `category`, `title`, `nature` (`actual`, `planned`, `unclear`),
  `fields`, `scope`, `quote` (up to 1,500 characters), and `page` (1–10). Scope can state activity name, full date,
  reporting period, subject, counting measure and coverage. Each item has a server-derived content key; order changes
  do not change its identity. Manual preparation works without an AI key.
- New built-in fields: stakeholders `audience`; inputs `financial_amount`, `currency`; outputs `session_count`,
  `output_item`, `output_quantity`, `output_unit`, plus the existing separate unique-person/registration/response counts.
  All three categories support `content_description` and `data_nature`. Legacy records default to actual.
  Currency is required with money. Numeric values must be finite and nonnegative; count fields must be integers.
  Numbers also have upper limits that catch typing mistakes (`server.FIELD_MAX`, e.g. 10,000,000 participants,
  10,000 working hours per person).
- During extraction every number must be explicitly supported by Arabic numerals in its quotation; unsupported
  Chinese-number-only quantities stay descriptions. No inferred totals, unit conversions, unique-person estimates
  or achieved impacts. Exact source-text quotation checks apply to TXT/DOCX; image/PDF quotes require visual review.
  `participant_count` requires an attendance-visits basis; unique people, registrations and responses use separate fields.
- Existing preparation save/confirm retains `report_items` and derives prepared text from reviewed fields/quotes.
  Source confirmation does not adopt or confirm any report item. Planning candidates retain their nature.
- `POST /api/files/{id}/report-adopt`: select item `key`, preparation `revision`, `target` (`new`, `link`, `update`),
  and `record_id` for existing targets. Preview returns destination title, field changes, original quotation, scope,
  and fingerprint. Confirmation requires `confirmed:true` and that fingerprint. `selections` supports an atomic batch
  with a combined preview/fingerprint. A stale source, target or decision rejects the request; any batch failure rolls
  back all its changes. Targets must belong to this activity and category, with compatible actual/planned nature.
- New adoption creates a pending record; link-only adds a source without changing values; update previews and replaces
  matching fields. Sources are retained as `source.document_links` snapshots and evidence links. Repeated adoption
  cannot silently create a second record. An explicit update can replace an older quotation of the same file/scope;
  previous snapshots remain in change history. Different scopes and currencies remain distinct.
- File details provide **Use this data → destination → preview → confirm** and links to adopted records. Activity metadata
  application and clue adoption share that interaction wording; metadata application now has an explicit preview stage.
  The UI file purpose `excel` is named **Input statistics table / 投入統計表**; the stored purpose and import behavior stay compatible.
- Document comparisons reuse Review > Data conflicts, its source cards, adopt/both/edit/undo operations and decisions.
  They compare within/across documents and with existing records. Actual and planned items are separate. Missing scope
  becomes a scope-check card rather than a definite contradiction. Exact duplicates prompt review; different currencies,
  material units, scopes and counting bases are not combined. Both-sources decisions require a scope explanation.
- Unreviewed extraction cannot remove existing confirmed report totals. Once its source is confirmed, unresolved
  document comparisons (and nonselected alternatives) are withheld from report totals. Stable content identities keep
  decisions valid after adoption; changed source content/values create new decisions. Count-correction controls meant
  for imported attendance data are not offered on document comparison cards.
- Editing, rescanning or changing the purpose of a document reopens only citing confirmed records. Missing/changed
  quotations prevent reconfirmation until rechecked/replaced. Saved source snapshots survive for traceability.
- Both the slide table and full HTML report render approved audience, descriptions, money/currency, sessions and
  deliverables. Confirmed planning references appear separately and do not enter actual totals; unclear nature is not
  reportable. Existing manually edited slide text is preserved; updated generated text remains available through Reset.

Validation uses synthetic sources and mocked extraction only; no uploaded client document or live AI call is needed.

Source-maintenance details: document updates preview the old quotations they replace, including obsolete quotations
whose scope was corrected. Record details also offer `POST /api/records/{id}/document-source-remove`: first preview,
then confirm with a fingerprint. This preserves the record and original file, retains the removed snapshot in history,
and returns the record to review. Equal source data can be linked to the existing record selected on a duplicate card;
blank destination fields are complements rather than contradictory values. Missing-field hints follow the actual
record type (audience, finance, deliverables, sessions or descriptions), without asking for unrelated attendance/personnel fields.

## Document entry discoverability follow-up (2026-12-03)

Document details always show Report data and a Prepare report data button, including empty or legacy preparations.
Supported legacy planning fields (target group, planned resources/activities/participants) appear as editable planned
report drafts in the preparation editor when no report_items property has been saved; opening the editor writes
nothing. Adoption remains an explicit user choice. Raw file actions are named Original worksheet/image/document/audio/video.
When a date source lacks full year/month/day, the activity-application form retains the existing date, explains why,
and disables unchanged application. A user-entered complete date still needs preview and confirmation before saving.

Legacy empty-array follow-up: report preparation treats absent or empty `report_items` as legacy content when it has
not been explicitly reviewed. It displays the supported planning fields directly in document details and seeds editable
planned report drafts in the editor. `report_items_reviewed` (document-only boolean) records a deliberate save, including
intentional removal of all report drafts, so removed rows do not reappear. This does not adopt records automatically.

## Grouped document presentation (2026-12-03)

Document details show report data in category order (stakeholders, inputs, outputs), then group all values of one
field together. Every value retains its nature, quotation and page; monetary and quantity values keep currency/unit
context. Quotations are collapsed until opened. This presentation does not merge or sum the stored records.
Preparation editors and the destination picker use the same category groups while retaining original item indexes
and keys. Raw planning rows are grouped by exact field type under Activity information and source notes; report-mapped
planning fields are not repeated in the read-only metadata section. Grouping does not change adoption or review rules.

Grouped text editing: each nonnumeric report value in document details has an inline Edit action with a multiline
input, Save and Cancel. The original array index is kept across visual grouping, so editing one audience value
cannot replace another. Saving uses preparation revision checking, retains quotation/page/provenance, and marks the
source pending review; citing confirmed records are reopened by the existing source lifecycle. Cancelling writes
nothing. Legacy planning-derived report drafts can be edited in the same place before adoption.

## One questionnaire, one place (2026-12-04)

Questionnaire records stay stored per question in their categories (ratings `impact`; choice and open questions
`observations`; respondents/speakers/session `stakeholders`/`inputs`/`outputs`), so reports and impact writing are
unchanged. The screens group them by source file and sheet (`source.file_id` + `source.sheet_name` of records with
`source.survey`):

- Review: every queue shows matching questionnaire records as one card per questionnaire above the other records,
  in sections Rating questions (`rating_distribution`), Choice questions (`*_counts`), Open questions (`open_text`) and
  Inferred from the questionnaire (records without a rule). **Confirm this questionnaire** confirms all its pending
  records in one request (`POST /activities/{id}/confirm`); single questions can still be opened, edited or excluded.
- Data: a **Questionnaires / 問卷** tab (count = questionnaires) shows the same cards. The Observations tab no longer
  lists questionnaire questions; it keeps field notes, descriptions and transcripts.
- Pagination counts only the records outside the cards.

## From an uploaded file to its SROI data (2026-12-04)

- In uploaded-file and worksheet details, the **SROI data →** link and every related-record title open SROI data
  showing only that file's (or worksheet's) related records (`uploadedFileUsage`), all statuses included, with a banner
  “只顯示與「…」相關的 N 筆紀錄” and **Show all records**. A record title also selects its tab (questionnaire records:
  Questionnaires, with the card opened), switches to the table view on the page holding it, highlights the row
  and scrolls to it. Non-questionnaire Impact records still open their details.
  The filter ends on Show all, choosing a category from Overview, or leaving the SROI data page.
- SROI data and review lists put pending-review records first, then confirmed, then excluded; the chosen sort order
  applies within each group. Questionnaire cards with pending records come first.

## Walk-through fixes (2026-12-10)

- Upload: the same photo, sign-in sheet, document or audio uploaded again to an activity is not stored twice (content
  SHA-256, any name); the batch shows "Original reused", as for workbooks.
- Document scans (`proposal.py`): an item the model got wrong (number not in its quote, quote not in the text) is left
  out and counted in the message instead of failing the scan. An amount whose currency is not written (e.g. only
  「元」) is kept as text in `content_description` (「金額 24,000（未註明幣別，確認時請補上）」).
- Questionnaire cards: 「確認這份問卷」 confirms the records read directly from the answers; values inferred from the
  questionnaire stay pending and are confirmed one by one. Review hint queues (missing fields, inferred values, …)
  list and count only records still pending review.
- An Impact record imported from an uploaded file counts that file as its evidence when confirmed; its row says
  「來自上傳檔案」 instead of 「已連結 0 份上傳資料」.
- Impact desk: saving a new draft moves the URL to the saved draft (the desk no longer resets to a blank one); a
  side-panel button pressed right after typing works on the first click. Integration copies the quantitative results
  of the drafts it used into the final impact, and the final desk lists how many of their sources it no longer cites.
- Impact list: grouped by what reaches the report (pending / in the report / merged material), each row saying
  whether it goes into the report; integration is marked optional. The slide table's Impact cell now lists every
  confirmed Impact (final impacts first) instead of only final impacts when one exists; merged drafts stay out.
- Adopting a clue found in a note returns to the note (it has no uploaded file). 「新增紀錄」 on the Questionnaire tab
  asks for a category.

## Flow and wording pass (2026-12-10)

- Workspace tabs follow the work order: 總覽 · 上傳資料 · SROI 資料 · 審核 · 衝擊 · 報告. Overview starts with one
  suggested next step (upload → finish file setup → review N items → write the impact → check the report).
- Home: with no activities at all, a first-use panel explains the four steps and offers 新增活動 / 開啟範例; "no
  match" is kept for filters. 封存活動 is a plain button and hidden when there is nothing to archive.
- An activity whose only data are observation notes is shown as 草稿, not 已審核.
- SROI data tabs never overlap: questionnaire records (any category) are only under 問卷, so the tab counts add up to
  全部紀錄; the questionnaire tab has no empty "0–0" pager.
- Upload: the purpose is guessed from the file name first (簽到/出席 → sign-in sheet, 問卷/回饋/滿意度 →
  questionnaire, 企劃/計畫書/成果報告 → document), then from the extension. Labels: 問卷, 資料表格. While a batch runs
  the dialog says to keep it open and what Stop does; a file whose processing failed says to set it up by hand.
- Table reading adds 辦理場次 (`session_count`) and 產出成果 (`output_item`; 「短片12部」 → item 短片, quantity 12,
  unit 部) for outputs sheets; the slide table and the appendix list sessions and works, and a row with both a count
  and a work keeps its attendance.
- Slide inputs: hand-written personnel types (志工, 實習生…) keep their own line; only rows without a type are
  「類別未註明的人力」. Rating and choice shares read 「5 分：8 人（66.7%）」; the slide's positive-feedback line now
  also works for numeric scales. Appendix: questionnaire output rows without counts are left out; attendance by
  organization falls back to the participant group.
- Impact sources and citations carry `show_title` / `show_location` / `show_text` (zh-TW) for the desk and for new
  `evidence_reference` text; the original fields and fingerprints are unchanged, so no citation goes stale.
- Confirmations use the app's own dialog (`askConfirm`) for archive, delete, confirming an Impact, leaving an unsaved
  desk (the draft stays in the browser), deleting an example and copying a slide with gaps. Batch delete lists the
  records. Photo people counts have an explicit 「採用為參與人數」 button, and adopting warns when other participant
  counts already exist. Choosing a print-like (fully filled, even) sign-in column warns that it may not be signatures.
- Questionnaire setup: importing with an unconfirmed rating question opens that question instead of only an error.
- Impact list: 新增草稿 is a visible button; 確認衝擊 explains why it is disabled; step 1 reads 撰寫草稿.
- Wording: no developer terms (客戶, API 端點); history names for every recorded action; file details say 「整理內容的
  核對」 and show 「另被其他紀錄引用為佐證」 only when there are such records. English: singular/plural summaries and
  year-month-day dates. Phone widths: record tables scroll inside their panel.

## Questionnaire content in the report is chosen on the 報告 tab (2026-12-13)

Problem: every confirmed rating question used to become a line in the Outputs cell, so a 30-question questionnaire
buried the real outputs. A first fix (an adopt checkbox per category on the Data tab, off by default) added a second
step after confirming, hid confirmed results from the report, and took a lot of space. It is replaced by:

- **Data tab:** questionnaire records are only checked (confirmed) there. The questionnaire card is grouped by question
  type again (rating, choice, open, inferred) and says that report content is chosen on the 報告 tab, with a link.
- **報告 tab:** under the Stakeholders, Inputs and Outputs cells, 「含 N 題問卷結果 · 選擇問卷內容」 opens a list where
  each item is the line it adds to that cell; ticking changes the cell at once. Unconfirmed items cannot be ticked.
- **Defaults** (`survey_usage.py`, stored as `source.survey.sroi_adopted`, missing = no choice):
  - inferred Stakeholders / Inputs / Outputs records go in unless turned off;
  - Outputs lists, per worksheet, its representative ratings only (question text with 整體/總體/滿意/推薦, at most two)
    until any rating of that worksheet is chosen; saving the dialog gives every listed item an explicit choice;
  - Outputs records with neither a count nor a duration are not offered (they write nothing).
- **Impact cell and Word 衝擊明細:** rating results are never listed; they are evidence cited in impact drafts. The
  Impact list labels them 「問卷結果：可在衝擊草稿中引用，本身不直接列入報告」.
- Statistics, the appendix and exports count ratings as data; inferred records switched off are left out.
- A manual slide edit saved before any choice existed (no signature) is kept; one saved after is set aside with
  「採用已變更」 when the cell's questionnaire content changes.
- `POST /api/activities/{id}/survey-usage {record_ids, adopted}` sets the choice; turning on needs a confirmed,
  unblocked, actual record.

## Office downloads, duplicating an activity, reusing questionnaire settings (2026-12-10)

- **Office downloads.** The report tab's download menu offers PowerPoint, Word, Excel and the existing web page.
  `GET /api/activities/{id}/export?format=pptx|docx|xlsx` (office_export.py, standard library only) builds:
  - pptx: one 16:9 slide with the four-column SROI table, using the same cells as the slide table.
  - docx: the same four sections, then the details of every confirmed impact (text without citation markers,
    quantitative results, method, limitations, evidence).
  - xlsx: the slide table, then one sheet per category (stakeholders, inputs, outputs, impact, observations) with
    title, review status, fields and source.
  All slide outputs (pptx, the web page download, the copied table and the 報告 tab preview) use the client layout:
  a blue band (#3AA9CB) with the activity name in white and a narrow light box (#E6F3F8) at its right end for the
  logo, green headings (#7CCF3A), pale green cells (#EEF7E8), a blue footer band, and columns of 16/17/33/34%.
  The logo itself is not drawn; the box is left empty.
  Without `format` the route is still the JSON export. Before downloading, pending slide edits are saved, and the
  person is asked to confirm when the table still has gaps.
- **Duplicate activity.** 「複製活動」 on the overview's activity information. `POST /api/activities/{id}/duplicate`
  with `{activity_name, activity_date, copy_inputs}` creates a new activity with the same project, organisation,
  reporting period, time and location. When `copy_inputs` is true, the non-excluded Inputs are copied as pending
  records (source: manual, 「複製自「…」」, with `copied_from`). Files, outputs, impacts and notes are not copied.
  The new activity's history has an `activity_duplicated` event.
- **Reusing questionnaire settings.** For a worksheet with no saved settings, `GET /api/files/{id}/survey` returns
  `earlier_config`: the saved settings of another questionnaire whose questions match by header text (at least half of
  the non-identity questions, and at least two). Candidates in the same activity win, then the same project, then
  the most recent. Question types and separators are reused. A rating keeps its order and positive answers, and counts
  as confirmed, only when it offers the same answers as before. The setup dialog offers 「沿用設定」. Nothing is
  applied until the person chooses it.

## Find and replace (2026-12-05)

SROI data and Review have a **Find & replace / 尋找與取代** button (`find_replace.py`).
`POST /api/activities/{id}/replace` with `find` (1–200 chars), `replace` (≤500) and optional `match_case` (default
false) returns every match as `{key: "<record_id>:<field>", record_id, title, category, status, field, before, after}`
(≤2,000). Only record titles and string fields are searched; numbers, `activity_date` and stored codes
(`data_nature`, `personnel_type`, `contribution_stage`, `currency`, `attendance_status`) are not. Excluded and
integrated records are skipped. Adding `keys` (the ticked matches) and `confirmed: true` replaces only those, in one
transaction; a key that no longer matches (text changed since the preview) rejects the whole request with 409.
Changed records return to pending review and each gets a `replaced` change-history event with before/after values.
The dialog prefills the current search text, highlights matches, shows the result per match and lets the person untick any.

## Observation note (2026-12-05)

The activity header has **Write a note / 記錄觀察**: a small document editor (no other fields) for what no uploaded
file records. Photos sit in the text where they belong: paste (Ctrl+V), drag, **Insert photo** from the computer, or
pick an uploaded photo. New images (JPG/PNG/WebP, ≤12 MB) stay in the browser until Save, then upload as purpose
`photo` without automatic description; cancelling uploads nothing. Pasted text is inserted as plain text.
There is no rich formatting (no bold, sizes or colours: AI tidy-up, clues and Impact citations read plain text only).
Lists work like a word processor: **條列** / **編號** (or typing 「- 」/「* 」 or 「1. 」 at a line start) make the
browser's own bulleted / numbered list, Enter adds an item and Enter on an empty item ends it. They are saved as
plain-text 「• 」 / 「1. 」 lines and shown as lists again in the editor, drafts, details and review. **重點** puts 【重點】 at the start of the line
(again to remove it); such lines are highlighted in the note details and the review view, and AI tidy-up keeps
【重點】 and list markers, tidying each list item on its own. Ctrl/⌘+S saves.
**Drafts**: the editor content, including not-yet-uploaded photos, is kept in this browser's IndexedDB
(`fieldnote-notes`, one draft per activity) shortly after every change. Opening the editor again restores it with
「已還原 … 未存的草稿」 and **捨棄草稿**. An open AI review is part of the draft (suggestions, edits to them,
rejections, 〔待補〕 questions and the original), so reopening returns to the same review; accepted notes keep their
`original_text`. A pending change is written at once when the editor closes or the page is left. Saving the note
removes the draft; cancelling keeps it. Drafts never reach the
server; on a shared computer they stay in that browser until saved or discarded.
The record keeps `source.doc` (`[{text}|{photo: file_id}]` in order, shown with photos in place in the note details)
and `content_description` as plain text with 〔照片：<file name>〕 at each photo position; every photo is linked as evidence.
For **AI 整理** the note is split into paragraphs at blank lines (a photo also ends a paragraph); only the paragraph
texts are sent (never the images), and photos stay where they are.
After saving, every photo in the note that has no description yet is described automatically (`POST /files/{id}/process`
with `context`: the nearest text block before and after it, ≤1,500 characters, identity names masked). The model uses
that text only when it fits the image and never takes facts from it that the photo does not show; otherwise it ignores
it. `photo_extraction.context_match` (`none | matches | partly | unrelated`) and `context` are stored and shown in
the photo editor (「已參考筆記中照片前後的文字來解讀」 / 「…只有部分符合」 / 「…對不上，已忽略」). Photos that already
have a description are not changed. Saving creates one `observations` record, confirmed straight away (no review step), (`content_description`
= the text, title 「觀察：<first line>」, source `{kind: "manual", label: "人工紀錄"}`) and links the photos as evidence
(`POST /records/{id}/evidence`). It can be cited when writing Impact like any observation; it never enters the report directly.

Note tidy-up and clues (`notes.py`):
- **AI 整理** (`POST /api/activities/{id}/note-polish {paragraphs}` → `{rewrites: [{index, text}], gaps}`) rewrites
  each paragraph on its own (no merging or splitting; unchanged, repeated or out-of-range rewrites are dropped) into complete sentences with
  no facts added (counts, times, names, quotes, reactions, outcomes); activity name/date/location only complete
  sentences the note already implies. Missing information becomes 〔待補：…〕 in the text and in `gaps` (≤10).
  Questionnaire identity names and contact details are replaced by numbered placeholders ⟦n⟧ before the call and
  restored after. Nothing is stored; the run is logged like other AI runs. The dialog then asks 「我這樣理解有對嗎？」
  and shows the note as a document with suggested edits: each rewritten paragraph sits in place with a light blue
  highlight and can be edited directly; hovering it offers **看原文** (original shown struck through above) and
  **拒絕** / **改用建議**. Unchanged paragraphs and photos appear as written. A bottom bar 「✦ AI 整理建議・N 處」 has
  **拒絕** (back to the original in the editor) and **✓ 接受** (the chosen versions go back into the editor to keep
  writing; the note keeps `original_text` / `ai_polished`). Saving with 〔待補〕 left asks first.
  The model may not finish an unfinished sentence with its own ending or inference; it keeps the sentence or adds
  〔待補：…〕.
- The note record keeps `source.note: true`, and `original_text` / `ai_polished` when tidied. It is confirmed on save.
- Then `POST /api/records/{id}/clues` extracts clues from the confirmed note with the same model, rules and
  verification as files. They are stored with the note's record id in `clues.file_id` (revision 0) and count only
  while the note is confirmed and unchanged since extraction (`created_at ≥ record.updated_at`). They feed data
  conflicts and are listed in the note's details (adopt / view / extract again). Adopted records reference the
  note as `source.note_id` (also inside `clue_links`), never as `file_id`, and get no file evidence link.
