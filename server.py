"""Local demo: Python standard library only. Bind to loopback, never public hosting."""
import argparse
import errno
from contextlib import contextmanager
import base64
import hashlib
import datetime as dt
import json
from html import escape
import os
from pathlib import Path
import re
import sqlite3
import socket
import sys
from socketserver import ThreadingMixIn
import uuid
from urllib.parse import parse_qs, urlparse
from wsgiref.simple_server import WSGIServer, make_server

from adapters import a_excel_report, c_media, survey
import localization
from localization import Msg, as_msg, field_label, t
from workspace import enrich_activity
import impact_workflow
import impact_ai
import office_export
import slide_report
import conflicts
import document_report
import file_formats
import clues
import sheet_review
import sheet_mapping
import workbook_entries
import find_replace
import notes
import survey_usage
import review_tools
import topic_settings

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("FIELDNOTE_DATA_DIR", ROOT / "data"))
CATEGORIES = {"stakeholders", "inputs", "outputs", "impact", "observations"}
ALLOWED = {".xlsx": "excel", ".xls": "excel", ".png": "media", ".jpg": "media", ".jpeg": "media", ".heic": "media", ".heif": "media", ".webp": "media", ".mp3": "media", ".wav": "media", ".m4a": "media", ".mp4": "media", ".mov": "media", ".pdf": "document", ".txt": "document", ".docx": "document", ".pptx": "document", ".csv": "document"}
MAX_FILE = 12 * 1024 * 1024


class LocalWSGIServer(ThreadingMixIn, WSGIServer):
    """Keep browser preconnections from blocking every other local request."""
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        # Windows SO_REUSEADDR permits several listeners and can send requests to an old process.
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class RequestError(Exception):
    """User-facing error. `message` is a catalog key (with params), a Msg, or legacy text passed through."""
    def __init__(self, message, status=400, **params):
        self.msg = as_msg(message, **params)
        super().__init__(str(self.msg))
        self.status = status

    @property
    def code(self):
        return self.msg.key


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


