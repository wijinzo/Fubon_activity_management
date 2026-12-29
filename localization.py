"""Backend message catalog (Traditional Chinese, Taiwan / English) and presentation labels.

Storage keys, enum values and raw user data are never translated. Everything a person reads goes through
`t(key, lang=None, **params)`; `lang=None` means the language of the current request (a contextvar set by
server.application), and outside a request the default zh-TW.

- normalize_lang(value) → "zh-TW" | "en" (zh, zh-TW, zh-Hant… → zh-TW; en* → en; anything else → zh-TW)
- t() returns a Msg: a str in the chosen language that also remembers its key and params, so callers that
  persist a message can store the key (encode_messages) and translate it again on read (decode_messages).
- localize_text(text) translates known legacy strings (old stored English or Chinese text, either language of
  any catalog template); unknown text is returned unchanged.
"""
from contextlib import contextmanager
import contextvars
from functools import lru_cache
import json
import re

DEFAULT_LANG = "zh-TW"
LANGS = ("zh-TW", "en")
_current = contextvars.ContextVar("fieldnote_lang", default=DEFAULT_LANG)


def normalize_lang(value):
    text = str(value or "").strip().replace("_", "-").lower()
    if text.startswith("en"):
        return "en"
    return DEFAULT_LANG


def get_lang():
    return _current.get()


def set_lang(lang):
    """Set the language for the current context; returns a token for reset_lang."""
    return _current.set(normalize_lang(lang))


def reset_lang(token):
    _current.reset(token)


@contextmanager
def use_lang(lang):
    token = set_lang(lang)
    try:
        yield normalize_lang(lang)
    finally:
        reset_lang(token)


def _lang(lang):
    return normalize_lang(lang) if lang else get_lang()


def html_lang(lang=None):
    return "en" if _lang(lang) == "en" else "zh-Hant-TW"


# ---------------------------------------------------------------- catalog

def _m(en, zh):
    return {"en": en, "zh-TW": zh}


