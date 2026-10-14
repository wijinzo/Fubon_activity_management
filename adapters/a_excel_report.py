"""Excel adapter and four-column HTML report renderer for Fieldnote."""
from datetime import date, timedelta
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
_HEADER_MARKERS = {
    "投入區間", "人力類別", "人員名稱", "工時", "小計", "人數",
    "數量", "活動時數", "參與人數", "參與對象", "所屬單位/學校",
    "成效評估方式", "量化評估結果", "評估特殊事項",
}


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


def _read_sheets(file_path):
    with ZipFile(file_path) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            relation.attrib["Id"]: relation.attrib["Target"]
            for relation in relationships.findall("p:Relationship", _NS)
        }
        shared_strings = _shared_strings(archive)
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
                        values[column] = _cell_value(cell, shared_strings)
                rows.append((row_number, values))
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


def _excel_date(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < 0 or not math.isfinite(value):
            return None
        try:
            return (date(1899, 12, 30) + timedelta(days=int(value))).isoformat()
        except (OverflowError, ValueError):
            return None
    text = _text(value)
    return text


def _stage(value):
    value = _text(value)
    return {
        "活動前期": "before",
        "活動期間": "during",
        "活動後期": "after",
    }.get(_compact_text(value), value)


def _personnel_type(value):
    value = _text(value)
    return {"內部人力": "internal", "外部人力": "external"}.get(
        _compact_text(value), value
    )


def _evaluation_method(value):
    value = _text(value)
    return {"問卷": "questionnaire", "訪談": "interview", "其他": "other"}.get(
        _compact_text(value), value
    )


def _record(category, title, fields, file_id, sheet_name, row_number):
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
        },
    }


def _detect_sheet_header(sheet_rows):
    if not sheet_rows:
        return None, {}, None

    best = None
    for header_index, (row_number, cells) in enumerate(sheet_rows[:_HEADER_SCAN_ROWS]):
        headers = {
            column: _normalized_header(_text(value))
            for column, value in cells.items()
            if _text(value)
        }
        names = set(headers.values())
        marker_count = len(names & _HEADER_MARKERS)
        has_capital_header = any(name.startswith("製造資本") for name in names)
        if marker_count == 0 and not has_capital_header:
            continue

        personnel_score = sum(
            weight for marker, weight in {
                "工時": 4, "人員名稱": 4, "人力類別": 4,
                "小計": 2, "投入區間": 1,
            }.items() if marker in names
        )
        resource_score = sum(
            weight for marker, weight in {
                "數量": 3, "投入區間": 1,
            }.items() if marker in names
        )
        if has_capital_header:
            resource_score += 6
        output_score = sum(
            3 for marker in (
                "活動時數", "參與人數", "參與對象", "所屬單位/學校",
                "成效評估方式", "量化評估結果", "評估特殊事項",
            ) if marker in names
        )
        scores = {
            "personnel": personnel_score,
            "resources": resource_score,
            "outputs": output_score,
        }
        kind = max(scores, key=scores.get)
        score = scores[kind]
        if best is None or score > best[0]:
            best = (score, header_index, row_number, headers, kind)

    if best is None:
        return None, {}, None
    _, header_index, header_row, headers, kind = best
    return (header_index, header_row), headers, kind


def _mapped_sheet_rows(sheet_rows, headers, header_index):
    rows = []
    has_unheaded_values = False
    for row_number, cells in sheet_rows[header_index + 1:]:
        if any(column not in headers and _text(value) for column, value in cells.items()):
            has_unheaded_values = True
        values = {
            headers[column]: value
            for column, value in cells.items()
            if column in headers
        }
        if any(_text(value) for value in values.values()):
            rows.append((row_number, values))
    return rows, has_unheaded_values


