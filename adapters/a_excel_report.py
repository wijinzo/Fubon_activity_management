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

import document_report

from localization import display_text, field_label, format_date, get_lang, html_lang, localize_text, normalize_lang, t, use_lang


_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS = {"a": _MAIN_NS, "r": _REL_NS, "p": _PKG_REL_NS}

_HEADER_SCAN_ROWS = 10
_REQUIRED_HEADERS = {
    "personnel": {"人力類別", "人員名稱", "人數", "工時"},
    "outputs": {"活動時數", "參與人數", "參與對象"},
}
_TEMPLATE_HEADERS = {
    "personnel": {"活動名稱", "活動日期", "投入區間", "人力類別", "人員名稱", "人數", "工時", "小計", "備註"},
    "resources": {"活動名稱", "活動日期", "投入區間", "數量", "備註"},
    "outputs": {"活動名稱", "活動日期", "活動時數", "參與人數", "參與對象", "所屬單位/學校", "辦理場次", "產出成果", "成效評估方式", "量化評估結果", "評估特殊事項"},
}
# 「短片12部」「繪本 1 本」: item, quantity and unit of a deliverable; anything else stays the item text.
_DELIVERABLE = re.compile(r"^(?P<item>.*?\D)\s*(?P<qty>\d+(?:\.\d+)?)\s*(?P<unit>[^\d\s]{1,3})?$")
# Header variants seen in client workbooks → canonical header (used only when the canonical one is absent).
_HEADER_ALIASES = {"人員類別": "人力類別", "人員類型": "人員名稱", "小記": "小計"}
# Columns listing people by name: checked against 人數, removed from original_values and stored only as
# pseudonymous keys for unique headcounts. Lecturer names are public and become stakeholder records.
_NAME_LIST_HEADERS = {"投入人員"}
_LECTURER_ROLE = "講師"
_SERIES_SUFFIX = re.compile(r"[\s_＿-]*(?:day\s*\d+|第\s*\d+\s*[天日場])$", re.IGNORECASE)
_DERIVED_HEADERS = {"小計"}
_OPTION_SHEET_KEYWORDS = ("選項", "列表", "清單", "list")
_CARRIED_NAME = "__activity_name_carried_down__"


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


def _read_csv(file_path):
    import csv
    raw = Path(file_path).read_bytes()
    for encoding in ("utf-8-sig", "cp950", "big5"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Unreadable CSV encoding")
    rows = []
    for number, cells in enumerate(csv.reader(text.splitlines()), 1):
        values = {column: value.strip() for column, value in enumerate(cells) if value.strip()}
        rows.append((number, values))
    return {Path(file_path).stem[:31] or "CSV": rows}


def read_sheets(file_path, display_dates=False):
    """Worksheets of an .xlsx file, or the single table of a .csv file, as [(row_number, {column: value})]."""
    if str(file_path).lower().endswith(".csv"):
        return _read_csv(file_path)
    return _read_sheets(file_path, display_dates)


def _deliverable(text):
    if not text:
        return {}
    match = _DELIVERABLE.match(text)
    if not match:
        return {"output_item": text}
    quantity = float(match["qty"])
    return {"output_item": match["item"].strip(), "output_quantity": int(quantity) if quantity.is_integer() else quantity,
            "output_unit": match["unit"] or None}


def _number(value, warnings, label, integer=False):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value.replace(",", "") if isinstance(value, str) else value)
    except (TypeError, ValueError):
        warnings.append(t("excel.warn.non_numeric", label=label))
        return None
    if not math.isfinite(number) or number < 0:
        warnings.append(t("excel.warn.negative", label=label))
        return None
    if integer and not number.is_integer():
        warnings.append(t("excel.warn.non_integer", label=label))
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
            values[_CARRIED_NAME] = True
        if has_data:
            rows.append((row_number, values))
    return rows, has_unheaded_values


def _custom_header_matches(headers, custom_fields):
    """Match explicit labels, never internal keys or approximate meanings."""
    matches = []
    destinations = set()
    for field in custom_fields:
        name = _normalized_header(field["label"]).casefold()
        columns = [column for column, header in headers.items() if header.casefold() == name]
        if not columns:
            continue
        destination = (field["category"], name)
        if len(columns) != 1 or destination in destinations:
            raise ValueError(f"Ambiguous custom column: {field['label']}")
        destinations.add(destination)
        matches.append((field, headers[columns[0]]))
    return matches