MESSAGES = {

    'document_report.description': _m('Description', '內容說明'),
    'document_report.err.items': _m('Invalid document report items. Check category, fields, source quotation and scope.', '檔案SROI 資料無效，請檢查分類、欄位、原文與範圍。'),
    'document_report.err.currency': _m('Specify the currency for a financial amount.', '經費金額需註明幣別。'),
    'document_report.err.measure': _m('Attendance visits require an explicit counting basis. Use the separate fields for unique people, registrations and responses.', '出席人次需註明計算口徑；不重複人數、報名數與回覆數請使用各自欄位。'),
    'document_report.err.target': _m('Choose a current item in the same category and activity.', '請選擇同一活動、同一分類的有效項目。'),
    'document_report.err.duplicate': _m('This content is already used or duplicates an existing item. Link it to that item instead.', '這份內容已採用或與既有項目重複，請選擇補充至既有項目。'),
    'document_report.err.nature': _m('Clarify whether the content is planned or actual; do not mix their destinations.', '請確認資料是規劃或實際內容，兩種性質不能混入同一項目。'),
    'document_report.err.conflicts': _m('Resolve the related Data conflicts before using or confirming this item.', '請先在「資料矛盾」處理相關差異，再採用或確認此項目。'),
    'document_report.err.stale': _m('The document source changed or was removed. Recheck or replace its quotation before confirmation.', '檔案來源已變更或移除，請重新核對或替換引用後再確認。'),
    'document_report.err.note': _m('Explain why both sources apply to different scopes.', '請說明兩份資料各自適用的範圍。'),
    'document_report.document_value': _m('Document and record values differ for the same scope.', '檔案與紀錄在相同範圍有不同數值。'),
    'document_report.document_duplicate': _m('Possible duplicate document data. Check scope before adding it to the report.', '檔案資料可能重複，納入報告前請核對範圍。'),
    'document_report.document_scope': _m('Document descriptions differ or their comparison scope is incomplete. Check both sources.', '檔案描述不同或比對範圍不完整，請核對兩邊來源。'),
    'document_report.planning': _m('Planning references', '規劃參考'),
    'document_report.source': _m('Document source', '檔案來源'),
    'document_report.conflict_help': _m('Use a source, edit the data, or keep both with a scope note. Unresolved document data is held out of report totals.', '可採用其中一份、修改資料，或說明範圍後保留雙方；未處理的檔案差異不納入報告統計。'),

    'proposal.err.read': _m('Cannot read this planning document. Use an unencrypted PDF (up to 10 pages), DOCX with readable text, UTF-8/UTF-16 TXT, or an image. Text limit: 50,000 characters.', '無法讀取企劃檔案。請使用未加密 PDF（最多 10 頁）、含可讀文字的 DOCX、UTF-8／UTF-16 TXT 或圖片，文字上限 50,000 字元。'),
    'proposal.err.items': _m('Invalid planning fields. Use at most 100 items with values and source quotations.', '企劃欄位無效，最多 100 項，每項需有內容及原文引用。'),
    'proposal.err.quote': _m('A quotation does not match the source text; the previous result was preserved.', '引用與原文不符，已保留原本的整理結果。'),
    'proposal.err.empty': _m('No readable planning information found. The previous result was preserved; enter it manually or use a clearer source.', '未找到可讀的企劃資訊，已保留原本結果。可手動整理或使用更清楚的來源。'),
    'proposal.no_key': _m('OpenAI is not configured. The document is saved and can be prepared manually.', '尚未設定 OpenAI，檔案已儲存，可手動整理。'),
    'proposal.err.consent': _m('Confirm sending the document content to OpenAI.', '請確認將企劃內容傳送至 OpenAI。'),
    'proposal.err.overwrite': _m('Explicitly allow replacing the current prepared document.', '請明確同意取代目前的企劃整理內容。'),
    'proposal.skipped': _m(' {n} item(s) could not be read reliably and were left out; add them by hand if needed.', '另有 {n} 項無法可靠讀取，已略過，需要的話請手動新增。'),
    'document_report.amount_no_currency': _m('Amount {amount} (currency not stated: add it when confirming)', '金額 {amount}（未註明幣別，確認時請補上）'),
    'proposal.done': _m('Document data prepared. Review the source, data nature and report destinations.', '檔案資料已整理完成，請核對來源、資料性質與報告用途。'),
    'proposal.planned': _m('[Planning only — not actual results]', '【企劃／預計，非實際成果】'),
    'proposal.quote': _m('Source quote', '原文引用'),
    'proposal.page': _m('Page/section {n}', '第 {n} 頁／段'),
    'proposal.field.goal': _m('Activity goal', '活動目標'),
    'proposal.field.target_group': _m('Intended participants', '預計參與對象'),
    'proposal.field.planned_participants': _m('Planned participant count', '預計參與人數'),
    'proposal.field.planned_time': _m('Planned time', '預計時間'),
    'proposal.field.location': _m('Planned venue / location', '預計地點'),
    'proposal.err.apply': _m('Choose a supported planning field and confirm application.', '請選擇支援的企劃欄位並確認帶入。'),
    'proposal.err.confirm_first': _m('Review and confirm the planning reference first.', '請先核對並確認企劃資料。'),
    'proposal.err.activity_changed': _m('The activity value changed. Reopen and check before applying.', '活動欄位已變更，請重新開啟並確認後再帶入。'),
    'proposal.field.planned_date': _m('Planned date', '預計日期'),
    'proposal.field.planned_resources': _m('Planned inputs', '預計投入資源'),
    'proposal.field.planned_activities': _m('Planned activities', '預計執行內容'),
    'proposal.field.expected_outcomes': _m('Expected outcomes', '預期成效'),
    'proposal.field.other': _m('Other planning information', '其他企劃資訊'),
    'count_fix.changed': _m('Related records changed. Review them before undoing this decision.', '相關紀錄已被修改，請先核對，無法直接復原核定。'),
    'count_fix.undo_first': _m('Undo the previous count decision before replacing it.', '請先復原原本的人數核定，再重新設定。'),
    'count_fix.invalid': _m('Answer all three questions and enter a non-negative whole number.', '請回答三個問題，並輸入非負整數。'),
    'count_fix.date': _m('Enter the date of the session.', '只算某一場時，請填入完整日期。'),
    'count_fix.no_outputs': _m('No active output records are available to replace.', '目前沒有可取代的有效產出紀錄。'),
    'count_fix.title': _m('Reviewed count · {scope}', '人工核定人數・{scope}'),
    'count_fix.source': _m('Human-reviewed count with basis', '附依據的人工核定人數'),
    'count_fix.unique_report': _m('{scope}: {value} unique participants. Basis: {basis}', '{scope}：人工核定 {value} 位不重複參與者。核定依據：{basis}'),
    'count_fix.report_line': _m('{scope}{date}: reviewed {approx}{value} {unit}. Basis: {basis}', '{scope}{date}：人工核定{approx}{value}{unit}。核定依據：{basis}'),
    'count_fix.approx': _m('about ', '約'),
    'count_unit.attended.each': _m('in-person attendances', '人次到場參與'),
    'count_unit.attended.once': _m('unique in-person participants', '位不重複到場參與者'),
    'count_unit.online.each': _m('online attendances', '人次線上參與'),
    'count_unit.online.once': _m('unique online participants', '位不重複線上參與者'),
    'count_unit.registered.each': _m('registrations (not participation)', '人次報名（不計入參與）'),
    'count_unit.registered.once': _m('registered people (not participation)', '位報名者（不計入參與）'),
    'count_unit.responses.each': _m('questionnaire responses (not participation)', '份問卷回覆（不計入參與）'),
    'count_unit.responses.once': _m('respondents (not participation)', '位填答者（不計入參與）'),
    'photo.no_key': _m('OpenAI is not configured. The photo is saved; you can write a description manually.', '尚未設定 OpenAI。照片已儲存，可先手動填寫描述。'),
    'photo.err.consent': _m('Confirm sending this photo to OpenAI.', '請確認將此照片傳送至 OpenAI。'),
    'photo.err.overwrite': _m('Replacing an existing photo description requires explicit overwrite.', '取代既有照片描述需明確同意覆蓋。'),
    'photo.err.format': _m('Use a JPG, JPEG, PNG, WebP or HEIC activity photo.', '請使用 JPG、JPEG、PNG、WebP 或 HEIC 活動照片。'),
    'photo.err.original': _m('Cannot read the original photo.', '無法讀取原始照片。'),
    'photo.err.response': _m('The photo response is invalid. The existing description was preserved.', '照片辨識回應無效，已保留原本的描述。'),
    'photo.visible_text': _m('Visible text (recognition errors corrected)', '畫面上的文字（已整理錯字與斷行）'),
    'photo.limitations': _m('Limitations', '辨識限制'),
    'photo.done': _m('Photo description draft is ready. Review it against the original before confirming.', '照片描述草稿已完成，請對照原圖檢查後再確認。'),
    'attendance.err.pdf_tools': _m('PDF processing needs Poppler (pdfinfo and pdftoppm). Install it or configure FIELDNOTE_PDFINFO and FIELDNOTE_PDFTOPPM.', 'PDF 處理需要 Poppler（pdfinfo、pdftoppm）。請安裝或設定 FIELDNOTE_PDFINFO 與 FIELDNOTE_PDFTOPPM。'),
    'attendance.err.pdf_read': _m('Cannot render this PDF. Check whether it is damaged or password-protected.', '無法轉換此 PDF，請確認檔案是否損毀或有密碼保護。'),
    'attendance.err.pdf_limit': _m('Use a PDF of at most {limit} pages; split longer files before recognition.', '每份 PDF 最多辨識 {limit} 頁，較長檔案請先分成多份。'),
    'attendance.err.pdf_page': _m('Invalid PDF page number.', 'PDF 頁碼無效。'),
    'attendance.done': _m('Recognition complete. Review the session columns and sign-in marks before using the counts.', '辨識完成。請核對場次欄位與簽到筆跡，再採用統計結果。'),
    'attendance.manual_total': _m('Attendance total', '簽到總人次'),
    'attendance.err.count': _m('Enter a whole number from 0 to 10,000,000.', '人數請填 0 到 10,000,000 的整數。'),
    'attendance.err.unique_count': _m('Unique participants must be between the largest session and total visits.', '不重複人數需介於單場最高人數和總人次之間。'),
    'attendance.err.table': _m('Invalid attendance table. Use 1–20 sessions, at most 500 rows, and one valid state per session.', '簽到表格式無效。請使用 1–20 個場次、最多 500 列，每場次需有有效的簽到狀態。'),
    'attendance.err.session_count': _m('The result must contain 1–20 session columns.', '辨識結果需有1–20個場次欄位。'),
    'attendance.err.row_count': _m('The participant list is incomplete or exceeds 500 rows.', '參與名單回傳不完整，或超過500列。'),
    'attendance.err.date': _m('Session {session} has an invalid date. Use YYYY-MM-DD or leave it blank when the year is unknown.', '第{session}個場次的日期格式不正確，應為西元年-月-日；沒有明確年份時應留空。'),
    'attendance.err.row_cells': _m('Participant row {row} must have exactly {expected} attendance cells, matching the session columns.', '第{row}列的簽到格數量與場次欄位不符，應有{expected}格。'),
    'attendance.err.cell_state': _m('Participant row {row}, session {session} has a missing or invalid attendance state.', '第{row}列、第{session}個場次缺少可判讀的簽到狀態。'),
    'attendance.err.cell_box': _m('Participant row {row}, session {session} has an invalid highlight area.', '第{row}列、第{session}個場次的原圖定位框格式不正確。'),
    'attendance.err.cell_page': _m('Participant row {row}, session {session} has an invalid source page.', '第{row}列、第{session}個場次的來源頁碼不正確。'),
    'attendance.err.recognition_page': _m('The AI result on page {page} is incomplete: {detail} Previous saved content is unchanged.', '第{page}頁的AI辨識結果不完整：{detail} 原本已儲存的內容未變動。'),
    'attendance.err.recognition_merge': _m('The recognized pages could not be combined: {detail} Previous saved content is unchanged.', '無法合併各頁辨識結果：{detail} 原本已儲存的內容未變動。'),
    'attendance.err.duplicate_session': _m('Page {page}, session column {session} repeats a session label/date on the same page. Columns cannot be matched safely.', '第{page}頁的第{session}個場次，與同頁其他場次的名稱及日期重複，無法安全對應欄位。'),
    'attendance.err.no_table': _m('No attendance table was recognized. Check the file and its readability; saved content is unchanged.', '沒有辨識出簽到表，請確認檔案內容及清晰度；原本已儲存的內容未變動。'),
    'attendance.err.ocr': _m('Windows Traditional Chinese OCR is unavailable. Use row order or identifiers.', '無法使用 Windows 繁體中文辨識，請改用名冊列序或識別碼。'),
    'attendance.err.identity': _m('Enter an identifier for each participant. The same identifier cannot appear twice in one session.', '請為每位出席者填寫識別碼，同一場次不能重複使用相同識別碼。'),
    'survey_usage.err.request': _m('Choose whether to adopt these questionnaire records.', '請選擇採用或取消採用這些問卷紀錄。'),
    'survey_usage.err.category': _m('Select questionnaire records in Stakeholders, Inputs, Outputs or Impact.', '請選取利害關係人、投入、產出或衝擊分類中的問卷紀錄。'),
    'survey_usage.err.review': _m('Confirm the questionnaire content and resolve blocked records before adopting it.', '請先確認問卷內容，並處理受阻的紀錄後再採用。'),
    'attendance.err.consent': _m('Confirm sending the original attendance image to OpenAI first.', '請先確認將簽到表原圖傳送至 OpenAI。'),
    'attendance.err.overwrite': _m('Existing attendance data requires explicit overwrite.', '已有簽到資料，需明確同意覆蓋。'),
    'attendance.err.original': _m('Cannot read the original image.', '無法讀取原始圖片。'),
    'attendance.err.confirm': _m('Confirm the attendance source before creating output records.', '請先確認簽到來源，再建立產出紀錄。'),
    'attendance.err.columns': _m('Confirm the session columns and resolve all unclear signature cells first.', '請先確認場次欄位，並處理所有待確認的簽到格。'),
    'attendance.err.exported': _m('Outputs already exist for this file. Review or delete those records before creating them again.', '此檔案已建立產出。請先檢查或刪除先前的產出紀錄，再重新建立，避免重複計算。'),
    'attendance.err.stale': _m('Attendance source changed. Update statistics from the sign-in sheet.', '簽到來源已變更，請回到簽到表按「更新統計」。'),
    'attendance.image_only': _m('Automatic recognition supports PDF, JPG, PNG and WebP. For spreadsheets, enter results manually or upload page images.', '自動辨識支援 PDF、JPG、PNG、WebP。試算表可手動整理，或改上傳頁面圖片。'),
    'attendance.local_only': _m('Sign-in sheets are judged in the browser; they are never sent to an AI service.', '簽到表在瀏覽器中判斷簽到格，不會傳送到 AI 服務。'),
    'attendance.no_key': _m('OpenAI is not configured. You can still prepare attendance manually.', '尚未設定 OpenAI，仍可手動整理簽到資料。'),
    'attendance.done': _m('Recognition saved as a draft. Check the session columns and signature states.', '辨識結果已存為草稿，請核對場次欄位與簽到狀態。'),
    'attendance.session': _m('Session 1', '場次 1'),
    'attendance.participants': _m('Activity participants', '活動參與者'),
    'attendance.output_note': _m('Reviewed sign-in marks for {session}; counts are attendances, not unique people. Names and signatures are retained only in the source.', '{session} 已核對的簽到紀錄；此數字為人次，非不重複人數。姓名與簽名僅保留於來源。'),
    "common.null": _m("null", "未提供"),
    # --- request / generic errors (server.application)
    "err.local_only": _m("Only local connections are accepted.", "僅接受本機連線。"),
    "err.cross_origin": _m("Cross-origin requests are not allowed.", "不允許跨來源請求。"),
    "photo.err.context": _m("The note text around the photo is too long.", "照片前後的筆記文字太長。"),
    "note.err.text": _m("Write the note first (up to 10,000 characters).", "請先寫筆記（最多 10,000 字）。"),
    "note.err.no_ai": _m("AI is not configured.", "尚未設定 AI。"),
    "note.err.response": _m("The AI response could not be used. Try again.", "AI 回覆無法使用，請再試一次。"),
    "replace.err.find": _m("Enter the text to find (up to 200 characters).", "請輸入要尋找的文字（最多 200 字）。"),
    "replace.err.replace": _m("The replacement can be up to 500 characters.", "取代文字最多 500 字。"),
    "replace.err.fields": _m("Choose valid fields to search.", "請選擇有效的搜尋欄位。"),
    "replace.err.too_many": _m("More than 2,000 matches. Use a more specific search.", "超過 2,000 處符合，請把搜尋文字寫得更明確。"),
    "replace.err.select": _m("Choose at least one match to replace.", "請至少勾選一處要取代的地方。"),
    "replace.err.changed": _m("The records changed since the preview. Search again.", "紀錄在預覽後有變動，請重新搜尋。"),
    "err.content_type": _m("Content type must be application/json.", "Content-Type 必須是 application/json。"),
    "err.too_large": _m("Request is too large.", "請求內容過大。"),
    "err.invalid_json": _m("Invalid JSON.", "JSON 格式無效。"),
    "err.json_object": _m("JSON must be an object.", "JSON 必須是物件。"),
    "err.page_not_found": _m("Page not found.", "找不到頁面。"),
    "err.endpoint_not_found": _m("This page or action does not exist. Go back and try again.", "找不到這個頁面或功能，請回上一頁再試一次。"),
    "err.server": _m("Server error. Previously saved data has been retained.", "伺服器發生錯誤。先前已儲存的資料均已保留。"),
    "err.method_not_supported": _m("Method not supported.", "不支援此操作方式。"),
    # --- validation
    "err.text_limit": _m("{label} must be text with at most {limit} characters.", "{label}必須是文字，且不超過 {limit} 個字元。"),
    "err.required": _m("{label} is required.", "{label}為必填。"),
    "err.date_format": _m("Use a valid date in YYYY-MM-DD format.", "請輸入有效日期，格式為 YYYY-MM-DD。"),
    "err.project_not_found": _m("Project not found.", "找不到專案。"),
    "err.invalid_project": _m("Invalid project.", "專案無效。"),
    "err.shared_fields_limit": _m("Provide up to 40 shared fields.", "共用欄位最多 40 個。"),
    "err.invalid_shared_field": _m("Invalid shared field.", "共用欄位無效。"),
    "err.unknown_shared_field": _m("Unknown shared field.", "未知的共用欄位。"),
    "err.unknown_category": _m("Unknown record category.", "未知的紀錄類別。"),
    "err.field_type": _m("Field type must be text or number.", "欄位類型必須是文字或數字。"),
    "err.duplicate_field_label": _m("Duplicate field label in {category}: {label}", "{category}中有重複的欄位名稱：{label}"),
    "err.fields_count": _m("Provide 1 to 40 fields as a JSON object.", "請以 JSON 物件提供 1 至 40 個欄位。"),
    "err.field_key_format": _m("Field keys must use lowercase English snake_case.", "欄位代碼必須使用小寫英文 snake_case。"),
    "err.field_value_type": _m("Fields must contain text, finite numbers, booleans or null.", "欄位值必須是文字、有限數字、布林值或 null。"),
    "err.finite_number": _m("Use a finite number.", "請輸入有限的數字。"),
    "err.non_negative_integer": _m("{label} must be a non-negative integer or null.", "{label}必須是非負整數或留空（null）。"),
    'err.number_too_large': _m('{label} looks too large (at most {max}). Check for an extra digit.', '{label} 的數字太大（上限 {max}），請確認是否多打了位數。'),
    "err.non_negative_number": _m("{label} must be a non-negative number or null.", "{label}必須是非負數字或留空（null）。"),
    "err.invalid_source": _m("Invalid source format.", "來源格式無效。"),
    "err.activity_not_found": _m("Activity not found.", "找不到活動。"),
    "err.record_not_found": _m("Record not found.", "找不到紀錄。"),
    "err.activity_not_in_trash": _m("Move the activity to the archive before deleting it permanently.", "請先把活動移到封存區，才能永久刪除。"),
    "clues.err.not_confirmed": _m("Confirm the transcript or prepared content first.", "請先確認逐字稿或整理後的內容。"),
    "clues.err.not_supported": _m("Clues are not taken from questionnaires or attendance sheets.", "問卷與簽到表不擷取線索。"),
    "clues.err.empty": _m("The confirmed content is empty.", "確認後的內容是空的。"),
    "clues.err.not_found": _m("Clue not found.", "找不到這條線索。"),
    "clues.err.already_record": _m("This clue is already a record.", "這條線索已經轉成紀錄了。"),
    "clues.err.not_convertible": _m("Only attendance-type people counts can become a record.", "只有出席、線上或報名人數可以轉成紀錄。"),
    'clues.err.stale': _m('The source changed. Confirm it and extract clues again.', '來源已變更，請重新確認內容並擷取線索。'),
    'clues.err.range': _m('This is a range. Use adoption preview to preserve it without choosing a single count.', '這是數值區間，請透過採用預覽保留範圍，不轉成單一人數。'),
    'clues.err.destination': _m('Choose an available destination in this activity.', '請選擇此活動中可用的帶入位置。'),
    'clues.err.role': _m('Specify the person or organization role first.', '請先確認人員或單位在活動中的角色。'),
    'clues.err.hours': _m('Specify whether these are hours per person or total person-hours.', '請確認這是每人工時或總人時。'),
    'clues.err.date_year': _m('The source quotation must include the stated year.', '日期原文須有明確年份，不自行推測。'),
    'clues.err.person_link': _m('The name differs from this record. Link only, or choose another record.', '姓名與此項目不同，請選擇僅連結來源，或改選其他項目。'),
    'clues.err.changed': _m('The destination changed. Preview again before adopting.', '帶入位置已有變更，請重新預覽後再採用。'),
    'clues.mode_note': _m('Activity format: {value}', '辦理形式：{value}'),
    'clues.online': _m('Online', '線上'),
    'clues.onsite': _m('On site', '實體'),
    'clues.title': _m('{name} ({approx}{number} {unit})', '{name}（{approx}{number}{unit}）'),
    'clues.title.about': _m('approximately ', '約'),
    'clues.title.participants': _m('Activity participation', '活動參與人數'),
    'clues.title.registered': _m('Activity registrations', '活動報名人數'),
    'clues.title.online': _m('Online participation', '線上參與人數'),
    'clues.title.responses': _m('Questionnaire responses', '問卷回覆數'),
    'clues.title.sessions': _m('Activity sessions', '活動辦理場次'),
    'clues.title.duration': _m('Activity duration', '活動辦理時數'),
    'clues.title.staff': _m('Activity staffing', '活動工作人力'),
    'clues.title.photographers': _m('Activity photography staffing', '活動攝影人力'),
    'clues.title.staff_hours': _m('Staff hours per person', '工作人員每人工時'),
    'clues.title.person_hours': _m('Total staff person-hours', '工作人員總人時'),
    'clues.unit.people': _m('people', '人'),
    'clues.unit.sessions': _m('sessions', '場'),
    'clues.unit.hours': _m('hours', '小時'),
    'clues.unit.person_hours': _m('person-hours', '人時'),
    'clues.unit.responses': _m('responses', '份'),
    "conflict.err.unknown": _m("This conflict no longer exists; the data changed.", "這個矛盾已不存在，資料已經變更。"),
    "conflict.err.invalid": _m("Invalid conflict decision.", "矛盾的處理方式不正確。"),
    "conflict.row": _m("row {n}", "第 {n} 列"),
    "conflict.same_sheet_rows": _m("Rows {rows} of the same sheet match except for {field} ({subject}). Are they separate entries (both count) or a typing mistake?",
                                   "同一張表的第 {rows} 列，除了{field}之外內容都一樣（{subject}）。請確認是分開的兩筆（都計算），還是輸入錯誤。"),
    "conflict.same_field": _m("{field} differs between records of the same {subject}.", "同一個「{subject}」的{field}在不同紀錄中不一樣。"),
    "conflict.clue_value": _m("{field}: a source says {clue}, the records add up to {total}.", "{field}：來源中提到 {clue}，紀錄合計為 {total}。"),
    "conflict.approx": _m("{field}: a source says about {clue}, the records add up to {total} (within 10%).", "{field}：來源中提到約 {clue}，紀錄合計為 {total}（差距在 10% 內）。"),
    "conflict.clue_date": _m("A source mentions the date {date}; the records say {dates}.", "來源中提到日期 {date}，紀錄中的日期是 {dates}。"),
    "conflict.clue_mode": _m("Sources disagree on whether the activity was online or on site.", "來源對活動是線上還是實體的說法不一致。"),
    "conflict.responses_title": _m("Questionnaire responses", "問卷回覆數"),
    "conflict.responses_over": _m("{responses} questionnaire responses but only {attendance} attendees.", "問卷回覆 {responses} 份，但參與人數只有 {attendance}。"),
    "conflict.person_hours": _m("{people} people × {hours} hours ≠ {total} person-hours.", "{people} 人 × {hours} 小時 ≠ 人時 {total}。"),
    "conflict.lecturer_hours": _m("A lecturer's hours ({hours}) exceed the activity's hours ({total}).", "講師時數（{hours}）超過活動時數（{total}）。"),
    "conflict.survey_before": _m("Questionnaire answered on {survey}, before the activity date {activity}.", "問卷填寫日期 {survey} 早於活動日期 {activity}。"),
    "conflict.outside_period": _m("Activity dates outside the reporting period {start} – {end}.", "活動日期超出報告期間 {start} – {end}。"),
    "conflict.similar_name": _m("“{a}” and “{b}” differ by one character. Same person or organization?", "「{a}」和「{b}」只差一個字，可能是同一人或同一單位？"),
    "slide.err.invalid": _m("Unknown slide cell or invalid text.", "簡報表的欄位或文字不正確。"),
    "slide.err.too_long": _m("This cell is too long (max 6000 characters).", "這一格太長了（最多 6000 字）。"),
    "err.record_integrated": _m("This draft was integrated into a final impact and is kept for traceability. Delete the final impact first.", "這則草稿已整合進最終衝擊，為了可追溯而保留。請先刪除最終衝擊。"),
    "err.file_not_found": _m("File not found.", "找不到檔案。"),
    "err.citations_stale": _m("Evidence changed. Reopen the Impact workspace and refresh its citations before confirming.",
                              "上傳資料已變更。請重新開啟衝擊工作區並更新引用後再確認。"),
    "err.confirm_citations_first": _m("Confirm the selected evidence before confirming this Impact record.",
                                      "請先確認所選的上傳資料，再確認這筆衝擊紀錄。"),
    "err.impact_needs_evidence": _m("Link supporting evidence before confirming impact data.", "確認衝擊資料前，請先連結上傳資料。"),
    "err.source_file_not_in_activity": _m("The source file does not belong to this activity.", "來源檔案不屬於此活動。"),
    "err.select_records": _m("Select 1 to 500 records.", "請選擇 1 至 500 筆紀錄。"),
    "err.invalid_record_selection": _m("Invalid record selection.", "所選紀錄無效。"),
    "err.records_not_in_activity": _m("One or more selected records do not belong to this activity.", "有一筆或多筆所選紀錄不屬於此活動。"),
    "err.xlsx_only": _m("{label} is available for .xlsx files.", "{label}僅適用於 .xlsx 檔案。"),
    "err.workbook_unreadable": _m("Cannot read this workbook. The original remains available.", "無法讀取此活頁簿。原始檔仍可使用。"),
    "err.project_has_activities": _m("Move or permanently delete this project's activities (including those in the archive) before deleting it.", "刪除專案前，請先移出或永久刪除其中的活動（包括封存區裡的活動）。"),
    "err.batch_fields": _m("Provide fields to update.", "請提供要更新的欄位。"),
    "err.invalid_file_name": _m("Invalid file name.", "檔案名稱無效。"),
    "format.pptx_limit": _m("PPTX extraction supports 1–10 slides per file.", "PPTX 每份檔案支援 1～10 張投影片。"),
    "format.pptx_preview": _m("Slide text preview. Slide layouts, pictures and speaker notes are not included.", "投影片文字預覽；不包含原始版面、圖片與講者備註。"),
    "format.heic_tool": _m("HEIC conversion is unavailable. Configure FIELDNOTE_HEIF_CONVERT.", "HEIC 轉換工具未就緒，請設定 FIELDNOTE_HEIF_CONVERT。"),
    "format.heic_read": _m("Cannot convert this HEIC image. Export it as JPG or PNG and try again.", "無法轉換這份 HEIC 圖片，請匯出為 JPG 或 PNG 後重試。"),
    "err.unsupported_format": _m("Choose a supported Excel, image, audio, video or document format.", "請選擇支援的 Excel、圖片、音訊、影片或文書檔格式。"),
    "err.invalid_encoding": _m("Invalid file encoding. Upload the file again.", "檔案編碼無效，請重新上傳。"),
    "err.file_size": _m("File must not be empty and must not exceed 12 MB.", "檔案不可為空，且不得超過 12 MB。"),
    "err.unknown_file_type": _m("Unknown file type.", "未知的檔案類型。"),
    "err.questionnaire_xlsx": _m("Questionnaire responses must be an .xlsx workbook.", "問卷回覆必須是 .xlsx 活頁簿。"),
    "err.file_ids": _m("Provide up to 100 distinct file IDs.", "最多提供 100 個不重複的檔案 ID。"),
    "err.evidence_not_in_activity": _m("Evidence must belong to this activity.", "上傳資料必須屬於此活動。"),
    "err.choose_worksheet": _m("Choose an existing worksheet.", "請選擇現有的工作表。"),
    "err.choose_rows": _m("Choose existing worksheet rows.", "請選擇工作表中現有的列。"),
    "err.exclude_reason": _m("Choose a reason for excluding the rows.", "請選擇排除這些列的原因。"),
    "err.unknown_row_action": _m("Unknown row action.", "未知的列操作。"),
    "err.invalid_column_setting": _m("Invalid column setting.", "欄設定無效。"),
    "err.unknown_checklist_item": _m("Unknown checklist item.", "未知的待處理項目。"),
    "err.worksheet_already_imported": _m("This worksheet is imported. Use Update questionnaire settings to recalculate it.",
                                         "此工作表已匯入，請使用更新問卷設定重新計算。"),
    'survey.err.settings_changed': _m('Questionnaire settings changed. Reopen setup before saving again.', '問卷設定已變更，請重新開啟設定後再儲存。'),
    "err.worksheet_blocking": _m("Resolve the {count} open items in the workbook review (suspected duplicates or name-like columns) before importing this worksheet.",
                                 "匯入此工作表前，請先處理工作表檢視中 {count} 個待處理項目（疑似重複作答或疑似姓名欄）。"),
    "err.no_header_row": _m("No header row was found in this worksheet.", "此工作表中找不到標題列。"),
    "err.mapping_required": _m("Choose a category and at least one field mapping.", "請選擇類別，並至少設定一個欄位對應。"),
    "err.mapping_rows": _m("Choose 1 to 500 distinct source rows.", "請選擇 1 至 500 個不重複的來源列。"),
    "err.invalid_mapping": _m("Invalid column mapping.", "欄位對應無效。"),
    "err.row_missing_or_mapped": _m("A selected row is missing or already mapped into this category.", "所選的某一列不存在，或已對應到此類別。"),
    "err.map_row_not_numeric": _m("Cannot map row {row}: {label} must be numeric or blank.", "無法對應第 {row} 列：{label}必須是數字或空白。"),
    "err.inline_preview_unsupported": _m("Inline preview is not supported for this file type.", "此檔案類型不支援直接預覽。"),
    # --- labels used inside error messages
    "label.this_view": _m("This view", "此檢視"),
    "label.workbook_review": _m("Workbook review", "工作表檢視"),
    "label.questionnaire_setup": _m("Questionnaire setup", "問卷設定"),
    "label.raw_preview": _m("Raw table preview", "原始表格預覽"),
    "label.mapping": _m("Mapping", "欄位對應"),
    "label.unconfigured_custom_field": _m("Unconfigured custom field", "未設定的自訂欄位"),
    # --- file status warnings (stored as keys in files.warning)
    "file.questionnaire_saved": _m("Questionnaire responses saved. Open Questionnaire setup to confirm the question types; no records were created yet.",
                                   "問卷回覆已儲存。請開啟問卷設定確認題型；尚未建立任何紀錄。"),
    "file.preview_unavailable": _m("This format cannot be previewed in the browser yet. You can download the original if needed.", "此格式目前無法在瀏覽器預覽，需要時可下載原始檔。"),
    "file.preview_download": _m("Download original", "下載原始檔"),
    "file.document_saved": _m("Saved as supporting evidence. No automatic document extraction was performed.", "已儲存為上傳資料，未自動擷取檔案內容。"),
    "file.processing_pending": _m("Original saved. Content has not been processed yet; open preparation to continue.", "原始檔已儲存，內容尚未處理；請開啟整理內容接續處理。"),
    "file.content_prepared": _m("Content is prepared. Open it to review and verify.", "內容已整理，可開啟檢視與核對。"),
    "file.processing_not_connected": _m("Original saved. Automatic processing is not connected; add content manually.", "原始檔已儲存。自動處理功能尚未串接，請手動新增內容。"),
    "file.evidence_saved": _m("Saved as supporting evidence. No automatic processing requested.", "已儲存為上傳資料，未要求自動處理。"),
    "file.processing_failed": _m("Processing failed. The original file is saved; no partial records were imported.", "處理失敗。原始檔已保留，未匯入不完整的紀錄。"),
    "file.excel_parser_missing": _m("Excel saved locally. The parser is not connected; no data was extracted.", "Excel 已存於本機。轉換功能尚未串接，尚未擷取資料。"),
    "file.media_saved": _m("Media saved locally. The extractor is not connected; no AI service was called.", "素材已存於本機。辨識功能尚未串接，未呼叫 AI 服務。"),
    # --- source labels (stored in records.source.label; translated for display)
    "source.manual": _m("Manual entry", "手動輸入"),
    "source.sample": _m("Synthetic sample data", "模擬示範資料"),
    "source.impact_workspace": _m("Impact workspace", "衝擊工作區"),
    "source.sheet_row": _m("{sheet}, row {row}", "{sheet}，第 {row} 列"),
    "source.survey_responses": _m("{sheet}, {count} survey responses", "{sheet}，{count} 份問卷回覆"),
    # --- review hints (workspace.py)
    "issue.missing": _m("Not provided: {field}", "未提供：{field}"),
    "issue.duplicate": _m("Possible duplicate. Compare sources before merging or excluding.", "可能重複。合併或排除前請比對來源。"),
    "issue.evidence": _m("No supporting evidence linked.", "尚未連結上傳資料。"),
    "issue.ai": _m("Extracted media content requires human review.", "從素材擷取的內容需經人工審核。"),
    "issue.inferred": _m("Inferred by the importer, check: {details}", "由匯入程式推斷，請檢查：{details}"),
    "issue.suggestion": _m("Suggestion only, not a result: {note}", "僅為建議，並非結果：{note}"),
    "issue.conflict": _m("Recorded person-hours differ from people × hours. Review the source.", "紀錄的人時與「人數 × 工時」不一致，請檢查來源。"),
    "summary.coverage_basis": _m("Suggested fields populated; provisional presentation rules, not client-required completeness.",
                                 "建議欄位的填寫比例，僅供審核參考，不是必填的完整度。"),
    # --- workbook review checklist (sheet_review.py)
    "review.identical_sheets": _m("Worksheets “{small}” and “{large}” contain the same answers (“{large}” has {extra} extra columns). Import only one of them, or the answers are counted twice.",
                                  "工作表「{small}」與「{large}」的回答相同（「{large}」多 {extra} 欄）。請只匯入其中一個，否則回答會被重複計算。"),
    "review.coloured_row": _m("Row {row} is coloured ({color}). Check whether the colour means something.", "第 {row} 列有底色（{color}），請確認顏色是否有特別含義。"),
    "review.name_column": _m("Column {letter} (“{header}”) looks like people's names but its header was not recognised. Anonymize it or mark it as not a name before importing.",
                             "第 {letter} 欄（「{header}」）看起來是人名，但標題無法辨識。匯入前請將其匿名化，或標記為非姓名。"),
    "review.duplicate": _m("Rows {rows} share a value in column {letters}. Exclude the repeated rows or mark them as different people.",
                           "第 {rows} 列在第 {letters} 欄有相同的值。請排除重複的列，或標記為不同的人。"),
    "reason.duplicate_answer": _m("Duplicate response", "重複作答"),
    "reason.invalid_answer": _m("Invalid response", "無效作答"),
    "reason.test_data": _m("Test data", "測試資料"),
    "reason.other": _m("Other", "其他"),
    # --- questionnaire (adapters/survey.py)
    "survey.err.columns_list": _m("Send the question types as a list of columns.", "請以欄位清單送出題型。"),
    "survey.err.column_missing": _m("A configured column does not exist in this worksheet.", "設定的欄位不存在於此工作表。"),
    "survey.err.column_twice": _m("Each column can be configured once.", "每個欄位只能設定一次。"),
    "survey.err.choose_type": _m("Choose a question type for “{header}”.", "請為「{header}」選擇題型。"),
    "survey.err.identity": _m("“{header}” identifies respondents; set it to Metadata or Excluded.", "「{header}」可識別填答者，請設為「中繼資料」或「排除」。"),
    "survey.err.separator": _m("Choose a valid answer separator for multiple-choice question “{header}”.", "請為複選題「{header}」選擇有效的答案分隔符號。"),
    "survey.err.scale": _m("List 2 to {max} distinct options, best first, for rating question “{header}”.", "請為評分題「{header}」列出 2 至 {max} 個不重複的選項，由最好排到最差。"),
    "survey.err.positive": _m("Choose which options count as positive for rating question “{header}”.", "請選擇評分題「{header}」中哪些選項算是正向。"),
    "survey.err.confirm_scale": _m("Confirm the option order and positive options for rating question “{header}”.", "請確認評分題「{header}」的選項順序與正向選項。"),
    "survey.reason.anonymized": _m("Anonymized column; identifies respondents", "已匿名化的欄位；可識別填答者"),
    "survey.reason.timestamp": _m("Submission timestamp", "提交時間戳記"),
    "survey.reason.identity": _m("Respondent identity; used only for duplicate hints, never stored", "填答者身分；僅用於重複作答提示，不會儲存"),
    "survey.reason.no_answers": _m("No answers", "沒有回答"),
    "survey.reason.known_scale": _m("Answers match a known rating scale", "回答符合已知的評分量表"),
    "survey.reason.numeric_scale": _m("Small whole numbers; confirm the order and positive values", "回答為小的整數；請確認順序與正向值"),
    "survey.reason.multiple_header": _m("The question says multiple answers are allowed (複選)", "題目註明可複選"),
    "survey.reason.repetition_multiple": _m("Answers split by {separator} give {options} options that recur across respondents ({share}% of selections); the header does not need to say 複選",
                                            "以{separator}分隔後，有 {options} 個選項在多位填答者間重複出現（占選擇的 {share}%）；題目不必註明複選"),
    "survey.reason.repetition_single": _m("{answers} answers recur across respondents ({share}% of answers)", "有 {answers} 種回答在多位填答者間重複出現（占回答的 {share}%）"),
    "survey.reason.few_distinct": _m("Few distinct answers", "不同的回答很少"),
    "survey.reason.free_text": _m("Free-text answers", "自由填答"),
    "survey.separator.comma": _m("comma (,)", "逗號（,）"),
    "survey.separator.enumeration": _m("enumeration comma (、)", "頓號（、）"),
    "survey.separator.semicolon": _m("semicolon (;)", "分號（;）"),
    "survey.separator.fullwidth_semicolon": _m("full-width semicolon (；)", "全形分號（；）"),
    "survey.separator.slash": _m("slash (/)", "斜線（/）"),
    "survey.separator.line_break": _m("line break", "換行"),
    "survey.warn.excluded_rows": _m("{sheet}: {count} rows excluded by the reviewer were not imported ({reasons}).", "{sheet}：審核者排除的 {count} 列未匯入（{reasons}）。"),
    "survey.warn.not_attendance": _m("{sheet}: {total} survey respondents is not an attendance count; enter participant counts and session hours from the attendance list.",
                                     "{sheet}：{total} 位問卷填答者不等於出席人數；請依簽到表填入參與人數與場次時數。"),
    "survey.warn.invalid_ratings": _m("{sheet}: {count} answers in “{header}” are not in the confirmed rating options.", "{sheet}：「{header}」中有 {count} 個回答不在已確認的評分選項中。"),
    "survey.inferred.activity_date": _m("Most common submission date; the activity may have taken place on another day.", "取最常見的提交日期；活動可能在其他日期舉行。"),
    "survey.inferred.activity_name": _m("Taken from 「{program}」 in a question header.", "取自題目標題中的「{program}」。"),
    "survey.inferred.speaker": _m("Speaker “{speaker}” and session “{session}” taken from a rating question header.", "講者「{speaker}」與場次「{session}」取自評分題標題。"),
    "survey.inferred.personnel_count": _m("1 because the header names one person.", "因標題只列出一人，故為 1。"),
    "survey.inferred.contribution_stage": _m("“during” assumed for a speaker of the session.", "場次講者預設為「活動期間」。"),
    "survey.suggestion.intention": _m("The question looks like a stated intention (keywords 接下來/想做什麼/打算). Intentions are not behaviour change; create an impact record yourself if the evidence supports it.",
                                      "此題看起來是詢問意向（關鍵字：接下來／想做什麼／打算）。意向不等於行為改變；若上傳資料足夠，請自行建立衝擊紀錄。"),
    "survey.suggestion.discovery": _m("Keyword rule: {found}/{answered} answers do not start with 沒有/無/否/no/none, which may mean respondents found something new. Read the answers before using this.",
                                      "關鍵字規則：{found}/{answered} 個回答不是以「沒有／無／否／no／none」開頭，可能代表填答者有新發現。使用前請閱讀回答內容。"),
    # --- Excel adapter (adapters/a_excel_report.py)
    "excel.label_at_row": _m("{header} at row {row}", "第 {row} 列的{header}"),
    "excel.warn.non_numeric": _m("A non-numeric value in {label} was left blank.", "{label}有非數字的值，已留空。"),
    "excel.warn.negative": _m("An invalid or negative value in {label} was left blank.", "{label}有無效或負數的值，已留空。"),
    "excel.warn.non_integer": _m("A non-integer value in {label} was left blank.", "{label}有非整數的值，已留空。"),
    "excel.warn.missing_template_columns": _m("Worksheet {sheet}: missing template columns for {template}: {columns}. Check the original data and column mapping before confirming records.",
                                              "工作表 {sheet}：{template}範本缺少欄位：{columns}。確認紀錄前請檢查原始資料與欄位對應。"),
    "excel.template.personnel": _m("personnel input", "人力投入"),
    "excel.template.outputs": _m("activity output", "活動產出"),
    "excel.template.capital": _m("capital input", "資本投入"),
    "excel.warn.legacy_xls": _m("Legacy .xls files are not supported; save this workbook as .xlsx and upload it again.", "不支援舊版 .xls 檔案；請將活頁簿另存為 .xlsx 後重新上傳。"),
    "excel.warn.unmapped_columns": _m("Worksheet {sheet}: additional unmapped columns: {columns}. Original values are retained. Configure custom fields or use manual mapping, then review the import.",
                                      "工作表 {sheet}：有未對應的其他欄位：{columns}。原始值均已保留。請設定自訂欄位或使用手動對應，再審核匯入結果。"),
    "excel.warn.custom_only": _m("Worksheet {sheet}: default template not recognized; only matching project custom fields were imported. Check the original data and column mapping.",
                                 "工作表 {sheet}：無法辨識預設範本，只匯入符合的專案自訂欄位。請檢查原始資料與欄位對應。"),
    "excel.warn.survey_copies": _m("These worksheets repeat columns of a survey response sheet and were not imported again: {sheets}.", "以下工作表重複了問卷回覆表的欄位，未再次匯入：{sheets}。"),
    "excel.warn.survey_sheets": _m("These worksheets look like questionnaire responses and were not imported: {sheets}. Open Questionnaire setup to confirm the question types.",
                                   "以下工作表看起來是問卷回覆，未匯入：{sheets}。請開啟問卷設定確認題型。"),
    "excel.warn.unrecognized_sheets": _m("These worksheets do not use the template headers and were not imported yet: {sheets}. Use “Map columns” to import them.", "以下工作表的欄名和範本不同，尚未匯入：{sheets}。可用「對應欄位」匯入。"),
    "excel.warn.remembered_mapping": _m("Imported with a column mapping confirmed earlier: {sheets}. Please review the records.", "以下工作表套用先前確認過的欄位對應匯入：{sheets}。請審核紀錄。"),
    "map.err.format": _m("Column mapping works with .xlsx and .csv files.", "欄位對應只支援 .xlsx 和 .csv 檔。"),
    "map.err.sheets": _m("Choose worksheets that still need mapping.", "請選擇需要對應欄位的工作表。"),
    "map.attendance_column_missing": _m("No attendance status column is mapped. Registration data cannot establish attendance.", "尚未對應實際出席狀態欄，不能讀取簽到紀錄；報名資料不代表出席。"),
    "map.attendance_registration": _m("This is a registration status column, not attendance. Keep the original roster.", "這欄是報名／錄取狀態，不是實際出席。請保留報名原表，不轉成簽到紀錄。"),
    "map.workflow.attendance": _m("Recognized individual attendance rows and an explicit status column. Review source values before adopting counts.", "已辨識逐人出席資料與明確的出席狀態欄，請核對原值後採用統計。"),
    "map.workflow.survey": _m("Recognized questionnaire responses. Continue with question and scale setup.", "已辨識問卷回覆，接續確認題型與量尺。"),
    "map.err.attendance_states": _m("Confirm each unresolved attendance state before importing.", "請先確認每一列待核對的出席狀態。"),
    "map.err.kind": _m("Choose what this sheet records.", "請選擇這張表記錄的是什麼。"),
    "map.err.header_row": _m("Choose the row that holds the column names.", "請選擇欄名所在的列。"),
    "map.err.duplicate_target": _m("Each field can be used by one column only.", "每個欄位只能對應一欄。"),
    "map.err.target": _m("A column is mapped to a field this kind of sheet does not have.", "有欄位對應到這種表沒有的欄位。"),
    "map.err.nothing_to_import": _m("No usable column for this kind of sheet. Map at least one main field (e.g. count, group, role, item).", "沒有可用的欄位，至少要對應一個主要欄位（例如人數、對象、角色、物資）。"),
    "map.err.already_imported": _m("This worksheet is already imported. Undo the import first to map it again.", "這張工作表已經匯入，請先復原匯入再重新對應。"),
    "map.err.confirmed_records": _m("Some records from this worksheet are confirmed. Reopen them before undoing the import.", "這張工作表有紀錄已確認，請先取消確認再復原匯入。"),
    "map.ai_no_answer": _m("The model did not describe this worksheet.", "模型沒有回覆這張工作表的判斷。"),
    'map.summary_layout': _m('This is a key/value summary: different rows describe different facts. Whole-column import would mix dates, hours and counts. Keep the original file for now.', '這是逐項摘要，不同列代表不同事實。整欄匯入會混淆日期、時數與人數，請先保留原檔，不強行分類。'),
    'map.ambiguous_columns': _m('AI assigned more than one meaning to the same column. The suggestion was withheld; keep the original file or set a verified mapping yourself.', 'AI 將同一欄對應到多種意義，這份建議已暫不採用。請先保留原檔，或自行確認正確對應。'),
    'worksheet.err.missing': _m('This worksheet is no longer available. Refresh the page.', '這張工作表已不存在，請重新整理。'),
    'worksheet.err.changed': _m('Worksheet data changed. Preview the deletion again.', '工作表資料已有變更，請重新確認刪除影響。'),
    'worksheet.err.removed': _m('This worksheet was removed. Re-upload the same file to restore it first.', '這張工作表已刪除，請先重新上傳同一份檔案補回。'),
    "excel.warn.skipped_sheets": _m("These worksheets were not imported because no supported data-table header was found: {sheets}.", "以下工作表找不到支援的資料表標題，未匯入：{sheets}。"),
    "excel.warn.unheaded_cells": _m("Some populated cells have no column header and were not mapped.", "部分有值的儲存格沒有欄位標題，未對應。"),
    "excel.warn.outputs_without_inputs": _m("{count} output activities have no input rows in this workbook (e.g. {examples}). Exclude them if they are outside this report's scope.",
                                            "此活頁簿中有 {count} 個產出活動沒有對應的投入列（例如：{examples}）。若不在本報告範圍內，請將其排除。"),
    "excel.warn.subtotal_differs": _m("Reported subtotal at row {row} differs from personnel count × working hours; the calculated value was used.",
                                      "第 {row} 列填寫的小計與「人數 × 工時」不一致，已採用計算值。"),
    "excel.warn.names_count": _m("At row {row}, 人數 is {count} but 投入人員 lists {listed} names.", "第 {row} 列的人數為 {count}，但投入人員列出 {listed} 個名字。"),
    "excel.warn.no_data": _m("No supported worksheet headers and data rows were found.", "找不到支援的工作表標題與資料列。"),
    "excel.warn.methods_without_results": _m("Evaluation methods without recorded results or notes were not treated as impact.", "沒有填寫結果或備註的評估方式，未視為衝擊。"),
    "excel.inferred.lecturer": _m("Lecturer name taken from the 投入人員 list of a 講師 row; check the full name.", "講師姓名取自講師列的投入人員清單，請確認全名。"),
    "excel.inferred.carried_name": _m("Blank 活動名稱 filled from the row above.", "空白的活動名稱已沿用上一列。"),
    # --- report (render_report)
    "report.title": _m("{name} - Activity report", "{name} - 活動報告"),
    "report.eyebrow": _m("Activity report", "活動報告"),
    "report.col.stakeholders": _m("Stakeholders (利害關係人)", "利害關係人"),
    "report.col.inputs": _m("Inputs (投入)", "投入"),
    "report.col.outputs": _m("Outputs (產出)", "產出"),
    "report.col.impact": _m("Impact (衝擊)", "衝擊"),
    "report.supporting_evidence": _m("Supporting evidence:", "上傳資料："),
    "report.calculation": _m("Calculation: {people} people × {hours} hours = {total} person-hours. Recorded total: {recorded}.",
                             "計算：{people} 人 × {hours} 小時 = {total} 人時。紀錄的合計：{recorded}。"),
    "report.source": _m("Source: {source}", "來源：{source}"),
    "report.empty_impact": _m("No evaluation evidence provided; impact cannot yet be assessed.", "尚未提供評估上傳資料，目前無法評估衝擊。"),
    "report.empty": _m("No confirmed records.", "沒有已確認的紀錄。"),
    "report.summary": _m("Summary", "摘要"),
    "report.participant_attendances": _m("Participant attendances", "參與人次"),
    "report.personnel_hours": _m("Personnel hours", "人力時數"),
    "report.confirmed_records": _m("Confirmed records", "已確認紀錄"),
    "report.pending_review": _m("Pending review", "待審核"),
    "report.source_files": _m("Source files", "來源檔案"),
    "report.limitations_title": _m("Data limitations", "資料限制"),
    "report.limitations": _m("Confirmed records only. Participant counts represent recorded attendances, not unique people. Missing values are not zero. Record counts are not session counts. Personnel headcounts in column summaries count distinct listed names and are shown only when every record in the group lists names.",
                             "僅含已確認的紀錄。參與人數代表紀錄的出席人次，並非不重複的人數。缺漏值不等於零。紀錄筆數不等於場次數。欄位摘要中的人力人數為不重複的列名人數，且只在該組每筆紀錄都列出姓名時顯示。"),
    "report.chart_attendances": _m("Participant attendances by organization or group", "各單位／對象參與人次"),
    "report.chart_hours": _m("Personnel hours by type", "各類別人力時數"),
    "report.chart_empty": _m("No confirmed numeric data provided.", "沒有已確認的數值資料。"),
    "report.meta_project": _m("Project: {value}", "專案：{value}"),
    "report.meta_date": _m("Date: {value}", "日期：{value}"),
    "report.meta_organization": _m("Organization: {value}", "單位：{value}"),
    "report.meta_period": _m("Reporting period: {value}", "報告期間：{value}"),
    "report.footer": _m("Confirmed records only. Pending review: {pending}.", "僅含已確認的紀錄。待審核：{pending}。"),
    "report.sum.participant_groups": _m("Participant groups: {value}", "參與對象：{value}"),
    "report.sum.personnel": _m("Personnel: {value}", "人員：{value}"),
    "report.sum.organizations": _m("Organizations: {value}", "單位：{value}"),
    "report.sum.resource": _m("Resource: {item}", "資源：{item}"),
    "report.sum.resource_unit": _m("Resource: {item} ({unit})", "資源：{item}（{unit}）"),
    "report.sum.internal": _m("Internal personnel (內部人力)", "內部人力"),
    "report.sum.lecturers": _m("External lecturers (外部講師)", "外部講師"),
    "report.sum.other_external": _m("Other external personnel (外部工作人員、志工等)", "其他外部人力（外部工作人員、志工等）"),
    "report.sum.unclassified": _m("Unclassified personnel (未分類人力)", "未分類人力"),
    "report.sum.people": _m("{count} people (inferred: distinct names in 投入人員)", "{count} 人（推斷：投入人員中不重複的姓名）"),
    "report.sum.person_times": _m("{count} person-times (人次)", "{count} 人次"),
    "report.sum.person_hours": _m("{count} person-hours", "{count} 人時"),
    "report.sum.roles": _m("roles: {value}", "角色：{value}"),
    "report.sum.no_numeric": _m("no numeric data", "無數值資料"),
    "report.sum.dates": _m("{count} dates", "{count} 個日期"),
    "report.sum.attendances": _m("{count} attendances", "{count} 人次"),
    "activity.copied_from": _m("Copied from “{name}”", "複製自「{name}」"),
    "export.slide_table": _m("Slide table", "簡報表"),
    "export.impact_details": _m("Impact details", "衝擊明細"),
    "export.err.format": _m("Choose PowerPoint, Word or Excel.", "請選擇 PowerPoint、Word 或 Excel。"),
    "report.sum.sessions": _m("{count} sessions", "{count} 場"),
    "report.sum.deliverables": _m("Outputs: {value}", "產出：{value}"),
    "report.sum.hours": _m("{count} hours", "{count} 小時"),
    "report.sum.grouping": _m("{name} (inferred grouping of {count} activity names)", "{name}（推斷合併 {count} 個活動名稱）"),
    "report.sum.shared_sessions": _m("{count} session(s) shared by several groups counted once", "{count} 個多組共用的場次只計一次"),
    "report.sum.uncertain_sessions": _m("⚠ hours not totaled for {count} possible shared session(s): {names} — check whether they are one session",
                                        "⚠ {count} 個可能共用的場次未加總時數：{names}——請確認是否為同一場次"),
    # --- evidence preparation and Impact drafts (impact_workflow.py)
    "prep.err.purpose": _m("Choose a valid file purpose.", "請選擇有效的檔案用途。"),
    "prep.err.purpose_format": _m("This file format does not match the selected purpose.", "此檔案格式與所選用途不符。"),
    "prep.err.payload": _m("Provide a valid preparation payload.", "請提供有效的整理內容。"),
    "prep.err.rows": _m("Invalid {column}; use the matching purpose and at most 500 rows.", "{column} 無效；請使用相符的用途，且最多 500 列。"),
    "prep.err.row_object": _m("Each prepared row must be an object.", "每一列整理內容都必須是物件。"),
    "prep.err.signature": _m("Choose a valid signature and name recognition state.", "請選擇有效的簽名與姓名辨識狀態。"),
    "prep.err.too_large": _m("Preparation is too large; split the source into smaller files.", "整理內容過大；請將來源拆成較小的檔案。"),
    "prep.err.purpose_confirmation": _m("Confirm the purpose change first.", "請先確認更改檔案用途。"),
    "prep.err.changed": _m("This source changed. Reopen it before saving.", "此來源已變更，請重新開啟後再儲存。"),
    "prep.err.review_state": _m("Unknown preparation review state.", "未知的整理審核狀態。"),
    "prep.err.empty": _m("Add content before confirming this source.", "確認此來源前，請先新增內容。"),
    "prep.err.attendance_uncertain": _m("Resolve uncertain attendance rows before confirming.", "確認前請先處理不確定的簽到列。"),
    "prep.process_not_connected": _m("Automatic processing is not connected. Add or review content manually.", "自動處理功能尚未串接，請手動新增或審核內容。"),
    "prep.index_not_connected": _m("Embedding and indexing are not connected. Evidence can still be selected manually.", "向量化與索引功能尚未串接，仍可手動選擇上傳資料。"),
    "prep.generate_not_connected": _m("AI generation and RAG are not connected. Write a draft and select evidence manually.", "AI 生成與 RAG 尚未串接，請手動撰寫草稿並選擇上傳資料。"),
    "draft.err.impact_not_found": _m("Impact record not found.", "找不到衝擊紀錄。"),
    "draft.err.changed": _m("This draft changed. Reopen it before saving.", "此草稿已變更，請重新開啟後再儲存。"),
    "draft.err.too_many_sources": _m("Choose at most 100 evidence sources.", "最多選擇 100 個佐證來源。"),
    "draft.err.invalid_selection": _m("Invalid evidence selection.", "上傳資料選擇無效。"),
    "draft.err.source_changed": _m("Selected evidence changed or is unavailable. Refresh and review it.", "所選上傳資料已變更或無法使用，請重新整理後審核。"),
    "draft.err.selected_twice": _m("Evidence cannot be selected twice.", "同一筆上傳資料不能選擇兩次。"),
    "draft.err.fields": _m("Provide Impact fields.", "請提供衝擊欄位。"),
    "draft.err.evidence_too_long": _m("Selected evidence is too long. Use fewer sources per Impact record.", "所選上傳資料過長，請減少每筆衝擊紀錄的來源數。"),
    "group.transcript": _m("Transcript", "逐字稿"),
    "group.prepared": _m("Prepared content", "整理後內容"),
    "group.attendance": _m("Attendance review", "簽到審核"),
    "group.records": _m("Records", "紀錄"),
    "group.summary": _m("Program summary (computed)", "程式摘要（計算）"),
    # --- audio transcription (adapters/audio_transcribe.py)
    "audio.err.terms_count": _m("Vocabulary hints: at most {max} terms.", "詞彙提示：最多 {max} 個詞。"),
    "audio.err.term_length": _m("Each vocabulary hint can have at most {max} characters.", "每個詞彙提示最多 {max} 個字元。"),
    "audio.err.not_configured": _m("Transcription is not configured.", "尚未設定逐字稿轉錄服務。"),
    "audio.err.service": _m("Transcription service error {code}: {detail}", "轉錄服務錯誤 {code}：{detail}"),
    "audio.err.unreachable": _m("Could not reach the transcription service ({reason}). Try again later.", "無法連線到轉錄服務（{reason}），請稍後再試。"),
    "audio.err.unreadable": _m("The transcription service returned an unreadable response.", "轉錄服務回傳了無法讀取的回應。"),
    "audio.err.no_segments": _m("The transcription service returned no segments.", "轉錄服務沒有回傳任何片段。"),
    "audio.err.too_many_segments": _m("The transcript has more than {max} segments; split the recording.", "逐字稿超過 {max} 個片段，請分割錄音檔。"),
    "audio.err.segments_invalid": _m("Invalid transcript_segments; use the audio purpose and at most {max} segments.", "transcript_segments 無效；請使用音訊用途，且最多 {max} 個片段。"),
    "audio.err.segment_fields": _m("Each transcript segment needs start, end and text.", "每個逐字稿片段都需要 start、end 與 text。"),
    "audio.err.segment_times": _m("Transcript segment times must be seconds with start ≤ end.", "逐字稿片段時間必須以秒為單位，且 start ≤ end。"),
    "audio.err.segment_order": _m("Transcript segments must be in time order.", "逐字稿片段必須依時間排序。"),
    "audio.err.changed": _m("This source changed. Reopen it before transcribing.", "此來源已變更，請重新開啟後再轉錄。"),
    "audio.err.has_transcript": _m("This file already has a transcript. Confirm that it may be replaced.", "此檔案已有逐字稿，請確認是否要取代。"),
    "audio.err.original_unreadable": _m("The stored original could not be read.", "無法讀取已儲存的原始檔。"),
    "audio.err.too_long": _m("The transcript is longer than 50,000 characters; split the recording.", "逐字稿超過 50,000 個字元，請分割錄音檔。"),
    "audio.err.too_large": _m("The transcript is too large; split the recording.", "逐字稿過大，請分割錄音檔。"),
    "audio.err.changed_while": _m("This source changed while transcribing. Reopen it and try again.", "轉錄期間此來源已變更，請重新開啟後再試。"),
    "audio.done": _m("Transcribed {count} segments in {seconds} s. Review and confirm the transcript.", "已在 {seconds} 秒內轉錄 {count} 個片段。請審核並確認逐字稿。"),
    "audio.done_simplified": _m("Transcribed {count} segments in {seconds} s. Review and confirm the transcript. {simplified} Simplified Chinese characters detected; check them.",
                                "已在 {seconds} 秒內轉錄 {count} 個片段。請審核並確認逐字稿。偵測到 {simplified} 個簡體字，請檢查。"),
    # --- AI drafting (impact_ai.py)
    "ai.warn.original_missing": _m("Original of {file} is missing; names from its identity columns cannot be masked.", "{file} 的原始檔不存在，無法遮蔽其身分欄中的姓名。"),
    "ai.warn.unreadable": _m("{file} could not be read; names from its identity columns cannot be masked.", "無法讀取 {file}，無法遮蔽其身分欄中的姓名。"),
    "ai.warn.fixed_over_budget": _m("Program-computed units alone exceed {budget} characters; they were all sent.", "僅程式計算的單元就超過 {budget} 個字元；已全部送出。"),
    "ai.activity_records": _m("Activity records", "活動紀錄"),
    "ai.err.not_configured": _m("AI drafting is not configured on this server (no OpenAI API key).", "此伺服器尚未設定 AI 草稿功能（沒有 OpenAI API 金鑰）。"),
    "ai.err.http": _m("OpenAI API returned HTTP {code}. {detail}", "OpenAI API 回傳 HTTP {code}。{detail}"),
    "ai.err.unreachable": _m("Could not reach the OpenAI API: {reason}", "無法連線到 OpenAI API：{reason}"),
    "ai.err.unreadable": _m("The OpenAI API returned an unreadable response.", "OpenAI API 回傳了無法讀取的回應。"),
    "ai.err.refusal": _m("The model declined: {detail}", "模型拒絕回應：{detail}"),
    "ai.err.cut_off": _m("The model response was cut off; nothing was saved.", "模型回應被截斷，未儲存任何內容。"),
    "ai.err.invalid_json_saved": _m("The model response was not valid JSON; nothing was saved.", "模型回應不是有效的 JSON，未儲存任何內容。"),
    "ai.err.invalid_json": _m("The model response was not valid JSON.", "模型回應不是有效的 JSON。"),
    "ai.flag.unknown_labels": _m("Unknown evidence labels were removed: {detail}", "已移除未知的佐證標籤：{detail}"),
    "ai.flag.example_cited": _m("A style example or draft was cited as evidence (not allowed); the label was removed: {detail}", "範例庫的範例或草稿被當作佐證引用（不允許），已移除標籤：{detail}"),
    "ai.flag.unverified_numbers": _m("Numbers not found in the cited sources: {detail}", "引用來源中找不到這些數字：{detail}"),
    "ai.flag.unverified_quotes": _m("Quoted text not found verbatim in the cited sources: {detail}", "引用來源中找不到逐字相同的引文：{detail}"),
    "ai.flag.basis_not_found": _m("The basis span is missing or not copied verbatim from a cited source", "依據段落缺漏，或並非逐字取自引用來源"),
    "ai.flag.large_rewrite": _m("Large rewrite: only {detail}% of the basis wording appears in the sentence", "改寫幅度大：句子中只出現 {detail}% 的依據用字"),
    "ai.flag.elsewhere": _m("; it appears verbatim in another sent source that was not cited: {location}", "；此依據逐字出現在另一個已送出但未引用的來源：{location}"),
    "ai.dropped.no_source": _m("No valid source was cited", "沒有引用有效的來源"),
    "ai.dropped.no_source_cited": _m("No valid source was cited (cited {labels})", "沒有引用有效的來源（引用了 {labels}）"),
    "ai.err.too_many_citations": _m("The draft cites {count} sources; at most {max} are kept per draft. Try again or narrow the sources.",
                                    "草稿引用了 {count} 個來源；每份草稿最多保留 {max} 個。請再試一次或縮小來源範圍。"),
    "ai.err.source_changed": _m("A cited source changed while drafting. Refresh and try again.", "撰寫草稿期間有引用來源變更，請重新整理後再試。"),
    "ai.err.choose_topic": _m("Choose a topic.", "請選擇主題。"),
    "ai.err.invalid_selection": _m("Invalid source selection.", "來源選擇無效。"),
    "ai.err.choose_topics": _m("Choose at least one topic.", "請至少選擇一個主題。"),
    "ai.err.no_sources": _m("No sources to send. Confirm sources (or include unconfirmed ones) and select them in the tree.", "沒有可送出的來源。請確認來源（或納入未確認的來源），並在樹狀清單中勾選。"),
    "ai.too_little_evidence": _m("The model found too little evidence for this topic; no draft was saved.", "模型認為此主題的上傳資料不足，未儲存草稿。"),
    "ai.err.integrate_count": _m("Choose 1 to 12 confirmed Impact drafts to integrate.", "請選擇 1 至 12 份已確認的衝擊草稿進行整合。"),
    "ai.err.integrate_only_drafts": _m("Only Impact drafts from this activity can be integrated.", "只能整合此活動的衝擊草稿。"),
    "ai.err.integrate_final": _m("Final impacts cannot be integrated again.", "最終衝擊不能再次整合。"),
    "ai.err.integrate_unconfirmed": _m("“{title}” is not confirmed (or its sources changed). Only confirmed topic drafts can be integrated.", "「{title}」尚未確認（或其來源已變更）。只能整合已確認的主題草稿。"),
    "ai.err.cited_missing": _m("A source cited by a draft no longer exists. Review the draft before integrating.", "草稿引用的某個來源已不存在，請先審核草稿再整合。"),
    "ai.err.impact_not_found": _m("Impact record not found.", "找不到衝擊紀錄。"),
    "ai.err.example_unconfirmed": _m("Only confirmed impacts can be added to the example library.", "只有已確認的衝擊才能加入範例庫。"),
    "ai.err.tags": _m("Use at most 12 tags.", "最多使用 12 個標籤。"),
    "ai.err.example_exists": _m("This impact is already in the example library.", "此衝擊已在範例庫中。"),
    "ai.err.example_not_found": _m("Example not found.", "找不到範例。"),
    "ai.err.topic_length": _m("Enter a topic of at most 40 characters.", "請輸入不超過 40 個字元的主題。"),
    "ai.err.confirm_preview": _m("Confirm the preview before sending sources to the AI service.", "將來源送至 AI 服務前，請先確認預覽內容。"),
    "ai.err.confirm_send": _m("Confirm before sending sources to the AI service.", "將來源送至 AI 服務前，請先確認。"),
    "ai.err.unknown_action": _m("Unknown generation action.", "未知的生成操作。"),
}