@contextmanager
def connect():
    db = sqlite3.connect(DATA / "activity.db")
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def init_db():
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "uploads").mkdir(exist_ok=True)
    with connect() as db:
        review_tools.init(db)
        topic_settings.init_db(db)
        db.executescript('''
        CREATE TABLE IF NOT EXISTS activities (
          id TEXT PRIMARY KEY, activity_name TEXT NOT NULL, project_name TEXT NOT NULL,
          activity_date TEXT NOT NULL, notes TEXT NOT NULL, is_demo INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS records (
          id TEXT PRIMARY KEY, activity_id TEXT NOT NULL, category TEXT NOT NULL,
          title TEXT NOT NULL, fields_json TEXT NOT NULL, source_json TEXT NOT NULL,
          review_status TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS files (
          id TEXT PRIMARY KEY, activity_id TEXT NOT NULL, name TEXT NOT NULL,
          kind TEXT NOT NULL, size INTEGER NOT NULL, stored_name TEXT NOT NULL,
          status TEXT NOT NULL, warning TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS evidence_links (
          record_id TEXT NOT NULL, file_id TEXT NOT NULL,
          PRIMARY KEY(record_id, file_id));
        CREATE TABLE IF NOT EXISTS review_events (
          id INTEGER PRIMARY KEY, activity_id TEXT NOT NULL, record_id TEXT NOT NULL,
          action TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS review_decisions (
          record_id TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(record_id, kind));
        CREATE TABLE IF NOT EXISTS projects (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS project_fields (
          id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, category TEXT NOT NULL,
          key TEXT NOT NULL, label TEXT NOT NULL, field_type TEXT NOT NULL, position INTEGER NOT NULL,
          UNIQUE(project_id, key));
        CREATE TABLE IF NOT EXISTS sheet_row_decisions (
          file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, row_number INTEGER NOT NULL,
          decision TEXT NOT NULL, reason TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
          PRIMARY KEY(file_id, sheet_name, row_number));
        CREATE TABLE IF NOT EXISTS sheet_column_settings (
          file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, column_index INTEGER NOT NULL,
          setting TEXT NOT NULL, updated_at TEXT NOT NULL,
          PRIMARY KEY(file_id, sheet_name, column_index, setting));
        CREATE TABLE IF NOT EXISTS sheet_resolutions (
          file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, item_key TEXT NOT NULL,
          resolution TEXT NOT NULL, updated_at TEXT NOT NULL,
          PRIMARY KEY(file_id, sheet_name, item_key));
        CREATE TABLE IF NOT EXISTS survey_column_stats (
          file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, stats_json TEXT NOT NULL, updated_at TEXT NOT NULL,
          PRIMARY KEY(file_id, sheet_name));
        CREATE TABLE IF NOT EXISTS survey_settings (
          file_id TEXT NOT NULL, sheet_name TEXT NOT NULL, config_json TEXT NOT NULL, version INTEGER NOT NULL,
          PRIMARY KEY(file_id,sheet_name));
        ''')
        impact_workflow.init_db(db)
        impact_ai.init_db(db)
        slide_report.init_db(db)
        db.execute("""CREATE TRIGGER IF NOT EXISTS clear_import_checks AFTER DELETE ON records
                    BEGIN DELETE FROM import_checks WHERE record_id=OLD.id; END""")
        conflicts.init_db(db)
        clues.init_db(db)
        sheet_mapping.init_db(db)
        workbook_entries.init_db(db)
        events = {row[1] for row in db.execute("PRAGMA table_info(review_events)")}
        if "details_json" not in events:  # change history: what changed (before / after) and on what
            db.execute("ALTER TABLE review_events ADD COLUMN details_json TEXT NOT NULL DEFAULT '{}'")
            db.execute("ALTER TABLE review_events ADD COLUMN entity TEXT NOT NULL DEFAULT 'record'")
            db.execute("ALTER TABLE review_events ADD COLUMN label TEXT NOT NULL DEFAULT ''")
        columns = {row[1] for row in db.execute("PRAGMA table_info(activities)")}
        if "deleted_at" not in columns:  # trash: '' = active, otherwise when it was moved to the trash
            db.execute("ALTER TABLE activities ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
        db.execute("CREATE TABLE IF NOT EXISTS activity_deletions (id INTEGER PRIMARY KEY, activity_id TEXT NOT NULL, "
                   "activity_name TEXT NOT NULL, summary_json TEXT NOT NULL, deleted_at TEXT NOT NULL)")
        for column in ("organization_name", "reporting_period", "project_id", "activity_time", "location"):
            if column not in columns:
                db.execute(f"ALTER TABLE activities ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

        if "field_sources_json" not in columns:
            db.execute("ALTER TABLE activities ADD COLUMN field_sources_json TEXT NOT NULL DEFAULT '{}'")
        clues.refresh_generated_titles(db, sys.modules[__name__])
        workbook_entries.backfill(db, sys.modules[__name__])


def clean_text(value, label, limit=500, required=False):
    """label: a field key from localization.FIELD_LABELS (or already translated text)."""
    label = field_label(label) if label in localization.FIELD_LABELS else label
    if not isinstance(value, str) or len(value) > limit:
        raise RequestError("err.text_limit", label=label, limit=f"{limit:,}")
    value = value.strip()
    if required and not value:
        raise RequestError("err.required", label=label)
    return value


def activity_values(body):
    name = clean_text(body.get("activity_name", ""), "activity_name", 160, True)
    project = clean_text(body.get("project_name", ""), "project_name", 160)
    date = clean_text(body.get("activity_date", ""), "activity_date", 10)
    if date:
        try:
            dt.date.fromisoformat(date)
        except ValueError:
            raise RequestError("err.date_format")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise RequestError("err.date_format")
    return name, project, date, clean_text(body.get("notes", ""), "notes", 4000)


def project_fields(db, project_id):
    if not project_id:
        return []
    return [dict(r) for r in db.execute("SELECT category, key, label, field_type, position FROM project_fields WHERE project_id=? ORDER BY category, position, id", (project_id,))]


def activity_fields(db, activity_id):
    row = db.execute("SELECT project_id FROM activities WHERE id=?", (activity_id,)).fetchone()
    return project_fields(db, row["project_id"]) if row else []


def get_project_row(db, project_id):
    row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise RequestError("err.project_not_found", 404)
    return row


def assign_project(db, activity_id, body):
    """Link an activity to a project; a linked activity's project_name mirrors the project name."""
    if "project_id" not in body:
        return
    project_id = body["project_id"]
    if not isinstance(project_id, str) or project_id and not re.fullmatch(r"prj_[a-f0-9]+", project_id):
        raise RequestError("err.invalid_project")
    if project_id:
        project = db.execute("SELECT name FROM projects WHERE id=?", (project_id,)).fetchone()
        if not project:
            raise RequestError("err.project_not_found")
        db.execute("UPDATE activities SET project_id=?,project_name=? WHERE id=?", (project_id, project["name"], activity_id))
    else:
        db.execute("UPDATE activities SET project_id='' WHERE id=?", (activity_id,))


def project_values(body):
    return (clean_text(body.get("name", ""), "project_name", 160, True),
            clean_text(body.get("description", ""), "description", 4000))


def save_project_fields(db, project_id, items):
    """Replace the field list. Keys and types are fixed once created; record values are never touched."""
    if not isinstance(items, list) or len(items) > 40:
        raise RequestError("err.shared_fields_limit")
    existing = {f["key"]: f for f in project_fields(db, project_id)}
    seen_keys, seen_labels, rows = set(), set(), []
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            raise RequestError("err.invalid_shared_field")
        label = clean_text(item.get("label", ""), "field_label", 160, True)
        key = item.get("key")
        if key:
            if key not in existing or key in seen_keys:
                raise RequestError("err.unknown_shared_field")
            category, field_type = existing[key]["category"], existing[key]["field_type"]
        else:
            category, field_type = item.get("category"), item.get("field_type")
            if category not in CATEGORIES:
                raise RequestError("err.unknown_category")
            if field_type not in ("text", "number"):
                raise RequestError("err.field_type")
            key = "custom_" + uuid.uuid4().hex[:8]
        if (category, label.casefold()) in seen_labels:
            raise RequestError("err.duplicate_field_label", category=field_label(category), label=label)
        seen_keys.add(key)
        seen_labels.add((category, label.casefold()))
        rows.append((project_id, category, key, label, field_type, position))
    db.execute("DELETE FROM project_fields WHERE project_id=?", (project_id,))
    db.executemany("INSERT INTO project_fields(project_id,category,key,label,field_type,position) VALUES (?,?,?,?,?,?)", rows)


def activity_rows(db, project_id=None, trashed=False):
    where, params = ("WHERE a.project_id=?", (project_id,)) if project_id is not None else ("WHERE 1=1", ())
    where += " AND a.deleted_at!=''" if trashed else " AND a.deleted_at=''"
    rows = db.execute(f'''SELECT a.*, (SELECT COUNT(*) FROM records r WHERE r.activity_id=a.id) AS record_count,
      (SELECT COUNT(*) FROM records r WHERE r.activity_id=a.id AND r.review_status='pending_review') AS pending_count
      FROM activities a {where} ORDER BY updated_at DESC''', params)
    result = [dict(r) for r in rows]
    for row in result:
        detail = get_activity(db, row["id"])
        amounts = {}
        for record in detail["records"]:
            fields = record["fields"]
            amount = fields.get("financial_amount")
            if (record["category"]=="inputs" and record["review_status"]=="confirmed"
                    and record["report_actual"] and type(amount) in (int,float)):
                currency = str(fields.get("currency") or "").strip().upper()
                amounts[currency] = amounts.get(currency,0) + amount
        row.update(amounts=amounts, participant_attendances=detail["summary"]["participant_attendances"],
                   personnel_hours=detail["summary"]["personnel_hours"],confirmed_count=detail["summary"]["confirmed_count"], field_coverage=detail["summary"]["field_coverage"],
                   file_count=len(detail["files"]), attention_count=detail["summary"]["attention_count"])
        row["_detail"] = detail
    return result


def get_project(db, project_id):
    project = dict(get_project_row(db, project_id))
    project["fields"] = project_fields(db, project_id)
    rows = activity_rows(db, project_id)
    details = [row.pop("_detail") for row in rows]
    def total(key):
        values = [d["summary"][key] for d in details if d["summary"][key] is not None]
        return sum(values) if values else None
    project["activities"] = rows
    project["summary"] = {
        "activity_count": len(details),
        "record_count": total("record_count"), "confirmed_count": total("confirmed_count"), "pending_count": total("pending_count"),
        "participant_attendances": total("participant_attendances"), "personnel_hours": total("personnel_hours"),
        "recorded_participant_attendances": total("recorded_participant_attendances"), "recorded_personnel_hours": total("recorded_personnel_hours"),
        "organization_count": len({r["fields"]["organization_name"] for d in details for r in d["records"]
                                   if r["review_status"] == "confirmed" and document_report.report_actual(r) and r["fields"].get("organization_name") not in (None, "")}),
    }
    return project


# Upper limits that catch typing mistakes (an extra zero, a pasted phone number) before they reach totals and reports.
FIELD_MAX = {"personnel_count": 100_000, "participant_count": 10_000_000, "unique_participant_count": 10_000_000,
             "registration_count": 10_000_000, "response_count": 10_000_000, "session_count": 100_000,
             "working_hours": 10_000, "activity_duration_hours": 10_000, "total_person_hours": 10_000_000,
             "resource_quantity": 1_000_000_000, "output_quantity": 1_000_000_000, "financial_amount": 1_000_000_000_000}


def validate_record(body, custom_fields=()):
    if body.get("category") not in CATEGORIES:
        raise RequestError("err.unknown_category")
    title = clean_text(body.get("title", ""), "title", 180, True)
    fields = body.get("fields")
    if not isinstance(fields, dict) or not 1 <= len(fields) <= 40:
        raise RequestError("err.fields_count")
    for key, value in fields.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,59}", key):
            raise RequestError("err.field_key_format")
        if value is not None and (type(value) not in (str, int, float, bool) or isinstance(value, str) and len(value) > 10000):
            raise RequestError("err.field_value_type")
        if type(value) in (float, int):
            import math
            if not math.isfinite(value):
                raise RequestError("err.finite_number")
        if key in ("personnel_count", "participant_count", "unique_participant_count", "registration_count", "response_count", "session_count") and value is not None and (type(value) is not int or value < 0):
            raise RequestError("err.non_negative_integer", label=field_label(key))
        if key in ("working_hours", "total_person_hours", "resource_quantity", "activity_duration_hours", "financial_amount", "output_quantity") and value is not None and (type(value) not in (int, float) or value < 0):
            raise RequestError("err.non_negative_number", label=field_label(key))
        if key in FIELD_MAX and type(value) in (int, float) and value > FIELD_MAX[key]:
            raise RequestError("err.number_too_large", label=field_label(key), max=f"{FIELD_MAX[key]:,}")
        custom = next((f for f in custom_fields if f["key"] == key), None)
        if custom and custom["field_type"] == "number" and value is not None and (type(value) not in (int, float) or value < 0):
            raise RequestError("err.non_negative_number", label=custom["label"])
    if fields.get('financial_amount') is not None and not fields.get('currency'):
        raise RequestError('document_report.err.currency')
    if (fields.get('data_nature') or 'actual') not in document_report.NATURES:
        raise RequestError('document_report.err.nature')
    source = body.get("source", {"kind": "manual", "label": str(t("source.manual", "en"))})
    if not isinstance(source, dict) or len(json.dumps(source)) > 100000:
        raise RequestError("err.invalid_source")
    return title, fields, source


def unpack(row):
    d = dict(row)
    d["fields"] = json.loads(d.pop("fields_json"))
    d["source"] = json.loads(d.pop("source_json"))
    return d


def get_activity(db, activity_id):
    row = db.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
    if not row:
        raise RequestError("err.activity_not_found", 404)
    result = dict(row)
    result["field_sources"] = json.loads(result.pop("field_sources_json", "{}"))
    result["records"] = [unpack(r) for r in db.execute("SELECT * FROM records WHERE activity_id=? ORDER BY rowid", (activity_id,))]
    result["files"] = [dict(r) for r in db.execute("SELECT id, name, kind, size, status, warning, created_at FROM files WHERE activity_id=? ORDER BY rowid DESC", (activity_id,))]
    stats = {}
    for row in db.execute("SELECT s.* FROM survey_column_stats s JOIN files f ON f.id=s.file_id WHERE f.activity_id=? ORDER BY s.rowid", (activity_id,)):
        columns = json.loads(row["stats_json"])
        for item in columns:  # stored separator names are English display text; show them in the request language
            for holder in (item, item.get("list_items") if isinstance(item.get("list_items"), dict) else None):
                if holder and isinstance(holder.get("separator_name"), str):
                    holder["separator_name"] = localization.localize_text(holder["separator_name"])
        stats.setdefault(row["file_id"], []).append({"sheet_name": row["sheet_name"], "columns": columns, "updated_at": row["updated_at"]})
    sheet_mapping.attach(db, result["files"])
    for file in result["files"]:
        file["survey_stats"] = stats.get(file["id"], [])
        # files.warning holds catalog keys (or legacy text); show it in the request language.
        file["warning_items"] = localization.decode_messages(file["warning"])
        file["warning"] = " ".join(item["message"] for item in file["warning_items"])
    workbook_entries.attach(db, result)
    links = {}
    for link in db.execute("SELECT e.* FROM evidence_links e JOIN records r ON r.id=e.record_id WHERE r.activity_id=?", (activity_id,)):
        links.setdefault(link["record_id"], []).append(link["file_id"])
    history, change_log = {}, []
    for event in db.execute("SELECT * FROM review_events WHERE activity_id=? ORDER BY id DESC", (activity_id,)):
        item = dict(event)
        item["details"] = json.loads(item.pop("details_json") or "{}")
        history.setdefault(event["record_id"], []).append(item)
        if len(change_log) < 500:
            change_log.append(item)
    for record in result["records"]:
        record["evidence_ids"] = links.get(record["id"], [])
        record["history"] = history.get(record["id"], [])
    decisions = {}
    for decision in db.execute("SELECT d.* FROM review_decisions d JOIN records r ON r.id=d.record_id WHERE r.activity_id=?", (activity_id,)):
        decisions.setdefault(decision["record_id"], []).append(decision["kind"])
    for record in result["records"]:
        record["dismissed_issue_kinds"] = decisions.get(record["id"], [])
        record["source_label"] = localization.localize_text(str(record["source"].get("label") or t("source.manual", "en")))
    project = db.execute("SELECT id, name FROM projects WHERE id=?", (result["project_id"],)).fetchone() if result["project_id"] else None
    result["project"] = dict(project) if project else None
    result["change_log"] = change_log
    result["custom_fields"] = project_fields(db, result["project_id"]) if project else []
    result["field_labels"] = {f["key"]: f["label"] for f in result["custom_fields"]}
    activity = enrich_activity(impact_ai.enrich(db, impact_workflow.enrich(db, result)))
    activity["clues"] = clues.with_adoptions(db, clues.current(db, activity_id), activity_id)
    activity["document_candidates"] = document_report.candidates(activity)
    activity["conflicts"] = conflicts.compute(db, activity)
    document_report.set_eligibility(activity)
    enrich_activity(activity)
    review_tools.enrich(db, activity)
    activity["summary"]["open_conflicts"] = sum(c["open"] for c in activity["conflicts"])
    return activity


HISTORY_TEXT = 2000  # characters kept per value in the change history


def history_value(value):
    if isinstance(value, str) and len(value) > HISTORY_TEXT:
        return value[:HISTORY_TEXT] + "…"
    return value


def field_changes(before, after):
    """[{field, before, after}] for keys whose value differs (long text shortened)."""
    return [{"field": key, "before": history_value(before.get(key)), "after": history_value(after.get(key))}
            for key in dict.fromkeys([*before, *after]) if before.get(key) != after.get(key)]


def record_snapshot(row):
    record = unpack(row) if not isinstance(row, dict) else row
    return {"title": record["title"], "category": record["category"], "status": record["review_status"],
            "fields": {k: history_value(v) for k, v in record["fields"].items()}}


def record_event(db, activity_id, record_id, action, details=None, entity="record", label=""):
    """Change history (shown in the drawers and in Review › Change history). details: what changed — usually
    {"changes": [{field, before, after}]} or a snapshot of something created / deleted. label: the name at the
    time, so deleted things stay readable. The server has one shared login, so who made a change is not known."""
    if entity == "record" and action in ("edited", "batch-edit", "replaced", "evidence_updated"):
        db.execute("UPDATE impact_drafts SET version=version+1 WHERE record_id=?", (record_id,))
    if entity == "record" and not label:
        row = db.execute("SELECT title FROM records WHERE id=?", (record_id,)).fetchone()
        label = row["title"] if row else (details or {}).get("title", "")
    db.execute("INSERT INTO review_events(activity_id,record_id,action,created_at,details_json,entity,label) VALUES (?,?,?,?,?,?,?)",
               (activity_id, record_id, action, now(), json.dumps(details or {}, ensure_ascii=False), entity, label or ""))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (now(), activity_id))