def _detect_custom_header(sheet_rows, custom_fields):
    for index, (number, cells) in enumerate(sheet_rows[:_HEADER_SCAN_ROWS]):
        headers = {column: _normalized_header(_text(value)) for column, value in cells.items() if _text(value)}
        if _custom_header_matches(headers, custom_fields):
            return (index, number), headers, "custom"
    return None, {}, None


def _missing_template_warnings(sheet_name, sheet_rows):
    """Describe recognizable incomplete templates without guessing an import mapping."""
    warnings = []
    for _, cells in sheet_rows[:_HEADER_SCAN_ROWS]:
        names = {_normalized_header(_text(value)) for value in cells.values() if _text(value)}
        candidates = []
        if names & {"人力類別", "人員名稱", "工時"}:
            candidates.append(("excel.template.personnel", _REQUIRED_HEADERS["personnel"]))
        if names & _REQUIRED_HEADERS["outputs"]:
            candidates.append(("excel.template.outputs", _REQUIRED_HEADERS["outputs"]))
        if any(name.startswith("製造資本") for name in names) and "數量" not in names:
            candidates.append(("excel.template.capital", {"數量"}))
        for template, required in candidates:
            missing = sorted(required - names)
            if missing:
                warnings.append(t("excel.warn.missing_template_columns", sheet=sheet_name, template=t(template), columns=", ".join(missing)))
    return list(dict.fromkeys(warnings))


def _add_custom_fields(records, rows, sheet_matches, file_id):
    owners = {(r["source"]["sheet_name"], r["source"]["row_number"], r["category"]): r for r in records}
    for sheet_name, _, row_number, row in rows:
        categories = {}
        for field, header in sheet_matches.get(sheet_name, []):
            raw = row.get(header)
            value = _text(raw)
            if field["field_type"] == "number" and value is not None:
                problems = []
                value = _number(raw, problems, field["label"])
                if isinstance(raw, bool) or value is None or problems:
                    raise ValueError(f"Invalid number for {field['label']} in {sheet_name}, row {row_number}.")
            categories.setdefault(field["category"], []).append((field, value))
        for category, values in categories.items():
            owner = owners.get((sheet_name, row_number, category))
            if owner is None:
                if not any(value is not None for _, value in values):
                    continue
                name = _text(row.get("活動名稱")) or "Unlabeled activity"
                activity_date = _excel_date(row.get("活動日期"))
                owner = _record(category, f"{name} - {field_label(category, 'en')}" + (f" ({activity_date})" if activity_date else ""),
                                {}, file_id, sheet_name, row_number, name, activity_date)
                records.append(owner)
                owners[(sheet_name, row_number, category)] = owner
            for field, value in values:
                owner["fields"][field["key"]] = value
                owner["source"].setdefault("custom_field_labels", {})[field["key"]] = field["label"]
            if len(owner["fields"]) > 40:
                raise ValueError(f"More than 40 fields in {sheet_name}, row {row_number}.")
def _first_header_names(sheet_rows):
    for _, cells in sheet_rows[:_HEADER_SCAN_ROWS]:
        names = {_normalized_header(_text(value)) for value in cells.values() if _text(value)}
        if names:
            return names
    return set()


def _resource_total(value):
    return bool(value and re.fullmatch(r"(?:合計|總計|小計|總額|total|subtotal)[:：]?", str(value).strip(), re.I))


