"""Questionnaire responses: column-type proposals, user-confirmed configuration and aggregation.

Flow: propose_sheet() suggests a type per column → the user confirms or edits them (rating order and
positive options must be confirmed explicitly) → validate_config() → build_records().

Records separate three kinds of content:
- facts: counts and answers read from the sheet (record fields, source.responses);
- inferences: values the importer derived, listed in source.inferred for the reviewer to check;
- suggestions: keyword-based interpretations in source.suggestion; never created as impact records.

The uploaded workbook is only read, never modified.
"""
from collections import Counter
from datetime import datetime, timedelta
import json
import math
import re

from adapters.a_excel_report import _HEADER_SCAN_ROWS, _compact_text, _normalized_header, _text

TYPES = ("rating", "single", "multiple", "text", "metadata", "excluded")
TIMESTAMP_HEADERS = {"時間戳記", "timestamp"}
IDENTITY_KEYWORDS = ("名字", "姓名", "帳號", "email", "電子郵件", "電話", "手機")
KNOWN_SCALES = (
    ("非常有收穫", "有收穫", "普普通通", "沒什麼收穫", "完全沒收穫"),
    ("非常滿意", "滿意", "普通", "不滿意", "非常不滿意"),
    ("非常同意", "同意", "普通", "不同意", "非常不同意"),
)
SCALE_SHARE = 0.8
MULTIPLE_HEADER_KEYWORDS = ("複選", "multiple")
INTENTION_KEYWORDS = ("接下來", "想做什麼", "打算")
DISCOVERY_KEYWORDS = ("好奇", "沒注意到")
NONE_ANSWER = re.compile(r"^(沒有|没有|無|否|no\b|none\b)", re.IGNORECASE)
SESSION = re.compile(r"\[\s*(.+?)\s*(?:[─—–]|\s-\s)\s*(.+?)\s*\]")
ORGANIZATION_KEYWORDS = ("團隊", "協會", "影展", "基金會", "學校", "大學", "公司", "中心")
PROGRAM = re.compile(r"「(.+?)」")
OPTION_SPLIT = re.compile(r",\s*(?![^()（）]*[)）])")
TIME = re.compile(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:\s*(上午|下午)?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?)?")
MAX_SCALE = 20
MAX_PROPOSED_OPTIONS = 30
MAX_DESCRIPTION = 10000
MAX_SOURCE_CHARS = 90000


class SurveyConfigError(ValueError):
    """The submitted configuration cannot be applied; the message is shown to the user."""


def column_letter(index):
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def is_timestamp(header):
    return _normalized_header(header).lower() in TIMESTAMP_HEADERS


def is_identity(header):
    return any(keyword in header.lower() for keyword in IDENTITY_KEYWORDS)


def _header_row(sheet_rows):
    """First row with two or more text cells in the first rows, preferring one with a timestamp header."""
    candidates = []
    for index, (row_number, cells) in enumerate(sheet_rows[:_HEADER_SCAN_ROWS]):
        headers = {column: _text(value) for column, value in cells.items() if isinstance(value, str) and _text(value)}
        if len(headers) >= 2:
            candidates.append((index, row_number, headers))
    for candidate in candidates:
        if any(is_timestamp(name) for name in candidate[2].values()):
            return candidate
    return candidates[0] if candidates else None


def _data_rows(sheet_rows, header_index, headers):
    return [
        (row_number, row) for row_number, row in sheet_rows[header_index + 1:]
        if any(_text(row.get(column)) for column in headers)
    ]


def _known_scale(answers):
    for scale in KNOWN_SCALES:
        if answers and sum(answer in scale for answer in answers) / len(answers) >= SCALE_SHARE:
            return scale
    return None


def _numeric_scale(answers):
    try:
        numbers = {int(answer) for answer in answers if float(answer).is_integer()}
    except ValueError:
        return None
    if answers and len(numbers) == len(set(answers)) and numbers <= set(range(0, 11)) and len(numbers) >= 2:
        return tuple(str(n) for n in sorted(numbers, reverse=True))
    return None