# Field labels (stored keys → people-facing names). Also used as {label} in validation errors.
FIELD_LABELS = {
    'actual': _m('Actual', '實際'),
    'planned': _m('Planned', '規劃'),
    'unclear': _m('Unclear', '尚不明確'),
    'data_nature': _m('Data nature', '資料性質'),
    'audience': _m('Target audience', '目標受眾'),
    'financial_amount': _m('Financial amount', '經費金額'),
    'currency': _m('Currency', '幣別'),
    'session_count': _m('Session count', '場次數'),
    'output_item': _m('Result (work, award…)', '成果項目（作品、獎項等）'),
    'output_quantity': _m('Result quantity', '成果數量'),
    'output_unit': _m('Result unit (件, 個…)', '成果單位（件、個…）'),

    'unique_participant_count': _m('Unique participant count', '不重複參與人數'),
    'registration_count': _m('Registration count', '報名人數'),
    'response_count': _m('Questionnaire responses', '問卷回覆數'),
    "stakeholders": _m("Stakeholders", "利害關係人"), "inputs": _m("Inputs", "投入"), "outputs": _m("Outputs", "產出"),
    "impact": _m("Impact", "衝擊"), "observations": _m("Observations", "觀察紀錄"),
    "personnel_type": _m("Personnel type", "人力類別"), "personnel_role": _m("Role", "角色"),
    "participant_group": _m("Participant group", "參與對象"), "organization_name": _m("Organization / school", "所屬單位／學校"),
    "contribution_stage": _m("Contribution stage", "投入區間"), "personnel_count": _m("Personnel count", "人數"),
    "working_hours": _m("Working hours", "工時"), "total_person_hours": _m("Total person-hours", "總人時"),
    "resource_item": _m("Resource item", "資源項目"), "resource_quantity": _m("Resource quantity", "資源數量"),
    "resource_unit": _m("Unit", "單位"), "participant_count": _m("Participant count", "參與人數"),
    "activity_duration_hours": _m("Activity duration (hours)", "活動時數（小時）"),
    "evaluation_method": _m("Evaluation method", "評估方式"), "quantitative_results": _m("Quantitative results", "量化結果"),
    "evaluation_notes": _m("Evaluation notes", "評估說明"), "evidence_reference": _m("Evidence reference", "上傳資料出處"),
    "content_description": _m("Description / transcript", "內容描述／逐字稿"), "limitations": _m("Limitations", "限制"),
    "activity_name": _m("Activity name", "活動名稱"), "project_name": _m("Project name", "專案名稱"),
    "activity_time": _m("Activity time", "活動時間"), "location": _m("Location", "活動地點"),
    "activity_date": _m("Activity date", "活動日期"), "notes": _m("Notes", "備註"), "title": _m("Record title", "紀錄標題"),
    "reporting_period": _m("Reporting period", "報告期間"), "description": _m("Description", "說明"),
    "field_label": _m("Field label", "欄位名稱"), "file_name": _m("File name", "檔案名稱"), "note": _m("Note", "備註"),
    "prepared_text": _m("Prepared text", "整理後文字"), "source_location": _m("Source location", "來源位置"),
    "name": _m("Name", "姓名"), "segment_text": _m("Segment text", "片段文字"), "heading": _m("Heading", "標題"),
    "explanation": _m("Explanation", "說明"), "tag": _m("Tag", "標籤"), "question": _m("Question", "題目"),
    "answer": _m("Answer", "回答"), "response_ref": _m("Response reference", "回覆出處"),
}
FIELD_LABELS["project"] = FIELD_LABELS["project_name"]

