"""Slide table: the client's one-slide summary of an activity (利害關係人 / 投入 / 產出 / 衝擊).

Each of the four cells starts as text generated from the activity's confirmed records; a person can edit any
cell (the edit is stored and wins until it is reset). Text is Traditional Chinese like the client's slides and
the AI-written impacts, whatever the UI language. Missing values are written as "＿" so they are easy to spot.

Routes:
  GET  /api/activities/{id}/slide              → {"cells": {cell: {text, generated, edited, missing}}, "order": [...]}
  PATCH /api/activities/{id}/slide             body {"cell": ..., "text": str | null}  (null = back to generated)
  GET  /api/activities/{id}/slide?download=1   → standalone HTML of the slide table
"""
import html
import hashlib
import json
import re
import survey_usage
import document_report
from localization import field_label, display_text, t
from collections import Counter

CELLS = ("stakeholders", "inputs", "outputs", "impact")
HEADINGS = {"stakeholders": "利害關係人", "inputs": "投入", "outputs": "產出", "impact": "衝擊"}
BLANK = "＿"
MAX_TEXT = 6000
_LECTURER_TITLE = re.compile(r" - 講師 - (.+?)(?: \(\d{4}-\d{2}-\d{2}\))?$")
_POSITIVE = re.compile(r"正向（[^）]*）([\d.]+%)（n=(\d+)）")
_MARKER = re.compile(r"\s*\[\d+\]")


def init_db(db):
    db.execute("CREATE TABLE IF NOT EXISTS slide_edits (activity_id TEXT NOT NULL, cell TEXT NOT NULL, "
               "text TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(activity_id, cell))")
    if 'survey_signature' not in {r[1] for r in db.execute('PRAGMA table_info(slide_edits)')}:
        db.execute('ALTER TABLE slide_edits ADD COLUMN survey_signature TEXT')


def _survey_signature(activity, cell):
    selected = [r for r in activity['records'] if r['category'] == cell and survey_usage.adopted(r)]
    if cell == 'outputs':
        keys = {survey_usage.key(r) for r in selected}
        selected += [r for r in activity['records'] if survey_usage.is_survey(r)
                     and r['source']['survey'].get('rule') == 'rating_distribution' and survey_usage.key(r) in keys]
    payload = [{'id': r.get('id'), 'status': r['review_status'], 'fields': r['fields'],
                'updated_at': r.get('updated_at'), 'blocked': bool(r.get('report_blocked'))} for r in selected]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _text(value):
    return str(value).strip() if value is not None and str(value).strip() else ""


def _num(value):
    return f"{value:g}" if type(value) in (int, float) else None


def _sum(values):
    numbers = [v for v in values if type(v) in (int, float)]
    return sum(numbers) if numbers else None


def _confirmed(activity, category):
    return [r for r in activity["records"] if r["category"] == category and r["review_status"] == "confirmed" and document_report.report_actual(r) and r.get("source", {}).get("kind") != "document_report"]


def _responses(activity):
    counts = [r["source"]["survey"]["responses"] for r in activity["records"]
              if r["review_status"] == "confirmed" and isinstance((r.get("source") or {}).get("survey"), dict)
              and isinstance(r["source"]["survey"].get("responses"), int)]
    return max(counts) if counts else None


def _lecturer_name(record):
    match = _LECTURER_TITLE.search(record.get("title") or "")
    return match.group(1).strip() if match else None


def stakeholders(activity):
    records = _confirmed(activity, "stakeholders")
    groups = {}
    explicit = any(r["fields"].get("participant_group") and not r.get("source", {}).get("survey") for r in records)
    for record in records:
        group = _text(record["fields"].get("participant_group"))
        if not group or (explicit and record.get("source", {}).get("survey")):
            continue
        groups.setdefault(group, []).append(_text(record["fields"].get("organization_name")))
    lecturers = [n for n in dict.fromkeys(_lecturer_name(r) for r in records) if n]
    organizations = [o for o in dict.fromkeys(_text(r["fields"].get("organization_name")) for r in records
                                             if not r["fields"].get("participant_group")) if o]
    others = [x for x in dict.fromkeys(_text(r["fields"].get("personnel_role")) for r in records
                                       if not _lecturer_name(r)) if x]
    parts = []
    for group, schools in groups.items():
        schools = list(dict.fromkeys(s for s in schools if s))
        parts.append(group + ("\n" + "、".join(schools) if schools else ""))
    if lecturers:
        parts.append("講師\n" + "、".join(lecturers))
    if others:
        parts.append("工作人員\n" + "、".join(others))
    if organizations:
        parts.append("合作單位\n" + "、".join(organizations))
    return "\n\n".join(f"{i}.{p}" for i, p in enumerate(parts, 1)) or f"1.{BLANK}"