def split_options(answer, multiple):
    if not multiple:
        return [answer]
    return list(dict.fromkeys(option.strip() for option in OPTION_SPLIT.split(answer) if option.strip()))


def _propose_type(header, answers):
    """Return (type, scale, positive, reason). Commas in answers never make a question multiple choice."""
    compact = [_compact_text(answer) for answer in answers]
    if is_timestamp(header):
        return "metadata", [], [], "Submission timestamp"
    if is_identity(header):
        return "metadata", [], [], "Respondent identity; used only for duplicate hints, never stored"
    if not answers:
        return "excluded", [], [], "No answers"
    scale = _known_scale(compact)
    if scale:
        return "rating", list(scale), list(scale[:2]), "Answers match a known rating scale"
    scale = _numeric_scale(compact)
    if scale:
        return "rating", list(scale), list(scale[:2]), "Small whole numbers; confirm the order and positive values"
    if any(keyword in header.lower() for keyword in MULTIPLE_HEADER_KEYWORDS):
        return "multiple", [], [], "The question says multiple answers are allowed (複選)"
    distinct = len(set(compact))
    if distinct <= 12 and distinct <= len(answers) / 2:
        return "single", [], [], "Few distinct answers"
    return "text", [], [], "Free-text answers"


def detect(sheet_rows):
    """Auto-detection used by parse_excel: a timestamp column plus at least one known rating scale."""
    found = _header_row(sheet_rows)
    if not found or not any(is_timestamp(name) for name in found[2].values()):
        return None
    index, _, headers = found
    data = _data_rows(sheet_rows, index, headers)
    for column in headers:
        if _known_scale([a for a in (_compact_text(row.get(column)) for _, row in data) if a]):
            return headers
    return None


def propose_sheet(sheet_rows, identity_columns=()):
    """Suggested configuration for one sheet, or None when no header row is found.

    identity_columns: extra columns treated as identity (e.g. anonymized in the workbook review)."""
    found = _header_row(sheet_rows)
    if not found:
        return None
    index, row_number, headers = found
    data = _data_rows(sheet_rows, index, headers)
    columns = []
    for column in sorted(headers):
        header = headers[column]
        answers = [a for a in (_text(row.get(column)) for _, row in data) if a]
        identity = is_identity(header) or column in identity_columns
        if column in identity_columns and not is_identity(header):
            kind, scale, positive, reason = "metadata", [], [], "Anonymized column; identifies respondents"
        else:
            kind, scale, positive, reason = _propose_type(header, answers)
        multiple = kind == "multiple"
        counts = Counter(option for answer in answers for option in split_options(answer, multiple))
        if identity:
            options = []  # never echo names back to the screen
        elif kind == "text":
            options = [{"value": value[:120], "count": count} for value, count in counts.most_common(3)]
        else:
            options = [{"value": value, "count": count} for value, count in counts.most_common(MAX_PROPOSED_OPTIONS)]
        columns.append({
            "column": column, "letter": column_letter(column), "header": header, "type": kind,
            "answered": len(answers), "distinct": len(counts), "options": options,
            "scale": scale, "positive": positive, "reason": reason, "identity": identity,
        })
    return {"header_row": row_number, "responses": len(data), "columns": columns}