VALUE_LABELS = {
    'actual': _m('Actual', '實際'), 'planned': _m('Planned', '規劃'), 'unclear': _m('Unclear', '尚不明確'),
    "internal": _m("Internal", "內部"), "external": _m("External", "外部"),
    "before": _m("Before", "活動前"), "during": _m("During", "活動期間"), "after": _m("After", "活動後"),
    "questionnaire": _m("Questionnaire", "問卷"), "interview": _m("Interview", "訪談"), "other": _m("Other", "其他"),
}

CATEGORY_KEYS = ("stakeholders", "inputs", "outputs", "impact", "observations")

# Stored workbook-review exclusion reasons (values stay Chinese; these are display names).
EXCLUDE_REASON_KEYS = {"重複作答": "reason.duplicate_answer", "無效作答": "reason.invalid_answer",
                       "測試資料": "reason.test_data", "其他": "reason.other"}

# Legacy stored strings with no catalog template of their own → catalog key.
LEGACY_TEXT = {
    "Excel 已存於本機。A 的轉換功能尚未串接，尚未擷取資料。": "file.excel_parser_missing",
    "素材已存於本機。C 的辨識功能尚未串接，未呼叫 AI 服務。": "file.media_saved",
    "接口處理失敗。原始檔已保留，未匯入不完整的紀錄。": "file.processing_failed",
    "Synthetic demo fixture": "source.sample",
}