def parse_excel(file_path, context):
    """Extract rows from worksheets recognized by their headers."""
    from adapters import survey  # survey imports helpers from this module

    file_path = Path(file_path)
    file_name = context.get("file_name") or file_path.name
    if Path(str(file_name)).suffix.lower() == ".xls":
        return {"records": [], "warnings": [t("excel.warn.legacy_xls")]}

    file_id = _text(context.get("file_id"))
    if not file_id:
        raise ValueError("The upload context must include file_id.")

    workbook_sheets = read_sheets(file_path)
    custom_fields = context.get("custom_fields") or []
    # Confirmed column mappings (sheet_mapping.py) and remembered layouts for sheets that are not template-shaped.
    overrides = context.get("sheet_mappings") or {}
    memory = context.get("sheet_memory") or {}
    only = context.get("only_sheets")
    mapped_sheets = {}
    sheet_matches = {}
    records = []
    warnings = []
    all_rows = []
    has_unheaded_values = False
    skipped_sheets = []
    surveys = []
    name_columns = {}
    for sheet_name, sheet_rows in workbook_sheets.items():
        if only is not None and sheet_name not in only:
            continue
        if _normalized_header(sheet_name).casefold() in {"選項清單", "選項", "下拉選單", "選項列表", "options", "optionlist", "dropdownoptions"}:
            continue
        if sheet_name in overrides:
            override = overrides[sheet_name]
            header_info, headers, kind = override["header_info"], override["headers"], override["kind"]
            mapped_sheets[sheet_name] = override.get("origin", "manual")
        else:
            header_info, headers, kind = _detect_sheet_header(sheet_rows)
            if header_info is None and memory:
                import sheet_mapping
                remembered = sheet_mapping.match_memory(sheet_rows, memory)
                if remembered:
                    header_info, headers, kind = remembered
                    mapped_sheets[sheet_name] = "memory"
        if header_info is None and custom_fields:
            header_info, headers, kind = _detect_custom_header(sheet_rows, custom_fields)
        if (header_info is None or kind == "custom") and "選項" not in sheet_name and "list" not in sheet_name.lower():
            warnings.extend(_missing_template_warnings(sheet_name, sheet_rows))
        if header_info is None:
            survey_headers = survey.detect(sheet_rows)
            if survey_headers:
                surveys.append((sheet_name, survey_headers))
            elif not any(keyword in sheet_name.lower() for keyword in _OPTION_SHEET_KEYWORDS):
                skipped_sheets.append(sheet_name)
            continue
        if kind in ("stakeholders", "impact", "attendance"):
            import sheet_mapping
            reverse = {v: k for k, v in sheet_mapping.TARGETS[kind].items()}
            columns = {c: reverse[h] for c, h in headers.items() if h in reverse}
            settings = overrides.get(sheet_name, {})
            remaining = [(n, c) for n, c in sheet_rows if n not in settings.get("excluded_rows", [])]
            name_columns[sheet_name] = {c for c, h in dict(sheet_rows[header_info[0]][1]).items() if _normalized_header(h) in _NAME_LIST_HEADERS}
            records.extend(sheet_mapping.typed_records(remaining, kind, header_info[1], columns, context, sheet_name,
                                                       settings.get("attendance_states")))
            continue
        name_columns[sheet_name] = {column for column, name in headers.items() if name in _NAME_LIST_HEADERS}
        header_index, _ = header_info
        sheet_matches[sheet_name] = _custom_header_matches(headers, custom_fields)
        known = (set().union(*_TEMPLATE_HEADERS.values()) if kind == "custom" else _TEMPLATE_HEADERS[kind]) | {"專案別"} | _NAME_LIST_HEADERS
        matched = {header for _, header in sheet_matches[sheet_name]}
        original_headers = dict(sheet_rows[header_index][1])
        extra = sorted({_text(original_headers[column]) for column, header in headers.items() if header not in known and header not in matched
                        and not (kind == "resources" and header.startswith("製造資本"))})
        if extra:
            warnings.append(t("excel.warn.unmapped_columns", sheet=sheet_name, columns=", ".join(extra)))
        if kind == "custom":
            warnings.append(t("excel.warn.custom_only", sheet=sheet_name))
        rows, has_unheaded = _mapped_sheet_rows(sheet_rows, headers, header_index)
        # Columns left out of a confirmed mapping were deliberately ignored.
        has_unheaded_values = has_unheaded_values or (has_unheaded and sheet_name not in mapped_sheets)
        all_rows.extend(
            (sheet_name, kind, row_number, row)
            for row_number, row in rows
        )

    selected_rows = all_rows
    # A form export often repeats the response sheet without the timestamp/account columns.
    survey_headers = [{_normalized_header(name) for name in headers.values()} for _, headers in surveys]
    survey_copies = [
        name for name in skipped_sheets
        if (names := _first_header_names(workbook_sheets[name])) and any(names <= headers for headers in survey_headers)
    ]
    skipped_sheets = [name for name in skipped_sheets if name not in survey_copies]
    if survey_copies:
        warnings.append(t("excel.warn.survey_copies", sheets=", ".join(survey_copies)))
    if surveys:
        # Question types and rating scales must be confirmed by a person (Questionnaire setup).
        warnings.append(t("excel.warn.survey_sheets", sheets=", ".join(name for name, _ in surveys)))
    if skipped_sheets:
        warnings.append(t("excel.warn.unrecognized_sheets", sheets=", ".join(skipped_sheets)))
    if [name for name, origin in mapped_sheets.items() if origin == "memory"]:
        warnings.append(t("excel.warn.remembered_mapping", sheets=", ".join(n for n, o in mapped_sheets.items() if o == "memory")))
    if has_unheaded_values:
        warnings.append(t("excel.warn.unheaded_cells"))

    # Output rows for activities that have no input rows usually belong to another report scope.
    kinds = {kind for _, kind, _, _ in selected_rows}
    if "outputs" in kinds and kinds & {"personnel", "resources"}:
        input_series = {_activity_series(row.get("活動名稱")) for _, kind, _, row in selected_rows if kind != "outputs"}
        other = list(dict.fromkeys(
            _text(row.get("活動名稱")) for _, kind, _, row in selected_rows
            if kind == "outputs" and _activity_series(row.get("活動名稱")) not in input_series
        ))
        if other:
            warnings.append(t("excel.warn.outputs_without_inputs", count=len(other), examples=", ".join(map(str, other[:3]))))

    person_scope = _text(context.get("activity_id")) or file_id
    lecturers = set()
    methods_without_results = False
    for sheet_name, kind, row_number, row in selected_rows:
        if kind == "custom":
            continue
        row_activity_name = (
            _text(row.get("活動名稱"))
            or context.get("activity_name") or "Unlabeled activity"
        )
        activity_date = _excel_date(row.get("活動日期"))
        suffix = f" ({activity_date})" if activity_date else ""
        if kind == "personnel":
            role = _text(row.get("人員名稱"))
            personnel_count = _number(
                row.get("人數"), warnings, t("excel.label_at_row", header="人數", row=row_number), integer=True
            )
            working_hours = _number(
                row.get("工時"), warnings, t("excel.label_at_row", header="工時", row=row_number)
            )
            reported_total = _number(
                row.get("小計"), warnings, t("excel.label_at_row", header="小計", row=row_number)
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
                warnings.append(t("excel.warn.subtotal_differs", row=row_number))
            people = _text(row.get("投入人員")) or ""
            # Only check plain name lists; text such as "4 photographers" is a description.
            listed = [] if re.search(r"\d", people) else [name for name in re.split(r"\s*[、,，;；/]\s*", people) if name]
            if listed and personnel_count is not None and len(listed) != personnel_count:
                warnings.append(t("excel.warn.names_count", row=row_number, count=personnel_count, listed=len(listed)))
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
                record["source"]["import_numbers"] = {
                    "personnel_count": personnel_count, "working_hours": working_hours,
                    "total_person_hours": reported_total}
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
                    records[-1]["source"]["inferred"] = {
                        "title": str(t("excel.inferred.lecturer", "en")),  # stored neutral; translated on display
                    }
        elif kind == "resources":
            resource = next(
                (_text(value) for key, value in row.items()
                 if key.startswith("製造資本") and _text(value)),
                None,
            )
            if _resource_total(resource):
                continue
            fields = {
                "contribution_stage": _stage(row.get("投入區間")),
                "resource_item": resource,
                "resource_quantity": _number(
                    row.get("數量"), warnings, t("excel.label_at_row", header="數量", row=row_number)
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
                t("excel.label_at_row", header="參與人數", row=row_number), integer=True
            )
            duration = _number(
                row.get("活動時數"), warnings, t("excel.label_at_row", header="活動時數", row=row_number)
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
            sessions = _number(
                row.get("辦理場次"), warnings, t("excel.label_at_row", header="辦理場次", row=row_number), integer=True
            )
            deliverable = _deliverable(_text(row.get("產出成果")))
            if any(value is not None for value in (
                participant_group, organization, participant_count, duration, sessions
            )) or deliverable:
                output_fields = {
                    "participant_group": participant_group,
                    "organization_name": organization,
                    "participant_count": participant_count,
                    "activity_duration_hours": duration,
                    **({"session_count": sessions} if sessions is not None else {}),
                    **deliverable,
                }
                records.append(_record(
                    "outputs", f"{row_activity_name} - 活動產出{suffix}", output_fields,
                    file_id, sheet_name, row_number, row_activity_name, activity_date,
                ))
                records[-1]["source"]["import_numbers"] = {
                    "participant_count": participant_count, "activity_duration_hours": duration, "session_count": sessions}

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

    _add_custom_fields(records, selected_rows, sheet_matches, file_id)
    if not selected_rows and not surveys and not records:
        warnings.append(t("excel.warn.no_data"))
    if methods_without_results:
        warnings.append(t("excel.warn.methods_without_results"))
    warnings = list(dict.fromkeys(warnings))
    raw_rows = {name: dict(rows) for name, rows in workbook_sheets.items()}
    carried = {(sheet_name, row_number) for sheet_name, _, row_number, row in selected_rows if row.get(_CARRIED_NAME)}
    for record in records:
        source = record["source"]
        if source.get("sheet_name") in mapped_sheets:
            source["sheet_mapping"] = mapped_sheets[source["sheet_name"]]
        if (source.get("sheet_name"), source.get("row_number")) in carried:
            source.setdefault("inferred", {})["activity_name"] = str(t("excel.inferred.carried_name", "en"))
        if "row_number" in source:
            raw = raw_rows.get(source["sheet_name"], {}).get(source["row_number"], {})
            hidden = name_columns.get(source["sheet_name"], set())
            source["original_values"] = {column: value for column, value in raw.items() if column not in hidden}
    return {"records": records, "warnings": warnings, "survey_sheets": [name for name, _ in surveys],
            "unrecognized_sheets": skipped_sheets, "mapped_sheets": [n for n, o in mapped_sheets.items() if o == "memory"]}


def _sum_numbers(values):
    values = [value for value in values if type(value) in (int, float)]
    return sum(values) if values else None


def _session_hours(group):
    """Total hours without double counting one session shared by several participant groups.

    Records are one session when activity name and date match and every duration is the same
    (e.g. 2 h students + 2 h teachers = 2 h). When that cannot be decided (no date, or different
    durations on the same activity and date) the hours are left out and flagged, not guessed.
    """
    sessions = {}
    for record in group:
        source = record.get("source", {})
        key = (source.get("activity_name") or record.get("title", ""), source.get("activity_date"))
        sessions.setdefault(key, []).append(record["fields"].get("activity_duration_hours"))
    total, counted, shared, uncertain = 0, False, 0, []
    for (name, day), durations in sessions.items():
        numbers = [d for d in durations if type(d) in (int, float)]
        if not numbers:
            continue
        if len(durations) == 1:
            total, counted = total + numbers[0], True
        elif day and len(numbers) == len(durations) and len(set(numbers)) == 1:
            total, counted, shared = total + numbers[0], True, shared + 1
        else:
            uncertain.append(f"{name}{f' {day}' if day else ''}")
    notes = []
    if shared:
        notes.append(t("report.sum.shared_sessions", count=shared))
    if uncertain:
        notes.append(t("report.sum.uncertain_sessions", count=len(uncertain), names="、".join(uncertain[:3])))
    return (total if counted else None), notes


def _column_summary(category, entries):
    """Aggregate lines shown above a report column, in the shape of the client's SROI slide."""
    lines = []
    if category == "stakeholders":
        groups = [g for g in dict.fromkeys(_text(r["fields"].get("participant_group")) for r in entries) if g]
        organizations = [o for o in dict.fromkeys(_text(r["fields"].get("organization_name")) for r in entries) if o]
        roles = Counter(_text(r["fields"].get("personnel_role")) for r in entries if _text(r["fields"].get("personnel_role")))
        if groups:
            lines.append(t("report.sum.participant_groups", value="、".join(groups)))
        if roles:
            lines.append(t("report.sum.personnel", value="、".join(f"{role} × {count}" for role, count in roles.items())))
        if organizations:
            lines.append(t("report.sum.organizations", value="、".join(organizations)))
    elif category == "inputs":
        groups = {}
        for record in entries:
            fields = record["fields"]
            role = _text(fields.get("personnel_role")) or ""
            if fields.get("financial_amount") is not None or not any(fields.get(k) is not None for k in ("resource_item", "personnel_count", "working_hours", "total_person_hours")):
                continue
            if fields.get("resource_item") is not None:
                key = ("resource", t("report.sum.resource_unit", item=fields["resource_item"], unit=fields["resource_unit"])
                       if fields.get("resource_unit") else t("report.sum.resource", item=fields["resource_item"]))
            elif fields.get("personnel_type") == "internal":
                key = ("personnel", t("report.sum.internal"))
            elif _LECTURER_ROLE in role:
                key = ("personnel", t("report.sum.lecturers"))
            elif fields.get("personnel_type") == "external":
                key = ("personnel", t("report.sum.other_external"))
            else:
                key = ("personnel", t("report.sum.unclassified"))
            groups.setdefault(key, []).append(record)
        for (kind, key), group in groups.items():
            if kind == "resource":
                quantity = _sum_numbers(r["fields"].get("resource_quantity") for r in group)
                lines.append(f"{key}: {quantity:g}" if quantity is not None else key)
                continue
            parts = []
            if all(r.get("source", {}).get("people_keys") for r in group):
                count = len({k for r in group for k in r["source"]["people_keys"]})
                parts.append(t("report.sum.people", count=count))
            person_times = _sum_numbers(r["fields"].get("personnel_count") for r in group)
            if person_times is not None:
                parts.append(t("report.sum.person_times", count=f"{person_times:g}"))
            hours = _sum_numbers(r["fields"].get("total_person_hours") for r in group)
            if hours is not None:
                parts.append(t("report.sum.person_hours", count=f"{hours:g}"))
            roles = [x for x in dict.fromkeys(_text(r["fields"].get("personnel_role")) for r in group) if x]
            if roles:
                parts.append(t("report.sum.roles", value="、".join(roles)))
            lines.append(f"{key}: " + " · ".join(parts or [t("report.sum.no_numeric")]))
    elif category == "outputs":
        series = {}
        for record in entries:
            if record.get('source',{}).get('kind')=='manual_count':
                from workspace import count_basis, count_field, count_report_line
                # Only per-visit attendance joins the attendance sums; every other reviewed count is its own line.
                if count_field(*count_basis(record['source'])[:2])!='participant_count' or record['source'].get('approx'):
                    lines.append(count_report_line(record))
                    continue
            name = _activity_series(record.get("source", {}).get("activity_name")) or record.get("title", "")
            series.setdefault(name, []).append(record)
        for name, group in series.items():
            dates = {r.get("source", {}).get("activity_date") for r in group} - {None}
            parts = [t("report.sum.dates", count=len(dates))] if len(dates) > 1 else []
            attendances = _sum_numbers(r["fields"].get("participant_count") for r in group)
            hours, notes = _session_hours(group)
            if attendances is not None:
                parts.append(t("report.sum.attendances", count=f"{attendances:g}"))
            sessions = _sum_numbers(r["fields"].get("session_count") for r in group)
            if sessions is not None:
                parts.append(t("report.sum.sessions", count=f"{sessions:g}"))
            works = list(dict.fromkeys(f"{_text(r['fields'].get('output_item'))}{'' if r['fields'].get('output_quantity') is None else ' ' + format(r['fields']['output_quantity'], 'g')}{_text(r['fields'].get('output_unit'))}"
                                       for r in group if _text(r["fields"].get("output_item"))))
            if works:
                parts.append(t("report.sum.deliverables", value="、".join(works)))
            if not parts and not notes and all(r.get("source", {}).get("survey") for r in group):
                continue  # a questionnaire's output record without counts says nothing here
            if hours is not None:
                parts.append(t("report.sum.hours", count=f"{hours:g}"))
            names = {r.get("source", {}).get("activity_name") or r.get("title", "") for r in group}
            label = t("report.sum.grouping", name=name, count=len(names)) if len(names) > 1 else name
            lines.append(f"{label}: " + " · ".join(parts + notes or [t("report.sum.no_numeric")]))
    if category == 'inputs':
        currencies = dict.fromkeys(r['fields'].get('currency') for r in entries if r['fields'].get('financial_amount') is not None)
        for currency in currencies:
            amount = _sum_numbers(r['fields'].get('financial_amount') for r in entries if r['fields'].get('currency') == currency)
            lines.append(f"{field_label('financial_amount')}: {amount:g} {currency or ''}")
    return lines


def render_report(activity, records, lang=None):
    """Return a self-contained four-column report with confirmed records only.

    lang: "zh-TW" or "en"; default is the current request language (localization.get_lang())."""
    lang = normalize_lang(lang) if lang else get_lang()
    with use_lang(lang):
        return _render_report(activity, records, lang)


def _render_report(activity, records, lang):
    import survey_usage
    categories = tuple((category, t("report.col." + category)) for category in ("stakeholders", "inputs", "outputs", "impact"))
    reviewed = [
        record for record in records
        if record.get("review_status") == "confirmed"
        and survey_usage.reportable(record)
        and record.get("category") in {category for category, _ in categories}
        and not record.get("report_blocked")
        and record.get("fields", {}).get("data_nature") != "unclear"
    ]
    confirmed = [record for record in reviewed if document_report.report_actual(record)]
    pending = sum(record.get("review_status") == "pending_review" for record in records)
    sections = []
    output_ratings = survey_usage.output_ratings({**activity, 'records': records})
    reported_survey_outputs = set()
    for category, heading in categories:
        entries = [record for record in reviewed if record.get("category") == category]
        items = []; planning_items = []
        for record in entries:
            fields = record.get("fields") or {}
            labels = {**record.get("source", {}).get("custom_field_labels", {}), **(activity.get("field_labels") or {})}
            if document_report.links(record):
                labels['content_description'] = str(t('document_report.description'))
            colon = "：" if get_lang() == "zh-TW" else ": "
            field_items = "".join(
                f"<li><span>{escape(str(labels.get(key) or (t('label.unconfigured_custom_field') if str(key).startswith('custom_') else field_label(str(key)))))}</span>{colon}"
                f"{escape(display_text(value, activity.get('is_demo', False), key))}</li>"
                for key, value in fields.items() if value not in (None, "")
            )
            source = record.get("source") or {}
            if category == 'outputs' and survey_usage.is_survey(record):
                sheet_key = survey_usage.key(record)
                if sheet_key not in reported_survey_outputs:
                    ratings = [r for r in output_ratings if survey_usage.key(r) == sheet_key]
                    field_items += ''.join('<li><span>' + escape(str(r['source']['survey'].get('question') or r['title']))
                                           + '</span>' + colon + escape(str(r['fields'].get('quantitative_results') or '')) + '</li>' for r in ratings)
                    reported_survey_outputs.add(sheet_key)
            source_text = localize_text(str(source.get("label") or t("source.manual")))
            evidence = [file for file in activity.get("files", []) if file["id"] in record.get("evidence_ids", [])]
            evidence_html = "".join(f'<li>{escape(file["name"])}</li>' for file in evidence)
            evidence_html = f'<p class="source">{escape(t("report.supporting_evidence"))}</p><ul class="fields">{evidence_html}</ul>' if evidence else ""
            document_sources = ''.join(f'<p class="source">{escape(str(t("document_report.source")))}: {escape(str(s["file_name"]))} · {escape(str(t("proposal.page", n=s["page"])))}</p><blockquote>{escape(s["quote"])}</blockquote>' for s in source.get('document_links', []))
            evidence_html += document_sources
            calculation = ""
            if category == "inputs" and all(type(fields.get(key)) in (int, float) for key in ("personnel_count", "working_hours")):
                people, hours = fields["personnel_count"], fields["working_hours"]
                calculation = '<p class="source">' + escape(t("report.calculation", people=f"{people:g}", hours=f"{hours:g}", total=f"{people * hours:g}",
                                                                     recorded=display_text(fields.get("total_person_hours")))) + '</p>'
            destination = planning_items if fields.get("data_nature") == "planned" else items
            destination.append(
                f'<li class="record"><h3>{escape(display_text(record.get("title"), activity.get("is_demo", False)))}</h3>'
                f'<ul class="fields">{field_items}</ul>'
                f'<p class="source">{escape(t("report.source", source=source_text))}</p>{calculation}{evidence_html}</li>'
            )
        empty = t("report.empty_impact") if category == "impact" else t("report.empty")
        body = "".join(items) or f'<li class="empty">{escape(empty)}</li>'
        if planning_items:
            body += f'<li class="planning-reference"><h3>{escape(str(t("document_report.planning")))}</h3><ul>{"".join(planning_items)}</ul></li>'
        summary_lines = _column_summary(category, [r for r in entries if document_report.report_actual(r)])
        column_summary = (
            f'<div class="column-summary"><h3>{escape(t("report.summary"))}</h3><ul>'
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
    activity_date = escape(format_date(display_text(activity.get("activity_date"))))
    demo = (
        f'<span class="notice">{escape(t("source.sample"))}</span>'
        if activity.get("is_demo") else ""
    )
    def sum_measure(category, key):
        values = [r.get("fields", {}).get(key) for r in confirmed if r["category"] == category]
        values = [v for v in values if type(v) in (int, float)]
        total = sum(values)
        return (f"{total:,}" if float(total).is_integer() and abs(total) >= 1000 else f"{total:g}") if values else t("common.null")
    summary_html = (
        f'<div class="summary"><div><span>{escape(t("report.participant_attendances"))}</span><strong>{sum_measure("outputs", "participant_count")}</strong></div>'
        f'<div><span>{escape(t("report.personnel_hours"))}</span><strong>{sum_measure("inputs", "total_person_hours")}</strong></div>'
        f'<div><span>{escape(t("report.confirmed_records"))}</span><strong>{len(confirmed):,}</strong></div>'
        f'<div><span>{escape(t("report.pending_review"))}</span><strong>{pending:,}</strong></div></div>'
    )
    source_ids = {r.get("source", {}).get("file_id") for r in confirmed}
    source_ids.update(fid for r in confirmed for fid in r.get("evidence_ids", []))
    source_names = [file["name"] for file in activity.get("files", []) if file["id"] in source_ids]
    sources_html = f"<h2>{escape(t('report.source_files'))}</h2><ul>" + "".join(f"<li>{escape(name)}</li>" for name in source_names) + "</ul>" if source_names else ""
    limitations = escape(t("report.limitations"))
    def chart(category, group_key, value_key, title):
        groups = {}
        for record in confirmed:
            fields = record.get("fields", {})
            value = fields.get(value_key)
            if record["category"] != category or type(value) not in (int, float):
                continue
            # Attendance by organization falls back to the participant group, so rows without a school are not "not provided".
            key = fields.get(group_key) or (fields.get("participant_group") if group_key == "organization_name" else None)
            group = display_text(key, False, group_key)
            groups[group] = groups.get(group, 0) + value
        maximum = max([1, *groups.values()])
        rows = "".join(f'<div class="bar-row"><span>{escape(str(key))}</span><div class="track"><div style="width:{100 * value / maximum:g}%"></div></div><strong>{value:g}</strong></div>' for key, value in sorted(groups.items(), key=lambda item: item[1], reverse=True)[:8])
        return f'<section class="chart"><h2>{escape(title)}</h2>{rows or "<p>" + escape(t("report.chart_empty")) + "</p>"}</section>'
    charts_html = '<div class="charts">' + chart("outputs", "organization_name", "participant_count", t("report.chart_attendances")) + chart("inputs", "personnel_type", "total_person_hours", t("report.chart_hours")) + '</div>'
    return f'''<!doctype html>
<html lang="{html_lang(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(t("report.title", name=display_text(activity.get("activity_name"), activity.get("is_demo", False))))}</title><style>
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
</style></head><body><main><div class="eyebrow">{escape(t("report.eyebrow"))}</div><h1>{activity_name}</h1>{demo}
<div class="meta"><span>{t("report.meta_project", value=project_name)}</span><span>{t("report.meta_date", value=activity_date)}</span><span>{t("report.meta_organization", value=escape(activity.get("organization_name") or t("common.null")))}</span><span>{t("report.meta_period", value=escape(activity.get("reporting_period") or t("common.null")))}</span></div>
{summary_html}
{charts_html}
<div class="grid-scroll"><div class="grid">{''.join(sections)}</div></div>
<section class="limitations"><h2>{escape(t("report.limitations_title"))}</h2><p>{limitations}</p>{sources_html}</section>
<footer>{escape(t("report.footer", pending=f"{pending:,}"))}</footer></main></body></html>'''