def parse_excel(file_path, context):
    """Extract rows from worksheets recognized by their headers."""
    file_path = Path(file_path)
    file_name = context.get("file_name") or file_path.name
    if Path(str(file_name)).suffix.lower() == ".xls":
        return {"records": [], "warnings": [
            "Legacy .xls files are not supported; save this workbook as .xlsx and upload it again."
        ]}

    activity_name = _text(context.get("activity_name"))
    file_id = _text(context.get("file_id"))
    if not file_id:
        raise ValueError("The upload context must include file_id.")

    workbook_sheets = _read_sheets(file_path)
    records = []
    warnings = []
    all_rows = []
    has_unheaded_values = False
    for sheet_name, sheet_rows in workbook_sheets.items():
        header_info, headers, kind = _detect_sheet_header(sheet_rows)
        if header_info is None:
            continue
        header_index, _ = header_info
        rows, has_unheaded = _mapped_sheet_rows(sheet_rows, headers, header_index)
        has_unheaded_values = has_unheaded_values or has_unheaded
        all_rows.extend(
            (sheet_name, kind, row_number, row)
            for row_number, row in rows
        )

    activity_matches = []
    if activity_name:
        normalized_activity_name = _compact_text(activity_name)
        activity_matches = [
            item for item in all_rows
            if _compact_text(_text(item[3].get("活動名稱"))) == normalized_activity_name
        ]
    selected_rows = activity_matches or all_rows
    if activity_name and not activity_matches and all_rows:
        warnings.append(
            f"No rows matched activity_name {activity_name!r}; all recognized worksheet rows were retained."
        )
    if has_unheaded_values:
        warnings.append(
            "Some populated cells have no column header and were not mapped."
        )

    methods_without_results = False
    for sheet_name, kind, row_number, row in selected_rows:
        row_activity_name = (
            _text(row.get("活動名稱"))
            or activity_name
            or Path(str(file_name)).stem
        )
        activity_date = _excel_date(row.get("活動日期"))
        suffix = f" ({activity_date})" if activity_date else ""
        if kind == "personnel":
            role = _text(row.get("人員名稱"))
            fields = {
                "contribution_stage": _stage(row.get("投入區間")),
                "personnel_type": _personnel_type(row.get("人力類別")),
                "personnel_role": role,
                "personnel_count": _number(
                    row.get("人數"), warnings, f"人數 at row {row_number}", integer=True
                ),
                "working_hours": _number(
                    row.get("工時"), warnings, f"工時 at row {row_number}"
                ),
                "total_person_hours": _number(
                    row.get("小計"), warnings, f"小計 at row {row_number}"
                ),
            }
            if any(value is not None for value in fields.values()):
                title = f"{row_activity_name} - 人力投入 - {role or '未分類'}{suffix}"
                records.append(_record(
                    "inputs", title, fields, file_id, sheet_name, row_number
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
            }
            if any(value is not None for value in fields.values()):
                records.append(_record(
                    "inputs", f"{row_activity_name} - 資本投入{suffix}", fields,
                    file_id, sheet_name, row_number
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
                    file_id, sheet_name, row_number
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
                    file_id, sheet_name, row_number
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
                    file_id, sheet_name, row_number
                ))
            elif method:
                methods_without_results = True

    if not selected_rows:
        warnings.append("No supported worksheet headers and data rows were found.")
    if methods_without_results:
        warnings.append(
            "Evaluation methods without recorded results or notes were not treated as impact."
        )
    warnings = list(dict.fromkeys(warnings))
    return {"records": records, "warnings": warnings}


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
    pending = sum(record.get("review_status") != "confirmed" for record in records)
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
            items.append(
                f'<li class="record"><h3>{escape(display_text(record.get("title"), activity.get("is_demo", False)))}</h3>'
                f'<ul class="fields">{field_items}</ul>'
                f'<p class="source">Source: {escape(source_text)}</p></li>'
            )
        empty = (
            "No evaluation evidence provided; impact cannot yet be assessed."
            if category == "impact" else "No confirmed records."
        )
        body = "".join(items) or f'<li class="empty">{escape(empty)}</li>'
        sections.append(
            f'<section class="column column-{category}"><h2>{escape(heading)}</h2>'
            f'<ul class="records">{body}</ul></section>'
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
.grid-scroll{{overflow-x:auto;margin-top:20px}}.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));min-width:980px;border:1px solid var(--line)}}
.column{{min-width:0;border-right:1px solid var(--line);background:#fff}}.column:last-child{{border-right:0}}
.column h2{{min-height:54px;margin:0;padding:14px 12px;background:var(--blue);color:white;font-size:17px;line-height:1.45}}
.column-inputs h2,.column-impact h2{{background:var(--teal)}}
.records,.fields{{margin:0;padding:0;list-style:none}}.records{{padding:12px}}
.record{{padding:0 0 14px;margin:0 0 14px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}}
.record h3{{margin:0 0 8px;font-size:15px;line-height:1.4}}.fields li{{margin:4px 0;color:var(--ink)}}
.fields span{{color:var(--muted);font-weight:600}}.source{{margin:8px 0 0;color:var(--muted);font-size:12px;overflow-wrap:anywhere}}
.empty{{padding:8px;color:var(--muted);font-style:italic}}footer{{margin-top:18px;padding-top:12px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}}
@media(max-width:700px){{main{{margin:0;padding:18px}}}}
@media print{{body{{background:#fff}}main{{max-width:none;margin:0;padding:0}}.grid-scroll{{overflow:visible}}.grid{{min-width:0;grid-template-columns:repeat(4,minmax(0,1fr))}}.column h2{{print-color-adjust:exact;-webkit-print-color-adjust:exact}}.record{{break-inside:avoid}}@page{{size:A4 landscape;margin:10mm}}}}
</style></head><body><main><div class="eyebrow">Activity report</div><h1>{activity_name}</h1>{demo}
<div class="meta"><span>Project: {project_name}</span><span>Date: {activity_date}</span></div>
<div class="grid-scroll"><div class="grid">{''.join(sections)}</div></div>
<footer>Confirmed records only. Pending review: {pending}.</footer></main></body></html>'''