# ---------------------------------------------------------------- translation

class Msg(str):
    """A translated message that remembers its catalog key and params (for storage as a key)."""
    key = None
    params = None

    def __new__(cls, text, key=None, params=None):
        value = super().__new__(cls, text)
        value.key, value.params = key, dict(params or {})
        return value

    def __reduce__(self):
        return (str, (str(self),))


def _format(template, params, lang):
    values = {k: (t(v.key, lang, **v.params) if isinstance(v, Msg) and v.key else v) for k, v in params.items()}
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        return template


def t(key, lang=None, **params):
    """Message `key` in `lang` (default: the current request language) as a Msg."""
    lang = _lang(lang)
    entry = MESSAGES.get(key)
    if entry is None:
        return Msg(key)
    return Msg(_format(entry.get(lang) or entry["en"], params, lang), key, params)


def is_key(value):
    return isinstance(value, str) and value in MESSAGES


def as_msg(value, **params):
    """A Msg for a catalog key, an existing Msg, or (legacy/raw) text passed through localize_text."""
    if isinstance(value, Msg):
        return value
    if is_key(value):
        return t(value, **params)
    return Msg(localize_text(str(value)))


def field_label(key, lang=None):
    entry = FIELD_LABELS.get(key)
    if entry:
        return entry[_lang(lang)]
    return str(key).replace("_", " ").title()