def check_confirmation(db, activity_id, record_ids):
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    records_activity = get_activity(db, activity_id)
    records = {r["id"]: r for r in records_activity["records"]}
    seen = set()
    accepted = set(record_ids)
    affected = {records[i]["duplicate_group"] for i in accepted if i in records}
    for candidate in records.values():
        if candidate["id"] not in accepted and candidate["review_status"]!="confirmed":
            continue
        if candidate["category"] not in ("inputs","outputs") or not any(i["kind"]=="duplicate" for i in candidate["issues"]):
            continue
        group = candidate["duplicate_group"]
        if group in seen and group in affected:
            raise RequestError(review_tools.say("疑似重複，請先排除多餘紀錄，或在明細中選擇分開保留。",
                "Possible duplicate. Exclude the extra row or choose Keep separate in its details."),409)
        seen.add(group)
    for rid in record_ids:
        if rid not in records:
            raise RequestError("err.record_not_found",404)
        record = records[rid]
        if record['source'].get('kind') == 'attendance':
            prep = db.execute('SELECT revision,review_status FROM file_preparations WHERE file_id=?', (record['source'].get('file_id'),)).fetchone()
            if not prep or prep['review_status'] != 'confirmed' or prep['revision'] != record['source'].get('attendance_revision'):
                raise RequestError('attendance.err.stale')
        document_report.check_confirmation(record, records_activity, sys.modules[__name__])
        if record.get("citations_stale"):
            raise RequestError("err.citations_stale")
        if any(c["review_status"] != "confirmed" for c in record.get("citations", [])):
            raise RequestError("err.confirm_citations_first")
        # A record imported from an uploaded file already has that file as its evidence.
        from_file = any(f["id"] == record["source"].get("file_id") for f in records_activity["files"])
        if record["category"] == "impact" and (not record["evidence_ids"] and not from_file and not record["fields"].get("evidence_reference")):
            raise RequestError("err.impact_needs_evidence")


def duplicate_activity(db, source_id, body):
    """A new activity that starts from another one: its details and project, and optionally its Inputs (people and
    resources usually repeat between sessions), copied as pending records. Files, outputs and notes are not copied."""
    source = get_activity(db, source_id)
    values = activity_values({"activity_name": body.get("activity_name", ""), "project_name": source.get("project_name") or "",
                              "activity_date": body.get("activity_date", ""), "notes": source.get("notes") or ""})
    aid = "act_" + uuid.uuid4().hex
    db.execute("INSERT INTO activities(id,activity_name,project_name,activity_date,notes,is_demo,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
               (aid, *values, 0, now(), now()))
    save_activity_extras(db, aid, {k: source.get(k) or "" for k in ("organization_name", "reporting_period", "activity_time", "location")})
    if source.get("project"):
        assign_project(db, aid, {"project_id": source["project"]["id"]})
    copied = 0
    if body.get("copy_inputs") is True:
        for record in source["records"]:
            if record["category"] != "inputs" or record["review_status"] == "excluded":
                continue
            fields = {k: v for k, v in record["fields"].items() if k not in ("activity_date",)}
            add_record(db, aid, {"category": "inputs", "title": record["title"].replace(source["activity_name"], values[0]), "fields": fields,
                                 "source": {"kind": "manual", "label": str(t("activity.copied_from", name=source["activity_name"])),
                                            "copied_from": {"activity_id": source_id, "record_id": record["id"]}}})
            copied += 1
    record_event(db, aid, aid, "activity_duplicated", {"from": source["activity_name"], "records": copied}, entity="activity", label=values[0])
    return get_activity(db, aid)


def save_activity_extras(db, activity_id, body):
    for key in ("organization_name", "reporting_period", "activity_time", "location"):
        if key in body:
            value = clean_text(body[key], key, 160)
            db.execute(f"UPDATE activities SET {key}=? WHERE id=?", (value, activity_id))


def calculate_person_hours(category, fields, changed):
    if category == "inputs" and any(key in changed for key in ("personnel_count", "working_hours")):
        people, hours = fields.get("personnel_count"), fields.get("working_hours")
        fields["total_person_hours"] = people * hours if type(people) in (int, float) and type(hours) in (int, float) else None
    return fields


def add_record(db, activity_id, body, status="pending_review"):
    custom_fields = activity_fields(db, activity_id)
    title, fields, source = validate_record(body, custom_fields)
    if source.get("kind") == "manual":
        fields = calculate_person_hours(body["category"], fields, fields)
        validate_record({**body, "fields": fields}, custom_fields)
    file_id = source.get("file_id")
    if file_id and not db.execute("SELECT 1 FROM files WHERE id=? AND activity_id=?", (file_id, activity_id)).fetchone():
        raise RequestError("err.source_file_not_in_activity")
    record_id = "rec_" + uuid.uuid4().hex
    db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,?,?)", (record_id, activity_id, body["category"], title, json.dumps(fields, ensure_ascii=False), json.dumps(source, ensure_ascii=False), status, now()))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (now(), activity_id))
    record_event(db, activity_id, record_id, "created" if source.get("kind") == "manual" else "imported",
                 {"after": {"title": title, "fields": {k: history_value(v) for k, v in fields.items()}}}, label=title)
    return record_id


def validate_record_selection(db, activity_id, body):
    record_ids = body.get("record_ids")
    if not isinstance(record_ids, list) or not 1 <= len(record_ids) <= 500:
        raise RequestError("err.select_records")
    if any(not isinstance(rid, str) or not re.fullmatch(r"rec_[a-f0-9]+", rid) for rid in record_ids) or len(set(record_ids)) != len(record_ids):
        raise RequestError("err.invalid_record_selection")
    placeholders = ",".join("?" for _ in record_ids)
    owned = db.execute(f"SELECT COUNT(*) FROM records WHERE activity_id=? AND id IN ({placeholders})", (activity_id, *record_ids)).fetchone()[0]
    if owned != len(record_ids):
        raise RequestError("err.records_not_in_activity")
    return record_ids, placeholders


def review_state(db, file_id):
    """Stored workbook-review decisions for one file (no cell values are ever stored)."""
    state = sheet_review.empty_state()
    for row in db.execute("SELECT * FROM sheet_row_decisions WHERE file_id=?", (file_id,)):
        state["decisions"].setdefault(row["sheet_name"], {})[row["row_number"]] = {
            "decision": row["decision"], "reason": row["reason"], "note": row["note"], "updated_at": row["updated_at"]}
    for row in db.execute("SELECT * FROM sheet_column_settings WHERE file_id=?", (file_id,)):
        state["columns"].setdefault(row["sheet_name"], {}).setdefault(row["column_index"], set()).add(row["setting"])
    for row in db.execute("SELECT * FROM sheet_resolutions WHERE file_id=?", (file_id,)):
        state["resolutions"].setdefault(row["sheet_name"], {})[row["item_key"]] = row["resolution"]
    return state


def xlsx_file(db, file_id, label="label.this_view"):
    file = db.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
    if not file:
        raise RequestError("err.file_not_found", 404)
    if not file["stored_name"].endswith(".xlsx"):
        raise RequestError("err.xlsx_only", label=t(label))
    return file


def workbook_review(db, file):
    """Sheets read live from the original, review analysis and stored decisions."""
    path = DATA / "uploads" / file["stored_name"]
    try:
        sheets = a_excel_report._read_sheets(path)
        fills = sheet_review.read_fills(path)
    except Exception:
        raise RequestError("err.workbook_unreadable")
    state = review_state(db, file["id"])
    return sheets, fills, state, sheet_review.analyze(sheets, fills, state)


def masked_sheet(sheets, analysis, name):
    info = analysis["sheets"][name]
    return sheet_review.mask_rows(sheets[name], info["header_row"], set(info["anonymized"]))


def preview_payload(db, file):
    sheets, fills, state, analysis = workbook_review(db, file)
    try:
        display_sheets = a_excel_report._read_sheets(DATA / "uploads" / file["stored_name"], display_dates=True)
    except Exception:
        raise RequestError("err.workbook_unreadable")
    references = {(r["source"].get("sheet_name"), r["source"].get("row_number")) for r in get_activity(db, file["activity_id"])["records"] if r["source"].get("file_id") == file["id"]}
    result = []
    for name, rows in sheets.items():
        info = analysis["sheets"][name]
        masked = dict(masked_sheet(sheets, analysis, name))
        display = dict(sheet_review.mask_rows(display_sheets.get(name, []), info["header_row"], set(info["anonymized"])))
        max_column = max((c for _, values in rows for c in values), default=-1)
        max_column = max([max_column] + [c for cells in fills.get(name, {}).values() for c in cells])
        result.append({
            "name": name, "max_row": max([n for n, _ in rows] + list(fills.get(name, {})) + [0]), "max_column": max_column,
            "fills": {number: cells for number, cells in fills.get(name, {}).items()},
            "decisions": state["decisions"].get(name, {}), **info,
            "rows": [{"row_number": number, "values": masked[number], "display_values": display.get(number, masked[number]),
                      "mapped": (name, number) in references} for number, _ in rows],
        })
    return {"file_id": file["id"], "file_name": file["name"], "sheets": result, "checklist": analysis["checklist"],
            "reasons": list(sheet_review.EXCLUDE_REASONS),
            "reason_labels": {reason: localization.reason_label(reason) for reason in sheet_review.EXCLUDE_REASONS}}


