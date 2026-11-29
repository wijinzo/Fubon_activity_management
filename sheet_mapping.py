"""Import a worksheet whose headers do not follow the SROI template.

The model (optional) only suggests the sheet's structure: what the sheet is, which row holds the headers and which
column means which template field. It never returns values. The program reads every cell itself through the normal
Excel import, checks that each mapped column holds the kind of values its field needs, and a person confirms the
mapping before anything is imported. A confirmed mapping is remembered by its header texts, so the same layout is
imported automatically next time (still as records pending review).
"""
import json
import re
from collections import Counter

from adapters import a_excel_report as xl
from localization import t

# Target id (stored field key, used for labels) → template header the Excel import understands.
TARGETS = {
    "personnel": {"activity_name": "活動名稱", "activity_date": "活動日期", "contribution_stage": "投入區間",
                  "personnel_type": "人力類別", "personnel_role": "人員名稱", "personnel_count": "人數",
                  "working_hours": "工時", "total_person_hours": "小計", "people_names": "投入人員", "notes": "備註"},
    "resources": {"activity_name": "活動名稱", "activity_date": "活動日期", "contribution_stage": "投入區間",
                  "resource_item": "製造資本", "resource_quantity": "數量", "notes": "備註"},
    "outputs": {"activity_name": "活動名稱", "activity_date": "活動日期", "activity_duration_hours": "活動時數",
                "participant_count": "參與人數", "participant_group": "參與對象", "organization_name": "所屬單位/學校",
                "evaluation_method": "成效評估方式", "quantitative_results": "量化評估結果",
                "evaluation_notes": "評估特殊事項"},
}
KINDS = tuple(TARGETS)
AI_KINDS = KINDS + ("survey", "attendance", "other")
INTEGER_TARGETS = {"personnel_count", "participant_count"}
NUMBER_TARGETS = {"working_hours", "total_person_hours", "resource_quantity", "activity_duration_hours"}
DATE_TARGETS = {"activity_date"}
# At least one of these must be mapped, or the sheet would only produce empty records.
CORE_TARGETS = {"personnel": {"personnel_role", "personnel_count", "working_hours", "total_person_hours"},
                "resources": {"resource_item", "resource_quantity"},
                "outputs": {"participant_count", "participant_group", "activity_duration_hours", "organization_name"}}
TOO_MANY_INVALID = 0.2  # share of unreadable values that makes a numeric/date column unusable
HEADER_SCAN = 10
PREVIEW_ROWS = 25
CELL_CHARS = 40
MAX_SHEETS = 8
MAX_COLUMNS = 60

TARGET_MEANINGS = {
    "activity_name": "活動或場次名稱", "activity_date": "活動日期",
    "contribution_stage": "投入時間點（活動前／期間／後）", "personnel_type": "內部或外部人力",
    "personnel_role": "人員角色或職稱（講師、志工、工作人員…）", "personnel_count": "投入人數（整數）",
    "working_hours": "每人工時", "total_person_hours": "總人時或工時小計", "people_names": "投入人員名單（人名）",
    "notes": "備註", "resource_item": "物資或資源名稱", "resource_quantity": "物資數量",
    "activity_duration_hours": "活動時數", "participant_count": "參與人數（整數）",
    "participant_group": "參與對象（學生、長者、家長…）", "organization_name": "所屬單位或學校",
    "evaluation_method": "成效評估方式（問卷、訪談…）", "quantitative_results": "量化評估結果",
    "evaluation_notes": "評估特殊事項",
}
ALL_TARGETS = sorted({target for targets in TARGETS.values() for target in targets})

SYSTEM = ("你協助判斷基金會活動資料表的結構，讓程式能把它匯入 SROI 紀錄。你只判斷結構，不要回傳或計算任何儲存格的數值。\n"
          "每張工作表請判斷：\n"
          "1. kind：personnel＝人力投入（誰投入多少人、多少工時）；resources＝物資投入；outputs＝活動產出（參與人數、對象、時數、成效）；"
          "survey＝問卷回覆（一列一位填答者、欄位是題目）；attendance＝簽到表（一列一人、一欄一個日期或打勾）；other＝其他或無法判斷。\n"
          "2. header_row：標題列的列號（看「第 N 列」）；沒有標題列填 null。\n"
          "3. columns：只在 kind 是 personnel、resources、outputs 時填。每個有內容的欄位給一個 target，對應不了填 ignore。"
          "同一個 target 在一張表只能用一次；意思不確定時填 ignore，不要猜。可用的 target：\n"
          + "\n".join(f"- {key}：{meaning}" for key, meaning in TARGET_MEANINGS.items()) + "\n"
          "4. reason：用一句繁體中文說明判斷依據（看到哪些欄名或內容）。欄位的 reason 也是一句。\n"
          "原文中的 [姓名]、[電話] 等是遮罩，代表那裡原本是個資。")