def value_label(value, lang=None):
    entry = VALUE_LABELS.get(value)
    return entry[_lang(lang)] if entry else str(value)


def category_label(category, lang=None):
    return field_label(category, lang)


def reason_label(reason, lang=None):
    key = EXCLUDE_REASON_KEYS.get(reason)
    return t(key, lang) if key else str(reason)


def list_join(items, lang=None):
    return ("、" if _lang(lang) == "zh-TW" else ", ").join(str(i) for i in items)


def display_text(value, is_demo=False, field=None):
    if value is None or value == "":
        return t("common.null")
    if field in ("personnel_type", "contribution_stage", "evaluation_method", "data_nature"):
        return value_label(value)
    return str(value)


def format_number(value, lang=None):
    """Numbers with thousands separators; integers without decimals."""
    if type(value) not in (int, float):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value:,}" if isinstance(value, int) else f"{value:,.6g}" if abs(value) >= 1000 else f"{value:g}"


def format_date(value, lang=None):
    """ISO date YYYY-MM-DD → YYYY/MM/DD for zh-TW; unchanged for en or anything else."""
    text = str(value or "")
    if _lang(lang) == "zh-TW" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text.replace("-", "/")
    return text


# ---------------------------------------------------------------- legacy text

_PATTERNS = None


def _compile(template):
    parts, seen, literal = [], set(), 0
    for chunk in re.split(r"(\{[a-z_]+\})", template):
        if re.fullmatch(r"\{[a-z_]+\}", chunk):
            name = chunk[1:-1]
            parts.append(f"(?P={name})" if name in seen else f"(?P<{name}>.+?)")
            seen.add(name)
        elif chunk:
            parts.append(re.escape(chunk))
            literal += len(chunk.strip())
    # Too little literal text would match arbitrary user data.
    return (re.compile("".join(parts), re.S), bool(seen)) if literal >= (4 if seen else 6) else (None, False)


