"""Workbook review before a questionnaire import (owned by B).

Read-only helpers. The original workbook is never modified, and cell values read here are never stored:
- read_fills(): cell background colours (styles.xml cellXfs → fills → patternFill fgColor);
- analyze(): per sheet identity/name-like columns, suspected duplicate groups, coloured rows, and the
  "待處理" checklist (identical worksheets, duplicates, coloured rows, name-like columns).

Decisions (row exclusions, column settings, resolutions) are stored by server.py and passed in as `state`.
"""
from collections import Counter
import re
from zipfile import ZipFile
import xml.etree.ElementTree as ET

from adapters.a_excel_report import _NS, _REL_NS, _column_index, _compact_text, _relationship_target, _text
from adapters import survey
from localization import list_join, t

EXCLUDE_REASONS = ("重複作答", "無效作答", "測試資料", "其他")
COLUMN_SETTINGS = ("anonymize", "not_name")
NAME_VALUE = re.compile(r"^([一-鿿]{2,4}|[A-Za-z][A-Za-z.'-]*( [A-Za-z][A-Za-z.'-]*){0,2}|[一-鿿]{1,3}[A-Za-z]{1,10})$")
NAME_SHARE = 0.7
NAME_DISTINCT = 0.8
NAME_MIN_VALUES = 5  # too few answers say nothing about a column


def anonymized(row_number):
    return f"row{row_number}"


def _color(node):
    """fgColor/bgColor element → '#RRGGBB', 'theme:N', 'indexed:N' or None."""
    if node is None:
        return None
    rgb = node.attrib.get("rgb")
    if rgb and re.fullmatch(r"[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8}", rgb):
        return "#" + rgb[-6:].upper()
    if "theme" in node.attrib:
        return f"theme:{node.attrib['theme']}"
    if node.attrib.get("indexed") not in (None, "64"):  # 64 = system foreground, i.e. no colour
        return f"indexed:{node.attrib['indexed']}"
    return None


def _style_fills(archive):
    """cellXfs index → colour (or None)."""
    if "xl/styles.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/styles.xml"))
    fills = []
    for fill in root.findall("a:fills/a:fill", _NS):
        pattern = fill.find("a:patternFill", _NS)
        if pattern is None or pattern.attrib.get("patternType", "none") in ("none", "gray125"):
            fills.append(None)
        else:
            fills.append(_color(pattern.find("a:fgColor", _NS)) or _color(pattern.find("a:bgColor", _NS)))
    styles = []
    for xf in root.findall("a:cellXfs/a:xf", _NS):
        try:
            fill_id = int(xf.attrib.get("fillId", 0))
        except ValueError:
            fill_id = 0
        styles.append(fills[fill_id] if 0 <= fill_id < len(fills) else None)
    return styles


def read_fills(file_path):
    """{sheet_name: {row_number: {column_index: colour}}} for cells (and styled rows) with a fill."""
    with ZipFile(file_path) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {r.attrib["Id"]: r.attrib["Target"] for r in relationships.findall("p:Relationship", _NS)}
        styles = _style_fills(archive)

        def style(value):
            try:
                index = int(value)
            except (TypeError, ValueError):
                return None
            return styles[index] if 0 <= index < len(styles) else None

        result = {}
        for sheet in workbook.findall("a:sheets/a:sheet", _NS):
            target = targets.get(sheet.attrib.get(f"{{{_REL_NS}}}id"))
            if not target:
                continue
            root = ET.fromstring(archive.read(_relationship_target(target)))
            rows = {}
            for index, row_node in enumerate(root.findall("a:sheetData/a:row", _NS)):
                row_number = int(row_node.attrib.get("r", index + 1))
                cells = {}
                row_color = style(row_node.attrib.get("s")) if row_node.attrib.get("customFormat") in ("1", "true") else None
                if row_color:
                    cells[-1] = row_color  # whole-row style; -1 marks "row default"
                for cell in row_node.findall("a:c", _NS):
                    column = _column_index(cell.attrib.get("r", ""))
                    color = style(cell.attrib.get("s"))
                    if column is not None and color:
                        cells[column] = color
                if cells:
                    rows[row_number] = cells
            result[sheet.attrib.get("name", "")] = rows
    return result