def delete_activity(db, activity):
    """Permanent delete of a trashed activity: originals, records, preparations, drafts, clues, slide edits,
    conflict decisions, AI run logs and its change history. One line stays in activity_deletions."""
    aid = activity["id"]
    summary = {"records": len(activity["records"]), "files": [f["name"] for f in activity["files"]],
               "project": (activity.get("project") or {}).get("name") or activity.get("project_name") or "",
               "trashed_at": activity.get("deleted_at")}
    for file in [dict(r) for r in db.execute("SELECT * FROM files WHERE activity_id=?", (aid,))]:
        delete_file(db, file)
    ids = [r["id"] for r in db.execute("SELECT id FROM records WHERE activity_id=?", (aid,))]
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ",".join("?" for _ in chunk)
        for table in ("evidence_links", "review_decisions", "impact_drafts", "impact_ai_drafts"):
            db.execute(f"DELETE FROM {table} WHERE record_id IN ({marks})", chunk)
    for table in ("records", "review_events", "impact_ai_runs", "slide_edits", "conflict_decisions", "conflict_overrides", "clues", "import_audit_runs", "service_usage", "evidence_sets", "import_checks"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            db.execute(f"DELETE FROM {table} WHERE activity_id=?", (aid,))
    db.execute("DELETE FROM topic_settings WHERE scope='activity' AND owner=?", (aid,))
    db.execute("DELETE FROM activities WHERE id=?", (aid,))
    db.execute("INSERT INTO activity_deletions(activity_id,activity_name,summary_json,deleted_at) VALUES (?,?,?,?)",
               (aid, activity["activity_name"], json.dumps(summary, ensure_ascii=False), now()))


def file_deletion_impact(db, file):
    """What deleting one evidence file removes or changes. Counts only; no cell values."""
    activity = get_activity(db, file["activity_id"])
    imported = [r for r in activity["records"] if r["source"].get("file_id") == file["id"]]
    imported_ids = {r["id"] for r in imported}
    by_category = {}
    for record in imported:
        by_category[record["category"]] = by_category.get(record["category"], 0) + 1
    linked = [r for r in activity["records"] if file["id"] in r["evidence_ids"] and r["id"] not in imported_ids]
    drafts = [{"id": r["id"], "title": r["title"]} for r in activity["records"]
              if r["id"] not in imported_ids and any(c.get("file_id") == file["id"] for c in r.get("citations", []))]
    count = lambda table: db.execute(f"SELECT COUNT(*) FROM {table} WHERE file_id=?", (file["id"],)).fetchone()[0]
    prepared = next((f["preparation"] for f in activity["files"] if f["id"] == file["id"]), None)
    return {"file_id": file["id"], "file_name": file["name"], "records": len(imported), "records_by_category": by_category,
            "evidence_links": db.execute("SELECT COUNT(*) FROM evidence_links WHERE file_id=?", (file["id"],)).fetchone()[0],
            "linked_records": [{"id": r["id"], "title": r["title"]} for r in linked],
            "row_decisions": count("sheet_row_decisions"), "column_settings": count("sheet_column_settings"),
            "resolutions": count("sheet_resolutions"), "survey_statistics": count("survey_column_stats"),
            "preparation": {"review_status": prepared["review_status"], "revision": prepared["revision"]} if prepared else None,
            "impact_drafts": drafts}


def delete_file(db, file):
    """Hard delete: original, file row, preparation, imported records and workbook-review state.

    Impact drafts that cited the file keep their citation snapshots; their sources disappear, so they become
    stale and are returned to pending review (confirmation stays blocked until the citations are reviewed)."""
    fid, aid = file["id"], file["activity_id"]
    # Clean up legacy check snapshots if this database previously used import checks.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_audit_runs'").fetchone():
        db.execute('DELETE FROM import_audit_runs WHERE activity_id=?', (aid,))
    imported = [r["id"] for r in db.execute("SELECT id, source_json FROM records WHERE activity_id=?", (aid,))
                if json.loads(r["source_json"]).get("file_id") == fid]
    snapshots = {r["id"]: record_snapshot(r) for r in db.execute("SELECT * FROM records WHERE activity_id=?", (aid,)) if r["id"] in set(imported)}
    for start in range(0, len(imported), 500):
        chunk = imported[start:start + 500]
        marks = ",".join("?" for _ in chunk)
        for table, column in (("records", "id"), ("evidence_links", "record_id"), ("review_decisions", "record_id"),
                              ("impact_drafts", "record_id")):
            db.execute(f"DELETE FROM {table} WHERE {column} IN ({marks})", chunk)
    for rid in imported:
        record_event(db, aid, rid, "deleted", {"before": snapshots.get(rid), "reason": "file_deleted", "file": file["name"]},
                     label=(snapshots.get(rid) or {}).get("title", ""))
    linked = [row["record_id"] for row in db.execute("SELECT record_id FROM evidence_links WHERE file_id=?", (fid,))]
    db.execute("DELETE FROM evidence_links WHERE file_id=?", (fid,))
    for rid in linked:
        # Same effect as editing the record's evidence links: back to review, draft version advances.
        db.execute("UPDATE records SET review_status='pending_review',updated_at=? WHERE id=?", (now(), rid))
        record_event(db, aid, rid, "evidence_updated", {"removed_files": [file["name"]]})
    for table in ("sheet_row_decisions", "sheet_column_settings", "sheet_resolutions", "survey_column_stats", "survey_settings", "file_preparations", "file_preparation_modes", "workbook_entries", "workbook_sources"):
        db.execute(f"DELETE FROM {table} WHERE file_id=?", (fid,))
    db.execute("DELETE FROM files WHERE id=?", (fid,))
    record_event(db, aid, fid, "file_deleted", {"records_deleted": len(imported)}, entity="file", label=file["name"])
    for record in get_activity(db, aid)["records"]:
        if record.get("citations_stale"):
            db.execute("UPDATE records SET review_status='pending_review' WHERE id=? AND review_status='confirmed'", (record["id"],))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (now(), aid))
    db.commit()  # remove the original only after the database no longer references it
    stored = (DATA / "uploads" / file["stored_name"]).resolve()
    if stored.parent == (DATA / "uploads").resolve():
        stored.unlink(missing_ok=True)


def demo_activity(db):
    existing = db.execute("SELECT id FROM activities WHERE is_demo=1 LIMIT 1").fetchone()
    if existing:
        return get_activity(db, existing["id"])
    aid = "act_" + uuid.uuid4().hex
    db.execute("INSERT INTO activities(id,activity_name,project_name,activity_date,notes,is_demo,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)", (aid, "Film & Storytelling Workshop", "Youth Learning · Sample project", "", "Synthetic sample for interface testing. Not based on the supplied workbook.", 1, now(), now()))
    examples = [
        ("stakeholders", "Students & teaching team", {"participant_group": "High school students", "organization_name": "Sample High School", "personnel_role": "Facilitator"}),
        ("inputs", "Workshop preparation", {"personnel_type": "internal", "personnel_role": "Facilitator", "contribution_stage": "before", "personnel_count": 2, "working_hours": 3, "total_person_hours": 6}),
        ("inputs", "Learning materials", {"resource_item": "Discussion worksheets", "resource_quantity": 20, "resource_unit": "copies"}),
        ("outputs", "Student participation", {"participant_group": "High school students", "participant_count": 20, "activity_duration_hours": 2}),
        ("observations", "Example observation", {"content_description": "This is a synthetic example of a photo description. No real photo has been analyzed."})
    ]
    for cat, title, fields in examples:
        add_record(db, aid, {"category": cat, "title": title, "fields": fields, "source": {"kind": "demo", "label": str(t("source.sample", "en"))}}, "pending_review" if cat == "observations" else "confirmed")
    return get_activity(db, aid)