def inputs(activity):
    records = _confirmed(activity, "inputs")
    people = {"internal": [], "external": [], "lecturer": [], "unclassified": []}
    resources = {}
    for record in records:
        fields = record["fields"]
        if fields.get("resource_item") is not None:
            resources.setdefault((_text(fields["resource_item"]), _text(fields.get("resource_unit"))), []).append(fields.get("resource_quantity"))
        elif fields.get("personnel_type") == "internal" or _text(fields.get("personnel_type")) in ("內部", "內部人員", "內部人力", "員工"):
            people["internal"].append(record)
        elif "講師" in _text(fields.get("personnel_role")):
            people["lecturer"].append(record)
        elif fields.get("personnel_type") == "external" or _text(fields.get("personnel_type")) in ("外部", "外部人員", "外部人力"):
            people["external"].append(record)
        else:
            people["unclassified"].append(record)

    def count(group):
        if group and all((r.get("source") or {}).get("people_keys") for r in group):
            return str(len({k for r in group for k in r["source"]["people_keys"]})) + "人"
        values = [r["fields"].get("personnel_count") for r in group]
        total = _sum(values) if all(type(v) in (int, float) for v in values) else None
        return (_num(total) or BLANK) + "人次"

    def hours(group):
        values = [r["fields"].get("total_person_hours") for r in group]
        return _num(_sum(values)) if values and all(type(v) in (int, float) for v in values) else BLANK
    lines = []
    letters = iter("abcdefghijklmnopqrstuvwxyz")
    if people["internal"]:
        roles = "、".join(x for x in dict.fromkeys(_text(r["fields"].get("personnel_role")) for r in people["internal"]) if x)
        lines.append(f"{next(letters)}.內部人力{count(people['internal'])}{f'（{roles}）' if roles else ''}，共計{hours(people['internal'])}人時")
    if people["external"]:
        lines.append(f"{next(letters)}.其他外部人力{count(people['external'])}，共計{hours(people['external'])}人時")
    if people["lecturer"]:
        teams = [r for r in people["lecturer"] if "團隊" in _text(r["fields"].get("personnel_role"))]
        single = [r for r in people["lecturer"] if r not in teams]
        if single:
            lines.append(f"{next(letters)}.外部講師{count(single)}，共計{hours(single)}人時")
        if teams:
            lines.append(f"{next(letters)}.講師團隊{count(teams)}，共計{hours(teams)}人時")
    # Other types written by hand (志工, 實習生…) keep their own name; only rows with no type are "類別未註明".
    named = {}
    for record in people["unclassified"]:
        named.setdefault(_text(record["fields"].get("personnel_type")), []).append(record)
    for name, group in sorted(named.items(), key=lambda item: item[0] == ""):
        lines.append(f"{next(letters)}.{name or '類別未註明的人力'}{count(group)}，共計{hours(group)}人時")
    resource_lines = []
    for (name, unit), values in resources.items():
        quantity = _num(_sum(values)) if all(type(v) in (int, float) for v in values) else None
        resource_lines.append(name + (f" {quantity}{unit}" if quantity is not None else (f"（{unit}）" if unit else "")))
    text = "1.人力投入：\n" + ("\n".join(lines) if lines else BLANK)
    text += "\n\n2.物資與資源：" + ("、".join(resource_lines) if resource_lines else BLANK)
    return text


def _output_sentence(group):
    """One plain sentence per activity: sessions, attendances and deliverables (works, awards).
    Hours are not reported in Outputs (client request, 2026-12-04)."""
    def total(values):
        return _num(_sum(values)) if values and all(type(v) in (int, float) for v in values) else None
    pieces = []
    sessions = [r["fields"].get("session_count") for r in group if r["fields"].get("session_count") is not None]
    if sessions:
        pieces.append(f"辦理{total(sessions) or BLANK}場")
    # Deliverable rows and session-only rows are not attendance rows; every other row needs a count.
    attendance = [r["fields"].get("participant_count") for r in group
                  if r["fields"].get("participant_count") is not None
                  or not _text(r["fields"].get("output_item")) and r["fields"].get("session_count") is None]
    if attendance:
        pieces.append(f"共{total(attendance) or BLANK}人次參與")
    deliverables = []
    for record in group:
        item = _text(record["fields"].get("output_item"))
        if item:
            quantity = _num(record["fields"].get("output_quantity"))
            deliverables.append((quantity or "") + _text(record["fields"].get("output_unit")) + item)
    if deliverables:
        pieces.append("產出" + "、".join(dict.fromkeys(deliverables)))
    # A record, question column or distinct date is not proof of a session count.
    return "，".join(pieces or [f"共{BLANK}人次參與"]) + "。"