def looks_like_names(values):
    values = [v for v in values if v]
    if len(values) < NAME_MIN_VALUES:
        return False
    share = sum(bool(NAME_VALUE.match(v)) for v in values) / len(values)
    return share >= NAME_SHARE and len(set(values)) / len(values) >= NAME_DISTINCT


def _sheet_layout(rows):
    found = survey._header_row(rows)
    if not found:
        return None
    index, header_row, headers = found
    return {"index": index, "header_row": header_row, "headers": headers,
            "data": survey._data_rows(rows, index, headers)}


def _vectors(layout):
    vectors = set()
    for column, header in layout["headers"].items():
        values = tuple(_compact_text(row.get(column)) for _, row in layout["data"])
        if any(values):
            vectors.add((_compact_text(header), values))
    return vectors


def identical_pairs(layouts):
    """[(smaller, larger)] when every answered column of one sheet appears unchanged in the other."""
    names = [name for name, layout in layouts.items() if layout and layout["data"]]
    vectors = {name: _vectors(layouts[name]) for name in names}
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            va, vb = vectors[a], vectors[b]
            if len(va) < 2 or len(vb) < 2:
                continue
            if va <= vb:
                pairs.append((a, b))
            elif vb <= va:
                pairs.append((b, a))
    return pairs


def duplicate_groups(data, identity_columns):
    """Rows sharing a non-empty normalised value in any identity column, merged transitively."""
    parent = {row_number: row_number for row_number, _ in data}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    reasons = {}
    for column in identity_columns:
        seen = {}
        for row_number, row in data:
            value = _compact_text(row.get(column))
            if not value:
                continue
            value = value.lower()
            if value in seen:
                first = seen[value]
                parent[find(row_number)] = find(first)
                reasons.setdefault(first, set()).add(column)
                reasons.setdefault(row_number, set()).add(column)
            else:
                seen[value] = row_number
    groups = {}
    for row_number, _ in data:
        groups.setdefault(find(row_number), []).append(row_number)
    result = []
    for members in groups.values():
        if len(members) > 1:
            members.sort()
            columns = sorted(set().union(*(reasons.get(m, set()) for m in members)))
            result.append({"key": "dup:" + ",".join(map(str, members)), "rows": members, "columns": columns})
    result.sort(key=lambda g: g["rows"][0])
    return result


def empty_state():
    return {"decisions": {}, "columns": {}, "resolutions": {}}