def dispatch(method, path, body, query=None):
    if path == '/api/attendance/read-names' and method == 'POST':
        import attendance
        return attendance.read_names(body, sys.modules[__name__])
    settings_match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/topic-settings", path)
    if settings_match:
        return topic_settings.dispatch(sys.modules[__name__], method, settings_match[1], body, impact_ai.BUILTIN_TOPICS)
    extra = review_tools.dispatch(sys.modules[__name__],method,path,body)
    if extra is not None:
        return extra
    query = query or {}
    sheet_request = re.match(r'/api/files/(file_[a-f0-9]+)/', path)
    if sheet_request and method == 'POST' and isinstance(body.get('sheet_name'), str) and '/worksheets/' not in path:
        with connect() as db:
            workbook_entries.require_active(db, sheet_request[1], body['sheet_name'], sys.modules[__name__])
    # AI drafting routes open their own connections so no write transaction is held during a model call.
    ai_result = impact_ai.dispatch(method, path, body, sys.modules[__name__])
    if ai_result is not None:
        return ai_result
    note_result = notes.dispatch(method, path, body, sys.modules[__name__])
    if note_result is not None:
        return note_result
    clue_result = clues.dispatch(method, path, body, sys.modules[__name__])
    if clue_result is not None:
        return clue_result
    mapping_result = sheet_mapping.dispatch(method, path, body, sys.modules[__name__])
    if mapping_result is not None:
        return mapping_result
    with connect() as db:
        workbook_result = workbook_entries.dispatch(db, method, path, body, sys.modules[__name__])
        if workbook_result is not None:
            return workbook_result
        workflow_result = impact_workflow.dispatch(db, method, path, body, sys.modules[__name__])
        if workflow_result is not None:
            return workflow_result
        conflict_result = conflicts.dispatch(db, method, path, body, sys.modules[__name__])
        if conflict_result is not None:
            return conflict_result
        usage_result = survey_usage.dispatch(db, method, path, body, sys.modules[__name__])
        if usage_result is not None:
            return usage_result
        slide_result = slide_report.dispatch(db, method, path, body, query, sys.modules[__name__])
        if slide_result is not None:
            return slide_result
        export_result = office_export.dispatch(db, method, path, query, sys.modules[__name__])
        if export_result is not None:
            return export_result
        if path == "/api/activities" and method == "GET" and query.get("trash"):
            rows = activity_rows(db, trashed=True)
            for row in rows:
                row.pop("_detail")
            deletions = [{**dict(r), "summary": json.loads(r["summary_json"])} for r in db.execute("SELECT * FROM activity_deletions ORDER BY id DESC LIMIT 100")]
            return {"activities": rows, "deletions": deletions}
        if path == "/api/activities" and method == "GET":
            rows = activity_rows(db, query.get("project_id"))
            for row in rows:
                project = row.pop("_detail")["project"]
                row["project"] = project
            return rows
        if path == "/api/activities" and method == "POST":
            aid = "act_" + uuid.uuid4().hex
            db.execute("INSERT INTO activities(id,activity_name,project_name,activity_date,notes,is_demo,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)", (aid, *activity_values(body), 0, now(), now()))
            save_activity_extras(db, aid, body)
            assign_project(db, aid, body)
            return get_activity(db, aid)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/duplicate", path)
        if match and method == "POST":
            return duplicate_activity(db, match[1], body)
        if path == "/api/projects" and method == "GET":
            return [dict(r) for r in db.execute('''SELECT p.*,
              (SELECT COUNT(*) FROM activities a WHERE a.project_id=p.id) AS activity_count,
              (SELECT COUNT(*) FROM records r JOIN activities a ON a.id=r.activity_id WHERE a.project_id=p.id) AS record_count,
              (SELECT COUNT(*) FROM records r JOIN activities a ON a.id=r.activity_id WHERE a.project_id=p.id AND r.review_status='pending_review') AS pending_count,
              (SELECT COUNT(*) FROM project_fields f WHERE f.project_id=p.id) AS field_count,
              MAX(p.updated_at, COALESCE((SELECT MAX(a.updated_at) FROM activities a WHERE a.project_id=p.id), '')) AS last_activity_at
              FROM projects p ORDER BY last_activity_at DESC''')]
        if path == "/api/projects" and method == "POST":
            pid = "prj_" + uuid.uuid4().hex
            db.execute("INSERT INTO projects VALUES (?,?,?,?,?)", (pid, *project_values(body), now(), now()))
            if "fields" in body:
                save_project_fields(db, pid, body["fields"])
            return get_project(db, pid)
        match = re.fullmatch(r"/api/projects/(prj_[a-f0-9]+)(?:/(delete|export))?", path)
        if match:
            pid, action = match.groups()
            get_project_row(db, pid)
            if not action and method == "GET":
                return get_project(db, pid)
            if not action and method == "PATCH":
                name, description = project_values(body)
                db.execute("UPDATE projects SET name=?,description=?,updated_at=? WHERE id=?", (name, description, now(), pid))
                db.execute("UPDATE activities SET project_name=? WHERE project_id=?", (name, pid))
                if "fields" in body:
                    save_project_fields(db, pid, body["fields"])
                return get_project(db, pid)
            if action == "delete" and method == "POST":
                if db.execute("SELECT 1 FROM activities WHERE project_id=? LIMIT 1", (pid,)).fetchone():
                    raise RequestError("err.project_has_activities")
                db.execute("DELETE FROM project_fields WHERE project_id=?", (pid,))
                db.execute("DELETE FROM topic_settings WHERE scope='project' AND owner=?", (pid,))
                db.execute("DELETE FROM projects WHERE id=?", (pid,))
                return {"deleted": pid}
            if action == "export" and method == "GET":
                project = get_project(db, pid)
                project["activities"] = [get_activity(db, a["id"]) for a in project["activities"]]
                return (json.dumps(project, ensure_ascii=False, indent=2).encode(), "application/json", [("Content-Disposition", 'attachment; filename="project.json"')])
        if path == "/api/demo" and method == "POST":
            return demo_activity(db)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/replace", path)
        if match and method == "POST":
            get_activity(db, match[1])
            return find_replace.run(db, match[1], body, sys.modules[__name__])
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/(confirm|reopen|delete-records|exclude|batch-edit)", path)
        if match and method == "POST":
            aid, action = match.groups()
            get_activity(db, aid)
            record_ids, placeholders = validate_record_selection(db, aid, body)
            timestamp = now()
            before = {r["id"]: record_snapshot(r) for r in db.execute(f"SELECT * FROM records WHERE activity_id=? AND id IN ({placeholders})", (aid, *record_ids))}
            if action == "confirm":
                check_confirmation(db, aid, record_ids)
                db.execute(f"UPDATE records SET review_status='confirmed',updated_at=? WHERE activity_id=? AND id IN ({placeholders})", (timestamp, aid, *record_ids))
            elif action == "reopen":
                db.execute(f"UPDATE records SET review_status='pending_review',updated_at=? WHERE activity_id=? AND id IN ({placeholders})", (timestamp, aid, *record_ids))
            elif action == "exclude":
                db.execute(f"UPDATE records SET review_status='excluded',updated_at=? WHERE activity_id=? AND id IN ({placeholders})", (timestamp, aid, *record_ids))
            elif action == "batch-edit":
                changes = body.get("fields")
                if not isinstance(changes, dict) or not changes:
                    raise RequestError("err.batch_fields")
                custom_fields = activity_fields(db, aid)
                for row in db.execute(f"SELECT * FROM records WHERE activity_id=? AND id IN ({placeholders})", (aid, *record_ids)).fetchall():
                    record = unpack(row)
                    fields = calculate_person_hours(record["category"], {**record["fields"], **changes}, changes)
                    _, fields, _ = validate_record({**record, "fields": fields}, custom_fields)
                    db.execute("UPDATE records SET fields_json=?,review_status='pending_review',updated_at=? WHERE id=?", (json.dumps(fields, ensure_ascii=False), timestamp, row["id"]))
                    db.execute("DELETE FROM review_decisions WHERE record_id=?", (row["id"],))
            else:
                db.execute(f"DELETE FROM records WHERE activity_id=? AND id IN ({placeholders})", (aid, *record_ids))
                db.execute(f"DELETE FROM evidence_links WHERE record_id IN ({placeholders})", record_ids)
                db.execute(f"DELETE FROM review_decisions WHERE record_id IN ({placeholders})", record_ids)
            after = {r["id"]: record_snapshot(r) for r in db.execute(f"SELECT * FROM records WHERE activity_id=? AND id IN ({placeholders})", (aid, *record_ids))}
            for rid in record_ids:
                old, new = before.get(rid) or {}, after.get(rid)
                if new is None:
                    details = {"before": old}
                elif action == "batch-edit":
                    details = {"changes": field_changes(old.get("fields", {}), new["fields"])}
                else:
                    details = {"changes": field_changes({"status": old.get("status")}, {"status": new["status"]})}
                record_event(db, aid, rid, action, details, label=old.get("title", ""))
            db.execute("UPDATE activities SET updated_at=? WHERE id=?", (timestamp, aid))
            return get_activity(db, aid)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/(trash|restore)", path)
        if match and method == "POST":
            aid, action = match.groups()
            activity = get_activity(db, aid)
            db.execute("UPDATE activities SET deleted_at=? WHERE id=?", (now() if action == "trash" else "", aid))
            record_event(db, aid, aid, "activity_" + ("trashed" if action == "trash" else "restored"),
                         {"records": len(activity["records"]), "files": len(activity["files"])}, entity="activity", label=activity["activity_name"])
            return get_activity(db, aid)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)", path)
        if match and method == "DELETE":
            activity = get_activity(db, match[1])
            if not activity.get("deleted_at"):
                raise RequestError("err.activity_not_in_trash")
            delete_activity(db, activity)
            return {"deleted": activity["id"]}
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)(?:/(records|files|report|export))?", path)
        if match:
            aid, action = match.groups()
            activity = get_activity(db, aid)
            if not action and method == "GET":
                return activity
            if not action and method == "PATCH":
                keys = ("activity_name", "project_name", "activity_date", "notes", "organization_name", "reporting_period", "project_id", "activity_time", "location")
                before = {k: activity.get(k) for k in keys}
                db.execute("UPDATE activities SET activity_name=?,project_name=?,activity_date=?,notes=?,updated_at=? WHERE id=?", (*activity_values(body), now(), aid))
                save_activity_extras(db, aid, body)
                if "project_id" in body:
                    assign_project(db, aid, body)
                elif activity["project_id"]:
                    assign_project(db, aid, {"project_id": activity["project_id"]})
                row = dict(db.execute("SELECT * FROM activities WHERE id=?", (aid,)).fetchone())
                changes = field_changes(before, {k: row.get(k) for k in keys})
                if changes:
                    sources = json.loads(row["field_sources_json"])
                    sources = {k: v for k, v in sources.items() if row.get(k) == v.get("value")}
                    db.execute("UPDATE activities SET field_sources_json=? WHERE id=?", (json.dumps(sources, ensure_ascii=False), aid))
                    record_event(db, aid, aid, "activity_edited", {"changes": changes}, entity="activity", label=row["activity_name"])
                return get_activity(db, aid)
            if action == "records" and method == "POST":
                add_record(db, aid, body)
                return get_activity(db, aid)
            if action == "files" and method == "POST":
                name = clean_text(body.get("name", ""), "file_name", 200, True)
                if "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
                    raise RequestError("err.invalid_file_name")
                ext = Path(name).suffix.lower()
                if ext not in ALLOWED:
                    raise RequestError("err.unsupported_format")
                purpose = body.get("purpose")
                if purpose is not None:
                    impact_workflow.validate_purpose(purpose, ext, sys.modules[__name__])
                try:
                    content = base64.b64decode(body.get("content", ""), validate=True)
                except (ValueError, TypeError):
                    raise RequestError("err.invalid_encoding")
                if not content or len(content) > MAX_FILE:
                    raise RequestError("err.file_size")
                file_type = body.get("file_type", "auto")
                if file_type not in ("auto", "questionnaire"):
                    raise RequestError("err.unknown_file_type")
                if file_type == "questionnaire" and ext != ".xlsx":
                    raise RequestError("err.questionnaire_xlsx")
                if purpose == "survey" and ext == ".xlsx":
                    # Questionnaire workbooks use the questionnaire setup flow, not an empty manual preparation.
                    file_type = "questionnaire"
                if ext in ('.xlsx', '.csv'):
                    if not db.in_transaction:
                        db.execute('BEGIN IMMEDIATE')
                    repeated = workbook_entries.duplicate(db, sys.modules[__name__], aid, content, ext)
                    if repeated is not None:
                        return repeated
                else:
                    # The same photo, sign-in sheet or document uploaded again is not saved twice (it could be counted twice).
                    digest = hashlib.sha256(content).hexdigest()
                    for same in db.execute("SELECT * FROM files WHERE activity_id=? AND size=? ORDER BY rowid", (aid, len(content))).fetchall():
                        path = DATA / "uploads" / same["stored_name"]
                        if path.suffix.lower() == ext and path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                            result = get_activity(db, aid)
                            result["upload_result"] = {"file_id": same["id"], "duplicate": True, "restored_sheets": []}
                            return result
                fid = "file_" + uuid.uuid4().hex
                stored = fid + ext
                target = DATA / "uploads" / stored
                target.write_bytes(content)
                db.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?)", (fid, aid, name, ALLOWED[ext], len(content), stored, "processing", "", now()))
                file_row = db.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
                workbook_entries.register(db, sys.modules[__name__], file_row, questionnaire=file_type == 'questionnaire')
                record_event(db, aid, fid, "file_uploaded", {"size": len(content), "purpose": purpose}, entity="file", label=name)
                if purpose is not None and not (purpose == "survey" and file_type == "questionnaire"):
                    impact_workflow.create_preparation(db, fid, purpose, now())
                if file_type == "questionnaire":
                    # Nothing is imported until a person confirms the question types.
                    db.execute("UPDATE files SET status='needs_setup',warning=? WHERE id=?", (localization.encode_messages([t("file.questionnaire_saved")]), fid))
                    return get_activity(db, aid)
                try:
                    handler = a_excel_report.parse_excel if ALLOWED[ext] == "excel" else c_media.extract_media
                    if ALLOWED[ext] == "document":
                        handler = lambda *_: {"records": [], "warnings": [t("file.document_saved")]}
                    if purpose == "excel":
                        handler = a_excel_report.parse_excel  # .xlsx or a .csv data table
                    if purpose is not None and purpose != "excel":
                        handler = lambda *_: {"records": [], "warnings": [
                            t("file.processing_pending") if purpose != "evidence" else t("file.evidence_saved")]}
                    result = handler(target, {
                        "activity_id": aid,
                        "file_id": fid,
                        "file_name": name,
                        "custom_fields": activity["custom_fields"],
                        **({"sheet_memory": sheet_mapping.load_memory(db), "activity_name": activity["activity_name"]} if handler is a_excel_report.parse_excel else {}),
                    })
                    if not isinstance(result, dict) or not isinstance(result.get("records"), list) or not isinstance(result.get("warnings"), list):
                        raise ValueError("Adapter must return records and warnings arrays")
                    # Savepoint prevents partially imported batches if an adapter returns invalid records.
                    db.execute("SAVEPOINT imported_records")
                    for r in result["records"]:
                        if not isinstance(r.get("source"), dict) or r["source"].get("file_id") != fid:
                            raise ValueError("Each extracted record must reference the uploaded file_id")
                        add_record(db, aid, r)
                    db.execute("RELEASE imported_records")
                    # Stored language-neutral (catalog keys + params); translated when read.
                    warning = localization.encode_messages(result["warnings"])
                    sheet_mapping.record_upload(db, fid, result, now(), ai_consent=body.get("ai_assist") is True)
                    workbook_entries.mark_surveys(db, fid, result.get('survey_sheets', []))
                    if purpose == 'excel' and ext in ('.xlsx','.csv'):
                        sheet_mapping.recognize_workflows(db,fid,a_excel_report.read_sheets(target),now())
                    tabular = ALLOWED[ext] == "excel" or purpose == "excel"
                    status = ("needs_review" if result["records"] else "saved" if not tabular and ALLOWED[ext] == "document"
                              else "needs_setup" if result.get("survey_sheets") else "needs_mapping" if result.get("unrecognized_sheets")
                              else "no_records" if tabular else "awaiting_adapter")
                    if purpose is not None and purpose != "excel":
                        status = "saved"
                except Exception:
                    if db.in_transaction:
                        try:
                            db.execute("ROLLBACK TO imported_records")
                            db.execute("RELEASE imported_records")
                        except sqlite3.OperationalError:
                            pass
                    status, warning = "error", localization.encode_messages([t("file.processing_failed")])
                db.execute("UPDATE files SET status=?,warning=? WHERE id=?", (status, warning, fid))
                return get_activity(db, aid)
            if action == "report" and method == "GET":
                return (a_excel_report.render_report(activity, activity["records"]).encode(), "text/html; charset=utf-8",
                        [("Content-Language", localization.html_lang())])
            if action == "export" and method == "GET":
                return (json.dumps(activity, ensure_ascii=False, indent=2).encode(), "application/json", [("Content-Disposition", 'attachment; filename="activity.json"')])
        match = re.fullmatch(r"/api/records/(rec_[a-f0-9]+)(?:/(confirm|reopen|evidence|keep-separate))?", path)
        if match:
            rid, action = match.groups()
            row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
            if not row:
                raise RequestError("err.record_not_found", 404)
            if action == "confirm" and method == "POST":
                check_confirmation(db, row["activity_id"], [rid])
                db.execute("UPDATE records SET review_status='confirmed',updated_at=? WHERE id=?", (now(), rid))
                record_event(db, row["activity_id"], rid, "confirmed", {"changes": [{"field": "status", "before": row["review_status"], "after": "confirmed"}]})
                return get_activity(db, row["activity_id"])
            if action == "reopen" and method == "POST":
                db.execute("UPDATE records SET review_status='pending_review',updated_at=? WHERE id=?", (now(), rid))
                record_event(db, row["activity_id"], rid, "returned_to_review", {"changes": [{"field": "status", "before": row["review_status"], "after": "pending_review"}]})
                return get_activity(db, row["activity_id"])
            if action == "evidence" and method == "POST":
                file_ids = body.get("file_ids")
                if not isinstance(file_ids, list) or len(file_ids) > 100 or any(not isinstance(fid, str) for fid in file_ids) or len(file_ids) != len(set(file_ids)):
                    raise RequestError("err.file_ids")
                for fid in file_ids:
                    if not db.execute("SELECT 1 FROM files WHERE id=? AND activity_id=?", (fid, row["activity_id"])).fetchone():
                        raise RequestError("err.evidence_not_in_activity")
                names = {f["id"]: f["name"] for f in db.execute("SELECT id, name FROM files WHERE activity_id=?", (row["activity_id"],))}
                linked = [r["file_id"] for r in db.execute("SELECT file_id FROM evidence_links WHERE record_id=?", (rid,))]
                db.execute("DELETE FROM evidence_links WHERE record_id=?", (rid,))
                db.executemany("INSERT INTO evidence_links VALUES (?,?)", [(rid, fid) for fid in file_ids])
                db.execute("UPDATE records SET review_status='pending_review',updated_at=? WHERE id=?", (now(), rid))
                record_event(db, row["activity_id"], rid, "evidence_updated", {"changes": [{"field": "evidence", "before": [names.get(f, f) for f in linked], "after": [names.get(f, f) for f in file_ids]}]})
                return get_activity(db, row["activity_id"])
            if action == "keep-separate" and method == "POST":
                db.execute("INSERT OR IGNORE INTO review_decisions VALUES (?, 'duplicate')", (rid,))
                record_event(db, row["activity_id"], rid, "kept_separate")
                return get_activity(db, row["activity_id"])
            if not action and method == "DELETE":
                # A draft merged into a final impact stays for traceability; delete the final first.
                if row["review_status"] == "integrated":
                    raise RequestError("err.record_integrated")
                db.execute("DELETE FROM records WHERE id=?", (rid,))
                for table in ("impact_drafts", "impact_ai_drafts"):
                    db.execute(f"DELETE FROM {table} WHERE record_id=?", (rid,))
                db.execute("DELETE FROM evidence_links WHERE record_id=?", (rid,))
                db.execute("DELETE FROM review_decisions WHERE record_id=?", (rid,))
                record_event(db, row["activity_id"], rid, "deleted", {"before": record_snapshot(row)}, label=row["title"])
                return get_activity(db, row["activity_id"])
            if not action and method == "PATCH":
                original = unpack(row)
                if isinstance(body.get("fields"), dict):
                    changed = {key: value for key, value in body["fields"].items() if value != original["fields"].get(key)}
                    body = {**body, "fields": calculate_person_hours(original["category"], dict(body["fields"]), changed)}
                title, fields, source = validate_record({**original, **body, "source": original["source"], "category": original["category"]}, activity_fields(db, row["activity_id"]))
                db.execute("UPDATE records SET title=?,fields_json=?,review_status='pending_review',updated_at=? WHERE id=?", (title, json.dumps(fields, ensure_ascii=False), now(), rid))
                db.execute("DELETE FROM review_decisions WHERE record_id=?", (rid,))
                record_event(db, row["activity_id"], rid, "edited", {"changes": field_changes({"title": original["title"], **original["fields"]}, {"title": title, **fields})}, label=title)
                return get_activity(db, row["activity_id"])
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/(rows|columns|resolutions)", path)
        if match and method == "POST":
            file = xlsx_file(db, match[1], "label.workbook_review")
            sheets, _, _, analysis = workbook_review(db, file)
            sheet_name = body.get("sheet_name")
            if not isinstance(sheet_name, str) or (sheet_name not in sheets and not (match[2] == "resolutions" and sheet_name == "")):
                raise RequestError("err.choose_worksheet")
            if match[2] == "rows":
                numbers, action = body.get("row_numbers"), body.get("action")
                existing = {n for n, _ in sheets[sheet_name]}
                if not isinstance(numbers, list) or not 1 <= len(numbers) <= 5000 or any(type(n) is not int or n not in existing for n in numbers):
                    raise RequestError("err.choose_rows")
                if action == "restore":
                    db.executemany("DELETE FROM sheet_row_decisions WHERE file_id=? AND sheet_name=? AND row_number=?", [(file["id"], sheet_name, n) for n in numbers])
                elif action == "exclude":
                    reason = body.get("reason")
                    if reason not in sheet_review.EXCLUDE_REASONS:
                        raise RequestError("err.exclude_reason")
                    note = clean_text(body.get("note", ""), "note", 500)
                    db.executemany("INSERT OR REPLACE INTO sheet_row_decisions VALUES (?,?,?,?,?,?,?)", [(file["id"], sheet_name, n, "excluded", reason, note, now()) for n in numbers])
                else:
                    raise RequestError("err.unknown_row_action")
            elif match[2] == "columns":
                column, setting, value = body.get("column"), body.get("setting"), body.get("value")
                if type(column) is not int or column < 0 or column > 16383 or setting not in sheet_review.COLUMN_SETTINGS or type(value) is not bool:
                    raise RequestError("err.invalid_column_setting")
                if value:
                    db.execute("INSERT OR REPLACE INTO sheet_column_settings VALUES (?,?,?,?,?)", (file["id"], sheet_name, column, setting, now()))
                else:
                    db.execute("DELETE FROM sheet_column_settings WHERE file_id=? AND sheet_name=? AND column_index=? AND setting=?", (file["id"], sheet_name, column, setting))
            else:
                key, value = body.get("key"), body.get("value")
                item = next((i for i in analysis["checklist"] if i["key"] == key and (i["sheet"] == sheet_name or (sheet_name == "" and i["kind"] == "identical_sheets"))), None)
                ignore = body.get("resolution") == "ignored"
                if not item or (item["kind"] == "name_column" and not ignore) or type(value) is not bool:
                    raise RequestError("err.unknown_checklist_item")
                kind = "ignored" if ignore else "not_same_person" if item["kind"] == "duplicate" else "acknowledged"
                if value:
                    db.execute("INSERT OR REPLACE INTO sheet_resolutions VALUES (?,?,?,?,?)", (file["id"], sheet_name, key, kind, now()))
                else:
                    db.execute("DELETE FROM sheet_resolutions WHERE file_id=? AND sheet_name=? AND item_key=?", (file["id"], sheet_name, key))
            if match[2] == "rows":
                details = {"sheet": sheet_name, "rows": numbers[:200], "count": len(numbers), "reason": body.get("reason"), "note": body.get("note", "")}
                record_event(db, file["activity_id"], file["id"], "rows_" + ("restored" if action == "restore" else "excluded"), details, entity="file", label=file["name"])
            elif match[2] == "columns":
                record_event(db, file["activity_id"], file["id"], "column_setting", {"sheet": sheet_name, "column": column, "setting": setting, "value": value}, entity="file", label=file["name"])
            else:
                record_event(db, file["activity_id"], file["id"], "checklist_" + (kind if value else "undone"), {"sheet": sheet_name, "item": item.get("message", key)}, entity="file", label=file["name"])
            return preview_payload(db, file)
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/survey", path)
        if match and method in ("GET", "POST"):
            file = xlsx_file(db, match[1], "label.questionnaire_setup")
            raw_sheets, _, state, analysis = workbook_review(db, file)
            sheets = {name: masked_sheet(raw_sheets, analysis, name) for name in raw_sheets}
            imported = {r["source"].get("sheet_name") for r in get_activity(db, file["activity_id"])["records"] if r["source"].get("file_id") == file["id"] and "survey" in r["source"]}
            import survey_settings
            stored_stats={r['sheet_name']:json.loads(r['stats_json']) for r in db.execute('SELECT * FROM survey_column_stats WHERE file_id=?',(file['id'],))}
            imported.update(stored_stats)
            settings={r['sheet_name']:dict(r) for r in db.execute('SELECT * FROM survey_settings WHERE file_id=?',(file['id'],))}

            def checklist(name):
                return [i for i in analysis["checklist"] if i["sheet"] == name or i.get("other_sheet") == name]

            def proposal_for(name):
                return survey.propose_sheet(sheets[name], set(analysis["sheets"][name]["identity_columns"]))
            if method == "GET":
                removed_sheets = {r[0] for r in db.execute("SELECT sheet_name FROM workbook_entries WHERE file_id=? AND deleted_at<>''", (file['id'],))}
                proposals = [{"name": name, "imported": name in imported, "checklist": checklist(name),
                              "settings_version":settings.get(name,{}).get('version',0),
                              "saved_config":json.loads(settings[name]['config_json']) if name in settings else survey_settings.legacy_config(stored_stats[name]) if name in stored_stats else None,
                              "earlier_config":None if name in settings or name in stored_stats else survey_settings.earlier_config(db,file,proposal["columns"]),
                              "blocking": analysis["sheets"][name]["blocking"],
                              "excluded_rows": len(state["decisions"].get(name, {})), **proposal}
                             for name in sheets if name not in removed_sheets and (proposal := proposal_for(name))]
                return {"file_id": file["id"], "file_name": file["name"], "sheets": proposals}
            sheet_name = body.get("sheet_name")
            if not isinstance(sheet_name, str) or sheet_name not in sheets:
                raise RequestError("err.choose_worksheet")
            updating=sheet_name in imported and body.get('update') is True
            if sheet_name in imported and not updating:
                raise RequestError("err.worksheet_already_imported")
            version=settings.get(sheet_name,{}).get('version',0)
            if updating and (type(body.get('settings_version')) is not int or body['settings_version']!=version):
                raise RequestError('survey.err.settings_changed',409)
            if analysis["sheets"][sheet_name]["blocking"]:
                raise RequestError("err.worksheet_blocking", count=analysis["sheets"][sheet_name]["blocking"])
            proposal = proposal_for(sheet_name)
            if not proposal:
                raise RequestError("err.no_header_row")
            warnings = []
            try:
                config = survey.validate_config(proposal, body)
                records = survey.build_records(sheet_name, sheets[sheet_name], config, file["id"], file["name"], warnings,
                                               excluded_rows=state["decisions"].get(sheet_name, {}))
            except survey.SurveyConfigError as error:
                raise RequestError(error.args[0] if error.args else str(error))
            if not db.in_transaction:db.execute('BEGIN')
            db.execute("SAVEPOINT survey_records")
            try:
                if updating:survey_settings.recompute(db,file,sheet_name,records,version+1,sys.modules[__name__])
                else:
                    for record in records:
                        record['source']['survey']['settings_version']=version+1
                        add_record(db, file["activity_id"], record)
            except Exception:
                db.execute("ROLLBACK TO survey_records")
                db.execute("RELEASE survey_records")
                raise
            db.execute("RELEASE survey_records")
            statistics = survey.column_statistics(sheets[sheet_name], proposal, config, state["decisions"].get(sheet_name, {}))
            db.execute('INSERT OR REPLACE INTO survey_settings VALUES (?,?,?,?)',(file['id'],sheet_name,json.dumps({'columns':[{'column':col,**entry,'confirmed':True} for col,entry in config.items()]},ensure_ascii=False),version+1))
            db.execute("INSERT OR REPLACE INTO survey_column_stats VALUES (?,?,?,?)",
                       (file["id"], sheet_name, json.dumps(statistics, ensure_ascii=False), now()))
            db.execute("UPDATE files SET status='needs_review',warning=? WHERE id=?", (localization.encode_messages(warnings), file["id"]))
            record_event(db, file["activity_id"], file["id"], "survey_settings_updated" if updating else "survey_imported", {"sheet": sheet_name, "records": len(records),
                         "columns": [{"column": c.get("column"), "type": c.get("type")} for c in (body.get("columns") or []) if isinstance(c, dict)][:200]},
                         entity="file", label=file["name"])
            db.execute('UPDATE activities SET updated_at=? WHERE id=?',(now(),file['activity_id']))
            for record in get_activity(db,file['activity_id'])['records']:
                if record.get('citations_stale'):db.execute("UPDATE records SET review_status='pending_review' WHERE id=? AND review_status='confirmed'",(record['id'],))
            return get_activity(db, file["activity_id"])
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/(preview|map)", path)
        if match and method == "POST" and match[2] == "map":
            file = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not file:
                raise RequestError("err.file_not_found", 404)
            if not file["stored_name"].endswith(".xlsx"):
                raise RequestError("err.xlsx_only", label=t("label.mapping"))
            category, mapping, numbers = body.get("category"), body.get("mapping"), body.get("row_numbers")
            if category not in CATEGORIES or not isinstance(mapping, dict) or not mapping or len(mapping) > 40:
                raise RequestError("err.mapping_required")
            if not isinstance(numbers, list) or not 1 <= len(numbers) <= 500 or any(type(n) is not int for n in numbers) or len(set(numbers)) != len(numbers):
                raise RequestError("err.mapping_rows")
            if any(not isinstance(key, str) or type(column) is not int or column < 0 for key, column in mapping.items()):
                raise RequestError("err.invalid_mapping")
            raw_sheets, _, _, analysis = workbook_review(db, file)
            sheet_name = body.get("sheet_name")
            if not isinstance(sheet_name, str) or sheet_name not in raw_sheets:
                raise RequestError("err.choose_worksheet")
            rows = dict(masked_sheet(raw_sheets, analysis, sheet_name))
            target_activity = get_activity(db, file["activity_id"])
            existing = {(r["category"], r["source"].get("sheet_name"), r["source"].get("row_number")) for r in target_activity["records"] if r["source"].get("file_id") == file["id"]}
            custom_numbers = {f["key"] for f in target_activity["custom_fields"] if f["field_type"] == "number"}
            for number in numbers:
                if number not in rows or (category, sheet_name, number) in existing:
                    raise RequestError("err.row_missing_or_mapped")
                fields = {key: rows[number].get(column) if rows[number].get(column) != "" else None for key, column in mapping.items()}
                for key, value in fields.items():
                    if key in custom_numbers:
                        warnings = []
                        parsed = a_excel_report._number(value, warnings, key)
                        if warnings:
                            raise RequestError("err.map_row_not_numeric", row=number, label=target_activity["field_labels"][key])
                        fields[key] = parsed
                    if key in ("personnel_count", "participant_count", "working_hours", "total_person_hours", "resource_quantity", "activity_duration_hours", "financial_amount", "output_quantity"):
                        warnings = []
                        parsed = a_excel_report._number(value, warnings, key, integer=key in ("personnel_count", "participant_count"))
                        if warnings:
                            raise RequestError("err.map_row_not_numeric", row=number, label=field_label(key))
                        fields[key] = parsed
                add_record(db, file["activity_id"], {"category": category, "title": f"{sheet_name} — row {number}", "fields": fields,
                           "source": {"kind": "excel", "file_id": file["id"], "sheet_name": sheet_name, "row_number": number, "label": f"{sheet_name}, row {number}", "mapping": mapping, "original_values": rows[number]}})
            db.execute("UPDATE files SET status='needs_review' WHERE id=?", (file["id"],))
            return get_activity(db, file["activity_id"])
        if match and method == "GET" and match[2] == "preview":
            return preview_payload(db, xlsx_file(db, match[1], "label.raw_preview"))
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)(?:/(deletion))?", path)
        if match and (method == "DELETE" and not match[2] or method == "GET" and match[2]):
            file = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not file:
                raise RequestError("err.file_not_found", 404)
            if method == "GET":
                return file_deletion_impact(db, file)
            delete_file(db, file)
            return get_activity(db, file["activity_id"])
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)(/(?:content|view))?", path)
        if match and method == "GET":
            row = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not row:
                raise RequestError("err.file_not_found", 404)
            if match[2]:
                original_path = DATA / "uploads" / row["stored_name"]
                if original_path.suffix.lower() in ('.heic', '.heif'):
                    image, mime = file_formats.image_content(original_path, sys.modules[__name__])
                    return (image, mime, [("Content-Disposition", "inline")])
                if original_path.suffix.lower() == '.pptx':
                    pages = file_formats.presentation_pages(original_path, sys.modules[__name__])
                    content = ''.join(f'<section id="page-{i}"><h2>{escape(str(t("proposal.page", n=i)))}</h2><pre>{escape(text)}</pre></section>' for i,text in enumerate(pages, 1))
                    html = f'<!doctype html><html lang="{localization.html_lang()}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(row["name"])}</title><style>body{{font:16px/1.7 system-ui;padding:20px;color:#172f3a}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}}section{{border-top:1px solid #dce6eb;padding:16px 0}}</style><h1>{escape(row["name"])}</h1><p>{escape(str(t("format.pptx_preview")))}</p>{content}</html>'
                    return (html.encode('utf-8'), 'text/html; charset=utf-8', [("Content-Disposition", "inline")])
                mime = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".mp4": "video/mp4", ".mov": "video/quicktime", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}.get(Path(row["stored_name"]).suffix)
                if not mime:
                    if match[2]=='/view':
                        title=escape(row['name'])
                        page=f"""<!doctype html><html lang="{localization.html_lang()}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
                        <style>body{{font:16px/1.6 system-ui,sans-serif;color:#173640;background:#eef5f6;margin:0;padding:24px}}main{{max-width:680px;margin:8vh auto;background:white;padding:28px;border:1px solid #d4e2e5;border-radius:12px}}h1{{font-size:22px;overflow-wrap:anywhere}}a{{display:inline-block;padding:10px 16px;background:#0095b8;color:white;border-radius:6px;text-decoration:none}}</style>
                        <main><h1>{title}</h1><p>{escape(str(t('file.preview_unavailable')))}</p><a href="/api/files/{row['id']}">{escape(str(t('file.preview_download')))}</a></main></html>"""
                        return (page.encode('utf-8'),'text/html; charset=utf-8',[])
                    raise RequestError("err.inline_preview_unsupported")
                return ((DATA / "uploads" / row["stored_name"]).read_bytes(), mime, [("Content-Disposition","inline")] if match[2]=="/view" else [])
            return ((DATA / "uploads" / row["stored_name"]).read_bytes(), "application/octet-stream", [("Content-Disposition", f'attachment; filename="{row["stored_name"]}"')])
        raise RequestError("err.endpoint_not_found", 404)


