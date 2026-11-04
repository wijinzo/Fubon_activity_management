"""Excel adapter and four-column HTML report renderer for Fieldnote."""
from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
from html import escape
import math
import posixpath
from pathlib import Path
import re
from zipfile import ZipFile
import xml.etree.ElementTree as ET

from localization import SOURCE_LABELS, display_text, field_label


_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS = {"a": _MAIN_NS, "r": _REL_NS, "p": _PKG_REL_NS}

_HEADER_SCAN_ROWS = 10
_REQUIRED_HEADERS = {
    "personnel": {"人力類別", "人員名稱", "人數", "工時"},
    "outputs": {"活動時數", "參與人數", "參與對象"},
}
# Header variants seen in client workbooks → canonical header (used only when the canonical one is absent).
_HEADER_ALIASES = {"人員類別": "人力類別", "人員類型": "人員名稱", "小記": "小計"}
# Columns listing people by name: checked against 人數, removed from original_values and stored only as
# pseudonymous keys for unique headcounts. Lecturer names are public and become stakeholder records.
_NAME_LIST_HEADERS = {"投入人員"}
_LECTURER_ROLE = "講師"
_SERIES_SUFFIX = re.compile(r"[\s_＿-]*(?:day\s*\d+|第\s*\d+\s*[天日場])$", re.IGNORECASE)
_DERIVED_HEADERS = {"小計"}
_OPTION_SHEET_KEYWORDS = ("選項", "列表", "清單", "list")

# Feedback survey layout (e.g. a Google Forms response sheet).
_SURVEY_TIMESTAMP_HEADERS = {"時間戳記", "timestamp"}
_SURVEY_IDENTITY_KEYWORDS = ("名字", "姓名", "帳號", "email", "電子郵件", "電話", "手機")
_SURVEY_SCALES = (
    ("非常有收穫", "有收穫", "普普通通", "沒什麼收穫", "完全沒收穫"),
    ("非常滿意", "滿意", "普通", "不滿意", "非常不滿意"),
    ("非常同意", "同意", "普通", "不同意", "非常不同意"),
)
_SURVEY_SCALE_SHARE = 0.8
_SURVEY_INTENTION_KEYWORDS = ("接下來", "想做什麼", "打算")
_SURVEY_DISCOVERY_KEYWORDS = ("好奇", "沒注意到")
_SURVEY_NONE_ANSWER = re.compile(r"^(沒有|没有|無|否|no\b|none\b)", re.IGNORECASE)
_SURVEY_SESSION = re.compile(r"\[\s*(.+?)\s*(?:[─—–]|\s-\s)\s*(.+?)\s*\]")
_SURVEY_ORGANIZATION_KEYWORDS = ("團隊", "協會", "影展", "基金會", "學校", "大學", "公司", "中心")
_SURVEY_PROGRAM = re.compile(r"「(.+?)」")
_SURVEY_OPTION_SPLIT = re.compile(r",\s*(?![^()（）]*[)）])")
_SURVEY_TIME = re.compile(
    r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:\s*(上午|下午)?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?)?"
)


def _text(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return str(value)


def _normalized_header(value):
    return re.sub(r"\s+", "", value or "")


def _compact_text(value):
    value = _text(value)
    return re.sub(r"\s+", "", value) if value else None


def _column_index(reference):
    match = re.match(r"([A-Z]+)", reference or "")
    if not match:
        return None
    index = 0
    for character in match.group(1):
        index = index * 26 + ord(character) - ord("A") + 1
    return index - 1


def _relationship_target(target):
    target = target.replace("\\", "/")
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join("xl", target))


def _shared_strings(archive):
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return [
        "".join(node.text or "" for node in item.findall(".//a:t", _NS))
        for item in root.findall("a:si", _NS)
    ]


def _cell_value(cell, shared_strings):
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return "".join(node.text or "" for node in cell.findall(".//a:t", _NS))
    value_node = cell.find("a:v", _NS)
    if value_node is None or value_node.text is None:
        return None
    value = value_node.text
    if cell_type == "s":
        return shared_strings[int(value)]
    if cell_type == "b":
        return value == "1"
    if cell_type in ("str", "e"):
        return value
    try:
        number = float(value)
    except ValueError:
        return value
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _date_style_indexes(archive):
    """Identify date styles without interpreting ordinary quantities as dates."""
    if "xl/styles.xml" not in archive.namelist():
        return set()
    root = ET.fromstring(archive.read("xl/styles.xml"))
    formats = {int(node.attrib["numFmtId"]): node.attrib.get("formatCode", "")
               for node in root.findall("a:numFmts/a:numFmt", _NS)}
    built_in_dates = {14, 15, 16, 17, 22, *range(27, 37), *range(50, 59)}
    indexes = set()
    for index, style in enumerate(root.findall("a:cellXfs/a:xf", _NS)):
        format_id = int(style.attrib.get("numFmtId", 0))
        code = formats.get(format_id, "").lower()
        code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", code)
        if format_id in built_in_dates or re.search(r"[yd]", code):
            indexes.add(index)
    return indexes