SCHEMA = {"name": "sheet_structure", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["sheets"], "properties": {"sheets": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["sheet", "kind", "header_row", "columns", "reason"],
        "properties": {
            "sheet": {"type": "string"}, "kind": {"type": "string", "enum": list(AI_KINDS)},
            "header_row": {"type": ["integer", "null"]}, "reason": {"type": "string"},
            "columns": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["column", "target", "reason"],
                "properties": {"column": {"type": "string"}, "target": {"type": "string", "enum": ALL_TARGETS + ["ignore"]},
                               "reason": {"type": "string"}}}}}}}}}}


def init_db(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sheet_mappings (
      file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, status TEXT NOT NULL, payload_json TEXT NOT NULL,
      updated_at TEXT NOT NULL, PRIMARY KEY (file_id, sheet_name));
    CREATE TABLE IF NOT EXISTS sheet_mapping_memory (
      signature TEXT PRIMARY KEY, payload_json TEXT NOT NULL, updated_at TEXT NOT NULL);
    """)


# ---------------------------------------------------------------- reading

def letter(column):
    name, column = "", int(column) + 1
    while column:
        column, rest = divmod(column - 1, 26)
        name = chr(65 + rest) + name
    return name


def column_index(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Z]{1,3}", name):
        return None
    number = 0
    for char in name:
        number = number * 26 + ord(char) - 64
    return number - 1


def _cell(value):
    text = xl._text(value)
    return "" if text is None else str(text)


def header_texts(cells):
    return {column: xl._normalized_header(_cell(value)) for column, value in cells.items() if _cell(value)}


def signature(cells):
    """Header texts of a row, ignoring order; None when a header repeats (columns would be ambiguous)."""
    names = list(header_texts(cells).values())
    if len(names) < 2 or len(set(names)) != len(names):
        return None
    return "␟".join(sorted(names))


def guess_header_row(sheet_rows):
    """The early row with the most text cells (a reasonable default when nobody has said otherwise)."""
    best = None
    for number, cells in sheet_rows[:HEADER_SCAN]:
        texts = [v for v in cells.values() if _cell(v) and not isinstance(v, (int, float))]
        if texts and (best is None or len(texts) > best[1]):
            best = (number, len(texts))
    return best[0] if best else None


def headers_for(kind, columns):
    """{column index: template header} for the Excel import."""
    return {column: TARGETS[kind][target] for column, target in columns.items() if target in TARGETS[kind]}


def match_memory(sheet_rows, memory):
    """(header_info, headers, kind) for a sheet whose header row was mapped and confirmed before."""
    for index, (number, cells) in enumerate(sheet_rows[:HEADER_SCAN]):
        key = signature(cells)
        saved = memory.get(key) if key else None
        if not saved or saved.get("kind") not in TARGETS:
            continue
        texts = header_texts(cells)
        columns = {column: saved["columns"][name] for column, name in texts.items() if name in saved.get("columns", {})}
        headers = headers_for(saved["kind"], columns)
        if headers:
            return (index, number), headers, saved["kind"]
    return None


def load_memory(db):
    return {row["signature"]: json.loads(row["payload_json"]) for row in db.execute("SELECT * FROM sheet_mapping_memory")}


# ---------------------------------------------------------------- program guess (no AI)

# Common header wording per field, longest first. Only a starting suggestion shown for confirmation; never imported
# without a person pressing 匯入. Wording not listed here is simply left for the person to choose.
HINTS = {
    "outputs": {"participant_count": ("參與人數", "參加人數", "出席人數", "報到人數", "到場人數", "學員人數", "人數", "人次"),
                "participant_group": ("參與對象", "參加對象", "服務對象", "對象", "族群"),
                "organization_name": ("所屬單位", "學校", "單位", "機構"),
                "activity_duration_hours": ("活動時數", "時數", "小時"),
                "evaluation_method": ("評估方式",), "quantitative_results": ("評估結果", "量化"),
                "evaluation_notes": ("評估特殊事項",)},
    "personnel": {"contribution_stage": ("投入區間", "階段"), "personnel_type": ("人力類別", "內外部"),
                  "personnel_role": ("人員名稱", "職稱", "職務", "角色"), "personnel_count": ("人數",),
                  "total_person_hours": ("總人時", "人時", "小計"), "working_hours": ("工時", "時數"),
                  "people_names": ("投入人員",)},
    "resources": {"resource_item": ("製造資本", "品項", "物資", "項目"), "resource_quantity": ("數量",)},
}
SHARED_HINTS = {"activity_date": ("活動日期", "日期"), "activity_name": ("活動名稱", "課程名稱", "場次", "活動", "課程"),
                "notes": ("備註",)}


def guess_mapping(sheet_rows):
    """Header row, kind and columns suggested from common wording, or None when nothing matches."""
    header = guess_header_row(sheet_rows)
    if header is None:
        return None
    texts = header_texts(dict(sheet_rows)[header])
    best = None
    for kind, hints in HINTS.items():
        table = {**hints, **{k: v for k, v in SHARED_HINTS.items() if k in TARGETS[kind]}}
        pairs = sorted(((len(word), column, target) for column, text in texts.items()
                        for target, words in table.items() for word in words if word in text), reverse=True)
        columns, used = {}, set()
        for _, column, target in pairs:
            if column not in columns and target not in used:
                columns[column], used = target, used | {target}
        score = len(columns) + 2 * len(used & CORE_TARGETS[kind])
        # Without a main field the wording says too little to tell what the sheet is.
        if used & CORE_TARGETS[kind] and (best is None or score > best[0]):
            best = (score, kind, columns)
    if not best:
        return None
    _, kind, columns = best
    return {"kind": kind, "header_row": header, "columns": {str(c): t for c, t in columns.items()}, "reasons": {},
            "reason": "", "source": "program"}


# ---------------------------------------------------------------- what is sent to the model

_NAME = re.compile(r"^([一-鿿]{2,4}|[A-Za-z][A-Za-z.'-]*( [A-Za-z][A-Za-z.'-]*){0,2})$")
_LIST_SPLIT = re.compile(r"\s*[、,，;；/]\s*")


def _looks_like_names(text):
    parts = [p for p in _LIST_SPLIT.split(text) if p]
    return bool(parts) and all(_NAME.match(p) for p in parts)


def name_columns(sheet_rows):
    """Columns whose values are mostly distinct person names or name lists; their cells are masked."""
    values = {}
    for _, cells in sheet_rows:
        for column, value in cells.items():
            if isinstance(value, str) and value.strip():
                values.setdefault(column, []).append(value.strip())
    found = set()
    for column, texts in values.items():
        if len(texts) < 5:
            continue
        names = [v for v in texts if _looks_like_names(v)]
        if len(names) >= 0.7 * len(texts) and len(set(names)) >= 0.8 * len(names):
            found.add(column)
    return found


def column_summary(sheet_rows, column, after_row):
    values = [cells[column] for number, cells in sheet_rows if number > after_row and _cell(cells.get(column))]
    if not values:
        return None
    numbers = []
    for value in values:
        problems = []
        number = xl._number(value, problems, "")
        if number is not None and not problems:
            numbers.append(number)
    text = f"{len(values)} 格有值"
    if numbers:
        share = round(100 * len(numbers) / len(values))
        whole = all(float(n).is_integer() for n in numbers)
        text += f"，數字 {share}%（{'整數' if whole else '含小數'}，{min(numbers):g}–{max(numbers):g}）"
    return text


def masked_preview(sheet_name, sheet_rows, masker):
    """The text one worksheet contributes to the model request: first rows plus per-column summaries."""
    hidden = name_columns(sheet_rows)
    rows = [(n, c) for n, c in sheet_rows if any(_cell(v) for v in c.values())][:PREVIEW_ROWS]
    lines = [f"## 工作表：{masker.mask(sheet_name)}"]
    for number, cells in rows:
        parts = []
        for column in sorted(cells)[:MAX_COLUMNS]:
            text = _cell(cells[column])
            if not text:
                continue
            text = "[姓名]" if column in hidden and _looks_like_names(text) else masker.mask(text[:CELL_CHARS])
            parts.append(f"{letter(column)}: {text}")
        lines.append(f"第 {number} 列 | " + " | ".join(parts))
    header = guess_header_row(sheet_rows) or 0
    columns = sorted({c for _, cells in sheet_rows for c in cells})[:MAX_COLUMNS]
    summaries = [f"{letter(c)}：{s}" for c in columns if (s := column_summary(sheet_rows, c, header))]
    if summaries:
        lines.append(f"欄位摘要（第 {header} 列之後）：" + "；".join(summaries))
    return "\n".join(lines)


# ---------------------------------------------------------------- program checks

def check(sheet_rows, kind, header_row, columns):
    """Per-column result of reading the mapped columns. Unusable columns are dropped, never guessed."""
    if kind not in TARGETS:
        raise ValueError("map.err.kind")
    numbers = [number for number, _ in sheet_rows]
    if header_row not in numbers:
        raise ValueError("map.err.header_row")
    used = Counter(target for target in columns.values() if target != "ignore")
    if any(count > 1 for count in used.values()):
        raise ValueError("map.err.duplicate_target")
    if any(target != "ignore" and target not in TARGETS[kind] for target in columns.values()):
        raise ValueError("map.err.target")
    data = [(number, cells) for number, cells in sheet_rows if number > header_row and any(_cell(cells.get(c)) for c in columns)]
    results, usable = [], {}
    for column, target in sorted(columns.items()):
        if target == "ignore":
            continue
        cells_in = [(number, cells[column]) for number, cells in data if _cell(cells.get(column))]
        values = [value for _, value in cells_in]
        bad_rows = []
        for number, value in cells_in:
            if target in INTEGER_TARGETS or target in NUMBER_TARGETS:
                problems = []
                xl._number(value, problems, "", integer=target in INTEGER_TARGETS)
                if problems:
                    bad_rows.append(number)
            elif target in DATE_TARGETS and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(xl._excel_date(value) or "")):
                bad_rows.append(number)
        bad = len(bad_rows)
        entry = {"column": column, "letter": letter(column), "target": target, "values": len(values), "invalid": bad,
                 "bad_rows": bad_rows[:200]}
        if not values:
            entry.update(status="warn", message="map.check.empty")
        elif bad > TOO_MANY_INVALID * len(values):
            entry.update(status="dropped", message="map.check.date" if target in DATE_TARGETS else
                         "map.check.integer" if target in INTEGER_TARGETS else "map.check.number")
        elif bad:
            entry.update(status="warn", message="map.check.some_invalid")
        else:
            entry.update(status="ok", message="")
        if entry["status"] != "dropped":
            usable[column] = target
        results.append(entry)
    return {"columns": results, "usable": usable, "rows": len(data),
            "ready": bool(set(usable.values()) & CORE_TARGETS[kind]) and bool(data)}


# ---------------------------------------------------------------- import

def excluded_rows(db, file_id, sheet_name):
    """Rows a person excluded in the workbook view (duplicates, test rows…) are not imported."""
    return {row["row_number"] for row in db.execute(
        "SELECT row_number FROM sheet_row_decisions WHERE file_id=? AND sheet_name=?", (file_id, sheet_name))}


def import_sheet(path, file, sheet_name, kind, header_row, usable, activity, origin, excluded=()):
    sheet_rows = xl.read_sheets(path)[sheet_name]
    index = next(i for i, (number, _) in enumerate(sheet_rows) if number == header_row)
    result = xl.parse_excel(path, {
        "activity_id": activity["id"], "file_id": file["id"], "file_name": file["name"],
        "custom_fields": activity["custom_fields"], "only_sheets": {sheet_name},
        "sheet_mappings": {sheet_name: {"header_info": (index, header_row), "headers": headers_for(kind, usable),
                                        "kind": kind, "origin": origin}}})
    result["records"] = [r for r in result["records"] if r["source"].get("row_number") not in excluded]
    return result


def remember(db, sheet_rows, header_row, kind, usable, now):
    cells = dict(sheet_rows)[header_row]
    key = signature(cells)
    if not key:
        return False
    texts = header_texts(cells)
    payload = {"kind": kind, "columns": {texts[c]: target for c, target in usable.items() if c in texts}}
    if not payload["columns"]:
        return False
    db.execute("INSERT OR REPLACE INTO sheet_mapping_memory VALUES (?,?,?)", (key, json.dumps(payload, ensure_ascii=False), now))
    return True


def record_upload(db, file_id, result, now, ai_consent=False):
    """Remember which worksheets could not be read by their headers, so the UI can offer the mapping step.

    ai_consent: the uploader agreed that such sheets may be sent (masked) to the AI service for a suggestion."""
    for name in result.get("unrecognized_sheets") or []:
        db.execute("INSERT OR IGNORE INTO sheet_mappings VALUES (?,?,?,?,?)",
                   (file_id, name, "pending", json.dumps({"ai_consent": bool(ai_consent)}), now))
    for name in result.get("mapped_sheets") or []:
        db.execute("INSERT OR REPLACE INTO sheet_mappings VALUES (?,?,?,?,?)",
                   (file_id, name, "imported", json.dumps({"origin": "memory"}), now))


def attach(db, files):
    counts = {}
    for row in db.execute("SELECT file_id, status FROM sheet_mappings"):
        counts.setdefault(row["file_id"], Counter())[row["status"]] += 1
    for file in files:
        c = counts.get(file["id"], Counter())
        file["sheet_mapping"] = {"pending": c["pending"], "imported": c["imported"]} if c else None


# ---------------------------------------------------------------- API

def _file(db, api, file_id):
    file = db.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
    if not file:
        raise api.RequestError("err.file_not_found", 404)
    if not file["stored_name"].lower().endswith((".xlsx", ".csv")):
        raise api.RequestError("map.err.format")
    return file


def _sheets(api, file, display=False):
    try:
        return xl.read_sheets(api.DATA / "uploads" / file["stored_name"], display_dates=display)
    except Exception:
        raise api.RequestError("err.workbook_unreadable")


def _state(db, api, file):
    sheets = _sheets(api, file, display=True)
    saved = {row["sheet_name"]: dict(row) for row in db.execute("SELECT * FROM sheet_mappings WHERE file_id=?", (file["id"],))}
    records = [r for r in api.get_activity(db, file["activity_id"])["records"] if r["source"].get("file_id") == file["id"]]
    out = []
    for name, rows in sheets.items():
        if name not in saved:
            continue
        payload = json.loads(saved[name]["payload_json"] or "{}")
        shown = [{"row": n, "cells": {str(c): _cell(v)[:200] for c, v in cells.items() if _cell(v)}}
                 for n, cells in rows if any(_cell(v) for v in cells.values())][:40]
        out.append({"name": name, "status": saved[name]["status"], "rows": shown,
                    "columns": sorted({c for _, cells in rows for c in cells})[:MAX_COLUMNS],
                    "guess_header_row": guess_header_row(rows), "proposal": payload.get("proposal"),
                    "guess": None if payload.get("proposal") else guess_mapping(rows), "ai_consent": bool(payload.get("ai_consent")),
                    "confirmed": payload.get("confirmed"), "origin": payload.get("origin"),
                    "records": sum(r["source"].get("sheet_name") == name for r in records),
                    "confirmed_records": sum(r["source"].get("sheet_name") == name and r["review_status"] == "confirmed" for r in records)})
    import impact_ai
    return {"file_id": file["id"], "file_name": file["name"], "ai_enabled": impact_ai.ai_enabled(),
            "targets": {kind: list(targets) for kind, targets in TARGETS.items()}, "sheets": out}


def _chosen(body, sheets, api):
    names = body.get("sheets")
    if not isinstance(names, list) or not 1 <= len(names) <= MAX_SHEETS or any(n not in sheets for n in names):
        raise api.RequestError("map.err.sheets")
    return names


def _columns(body, api):
    columns = body.get("columns")
    if not isinstance(columns, dict) or len(columns) > MAX_COLUMNS:
        raise api.RequestError("map.err.target")
    out = {}
    for key, target in columns.items():
        if not (isinstance(key, str) and key.isdigit()) or not isinstance(target, str):
            raise api.RequestError("map.err.target")
        out[int(key)] = target
    return out


def _preview_text(db, api, file, names):
    import impact_ai
    sheets = _sheets(api, file)
    activity = api.get_activity(db, file["activity_id"])
    masker = impact_ai.Masker(impact_ai.identity_names(db, api, activity)[0])
    return "\n\n".join(masked_preview(name, sheets[name], masker) for name in names)


def propose(api, file_id, body):
    """Ask the model for each chosen sheet's structure. Runs without holding a write transaction."""
    import impact_ai
    with api.connect() as db:
        file = _file(db, api, file_id)
        sheets = _sheets(api, file)
        names = _chosen(body, sheets, api)
        consented = {row["sheet_name"] for row in db.execute("SELECT sheet_name, payload_json FROM sheet_mappings WHERE file_id=?", (file_id,))
                     if json.loads(row["payload_json"] or "{}").get("ai_consent")}
        if body.get("confirm_send") is not True and not set(names) <= consented:
            raise api.RequestError("ai.err.confirm_send")
        text = _preview_text(db, api, file, names)
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    content, usage, model = impact_ai.call_model(messages, SCHEMA, timeout=90)
    answers = {item.get("sheet"): item for item in content.get("sheets") or [] if isinstance(item, dict)}
    with api.connect() as db:
        file = _file(db, api, file_id)
        for name in names:
            answer = answers.get(name) or (answers.get(list(answers)[0]) if len(names) == 1 and len(answers) == 1 else None)
            proposal = {"kind": "other", "header_row": None, "columns": {}, "reasons": {}, "reason": str(t("map.ai_no_answer"))}
            if answer:
                kind = answer.get("kind") if answer.get("kind") in AI_KINDS else "other"
                columns, reasons = {}, {}
                for item in answer.get("columns") or []:
                    column = column_index(item.get("column"))
                    if column is None or kind not in TARGETS:
                        continue
                    target = item.get("target") if item.get("target") in TARGETS[kind] else "ignore"
                    if target != "ignore" and target in columns.values():
                        target = "ignore"  # the program keeps the first column for a field; a person can change it
                    columns[str(column)] = target
                    reasons[str(column)] = str(item.get("reason") or "")[:200]
                header = answer.get("header_row") if type(answer.get("header_row")) is int else None
                proposal = {"kind": kind, "header_row": header, "columns": columns, "reasons": reasons,
                            "reason": str(answer.get("reason") or "")[:300]}
                if kind in TARGETS and header in [n for n, _ in sheets[name]]:
                    try:
                        proposal["check"] = check(sheets[name], kind, header, {int(c): v for c, v in columns.items()})
                    except ValueError:
                        pass
            row = db.execute("SELECT payload_json FROM sheet_mappings WHERE file_id=? AND sheet_name=?", (file_id, name)).fetchone()
            payload = json.loads(row["payload_json"]) if row else {}
            payload["proposal"] = proposal
            if row:
                db.execute("UPDATE sheet_mappings SET payload_json=?,updated_at=? WHERE file_id=? AND sheet_name=?",
                           (json.dumps(payload, ensure_ascii=False), api.now(), file_id, name))
        impact_ai.log_run(db, api, file["activity_id"], "sheet_mapping", file["name"], model, messages, content, usage, [])
        api.record_event(db, file["activity_id"], file_id, "sheet_mapping_proposed", {"sheets": names}, entity="file", label=file["name"])
        return _state(db, api, file)


def dispatch(method, path, body, api):
    match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/sheet-mapping(?:/(preview|propose|check|undo|skip))?", path)
    if not match:
        return None
    file_id, action = match[1], match[2]
    if action == "propose" and method == "POST":
        import impact_ai
        try:
            return propose(api, file_id, body)
        except impact_ai.AIError as error:
            raise api.RequestError(error.msg, error.status) from None
    with api.connect() as db:
        file = _file(db, api, file_id)
        if method == "GET" and action is None:
            return _state(db, api, file)
        if method != "POST":
            return None
        if action == "preview":
            sheets = _sheets(api, file)
            return {"text": _preview_text(db, api, file, _chosen(body, sheets, api))}
        sheets = _sheets(api, file)
        name = body.get("sheet_name")
        row = db.execute("SELECT * FROM sheet_mappings WHERE file_id=? AND sheet_name=?", (file_id, name)).fetchone()
        if not isinstance(name, str) or name not in sheets or not row:
            raise api.RequestError("map.err.sheets")
        payload = json.loads(row["payload_json"] or "{}")
        activity = api.get_activity(db, file["activity_id"])
        mine = [r for r in activity["records"] if r["source"].get("file_id") == file_id and r["source"].get("sheet_name") == name]
        if action == "skip":
            if row["status"] == "imported":
                raise api.RequestError("map.err.already_imported", 409)
            status = "skipped" if body.get("skip") is not False else "pending"
            db.execute("UPDATE sheet_mappings SET status=?,updated_at=? WHERE file_id=? AND sheet_name=?", (status, api.now(), file_id, name))
            api.record_event(db, file["activity_id"], file_id, "sheet_mapping_" + status, {"sheet": name}, entity="file", label=file["name"])
            if status == "skipped" and not db.execute("SELECT 1 FROM sheet_mappings WHERE file_id=? AND status='pending'", (file_id,)).fetchone() \
                    and file["status"] == "needs_mapping":
                db.execute("UPDATE files SET status='no_records' WHERE id=?", (file_id,))
            return {"activity": api.get_activity(db, file["activity_id"]), **_state(db, api, file)}
        if action == "undo":
            if any(r["review_status"] == "confirmed" for r in mine):
                raise api.RequestError("map.err.confirmed_records", 409)
            for record in mine:
                db.execute("DELETE FROM evidence_links WHERE record_id=?", (record["id"],))
                db.execute("DELETE FROM review_decisions WHERE record_id=?", (record["id"],))
                db.execute("DELETE FROM records WHERE id=?", (record["id"],))
            payload.pop("confirmed", None)
            db.execute("UPDATE sheet_mappings SET status='pending',payload_json=?,updated_at=? WHERE file_id=? AND sheet_name=?",
                       (json.dumps(payload, ensure_ascii=False), api.now(), file_id, name))
            api.record_event(db, file["activity_id"], file_id, "sheet_mapping_undone", {"sheet": name, "records": len(mine)}, entity="file", label=file["name"])
            return _state(db, api, file)
        kind, header_row, columns = body.get("kind"), body.get("header_row"), _columns(body, api)
        if type(header_row) is not int:
            raise api.RequestError("map.err.header_row")
        excluded = excluded_rows(db, file_id, name) - {header_row}
        try:
            result = check([(n, c) for n, c in sheets[name] if n not in excluded], kind, header_row, columns)
            result["excluded"] = sum(n > header_row for n in excluded)
        except ValueError as error:
            raise api.RequestError(error.args[0]) from None
        if action == "check":
            return result
        if row["status"] == "imported" or mine:
            raise api.RequestError("map.err.already_imported", 409)
        if not result["ready"]:
            raise api.RequestError("map.err.nothing_to_import")
        origin = "ai" if payload.get("proposal") and body.get("from_proposal") else "manual"
        imported = import_sheet(api.DATA / "uploads" / file["stored_name"], file, name, kind, header_row, result["usable"], activity, origin, excluded)
        db.execute("SAVEPOINT mapped_records")
        try:
            for record in imported["records"]:
                api.add_record(db, file["activity_id"], record)
        except Exception:
            db.execute("ROLLBACK TO mapped_records")
            db.execute("RELEASE mapped_records")
            raise
        db.execute("RELEASE mapped_records")
        remembered = remember(db, sheets[name], header_row, kind, result["usable"], api.now())
        payload.update(confirmed={"kind": kind, "header_row": header_row, "columns": {str(c): v for c, v in result["usable"].items()}},
                       origin=origin, warnings=[str(w) for w in imported["warnings"]][:50])
        db.execute("UPDATE sheet_mappings SET status='imported',payload_json=?,updated_at=? WHERE file_id=? AND sheet_name=?",
                   (json.dumps(payload, ensure_ascii=False), api.now(), file_id, name))
        if imported["records"]:
            db.execute("UPDATE files SET status='needs_review' WHERE id=?", (file_id,))
        api.record_event(db, file["activity_id"], file_id, "sheet_mapping_imported",
                         {"sheet": name, "kind": kind, "records": len(imported["records"]), "origin": origin,
                          "columns": {letter(c): v for c, v in result["usable"].items()}}, entity="file", label=file["name"])
        db.execute("UPDATE activities SET updated_at=? WHERE id=?", (api.now(), file["activity_id"]))
        return {"activity": api.get_activity(db, file["activity_id"]), "records": len(imported["records"]),
                "warnings": [str(w) for w in imported["warnings"]][:20], "remembered": remembered, **_state(db, api, file)}