def outputs(activity):
    records = _confirmed(activity, "outputs")
    series = {}
    for record in records:
        if record.get('source',{}).get('kind')=='manual_count':
            series.setdefault('__manual__'+record['id'],[]).append(record)
            continue
        if ((record.get("source") or {}).get("survey") and
                all(record["fields"].get(k) is None for k in ("participant_count", "activity_duration_hours"))):
            continue
        name = _text((record.get("source") or {}).get("activity_name")) or _text(record.get("title"))
        series.setdefault(name, []).append(record)
    parts = []
    for name, group in series.items():
        if name.startswith('__manual__'):
            from workspace import count_report_line
            parts.append(count_report_line(group[0], 'zh'))
            continue
        text = f"{name}\n- {_output_sentence(group)}"
        for field in activity.get("custom_fields") or []:
            if field.get("category") == "outputs" and field.get("field_type") == "number":
                values = list(dict.fromkeys(_num(r["fields"].get(field["key"])) for r in group
                                           if _num(r["fields"].get(field["key"])) is not None))
                if values:
                    text += f"\n- {field['label']}：{'、'.join(values)}。"
        parts.append(text)
    # Outputs uses this worksheet's reviewed ratings only when its Outputs
    # record is explicitly adopted and confirmed. Other purposes are independent.
    ratings = survey_usage.output_ratings(activity)
    for record in ratings:
        match = _POSITIVE.search(_text(record["fields"].get("quantitative_results")))
        if match:
            question = _text(record["source"]["survey"].get("question"))
            topic = re.search(r"\[(.+?)\]", question)
            label = topic.group(1).split("─")[0] if topic else question
            parts.append(f"- 課後問卷（{label}）：{match.group(1)}正向回饋（n={match.group(2)}）。")
    if not parts:
        return f"1.{BLANK}"
    numbered, out = 0, []
    for part in parts:
        if part.startswith("- "):
            out.append(part)
        else:
            numbered += 1
            out.append(f"{numbered}.{part}")
    return "\n".join(out)


def impact(activity):
    records = _confirmed(activity, "impact")
    # Every confirmed Impact goes in: drafts merged into a final impact are `integrated`, not confirmed, so nothing is
    # said twice. Final impacts come first.
    chosen = sorted(records, key=lambda r: (r.get("ai_draft") or {}).get("kind") != "final")
    parts = []
    seen = set()
    for record in chosen:
        body = _MARKER.sub("", _text(record["fields"].get("evaluation_notes"))).strip()
        if survey_usage.is_survey(record) and record['source']['survey'].get('rule') == 'rating_distribution':
            body = _text(record['fields'].get('quantitative_results'))
        limitations = _text(record["fields"].get("limitations"))
        if limitations and limitations not in body:
            body += "\n" + limitations
        title = _text(record['title'])
        prefix = _text(activity.get('activity_name')) + ' - '
        if title.startswith(prefix):
            title = title[len(prefix):]
        key = (title, body)
        if key not in seen:
            seen.add(key)
            parts.append(f"{len(parts)+1}.{title}\n{body.strip() or BLANK}")
    return "\n\n".join(parts) or f"1.{BLANK}"


GENERATORS = {"stakeholders": stakeholders, "inputs": inputs, "outputs": outputs, "impact": impact}


CONFLICT_CELLS = {"participant_count": "outputs", "activity_duration_hours": "outputs", "activity_date": "outputs", "mode": "outputs",
                  "responses": "outputs", "personnel_count": "inputs", "working_hours": "inputs", "total_person_hours": "inputs",
                  "name": "stakeholders"}


def cells(db, activity):
    edits = {row['cell']: dict(row) for row in db.execute('SELECT cell,text,survey_signature FROM slide_edits WHERE activity_id=?', (activity['id'],))}
    out = {}
    for cell in CELLS:
        generated = GENERATORS[cell](activity)
        document_parts = []
        for record in activity['records']:
            if record['category'] != cell or record['review_status'] != 'confirmed' or record.get('report_blocked') or not survey_usage.reportable(record):
                continue
            fields = record['fields']; nature = fields.get('data_nature') or 'actual'
            if nature == 'unclear': continue
            full = record.get('source', {}).get('kind') == 'document_report' or nature == 'planned'
            if not full and not document_report.links(record): continue
            extra_keys = {'audience', 'financial_amount', 'currency', 'session_count', 'output_item', 'output_quantity', 'output_unit', 'content_description'}
            values = '\n'.join(f"- {t('document_report.description', 'zh-TW') if k == 'content_description' else field_label(k, 'zh-TW')}：{display_text(v, field=k)}" for k, v in fields.items()
                               if v not in (None, '') and k != 'data_nature' and (full or k in extra_keys))
            if values:
                prefix = '規劃參考｜' if nature == 'planned' else ''
                document_parts.append(prefix + record['title'] + '\n' + values)
        if document_parts:
            generated = '\n\n'.join(([generated] if _confirmed(activity, cell) else []) + document_parts)

        saved = edits.get(cell)
        legacy_survey = any(survey_usage.is_survey(r) and (r['category'] == cell or
                            cell == 'outputs' and r['source']['survey'].get('rule') == 'rating_distribution') for r in activity['records'])
        stale = bool(saved and ((saved['survey_signature'] is None and legacy_survey) or
                     saved['survey_signature'] is not None and saved['survey_signature'] != _survey_signature(activity, cell)))
        text = saved['text'] if saved and not stale else generated
        out[cell] = {"text": text, "generated": generated, "edited": bool(saved and not stale),
                     "usage_changed": stale, "saved_text": saved['text'] if stale else None,
                     "missing": BLANK in text, "conflicts": []}
    # Open data conflicts (conflicts.py) that touch a cell's numbers or names are listed with it.
    for conflict in activity.get("conflicts", []):
        if conflict.get("open"):
            out[conflict.get("category") or CONFLICT_CELLS.get(conflict.get("field"), "outputs")]["conflicts"].append(conflict["message"])
    return out