def _read_sheets(file_path, display_dates=False):
    with ZipFile(file_path) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            relation.attrib["Id"]: relation.attrib["Target"]
            for relation in relationships.findall("p:Relationship", _NS)
        }
        shared_strings = _shared_strings(archive)
        properties = workbook.find("a:workbookPr", _NS)
        date1904 = properties is not None and properties.attrib.get("date1904") in ("1", "true")
        date_styles = _date_style_indexes(archive) if display_dates else set()
        sheets = {}
        for sheet in workbook.findall("a:sheets/a:sheet", _NS):
            relationship_id = sheet.attrib.get(f"{{{_REL_NS}}}id")
            target = targets.get(relationship_id)
            if not target:
                continue
            member = _relationship_target(target)
            root = ET.fromstring(archive.read(member))
            rows = []
            for row_node in root.findall("a:sheetData/a:row", _NS):
                row_number = int(row_node.attrib.get("r", len(rows) + 1))
                values = {}
                for cell in row_node.findall("a:c", _NS):
                    column = _column_index(cell.attrib.get("r", ""))
                    if column is not None:
                        value = _cell_value(cell, shared_strings)
                        if display_dates and int(cell.attrib.get("s", 0)) in date_styles and type(value) in (int, float):
                            value = _excel_date(value, date1904) or value
                        values[column] = value
                rows.append((row_number, values))
            if display_dates:
                # Some workbooks omit a date style. Use explicit date headers only.
                date_columns = {column for _, values in rows[:_HEADER_SCAN_ROWS]
                                for column, value in values.items() if isinstance(value, str)
                                and re.sub(r"[\s_]", "", value).lower() in ("活動日期", "日期", "activitydate", "date")}
                for _, values in rows:
                    for column in date_columns:
                        value = values.get(column)
                        if type(value) in (int, float):
                            values[column] = _excel_date(value, date1904) or value
            sheets[sheet.attrib.get("name", "")] = rows
    return sheets


def _number(value, warnings, label, integer=False):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value.replace(",", "") if isinstance(value, str) else value)
    except (TypeError, ValueError):
        warnings.append(f"A non-numeric value in {label} was left blank.")
        return None
    if not math.isfinite(number) or number < 0:
        warnings.append(f"An invalid or negative value in {label} was left blank.")
        return None
    if integer and not number.is_integer():
        warnings.append(f"A non-integer value in {label} was left blank.")
        return None
    return int(number) if number.is_integer() else number


def _excel_date(value, date1904=False):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < 0 or not math.isfinite(value):
            return None
        try:
            origin = date(1904, 1, 1) if date1904 else date(1899, 12, 30)
            return (origin + timedelta(days=int(value))).isoformat()
        except (OverflowError, ValueError):
            return None
    text = _text(value)
    match = re.fullmatch(r"(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})", text or "")
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            return text
    return text


def _stage(value):
    value = _text(value)
    return {
        "活動前期": "before",
        "活動籌備期": "before",
        "活動期間": "during",
        "活動後期": "after",
    }.get(_compact_text(value), value)


def _personnel_type(value):
    value = _text(value)
    return {
        "內部人力": "internal", "內部支援人力": "internal",
        "外部人力": "external", "外部支援人力": "external",
    }.get(_compact_text(value), value)


def _evaluation_method(value):
    value = _text(value)
    return {"問卷": "questionnaire", "訪談": "interview", "其他": "other"}.get(
        _compact_text(value), value
    )


def _activity_series(name):
    """Group multi-day rows such as "營隊Day1".."營隊Day4" (or "營隊" in the input sheet) under one name."""
    name = _text(name) or ""
    return re.sub(r"[\s_＿-]+", "-", _SERIES_SUFFIX.sub("", name)).strip("-")


def _person_key(scope, name):
    return hashlib.sha256(f"{scope}\n{_compact_text(name)}".encode()).hexdigest()[:12]


def _record(
    category, title, fields, file_id, sheet_name, row_number,
    activity_name=None, activity_date=None,
):
    return {
        "category": category,
        "title": title[:180],
        "fields": fields,
        "source": {
            "kind": "excel",
            "file_id": file_id,
            "label": f"{sheet_name}, row {row_number}",
            "sheet_name": sheet_name,
            "row_number": row_number,
            "activity_name": activity_name,
            "activity_date": activity_date,
        },
    }


def _detect_sheet_header(sheet_rows):
    if not sheet_rows:
        return None, {}, None

    for header_index, (row_number, cells) in enumerate(sheet_rows[:_HEADER_SCAN_ROWS]):
        headers = {
            column: _normalized_header(_text(value))
            for column, value in cells.items()
            if _text(value)
        }
        present = set(headers.values())
        headers = {
            column: _HEADER_ALIASES[name]
            if name in _HEADER_ALIASES and _HEADER_ALIASES[name] not in present else name
            for column, name in headers.items()
        }
        names = set(headers.values())
        matches = []
        if _REQUIRED_HEADERS["personnel"].issubset(names):
            matches.append("personnel")
        if "數量" in names and any(name.startswith("製造資本") for name in names):
            matches.append("resources")
        if _REQUIRED_HEADERS["outputs"].issubset(names):
            matches.append("outputs")
        if len(matches) == 1:
            return (header_index, row_number), headers, matches[0]

    return None, {}, None


def _mapped_sheet_rows(sheet_rows, headers, header_index):
    rows = []
    has_unheaded_values = False
    current_activity_name = None
    for row_number, cells in sheet_rows[header_index + 1:]:
        if any(column not in headers and _text(value) for column, value in cells.items()):
            has_unheaded_values = True
        values = {
            headers[column]: value
            for column, value in cells.items()
            if column in headers
        }
        # Rows holding only a copied-down formula subtotal (often 0) are not data.
        has_data = any(_text(value) for key, value in values.items() if key not in _DERIVED_HEADERS)
        row_activity_name = _text(values.get("活動名稱"))
        if row_activity_name:
            current_activity_name = row_activity_name
        elif current_activity_name:
            values["活動名稱"] = current_activity_name
        if has_data:
            rows.append((row_number, values))
    return rows, has_unheaded_values