def analyze(sheets, fills, state):
    """Per-sheet review data and the checklist. `state` = {"decisions": {sheet: {row: {...}}},
    "columns": {sheet: {column: set(settings)}}, "resolutions": {sheet: {key: kind}}}."""
    layouts = {name: _sheet_layout(rows) for name, rows in sheets.items()}
    result = {"sheets": {}, "checklist": []}
    checklist = result["checklist"]
    for small, large in identical_pairs(layouts):
        key = f"same:{small}|{large}"
        resolved = state["resolutions"].get("", {}).get(key) in ("acknowledged", "ignored")
        checklist.append({
            "kind": "identical_sheets", "key": key, "sheet": small, "other_sheet": large, "blocking": False,
            "resolved": resolved, "marked": resolved,
            "message": t("review.identical_sheets", small=small, large=large,
                         extra=len(layouts[large]['headers']) - len(layouts[small]['headers'])),
        })
    for name, rows in sheets.items():
        layout = layouts[name]
        settings = state["columns"].get(name, {})
        decisions = state["decisions"].get(name, {})
        resolutions = state["resolutions"].get(name, {})
        anonymize = sorted(c for c, s in settings.items() if "anonymize" in s)
        info = {"header_row": None, "anonymized": anonymize, "not_name": sorted(c for c, s in settings.items() if "not_name" in s),
                "identity_columns": [], "name_like": [], "timestamp_column": None, "duplicate_groups": [],
                "coloured_rows": [], "blocking": 0}
        result["sheets"][name] = info
        for row_number, cells in sorted(fills.get(name, {}).items()):
            colors = Counter(cells.values())
            info["coloured_rows"].append({"row": row_number, "color": colors.most_common(1)[0][0], "cells": len(cells)})
        for item in info["coloured_rows"]:
            checklist.append({"kind": "coloured_row", "key": f"colour:{item['row']}", "sheet": name, "row": item["row"],
                              "color": item["color"], "blocking": False,
                              "marked": resolutions.get(f"colour:{item['row']}") in ("acknowledged", "ignored"),
                              "resolved": item["row"] in decisions or resolutions.get(f"colour:{item['row']}") in ("acknowledged", "ignored"),
                              "message": t("review.coloured_row", row=item["row"], color=item["color"])})
        if not layout:
            continue
        headers, data = layout["headers"], layout["data"]
        info["header_row"] = layout["header_row"]
        info["timestamp_column"] = next((c for c, h in headers.items() if survey.is_timestamp(h)), None)
        header_identity = [c for c, h in headers.items() if survey.is_identity(h)]
        for column, header in headers.items():
            if column in header_identity or column == info["timestamp_column"] or column in anonymize:
                continue
            if looks_like_names([_text(row.get(column)) for _, row in data]):
                info["name_like"].append(column)
        identity = sorted(set(header_identity) | set(anonymize) | {c for c in info["name_like"] if c not in info["not_name"]})
        info["identity_columns"] = identity
        for column in info["name_like"]:
            # "ignored" = the person saw it and chose not to decide; the column stays masked as an identity column.
            ignored = resolutions.get(f"name:{column}") == "ignored"
            resolved = column in anonymize or column in info["not_name"] or ignored
            checklist.append({
                "kind": "name_column", "key": f"name:{column}", "sheet": name, "column": column,
                "letter": survey.column_letter(column), "blocking": True, "resolved": resolved, "marked": ignored, "ignored": ignored,
                "message": t("review.name_column", letter=survey.column_letter(column), header=headers[column]),
            })
        timestamps = {}
        if info["timestamp_column"] is not None:
            for row_number, row in data:
                moment = survey.submission_time(row.get(info["timestamp_column"]))
                timestamps[row_number] = moment.isoformat(sep=" ", timespec="minutes") if moment else None
        for group in duplicate_groups(data, identity):
            active = [r for r in group["rows"] if r not in decisions]
            not_same = resolutions.get(group["key"]) == "not_same_person"
            # "ignored" keeps every row of the group (same effect on counts as "not the same person").
            ignored = resolutions.get(group["key"]) == "ignored"
            resolved = not_same or ignored or len(active) <= 1
            group = {**group, "letters": [survey.column_letter(c) for c in group["columns"]],
                     "timestamps": {r: timestamps.get(r) for r in group["rows"]}, "resolved": resolved, "not_same": not_same}
            info["duplicate_groups"].append(group)
            checklist.append({
                "kind": "duplicate", "key": group["key"], "sheet": name, "rows": group["rows"], "row": group["rows"][0],
                "timestamps": group["timestamps"], "letters": group["letters"], "blocking": True, "resolved": resolved,
                "marked": not_same or ignored, "ignored": ignored,
                "message": t("review.duplicate", rows=list_join(group["rows"]), letters=list_join(group["letters"])),
            })
        info["blocking"] = sum(1 for item in checklist if item["sheet"] == name and item["blocking"] and not item["resolved"])
    return result


def mask_rows(rows, header_row, anonymize):
    """Copy of [(row_number, {col: value})] with anonymized columns replaced by row{N} below the header."""
    if not anonymize:
        return rows
    masked = []
    for row_number, values in rows:
        if header_row is None or row_number > header_row:
            values = {c: (anonymized(row_number) if c in anonymize and _text(v) else v) for c, v in values.items()}
        masked.append((row_number, values))
    return masked