def render_html(activity, cell_map):
    """Standalone slide table (client colours). Plain text, escaped; line breaks kept."""
    rows = "".join(f"<td>{html.escape(cell_map[c]['text'])}</td>" for c in CELLS)
    heads = "".join(f"<th>{HEADINGS[c]}</th>" for c in CELLS)
    title = html.escape(activity.get("activity_name") or "")
    return f"""<!doctype html><html lang="zh-Hant-TW"><head><meta charset="utf-8"><title>{title}</title><style>
body{{margin:24px;font:15px/1.6 "Noto Sans TC","Microsoft JhengHei",sans-serif;color:#404040}}
.slide{{border:1px solid #2f8fae;background:#eef7e8;display:flex;flex-direction:column;min-height:calc(100vh - 50px)}}
.band{{display:flex;background:#3aa9cb;min-height:84px}}.band h1{{flex:1;margin:0;padding:18px 32px;color:#fff;font-size:30px;align-self:center}}
.logo{{width:10%;background:#e6f3f8}}.foot{{background:#3aa9cb;height:36px;margin-top:auto}}
table{{width:100%;border-collapse:collapse;table-layout:fixed}}
th{{background:#7ccf3a;color:#fff;font-size:17px;padding:3px;border:1px solid #cfe9bd;letter-spacing:2px}}
td{{vertical-align:top;padding:8px 10px;border:1px solid #cfe9bd;white-space:pre-wrap;font-size:14px;height:calc(100vh - 230px)}}
col.c1{{width:16%}}col.c2{{width:17%}}col.c3{{width:33%}}col.c4{{width:34%}}
@media print{{@page{{size:A4 landscape;margin:8mm}}body{{margin:0}}.slide{{min-height:0}}td{{height:140mm}}}}</style></head><body><div class="slide">
<div class="band"><h1>{title}</h1><div class="logo"></div></div>
<table><colgroup><col class="c1"><col class="c2"><col class="c3"><col class="c4"></colgroup><tr>{heads}</tr><tr>{rows}</tr></table>
<div class="foot"></div></div></body></html>"""


def dispatch(db, method, path, body, query, api):
    match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/slide", path)
    if not match:
        return None
    activity = api.get_activity(db, match[1])
    if method == "GET":
        cell_map = cells(db, activity)
        if query.get("download"):
            return (render_html(activity, cell_map).encode(), "text/html; charset=utf-8",
                    [("Content-Disposition", 'attachment; filename="slide.html"')])
        return {"cells": cell_map, "order": list(CELLS), "headings": HEADINGS}
    if method == "PATCH":
        cell, text = body.get("cell"), body.get("text")
        if cell not in CELLS or not (text is None or isinstance(text, str)):
            raise api.RequestError("slide.err.invalid")
        if isinstance(text, str) and len(text) > MAX_TEXT:
            raise api.RequestError("slide.err.too_long")
        before = cells(db, activity)[cell]["text"]
        if text is None:
            db.execute("DELETE FROM slide_edits WHERE activity_id=? AND cell=?", (activity["id"], cell))
        else:
            db.execute('INSERT OR REPLACE INTO slide_edits (activity_id,cell,text,updated_at,survey_signature) VALUES (?,?,?,?,?)',
                       (activity['id'], cell, text, api.now(), _survey_signature(activity, cell)))
        after = cells(db, activity)[cell]["text"]
        if before != after:
            api.record_event(db, activity["id"], f"slide:{cell}", "slide_reset" if text is None else "slide_edited",
                             {"changes": [{"field": HEADINGS[cell], "before": api.history_value(before), "after": api.history_value(after)}]},
                             entity="slide", label=HEADINGS[cell])
        return {"cells": cells(db, activity), "order": list(CELLS), "headings": HEADINGS}
    raise api.RequestError("err.method_not_supported", 405)