def request_lang(environ):
    """X-Lang header, else ?lang=, else zh-TW (see localization.normalize_lang)."""
    value = environ.get("HTTP_X_LANG")
    if not value:
        value = (parse_qs(environ.get("QUERY_STRING", "")).get("lang") or [""])[0]
    return localization.normalize_lang(value)


def application(environ, start_response):
    token = localization.set_lang(request_lang(environ))
    try:
        return _application(environ, start_response)
    finally:
        localization.reset_lang(token)


def _application(environ, start_response):
    method, path = environ["REQUEST_METHOD"], environ.get("PATH_INFO", "/")
    extra = []
    try:
        host = environ.get("HTTP_HOST", "")
        if host.split(":")[0] not in ("127.0.0.1", "localhost"):
            raise RequestError("err.local_only", 403)
        if method not in ("GET", "HEAD"):
            origin = environ.get("HTTP_ORIGIN")
            if origin and urlparse(origin).netloc != host:
                raise RequestError("err.cross_origin", 403)
        if path.startswith("/api/"):
            body = {}
            if method in ("POST", "PATCH"):
                if environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
                    raise RequestError("err.content_type", 415)
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if length < 0 or length > 18 * 1024 * 1024:
                    raise RequestError("err.too_large", 413)
                try:
                    body = json.loads(environ["wsgi.input"].read(length) or b"{}")
                except (ValueError, UnicodeDecodeError):
                    raise RequestError("err.invalid_json")
                if not isinstance(body, dict):
                    raise RequestError("err.json_object")
            query = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True).items()}
            with connect() as settings_db:
                preference = review_tools.preference(settings_db)
            mode_token = review_tools.mode.set(preference)
            events = []
            log_token = review_tools.calls.set(events)
            try:
                result = dispatch(method, path, body, query)
            finally:
                review_tools.mode.reset(mode_token)
                review_tools.calls.reset(log_token)
                review_tools.log_calls(sys.modules[__name__], path, events)
            if isinstance(result, tuple):
                content, mime, extra = result
                if "/report" in path and "download=1" in environ.get("QUERY_STRING", ""):
                    extra.append(("Content-Disposition", 'attachment; filename="activity-report.html"'))
            else:
                content, mime = json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8"
        elif method == "GET" and path in ("/", "/review_tools.js", "/i18n.js", "/app.js", "/workspace.js", "/impact.js", "/audio.js", "/attendance.js", "/photo.js", "/document.js", "/document_report.js", "/sheet_mapping.js", "/upload_usage.js", "/attendance.css", "/style.css", "/workspace.css", "/impact.css", "/zh.css"):
            name = "index.html" if path == "/" else path[1:]
            content = (ROOT / "static" / name).read_bytes()
            mime = ("text/html" if name.endswith(".html") else "text/javascript" if name.endswith(".js") else "text/css") + "; charset=utf-8"
        else:
            raise RequestError("err.page_not_found", 404)
        status = "200 OK"
    except RequestError as error:
        status = f"{error.status} Error"
        content, mime = json.dumps({"error": str(error), "code": error.code}, ensure_ascii=False).encode(), "application/json; charset=utf-8"
    except Exception:
        import traceback
        traceback.print_exc()
        status, content, mime = "500 Internal Server Error", json.dumps({"error": str(t("err.server")), "code": "err.server"}, ensure_ascii=False).encode(), "application/json; charset=utf-8"
    # Uploaded photos are large and never change under the same file id: let the browser keep them for a while so the
    # preview does not download several MB again on every dialog. Everything else stays uncached.
    cache = ("private, max-age=600" if status == "200 OK" and method == "GET" and mime.startswith("image/")
             and re.fullmatch(r"/api/files/file_[a-f0-9]+/content", path) else "no-store")
    headers = [("Content-Type", mime), ("Content-Length", str(len(content))), ("Cache-Control", cache), ("Vary", "X-Lang"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "SAMEORIGIN"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'")]
    start_response(status, headers + extra)
    return [content]


# Browsers (and VS Code port forwarding) keep idle connections open; a single-threaded
# server would wait on them and stop answering other requests.
# Backward-compatible name used by older launchers.
ThreadingWSGIServer = LocalWSGIServer


def run_server(port):
    try:
        httpd = make_server("127.0.0.1", port, application, server_class=LocalWSGIServer)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(f"Port {port} is already in use (maybe someone else's server). "
                  "Start yours with: python server.py --port <another port>", file=sys.stderr)
            return 1
        raise
    with httpd:
        print(f"Fieldnote local demo: http://127.0.0.1:{port}", flush=True)
        print("Local-only demo. No authentication; do not expose this server to a network.", flush=True)
        httpd.serve_forever()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    init_db()
    sys.exit(run_server(args.port))