def validate_config(proposal, config):
    """Return {column: {"type", "scale", "positive"}}; raise SurveyConfigError with a readable message."""
    if not isinstance(config, dict) or not isinstance(config.get("columns"), list):
        raise SurveyConfigError("Send the question types as a list of columns.")
    headers = {column["column"]: column for column in proposal["columns"]}
    chosen = {}
    for item in config["columns"]:
        if not isinstance(item, dict) or type(item.get("column")) is not int or item["column"] not in headers:
            raise SurveyConfigError("A configured column does not exist in this worksheet.")
        if item["column"] in chosen:
            raise SurveyConfigError("Each column can be configured once.")
        header = headers[item["column"]]["header"]
        kind = item.get("type")
        if kind not in TYPES:
            raise SurveyConfigError(f"Choose a question type for “{header}”.")
        if headers[item["column"]].get("identity") and kind not in ("metadata", "excluded"):
            raise SurveyConfigError(f"“{header}” identifies respondents; set it to Metadata or Excluded.")
        entry = {"type": kind, "scale": [], "positive": []}
        if kind == "rating":
            scale, positive = item.get("scale"), item.get("positive")
            if (not isinstance(scale, list) or not 2 <= len(scale) <= MAX_SCALE
                    or any(not isinstance(v, str) or not v.strip() for v in scale) or len(set(scale)) != len(scale)):
                raise SurveyConfigError(f"List 2 to {MAX_SCALE} distinct options, best first, for rating question “{header}”.")
            if not isinstance(positive, list) or not positive or any(v not in scale for v in positive):
                raise SurveyConfigError(f"Choose which options count as positive for rating question “{header}”.")
            if item.get("confirmed") is not True:
                raise SurveyConfigError(f"Confirm the option order and positive options for rating question “{header}”.")
            entry["scale"] = [_compact_text(v) for v in scale]
            entry["positive"] = [_compact_text(v) for v in positive]
        chosen[item["column"]] = entry
    for column in headers:
        chosen.setdefault(column, {"type": "excluded", "scale": [], "positive": []})
    return chosen