def _patterns():
    global _PATTERNS
    if _PATTERNS is None:
        exact, templated = {}, []
        for key, entry in MESSAGES.items():
            for text in entry.values():
                pattern, has_params = _compile(text)
                if pattern is None:
                    continue
                if has_params:
                    templated.append((pattern, key))
                else:
                    exact.setdefault(text, key)
        for text, key in LEGACY_TEXT.items():
            exact[text] = key
        templated.sort(key=lambda item: -len(item[0].pattern))
        _PATTERNS = (exact, templated)
    return _PATTERNS


def match_text(text):
    """(key, params) when text is a known message in any language, else None."""
    exact, templated = _patterns()
    text = str(text)
    if text in exact:
        return exact[text], {}
    for pattern, key in templated:
        found = pattern.fullmatch(text)
        if found:
            return key, found.groupdict()
    return None


def localize_text(text, lang=None):
    """Translate a stored legacy string (either language) when it matches the catalog; else unchanged."""
    if not isinstance(text, str) or not text:
        return text
    return _localize(text, _lang(lang))


@lru_cache(maxsize=8192)
def _localize(text, lang):
    # Legacy warnings were stored as several messages joined with spaces: translate sentence by sentence
    # when every sentence is a known message (a single template would otherwise swallow the rest as a parameter).
    parts = re.split(r"(?<=[.。])\s+", text)
    if len(parts) > 1 and all(match_text(part) for part in parts):
        return ("" if lang == "zh-TW" else " ").join(_localize(part, lang) for part in parts)
    found = match_text(text)
    if not found:
        return text
    key, params = found
    return str(t(key, lang, **{k: localize_text(v, lang) for k, v in params.items()}))