def _survey_scale(values):
    answers = [answer for answer in map(_compact_text, values) if answer]
    for scale in _SURVEY_SCALES:
        if answers and sum(answer in scale for answer in answers) / len(answers) >= _SURVEY_SCALE_SHARE:
            return scale
    return None


def _detect_survey(sheet_rows):
    """Return (headers, data rows, Likert scales by column) for a survey response sheet."""
    for header_index, (_, cells) in enumerate(sheet_rows[:_HEADER_SCAN_ROWS]):
        headers = {column: _text(value) for column, value in cells.items() if _text(value)}
        if not any(_normalized_header(name).lower() in _SURVEY_TIMESTAMP_HEADERS for name in headers.values()):
            continue
        data = [
            (row_number, row) for row_number, row in sheet_rows[header_index + 1:]
            if any(_text(row.get(column)) for column in headers)
        ]
        scales = {}
        for column in headers:
            scale = _survey_scale([row.get(column) for _, row in data])
            if scale:
                scales[column] = scale
        return (headers, data, scales) if scales else None
    return None


def _first_header_names(sheet_rows):
    for _, cells in sheet_rows[:_HEADER_SCAN_ROWS]:
        names = {_normalized_header(_text(value)) for value in cells.values() if _text(value)}
        if names:
            return names
    return set()