def submission_time(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        try:
            return datetime(1899, 12, 30) + timedelta(days=value)
        except OverflowError:
            return None
    match = TIME.search(_text(value) or "")
    if not match:
        return None
    year, month, day, half, hour, minute, second = match.groups()
    hour = int(hour or 0)
    if half == "下午" and hour < 12:
        hour += 12
    elif half == "上午" and hour == 12:
        hour = 0
    try:
        return datetime(int(year), int(month), int(day), hour, int(minute or 0), int(second or 0))
    except ValueError:
        return None


def _percent(count, total):
    return f"{count / total * 100:.1f}%"


def option_counts(answers, multiple):
    """Respondents per option. In multiple choice, options chosen by only one respondent are grouped
    as 其他 and 其他 counts distinct respondents, so no percentage can exceed 100%."""
    chosen = [split_options(answer, multiple) for answer in answers]
    counts = Counter(option for options in chosen for option in options)
    if not multiple or len(answers) < 2:
        return counts
    rare = {option for option, count in counts.items() if count == 1}
    grouped = Counter({option: count for option, count in counts.items() if option not in rare})
    other = sum(any(option in rare for option in options) for options in chosen)
    if other:
        grouped["其他"] = other
    return grouped


def _counts_text(counts, answered, multiple):
    parts = "；".join(f"{option} {count}（{_percent(count, answered)}）" for option, count in counts.most_common())
    if multiple:
        return parts + f"（n={answered} 位填答者；可複選，各項比例 = 選該項的填答者 ÷ n，合計可超過 100%）"
    return parts + f"（n={answered}）"


def build_records(sheet_name, sheet_rows, config, file_id, file_name, warnings, excluded_rows=None):
    """Aggregate one confirmed sheet into records; config comes from validate_config().

    excluded_rows: {row_number: {"reason", "note"}} decided by a person; those rows are left out and listed in
    source.survey.excluded_rows. Repeated submissions are never removed automatically."""
    found = _header_row(sheet_rows)
    if not found:
        raise SurveyConfigError("No header row was found in this worksheet.")
    index, _, headers = found
    data = _data_rows(sheet_rows, index, headers)
    timestamp_column = next((column for column, name in headers.items() if is_timestamp(name)), None)

    # Nothing is dropped automatically: only rows a person excluded in the workbook review are left out.
    excluded_rows = excluded_rows or {}
    excluded = [
        {"row_number": row_number, "reason": excluded_rows[row_number].get("reason"), "note": excluded_rows[row_number].get("note") or ""}
        for row_number, _ in data if row_number in excluded_rows
    ]
    kept = [(row_number, row) for row_number, row in data if row_number not in excluded_rows]
    respondents = [(f"R{number:03d}", row_number, row) for number, (row_number, row) in enumerate(kept, 1)]
    total = len(respondents)
    removed = len(excluded)
    if removed:
        reasons = Counter(item["reason"] for item in excluded)
        warnings.append(
            f"{sheet_name}: {removed} rows excluded by the reviewer were not imported ("
            + "、".join(f"{reason} {count}" for reason, count in reasons.items()) + ")."
        )

    inferred = {}
    dates = Counter(
        moment.date().isoformat() for moment in
        (submission_time(row.get(timestamp_column)) for _, _, row in respondents) if moment
    ) if timestamp_column is not None else Counter()
    activity_date = dates.most_common(1)[0][0] if dates else None
    if activity_date:
        inferred["activity_date"] = "Most common submission date; the activity may have taken place on another day."
    program = next((m.group(1) for name in headers.values() for m in [PROGRAM.search(name)] if m), None)
    if program:
        inferred["activity_name"] = f"Taken from 「{program}」 in a question header."
    activity_name = program or "問卷"
    suffix = f" ({activity_date})" if activity_date else ""
    evidence = f"{file_name} › {sheet_name}"

    def record(category, title, fields, column=None, rule=None, answered=total, extra=None):
        source = {
            "kind": "excel", "file_id": file_id, "file_name": file_name, "sheet_name": sheet_name,
            "label": f"{sheet_name}, {total} survey responses",
            "activity_name": program, "activity_date": activity_date,
            "survey": {"responses": total, "excluded": removed, "excluded_rows": excluded},
        }
        if inferred:
            source["inferred"] = dict(inferred)
        if column is not None:
            source["survey"].update(column=column, column_letter=column_letter(column),
                                    question=headers[column], answered=answered, rule=rule)
        source.update(extra or {})
        return {"category": category, "title": f"{activity_name} - {title}{suffix}"[:180], "fields": fields, "source": source}

    records = [record("stakeholders", "利害關係人 - 問卷填答者", {
        "participant_group": "活動參加者（問卷填答者）",
        "organization_name": None,
    })]

    sessions = []
    for column in sorted(headers):
        match = SESSION.search(headers[column])
        if config[column]["type"] == "rating" and match and match.groups() not in sessions:
            sessions.append(match.groups())
    for session, speaker in sessions:
        organization = any(keyword in speaker for keyword in ORGANIZATION_KEYWORDS)
        speaker_inferred = {"speaker": f"Speaker “{speaker}” and session “{session}” taken from a rating question header."}
        if not organization:
            speaker_inferred["personnel_count"] = "1 because the header names one person."
        records.append(record("stakeholders", f"利害關係人 - 講師 - {speaker}", {
            "personnel_type": None,
            "personnel_role": f"講師（{session}）",
            "organization_name": re.sub(r"團隊$", "", speaker) if organization else None,
        }, extra={"inferred": {**inferred, **speaker_inferred}}))
        records.append(record("inputs", f"人力投入 - {speaker}", {
            "contribution_stage": "during",
            "personnel_type": None,
            "personnel_role": f"講師團隊（{session}）" if organization else f"講師（{session}）",
            "personnel_count": None if organization else 1,
            "working_hours": None,
            "total_person_hours": None,
            "notes": "由問卷題目推得；請補上人力類別、人數與授課時數。",
        }, extra={"inferred": {**inferred, **speaker_inferred,
                               "contribution_stage": "“during” assumed for a speaker of the session."}}))
    title = "活動產出" + (f" - {'、'.join(session for session, _ in sessions)}" if sessions else "")
    records.append(record("outputs", title, {
        "participant_group": "活動參加者",
        "organization_name": None,
        "participant_count": None,
        "activity_duration_hours": None,
    }))
    warnings.append(
        f"{sheet_name}: {total} survey respondents is not an attendance count; enter participant counts and session hours from the attendance list."
    )

    for column in sorted(headers):
        kind = config[column]["type"]
        if kind in ("metadata", "excluded"):
            continue
        header = headers[column]
        answered_rows = [(rid, row_number, _text(row.get(column))) for rid, row_number, row in respondents]
        answered_rows = [item for item in answered_rows if item[2]]
        if not answered_rows:
            continue
        answers = [text for _, _, text in answered_rows]
        answered = len(answers)
        intention = any(keyword in header for keyword in INTENTION_KEYWORDS)
        discovery = any(keyword in header for keyword in DISCOVERY_KEYWORDS)

        if kind == "rating":
            scale, positive = config[column]["scale"], config[column]["positive"]
            counts = Counter(_compact_text(answer) for answer in answers)
            invalid = sum(count for level, count in counts.items() if level not in scale)
            parts = [f"{level} {counts[level]}（{_percent(counts[level], answered)}）" for level in scale if counts[level]]
            if invalid:
                parts.append(f"無效 {invalid}")
                warnings.append(f"{sheet_name}: {invalid} answers in “{header}” are not in the confirmed rating options.")
            positive_count = sum(counts[level] for level in positive)
            match = SESSION.search(header)
            records.append(record("impact", f"評分結果 - {match.group(1) if match else header[:60]}", {
                "evaluation_method": "questionnaire",
                "quantitative_results": "；".join(parts)
                + f"。正向（{'＋'.join(positive)}）{_percent(positive_count, answered)}（n={answered}）",
                "evaluation_notes": "活動結束時的自評（短期成果），不代表行為改變。",
                "evidence_reference": evidence,
            }, column, "rating_distribution", answered, {"rating": {"scale": scale, "positive": positive}}))
            continue

        if kind in ("single", "multiple"):
            multiple = kind == "multiple"
            counts = option_counts(answers, multiple)
            extra = {}
            if intention:
                extra["suggestion"] = {
                    "proposed_category": "impact",
                    "rule": "intention_keywords",
                    "note": "The question looks like a stated intention (keywords 接下來/想做什麼/打算). "
                            "Intentions are not behaviour change; create an impact record yourself if the evidence supports it.",
                }
            records.append(record("observations", f"問卷 - {header[:60]}", {
                "content_description": f"{header}：{_counts_text(counts, answered, multiple)}",
            }, column, "multiple_choice_counts" if multiple else "single_choice_counts", answered, extra))
            continue

        # Open-ended: keep every answer with an anonymous respondent ID and its exact cell.
        responses = [
            {"respondent_id": rid, "row_number": row_number, "column": column,
             "cell": f"{column_letter(column)}{row_number}", "text": text}
            for rid, row_number, text in answered_rows
        ]
        extra = {}
        if discovery:
            discovered = sum(not NONE_ANSWER.match(text) for text in answers)
            extra["suggestion"] = {
                "proposed_category": "impact",
                "rule": "discovery_keywords",
                "note": f"Keyword rule: {discovered}/{answered} answers do not start with 沒有/無/否/no/none, "
                        "which may mean respondents found something new. Read the answers before using this.",
            }
        chunks, current = [], []
        for response in responses:
            if current and len(json.dumps(current + [response], ensure_ascii=False)) > MAX_SOURCE_CHARS:
                chunks.append(current)
                current = []
            current.append(response)
        chunks.append(current)
        for part, chunk in enumerate(chunks, 1):
            label = f"問卷 - {header[:60]}" + (f"（{part}/{len(chunks)}）" if len(chunks) > 1 else "")
            lines = [f"{item['respondent_id']}（{item['cell']}）：{item['text']}" for item in chunk]
            description = f"{header}\n{len(chunk)} 則文字回覆"
            for number, line in enumerate(lines):
                if len(description) + len(line) + 1 > MAX_DESCRIPTION - 60:
                    description += f"\n…其餘 {len(lines) - number} 則請見來源資料（source.responses）"
                    break
                description += "\n" + line
            records.append(record("observations", label, {"content_description": description},
                                  column, "open_text", answered, {**extra, "responses": chunk}))
    return records