# ---------------------------------------------------------------- storage

STORED_PREFIX = '{"i18n":'


def _encode(value):
    if isinstance(value, Msg) and value.key:
        return {"key": value.key, "params": {k: _encode(v) for k, v in value.params.items()}}
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)


def _decode(item, lang):
    if isinstance(item, dict) and "key" in item:
        return t(item["key"], lang, **{k: _decode(v, lang) for k, v in (item.get("params") or {}).items()})
    if isinstance(item, dict) and "text" in item:
        return localize_text(str(item["text"]), lang)
    return item


def encode_messages(messages):
    """Language-neutral storage string for a list of messages (Msg → key + params; plain text kept)."""
    items = []
    for message in dict.fromkeys(messages):
        encoded = _encode(message)
        items.append(encoded if isinstance(encoded, dict) else {"text": str(message)})
    return json.dumps({"i18n": items}, ensure_ascii=False) if items else ""


def decode_messages(stored, lang=None):
    """[{"code": key or None, "message": text}] for a stored value (encoded list or legacy plain text)."""
    if not stored:
        return []
    if isinstance(stored, str) and stored.startswith(STORED_PREFIX):
        try:
            items = json.loads(stored)["i18n"]
        except (ValueError, KeyError, TypeError):
            items = None
        if isinstance(items, list):
            result = []
            for item in items:
                message = _decode(item, lang)
                result.append({"code": item.get("key") if isinstance(item, dict) else None, "message": str(message)})
            return result
    found = match_text(stored)
    return [{"code": found[0] if found else None, "message": localize_text(stored, lang)}]


def decode_text(stored, lang=None):
    return " ".join(item["message"] for item in decode_messages(stored, lang))