def _survey_time(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        try:
            return datetime(1899, 12, 30) + timedelta(days=value)
        except OverflowError:
            return None
    match = _SURVEY_TIME.search(_text(value) or "")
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


def _survey_options(answer, multiple):
    if not multiple:
        return [answer]
    return [option.strip() for option in _SURVEY_OPTION_SPLIT.split(answer) if option.strip()]


def _survey_is_multiple(header, answers):
    if "複選" in header:
        return True
    split = sum(len(_survey_options(answer, True)) > 1 for answer in answers)
    return bool(answers) and split / len(answers) >= 0.3


def _percent(count, total):
    return f"{count / total * 100:.1f}%"


def _survey_option_counts(answers, multiple):
    """Count options; options chosen by only one respondent are grouped as 其他 (often free text)."""
    counts = Counter(option for answer in answers for option in _survey_options(answer, multiple))
    if multiple and len(answers) > 1:
        other = sum(count for count in counts.values() if count == 1)
        counts = Counter({option: count for option, count in counts.items() if count > 1})
        if other:
            counts["其他"] += other
    return counts


def _survey_records(sheet_name, headers, data, scales, file_id, file_name, warnings):
    """Aggregate one survey sheet into stakeholder, input, output, impact and observation records."""
    timestamp_column = next(
        column for column, name in headers.items()
        if _normalized_header(name).lower() in _SURVEY_TIMESTAMP_HEADERS
    )
    identity_columns = [
        column for column, name in headers.items()
        if any(keyword in name.lower() for keyword in _SURVEY_IDENTITY_KEYWORDS)
    ]

    # Keep the latest response per respondent; names are used only for this step.
    latest = {}
    for order, (row_number, row) in enumerate(data):
        identity = tuple(_compact_text(row.get(column)) for column in identity_columns)
        key = identity if any(identity) else ("row", order)
        rank = (_survey_time(row.get(timestamp_column)) or datetime.min, order)
        if key not in latest or rank >= latest[key][0]:
            latest[key] = (rank, row)
    responses = [row for _, row in latest.values()]
    total = len(responses)
    removed = len(data) - total
    if removed:
        warnings.append(
            f"{sheet_name}: {removed} repeated survey responses from the same respondent were removed; the latest one was kept."
        )

    dates = Counter(
        moment.date().isoformat() for moment in
        (_survey_time(row.get(timestamp_column)) for row in responses) if moment
    )
    activity_date = dates.most_common(1)[0][0] if dates else None
    program = next(
        (match.group(1) for name in headers.values() for match in [_SURVEY_PROGRAM.search(name)] if match),
        None,
    )
    activity_name = program or "問卷"
    suffix = f" ({activity_date})" if activity_date else ""
    evidence = f"{file_name} › {sheet_name}"

    def record(category, title, fields, column=None, rule=None, count=total):
        source = {
            "kind": "excel",
            "file_id": file_id,
            "label": f"{sheet_name}, {total} survey responses",
            "sheet_name": sheet_name,
            "activity_name": program,
            "activity_date": activity_date,
            "aggregation": {"responses": total, "duplicates_removed": removed},
        }
        if column is not None:
            source["aggregation"].update(column=column, header=headers[column], answered=count, rule=rule)
        return {"category": category, "title": f"{activity_name} - {title}{suffix}"[:180], "fields": fields, "source": source}

    records = [record("stakeholders", "利害關係人 - 問卷填答者", {
        "participant_group": "活動參加者（問卷填答者）",
        "organization_name": None,
    })]

    sessions = []
    for column in sorted(scales):
        match = _SURVEY_SESSION.search(headers[column])
        if match and match.groups() not in sessions:
            sessions.append(match.groups())
    for session, speaker in sessions:
        organization = any(keyword in speaker for keyword in _SURVEY_ORGANIZATION_KEYWORDS)
        records.append(record("stakeholders", f"利害關係人 - 講師 - {speaker}", {
            "personnel_type": None,
            "personnel_role": f"講師（{session}）",
            "organization_name": re.sub(r"團隊$", "", speaker) if organization else None,
        }))
        records.append(record("inputs", f"人力投入 - {speaker}", {
            "contribution_stage": "during",
            "personnel_type": None,
            "personnel_role": f"講師（{session}）" if not organization else f"講師團隊（{session}）",
            "personnel_count": None if organization else 1,
            "working_hours": None,
            "total_person_hours": None,
            "notes": "由問卷題目推得；請補上人力類別、人數與授課時數。",
        }))
    # Rated sessions are parts of one event; one output avoids counting the same attendance twice.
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
    if sessions:
        warnings.append(f"{sheet_name}: speaker inputs were inferred from question headers; add personnel type and working hours.")

    for column in sorted(headers):
        if column == timestamp_column or column in identity_columns:
            continue
        header = headers[column]
        answers = [answer for answer in (_text(row.get(column)) for row in responses) if answer]
        if not answers:
            continue
        answered = len(answers)
        if column in scales:
            scale = scales[column]
            counts = Counter(_compact_text(answer) for answer in answers)
            invalid = sum(count for level, count in counts.items() if level not in scale)
            parts = [f"{level} {counts[level]}（{_percent(counts[level], answered)}）" for level in scale if counts[level]]
            if invalid:
                parts.append(f"無效 {invalid}")
                warnings.append(f"{sheet_name}: {invalid} answers in “{header}” are outside the rating scale.")
            positive = counts[scale[0]] + counts[scale[1]]
            match = _SURVEY_SESSION.search(header)
            records.append(record("impact", f"課程收穫 - {match.group(1) if match else header}", {
                "evaluation_method": "questionnaire",
                "quantitative_results": "；".join(parts)
                + f"。正向（{scale[0]}＋{scale[1]}）{_percent(positive, answered)}（n={answered}）",
                "evaluation_notes": "活動結束時的自評感受（短期成果），不代表行為改變。",
                "evidence_reference": evidence,
            }, column, "rating_distribution", answered))
        elif any(keyword in header for keyword in _SURVEY_INTENTION_KEYWORDS):
            multiple = _survey_is_multiple(header, answers)
            counts = _survey_option_counts(answers, multiple)
            records.append(record("impact", "活動後行動意向", {
                "evaluation_method": "questionnaire",
                "quantitative_results": "；".join(
                    f"{option} {count}（{_percent(count, answered)}）" for option, count in counts.most_common()
                ) + f"（n={answered}" + ("，可複選" if multiple else "") + "）",
                "evaluation_notes": "填答者自述的意向，尚非實際行為；需追蹤調查確認。",
                "evidence_reference": evidence,
            }, column, "option_counts", answered))
        elif any(keyword in header for keyword in _SURVEY_DISCOVERY_KEYWORDS):
            discovered = sum(not _SURVEY_NONE_ANSWER.match(answer) for answer in answers)
            records.append(record("impact", "新增關注", {
                "evaluation_method": "questionnaire",
                "quantitative_results": f"{discovered}/{answered}（{_percent(discovered, answered)}）位填答者提出原本未注意、聽完後開始好奇的對象",
                "evaluation_notes": "開放題以關鍵字規則判定（以「沒有／無」開頭視為否），建議人工抽查。",
                "evidence_reference": evidence,
            }, column, "open_text_keyword", answered))
        elif _survey_is_multiple(header, answers):
            counts = _survey_option_counts(answers, True)
            records.append(record("observations", f"問卷 - {header[:60]}", {
                "content_description": f"{header}：" + "；".join(
                    f"{option} {count}（{_percent(count, answered)}）" for option, count in counts.most_common()
                ) + f"（n={answered}，可複選）",
            }, column, "option_counts", answered))
        else:
            records.append(record("observations", f"問卷 - {header[:60]}", {
                "content_description": f"{header}：{answered} 則文字回覆（內容未匯入，請見原始檔）。",
            }, column, "open_text_count", answered))
    return records


def parse_excel(file_path, context):
    """Extract rows from worksheets recognized by their headers."""
    file_path = Path(file_path)
    file_name = context.get("file_name") or file_path.name
    if Path(str(file_name)).suffix.lower() == ".xls":
        return {"records": [], "warnings": [
            "Legacy .xls files are not supported; save this workbook as .xlsx and upload it again."
        ]}

    file_id = _text(context.get("file_id"))
    if not file_id:
        raise ValueError("The upload context must include file_id.")

    workbook_sheets = _read_sheets(file_path)
    records = []
    warnings = []
    all_rows = []
    has_unheaded_values = False
    skipped_sheets = []
    surveys = []
    name_columns = {}
    for sheet_name, sheet_rows in workbook_sheets.items():
        header_info, headers, kind = _detect_sheet_header(sheet_rows)
        if header_info is None:
            survey = _detect_survey(sheet_rows)
            if survey:
                surveys.append((sheet_name, *survey))
            elif not any(keyword in sheet_name.lower() for keyword in _OPTION_SHEET_KEYWORDS):
                skipped_sheets.append(sheet_name)
            continue
        name_columns[sheet_name] = {column for column, name in headers.items() if name in _NAME_LIST_HEADERS}
        header_index, _ = header_info
        rows, has_unheaded = _mapped_sheet_rows(sheet_rows, headers, header_index)
        has_unheaded_values = has_unheaded_values or has_unheaded
        all_rows.extend(
            (sheet_name, kind, row_number, row)
            for row_number, row in rows
        )

    selected_rows = all_rows
    # A form export often repeats the response sheet without the timestamp/account columns.
    survey_headers = [{_normalized_header(name) for name in headers.values()} for _, headers, _, _ in surveys]
    survey_copies = [
        name for name in skipped_sheets
        if (names := _first_header_names(workbook_sheets[name])) and any(names <= headers for headers in survey_headers)
    ]
    skipped_sheets = [name for name in skipped_sheets if name not in survey_copies]
    if survey_copies:
        warnings.append(
            "These worksheets repeat columns of a survey response sheet and were not imported again: "
            + ", ".join(survey_copies) + "."
        )
    for sheet_name, headers, data, scales in surveys:
        records.extend(_survey_records(
            sheet_name, headers, data, scales, file_id, file_name, warnings,
        ))
    if skipped_sheets:
        warnings.append(
            "These worksheets were not imported because no supported data-table header was found: "
            + ", ".join(skipped_sheets) + "."
        )
    if has_unheaded_values:
        warnings.append(
            "Some populated cells have no column header and were not mapped."
        )

    # Output rows for activities that have no input rows usually belong to another report scope.
    kinds = {kind for _, kind, _, _ in selected_rows}
    if "outputs" in kinds and kinds & {"personnel", "resources"}:
        input_series = {_activity_series(row.get("活動名稱")) for _, kind, _, row in selected_rows if kind != "outputs"}
        other = list(dict.fromkeys(
            _text(row.get("活動名稱")) for _, kind, _, row in selected_rows
            if kind == "outputs" and _activity_series(row.get("活動名稱")) not in input_series
        ))
        if other:
            warnings.append(
                f"{len(other)} output activities have no input rows in this workbook (e.g. {', '.join(map(str, other[:3]))}). "
                "Exclude them if they are outside this report's scope."
            )

    person_scope = _text(context.get("activity_id")) or file_id
    lecturers = set()
    methods_without_results = False
    for sheet_name, kind, row_number, row in selected_rows:
        row_activity_name = (
            _text(row.get("活動名稱"))
            or "Unlabeled activity"
        )
        activity_date = _excel_date(row.get("活動日期"))
        suffix = f" ({activity_date})" if activity_date else ""
        if kind == "personnel":
            role = _text(row.get("人員名稱"))
            personnel_count = _number(
                row.get("人數"), warnings, f"人數 at row {row_number}", integer=True
            )
            working_hours = _number(
                row.get("工時"), warnings, f"工時 at row {row_number}"
            )
            reported_total = _number(
                row.get("小計"), warnings, f"小計 at row {row_number}"
            )
            calculated_total = (
                personnel_count * working_hours
                if personnel_count is not None and working_hours is not None
                else None
            )
            if (
                reported_total is not None and calculated_total is not None
                and not math.isclose(reported_total, calculated_total)
            ):
                warnings.append(
                    f"Reported subtotal at row {row_number} differs from personnel count × working hours; the calculated value was used."
                )
            people = _text(row.get("投入人員")) or ""
            # Only check plain name lists; text such as "4 photographers" is a description.
            listed = [] if re.search(r"\d", people) else [name for name in re.split(r"\s*[、,，;；/]\s*", people) if name]
            if listed and personnel_count is not None and len(listed) != personnel_count:
                warnings.append(
                    f"At row {row_number}, 人數 is {personnel_count} but 投入人員 lists {len(listed)} names."
                )
            fields = {
                "contribution_stage": _stage(row.get("投入區間")),
                "personnel_type": _personnel_type(row.get("人力類別")),
                "personnel_role": role,
                "personnel_count": personnel_count,
                "working_hours": working_hours,
                "total_person_hours": calculated_total if calculated_total is not None else reported_total,
                "notes": _text(row.get("備註")),
            }
            if any(value is not None for value in fields.values()):
                title = f"{row_activity_name} - 人力投入 - {role or '未分類'}{suffix}"
                record = _record(
                    "inputs", title, fields, file_id, sheet_name, row_number,
                    row_activity_name, activity_date,
                )
                if listed:
                    record["source"]["people_keys"] = [_person_key(person_scope, name) for name in listed]
                records.append(record)
            if role and _LECTURER_ROLE in role:
                for name in listed:
                    if _compact_text(name) in lecturers:
                        continue
                    lecturers.add(_compact_text(name))
                    records.append(_record(
                        "stakeholders", f"{row_activity_name} - 講師 - {name}", {
                            "personnel_type": fields["personnel_type"],
                            "personnel_role": role,
                        }, file_id, sheet_name, row_number, row_activity_name, activity_date,
                    ))
        elif kind == "resources":
            resource = next(
                (_text(value) for key, value in row.items()
                 if key.startswith("製造資本") and _text(value)),
                None,
            )
            fields = {
                "contribution_stage": _stage(row.get("投入區間")),
                "resource_item": resource,
                "resource_quantity": _number(
                    row.get("數量"), warnings, f"數量 at row {row_number}"
                ),
                "notes": _text(row.get("備註")),
            }
            if any(value is not None for value in fields.values()):
                records.append(_record(
                    "inputs", f"{row_activity_name} - 資本投入{suffix}", fields,
                    file_id, sheet_name, row_number, row_activity_name, activity_date,
                ))
        else:
            participant_group = _text(row.get("參與對象"))
            organization = _text(row.get("所屬單位/學校"))
            participant_count = _number(
                row.get("參與人數"), warnings,
                f"參與人數 at row {row_number}", integer=True
            )
            duration = _number(
                row.get("活動時數"), warnings, f"活動時數 at row {row_number}"
            )
            if participant_group or organization:
                stakeholder_fields = {
                    "participant_group": participant_group,
                    "organization_name": organization,
                }
                records.append(_record(
                    "stakeholders",
                    f"{row_activity_name} - 利害關係人{suffix}", stakeholder_fields,
                    file_id, sheet_name, row_number, row_activity_name, activity_date,
                ))
            if any(value is not None for value in (
                participant_group, organization, participant_count, duration
            )):
                output_fields = {
                    "participant_group": participant_group,
                    "organization_name": organization,
                    "participant_count": participant_count,
                    "activity_duration_hours": duration,
                }
                records.append(_record(
                    "outputs", f"{row_activity_name} - 活動產出{suffix}", output_fields,
                    file_id, sheet_name, row_number, row_activity_name, activity_date,
                ))

            method = _text(row.get("成效評估方式"))
            quantitative_result = _text(row.get("量化評估結果"))
            evaluation_notes = _text(row.get("評估特殊事項"))
            if quantitative_result or evaluation_notes:
                impact_fields = {}
                if method:
                    impact_fields["evaluation_method"] = _evaluation_method(method)
                if quantitative_result:
                    impact_fields["quantitative_results"] = quantitative_result
                if evaluation_notes:
                    impact_fields["evaluation_notes"] = evaluation_notes
                records.append(_record(
                    "impact", f"{row_activity_name} - 成效評估{suffix}", impact_fields,
                    file_id, sheet_name, row_number, row_activity_name, activity_date,
                ))
            elif method:
                methods_without_results = True

    if not selected_rows and not surveys:
        warnings.append("No supported worksheet headers and data rows were found.")
    if methods_without_results:
        warnings.append(
            "Evaluation methods without recorded results or notes were not treated as impact."
        )
    warnings = list(dict.fromkeys(warnings))
    raw_rows = {name: dict(rows) for name, rows in workbook_sheets.items()}
    for record in records:
        source = record["source"]
        if "row_number" in source:  # survey records aggregate many rows and keep no raw values
            raw = raw_rows.get(source["sheet_name"], {}).get(source["row_number"], {})
            hidden = name_columns.get(source["sheet_name"], set())
            source["original_values"] = {column: value for column, value in raw.items() if column not in hidden}
    return {"records": records, "warnings": warnings}


def _sum_numbers(values):
    values = [value for value in values if type(value) in (int, float)]
    return sum(values) if values else None


def _column_summary(category, entries):
    """Aggregate lines shown above a report column, in the shape of the client's SROI slide."""
    lines = []
    if category == "stakeholders":
        groups = [g for g in dict.fromkeys(_text(r["fields"].get("participant_group")) for r in entries) if g]
        organizations = [o for o in dict.fromkeys(_text(r["fields"].get("organization_name")) for r in entries) if o]
        roles = Counter(_text(r["fields"].get("personnel_role")) for r in entries if _text(r["fields"].get("personnel_role")))
        if groups:
            lines.append(f"Participant groups: {'、'.join(groups)}")
        if roles:
            lines.append("Personnel: " + "、".join(f"{role} × {count}" for role, count in roles.items()))
        if organizations:
            lines.append(f"Organizations: {'、'.join(organizations)}")
    elif category == "inputs":
        groups = {}
        for record in entries:
            fields = record["fields"]
            role = _text(fields.get("personnel_role")) or ""
            if fields.get("resource_item") is not None:
                key = f"Resource: {fields['resource_item']}" + (f" ({fields['resource_unit']})" if fields.get("resource_unit") else "")
            elif fields.get("personnel_type") == "internal":
                key = "Internal personnel (內部人力)"
            elif _LECTURER_ROLE in role:
                key = "External lecturers (外部講師)"
            elif fields.get("personnel_type") == "external":
                key = "Other external personnel (外部工作人員、志工等)"
            else:
                key = "Unclassified personnel (未分類人力)"
            groups.setdefault(key, []).append(record)
        for key, group in groups.items():
            if key.startswith("Resource: "):
                quantity = _sum_numbers(r["fields"].get("resource_quantity") for r in group)
                lines.append(f"{key}: {quantity:g}" if quantity is not None else key)
                continue
            parts = []
            if all(r.get("source", {}).get("people_keys") for r in group):
                parts.append(f"{len({k for r in group for k in r['source']['people_keys']})} people")
            person_times = _sum_numbers(r["fields"].get("personnel_count") for r in group)
            if person_times is not None:
                parts.append(f"{person_times:g} person-times (人次)")
            hours = _sum_numbers(r["fields"].get("total_person_hours") for r in group)
            if hours is not None:
                parts.append(f"{hours:g} person-hours")
            roles = [x for x in dict.fromkeys(_text(r["fields"].get("personnel_role")) for r in group) if x]
            if roles:
                parts.append(f"roles: {'、'.join(roles)}")
            lines.append(f"{key}: " + " · ".join(parts or ["no numeric data"]))
    elif category == "outputs":
        series = {}
        for record in entries:
            name = _activity_series(record.get("source", {}).get("activity_name")) or record.get("title", "")
            series.setdefault(name, []).append(record)
        for name, group in series.items():
            dates = {r.get("source", {}).get("activity_date") for r in group} - {None}
            parts = [f"{len(dates)} dates"] if len(dates) > 1 else []
            attendances = _sum_numbers(r["fields"].get("participant_count") for r in group)
            hours = _sum_numbers(r["fields"].get("activity_duration_hours") for r in group)
            if attendances is not None:
                parts.append(f"{attendances:g} attendances")
            if hours is not None:
                parts.append(f"{hours:g} hours")
            lines.append(f"{name}: " + " · ".join(parts or ["no numeric data"]))
    return lines


def render_report(activity, records):
    """Return a self-contained four-column report with confirmed records only."""
    categories = (
        ("stakeholders", "Stakeholders (利害關係人)"),
        ("inputs", "Inputs (投入)"),
        ("outputs", "Outputs (產出)"),
        ("impact", "Impact (衝擊)"),
    )
    confirmed = [
        record for record in records
        if record.get("review_status") == "confirmed"
        and record.get("category") in {category for category, _ in categories}
    ]
    pending = sum(record.get("review_status") == "pending_review" for record in records)
    sections = []
    for category, heading in categories:
        entries = [record for record in confirmed if record.get("category") == category]
        items = []
        for record in entries:
            fields = record.get("fields") or {}
            field_items = "".join(
                f"<li><span>{escape(field_label(str(key)))}</span>: "
                f"{escape(display_text(value, activity.get('is_demo', False), key))}</li>"
                for key, value in fields.items()
            )
            source = record.get("source") or {}
            source_label = source.get("label", "Manual entry")
            source_text = SOURCE_LABELS.get(str(source_label), str(source_label))
            evidence = [file for file in activity.get("files", []) if file["id"] in record.get("evidence_ids", [])]
            evidence_html = "".join(f'<li>{escape(file["name"])}</li>' for file in evidence)
            evidence_html = f'<p class="source">Supporting evidence:</p><ul class="fields">{evidence_html}</ul>' if evidence else ""
            calculation = ""
            if category == "inputs" and all(type(fields.get(key)) in (int, float) for key in ("personnel_count", "working_hours")):
                people, hours = fields["personnel_count"], fields["working_hours"]
                calculation = f'<p class="source">Calculation: {people:g} people × {hours:g} hours = {people * hours:g} person-hours. Recorded total: {escape(str(fields.get("total_person_hours", "Not provided")))}.</p>'
            items.append(
                f'<li class="record"><h3>{escape(display_text(record.get("title"), activity.get("is_demo", False)))}</h3>'
                f'<ul class="fields">{field_items}</ul>'
                f'<p class="source">Source: {escape(source_text)}</p>{calculation}{evidence_html}</li>'
            )
        empty = (
            "No evaluation evidence provided; impact cannot yet be assessed."
            if category == "impact" else "No confirmed records."
        )
        body = "".join(items) or f'<li class="empty">{escape(empty)}</li>'
        summary_lines = _column_summary(category, entries)
        column_summary = (
            '<div class="column-summary"><h3>Summary</h3><ul>'
            + "".join(f"<li>{escape(line)}</li>" for line in summary_lines)
            + "</ul></div>"
        ) if summary_lines else ""
        sections.append(
            f'<section class="column column-{category}"><h2>{escape(heading)}</h2>'
            f'{column_summary}<ul class="records">{body}</ul></section>'
        )

    activity_name = escape(display_text(
        activity.get("activity_name"), activity.get("is_demo", False)
    ))
    project_name = escape(display_text(
        activity.get("project_name"), activity.get("is_demo", False)
    ))
    activity_date = escape(display_text(activity.get("activity_date")))
    demo = (
        '<span class="notice">Synthetic sample data</span>'
        if activity.get("is_demo") else ""
    )
    def sum_measure(category, key):
        values = [r.get("fields", {}).get(key) for r in confirmed if r["category"] == category]
        values = [v for v in values if type(v) in (int, float)]
        return f"{sum(values):g}" if values else "Not provided"
    summary_html = (
        f'<div class="summary"><div><span>Participant attendances</span><strong>{sum_measure("outputs", "participant_count")}</strong></div>'
        f'<div><span>Personnel hours</span><strong>{sum_measure("inputs", "total_person_hours")}</strong></div>'
        f'<div><span>Confirmed records</span><strong>{len(confirmed)}</strong></div>'
        f'<div><span>Pending review</span><strong>{pending}</strong></div></div>'
    )
    source_ids = {r.get("source", {}).get("file_id") for r in confirmed}
    source_ids.update(fid for r in confirmed for fid in r.get("evidence_ids", []))
    source_names = [file["name"] for file in activity.get("files", []) if file["id"] in source_ids]
    sources_html = "<h2>Source files</h2><ul>" + "".join(f"<li>{escape(name)}</li>" for name in source_names) + "</ul>" if source_names else ""
    limitations = "Confirmed records only. Participant counts represent recorded attendances, not unique people. Missing values are not zero. Record counts are not session counts. Personnel headcounts in column summaries count distinct listed names and are shown only when every record in the group lists names."
    def chart(category, group_key, value_key, title):
        groups = {}
        for record in confirmed:
            fields = record.get("fields", {})
            value = fields.get(value_key)
            if record["category"] != category or type(value) not in (int, float):
                continue
            group = display_text(fields.get(group_key), False, group_key)
            groups[group] = groups.get(group, 0) + value
        maximum = max([1, *groups.values()])
        rows = "".join(f'<div class="bar-row"><span>{escape(str(key))}</span><div class="track"><div style="width:{100 * value / maximum:g}%"></div></div><strong>{value:g}</strong></div>' for key, value in sorted(groups.items(), key=lambda item: item[1], reverse=True)[:8])
        return f'<section class="chart"><h2>{title}</h2>{rows or "<p>No confirmed numeric data provided.</p>"}</section>'
    charts_html = '<div class="charts">' + chart("outputs", "organization_name", "participant_count", "Participant attendances by organization") + chart("inputs", "personnel_type", "total_person_hours", "Personnel hours by type") + '</div>'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{activity_name} - Activity report</title><style>
:root{{--blue:#0095b8;--teal:#00a29d;--ink:#173640;--muted:#536970;--line:#d4e2e5;--paper:#fff;--page:#eef5f6}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--page);color:var(--ink);font:15px/1.55 "Microsoft JhengHei","Segoe UI",sans-serif}}
main{{max-width:1480px;margin:24px auto;padding:28px;background:var(--paper)}}
.eyebrow{{color:var(--blue);font-size:12px;font-weight:700;text-transform:uppercase}}
h1{{margin:8px 0 14px;font-size:26px;line-height:1.25;overflow-wrap:anywhere}}
.meta{{display:flex;gap:24px;flex-wrap:wrap;color:var(--muted);padding-bottom:16px;border-bottom:2px solid var(--line)}}
.notice{{display:inline-block;margin:0 0 10px;padding:3px 8px;border:1px solid var(--teal);color:#08746f;font-size:12px}}
.summary{{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:22px 0}}.summary>div{{border:1px solid var(--line);border-top:3px solid var(--teal);padding:14px}}.summary span{{display:block;font-size:12px;color:var(--muted)}}.summary strong{{display:block;font-size:24px;margin-top:6px}}.limitations{{font-size:12px;color:var(--muted);margin-top:22px}}.limitations h2{{font-size:16px}}
.charts{{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:20px 0}}.chart{{border:1px solid var(--line);padding:18px}}.chart h2{{font-size:16px;margin:0 0 16px}}.chart p{{font-size:12px;color:var(--muted)}}.bar-row{{display:grid;grid-template-columns:1fr 1fr 50px;gap:12px;align-items:center;font-size:12px;margin:12px 0}}.track{{background:#edf3f5;height:8px}}.track>div{{background:var(--blue);height:100%}}.bar-row strong{{text-align:right}}.bar-row span{{overflow-wrap:anywhere}}
.grid-scroll{{overflow-x:auto;margin-top:20px}}.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));min-width:980px;border:1px solid var(--line)}}
.column{{min-width:0;border-right:1px solid var(--line);background:#fff}}.column:last-child{{border-right:0}}
.column h2{{min-height:54px;margin:0;padding:14px 12px;background:var(--blue);color:white;font-size:17px;line-height:1.45}}
.column-inputs h2,.column-impact h2{{background:var(--teal)}}
.records,.fields{{margin:0;padding:0;list-style:none}}.records{{padding:12px}}
.record{{padding:0 0 14px;margin:0 0 14px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}}
.record h3{{margin:0 0 8px;font-size:15px;line-height:1.4}}.fields li{{margin:4px 0;color:var(--ink)}}
.fields span{{color:var(--muted);font-weight:600}}.source{{margin:8px 0 0;color:var(--muted);font-size:12px;overflow-wrap:anywhere}}
.column-summary{{margin:12px 12px 0;padding:10px 12px;background:#f2f8f9;border-left:3px solid var(--teal)}}.column-summary h3{{margin:0 0 6px;font-size:13px;color:var(--muted)}}.column-summary ul{{margin:0;padding-left:18px}}.column-summary li{{margin:4px 0;overflow-wrap:anywhere}}
.empty{{padding:8px;color:var(--muted);font-style:italic}}footer{{margin-top:18px;padding-top:12px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}}
@media(max-width:700px){{main{{margin:0;padding:18px}}}}
@media print{{body{{background:#fff}}main{{max-width:none;margin:0;padding:0}}.grid-scroll{{overflow:visible}}.grid{{min-width:0;grid-template-columns:repeat(4,minmax(0,1fr))}}.column h2{{print-color-adjust:exact;-webkit-print-color-adjust:exact}}.record{{break-inside:avoid}}@page{{size:A4 landscape;margin:10mm}}}}
</style></head><body><main><div class="eyebrow">Activity report</div><h1>{activity_name}</h1>{demo}
<div class="meta"><span>Project: {project_name}</span><span>Date: {activity_date}</span><span>Organization: {escape(activity.get("organization_name") or "Not provided")}</span><span>Reporting period: {escape(activity.get("reporting_period") or "Not provided")}</span></div>
{summary_html}
{charts_html}
<div class="grid-scroll"><div class="grid">{''.join(sections)}</div></div>
<section class="limitations"><h2>Data limitations</h2><p>{limitations}</p>{sources_html}</section>
<footer>Confirmed records only. Pending review: {pending}.</footer></main></body></html>'''
