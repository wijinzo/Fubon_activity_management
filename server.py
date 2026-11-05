"""Local demo: Python standard library only. Bind to loopback, never public hosting."""
import argparse
from contextlib import contextmanager
import base64
import datetime as dt
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid
from socketserver import ThreadingMixIn
from urllib.parse import urlparse
from wsgiref.simple_server import WSGIServer, make_server

from adapters import a_excel_report, c_media, survey
from localization import field_label
from workspace import enrich_activity

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("FIELDNOTE_DATA_DIR", ROOT / "data"))
CATEGORIES = {"stakeholders", "inputs", "outputs", "impact", "observations"}
ALLOWED = {".xlsx": "excel", ".xls": "excel", ".png": "media", ".jpg": "media", ".jpeg": "media", ".webp": "media", ".mp3": "media", ".wav": "media", ".m4a": "media", ".mp4": "media", ".mov": "media", ".pdf": "document", ".txt": "document", ".docx": "document", ".csv": "document"}
MAX_FILE = 12 * 1024 * 1024


class RequestError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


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
        ''')
        columns = {row[1] for row in db.execute("PRAGMA table_info(activities)")}
        for column in ("organization_name", "reporting_period"):
            if column not in columns:
                db.execute(f"ALTER TABLE activities ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")


def clean_text(value, label, limit=500, required=False):
    if not isinstance(value, str) or len(value) > limit:
        raise RequestError(f"{label} must be text with at most {limit} characters.")
    value = value.strip()
    if required and not value:
        raise RequestError(f"{label} is required.")
    return value


def activity_values(body):
    name = clean_text(body.get("activity_name", ""), "Activity name", 160, True)
    project = clean_text(body.get("project_name", ""), "Project name", 160)
    date = clean_text(body.get("activity_date", ""), "Activity date", 10)
    if date:
        try:
            dt.date.fromisoformat(date)
        except ValueError:
            raise RequestError("Use a valid date in YYYY-MM-DD format.")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise RequestError("Use a valid date in YYYY-MM-DD format.")
    return name, project, date, clean_text(body.get("notes", ""), "Notes", 4000)


def validate_record(body):
    if body.get("category") not in CATEGORIES:
        raise RequestError("Unknown record category.")
    title = clean_text(body.get("title", ""), "Record title", 180, True)
    fields = body.get("fields")
    if not isinstance(fields, dict) or not 1 <= len(fields) <= 40:
        raise RequestError("Provide 1 to 40 fields as a JSON object.")
    for key, value in fields.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,59}", key):
            raise RequestError("Field keys must use lowercase English snake_case.")
        if value is not None and (type(value) not in (str, int, float, bool) or isinstance(value, str) and len(value) > 10000):
            raise RequestError("Fields must contain text, finite numbers, booleans or null.")
        if type(value) in (float, int):
            import math
            if not math.isfinite(value):
                raise RequestError("Use a finite number.")
        if key in ("personnel_count", "participant_count") and value is not None and (type(value) is not int or value < 0):
            raise RequestError(f"{field_label(key)} must be a non-negative integer or null.")
        if key in ("working_hours", "total_person_hours", "resource_quantity", "activity_duration_hours") and value is not None and (type(value) not in (int, float) or value < 0):
            raise RequestError(f"{field_label(key)} must be a non-negative number or null.")
    source = body.get("source", {"kind": "manual", "label": "Manual entry"})
    if not isinstance(source, dict) or len(json.dumps(source)) > 100000:
        raise RequestError("Invalid source format.")
    return title, fields, source


def unpack(row):
    d = dict(row)
    d["fields"] = json.loads(d.pop("fields_json"))
    d["source"] = json.loads(d.pop("source_json"))
    return d


def get_activity(db, activity_id):
    row = db.execute("SELECT * FROM activities WHERE id=?", (activity_id,)).fetchone()
    if not row:
        raise RequestError("Activity not found.", 404)
    result = dict(row)
    result["records"] = [unpack(r) for r in db.execute("SELECT * FROM records WHERE activity_id=? ORDER BY rowid", (activity_id,))]
    result["files"] = [dict(r) for r in db.execute("SELECT id, name, kind, size, status, warning, created_at FROM files WHERE activity_id=? ORDER BY rowid DESC", (activity_id,))]
    links = {}
    for link in db.execute("SELECT e.* FROM evidence_links e JOIN records r ON r.id=e.record_id WHERE r.activity_id=?", (activity_id,)):
        links.setdefault(link["record_id"], []).append(link["file_id"])
    history = {}
    for event in db.execute("SELECT * FROM review_events WHERE activity_id=? ORDER BY id DESC", (activity_id,)):
        history.setdefault(event["record_id"], []).append(dict(event))
    for record in result["records"]:
        record["evidence_ids"] = links.get(record["id"], [])
        record["history"] = history.get(record["id"], [])
    decisions = {}
    for decision in db.execute("SELECT d.* FROM review_decisions d JOIN records r ON r.id=d.record_id WHERE r.activity_id=?", (activity_id,)):
        decisions.setdefault(decision["record_id"], []).append(decision["kind"])
    for record in result["records"]:
        record["dismissed_issue_kinds"] = decisions.get(record["id"], [])
    return enrich_activity(result)


def record_event(db, activity_id, record_id, action):
    db.execute("INSERT INTO review_events(activity_id,record_id,action,created_at) VALUES (?,?,?,?)", (activity_id, record_id, action, now()))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (now(), activity_id))


def check_confirmation(db, activity_id, record_ids):
    records = {r["id"]: r for r in get_activity(db, activity_id)["records"]}
    for rid in record_ids:
        record = records[rid]
        if record["category"] == "impact" and (not record["evidence_ids"] and not record["fields"].get("evidence_reference")):
            raise RequestError("Link supporting evidence before confirming impact data.")


def save_activity_extras(db, activity_id, body):
    for key in ("organization_name", "reporting_period"):
        if key in body:
            value = clean_text(body[key], key, 160)
            db.execute(f"UPDATE activities SET {key}=? WHERE id=?", (value, activity_id))


def calculate_person_hours(category, fields, changed):
    if category == "inputs" and any(key in changed for key in ("personnel_count", "working_hours")):
        people, hours = fields.get("personnel_count"), fields.get("working_hours")
        fields["total_person_hours"] = people * hours if type(people) in (int, float) and type(hours) in (int, float) else None
    return fields


def add_record(db, activity_id, body, status="pending_review"):
    title, fields, source = validate_record(body)
    if source.get("kind") == "manual":
        fields = calculate_person_hours(body["category"], fields, fields)
        validate_record({**body, "fields": fields})
    file_id = source.get("file_id")
    if file_id and not db.execute("SELECT 1 FROM files WHERE id=? AND activity_id=?", (file_id, activity_id)).fetchone():
        raise RequestError("The source file does not belong to this activity.")
    record_id = "rec_" + uuid.uuid4().hex
    db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,?,?)", (record_id, activity_id, body["category"], title, json.dumps(fields, ensure_ascii=False), json.dumps(source, ensure_ascii=False), status, now()))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (now(), activity_id))
    record_event(db, activity_id, record_id, "created" if source.get("kind") == "manual" else "imported")
    return record_id


def validate_record_selection(db, activity_id, body):
    record_ids = body.get("record_ids")
    if not isinstance(record_ids, list) or not 1 <= len(record_ids) <= 500:
        raise RequestError("Select 1 to 500 records.")
    if any(not isinstance(rid, str) or not re.fullmatch(r"rec_[a-f0-9]+", rid) for rid in record_ids) or len(set(record_ids)) != len(record_ids):
        raise RequestError("Invalid record selection.")
    placeholders = ",".join("?" for _ in record_ids)
    owned = db.execute(f"SELECT COUNT(*) FROM records WHERE activity_id=? AND id IN ({placeholders})", (activity_id, *record_ids)).fetchone()[0]
    if owned != len(record_ids):
        raise RequestError("One or more selected records do not belong to this activity.")
    return record_ids, placeholders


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
        add_record(db, aid, {"category": cat, "title": title, "fields": fields, "source": {"kind": "demo", "label": "Synthetic sample data"}}, "pending_review" if cat == "observations" else "confirmed")
    return get_activity(db, aid)


def dispatch(method, path, body):
    with connect() as db:
        if path == "/api/activities" and method == "GET":
            rows = db.execute('''SELECT a.*, (SELECT COUNT(*) FROM records r WHERE r.activity_id=a.id) AS record_count,
              (SELECT COUNT(*) FROM records r WHERE r.activity_id=a.id AND r.review_status='pending_review') AS pending_count
              FROM activities a ORDER BY updated_at DESC''')
            result = [dict(r) for r in rows]
            for row in result:
                detail = get_activity(db, row["id"])
                row.update(confirmed_count=detail["summary"]["confirmed_count"], field_coverage=detail["summary"]["field_coverage"],
                           file_count=len(detail["files"]), attention_count=detail["summary"]["attention_count"])
            return result
        if path == "/api/activities" and method == "POST":
            aid = "act_" + uuid.uuid4().hex
            db.execute("INSERT INTO activities(id,activity_name,project_name,activity_date,notes,is_demo,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)", (aid, *activity_values(body), 0, now(), now()))
            save_activity_extras(db, aid, body)
            return get_activity(db, aid)
        if path == "/api/demo" and method == "POST":
            return demo_activity(db)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/(confirm|reopen|delete-records|exclude|batch-edit)", path)
        if match and method == "POST":
            aid, action = match.groups()
            get_activity(db, aid)
            record_ids, placeholders = validate_record_selection(db, aid, body)
            timestamp = now()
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
                    raise RequestError("Provide fields to update.")
                for row in db.execute(f"SELECT * FROM records WHERE activity_id=? AND id IN ({placeholders})", (aid, *record_ids)).fetchall():
                    record = unpack(row)
                    fields = calculate_person_hours(record["category"], {**record["fields"], **changes}, changes)
                    _, fields, _ = validate_record({**record, "fields": fields})
                    db.execute("UPDATE records SET fields_json=?,review_status='pending_review',updated_at=? WHERE id=?", (json.dumps(fields, ensure_ascii=False), timestamp, row["id"]))
                    db.execute("DELETE FROM review_decisions WHERE record_id=?", (row["id"],))
            else:
                db.execute(f"DELETE FROM records WHERE activity_id=? AND id IN ({placeholders})", (aid, *record_ids))
                db.execute(f"DELETE FROM evidence_links WHERE record_id IN ({placeholders})", record_ids)
                db.execute(f"DELETE FROM review_decisions WHERE record_id IN ({placeholders})", record_ids)
            for rid in record_ids:
                record_event(db, aid, rid, action)
            db.execute("UPDATE activities SET updated_at=? WHERE id=?", (timestamp, aid))
            return get_activity(db, aid)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)(?:/(records|files|report|export))?", path)
        if match:
            aid, action = match.groups()
            activity = get_activity(db, aid)
            if not action and method == "GET":
                return activity
            if not action and method == "PATCH":
                db.execute("UPDATE activities SET activity_name=?,project_name=?,activity_date=?,notes=?,updated_at=? WHERE id=?", (*activity_values(body), now(), aid))
                save_activity_extras(db, aid, body)
                return get_activity(db, aid)
            if action == "records" and method == "POST":
                add_record(db, aid, body)
                return get_activity(db, aid)
            if action == "files" and method == "POST":
                name = clean_text(body.get("name", ""), "File name", 200, True)
                if "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
                    raise RequestError("Invalid file name.")
                ext = Path(name).suffix.lower()
                if ext not in ALLOWED:
                    raise RequestError("Choose a supported Excel, image, audio, video or document format.")
                try:
                    content = base64.b64decode(body.get("content", ""), validate=True)
                except (ValueError, TypeError):
                    raise RequestError("Invalid file encoding. Upload the file again.")
                if not content or len(content) > MAX_FILE:
                    raise RequestError("File must not be empty and must not exceed 12 MB.")
                file_type = body.get("file_type", "auto")
                if file_type not in ("auto", "questionnaire"):
                    raise RequestError("Unknown file type.")
                if file_type == "questionnaire" and ext != ".xlsx":
                    raise RequestError("Questionnaire responses must be an .xlsx workbook.")
                fid = "file_" + uuid.uuid4().hex
                stored = fid + ext
                target = DATA / "uploads" / stored
                target.write_bytes(content)
                db.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?)", (fid, aid, name, ALLOWED[ext], len(content), stored, "processing", "", now()))
                if file_type == "questionnaire":
                    # Nothing is imported until a person confirms the question types.
                    db.execute("UPDATE files SET status='needs_setup',warning=? WHERE id=?", ("Questionnaire responses saved. Open Questionnaire setup to confirm the question types; no records were created yet.", fid))
                    return get_activity(db, aid)
                try:
                    handler = a_excel_report.parse_excel if ALLOWED[ext] == "excel" else c_media.extract_media
                    if ALLOWED[ext] == "document":
                        handler = lambda *_: {"records": [], "warnings": ["Saved as supporting evidence. No automatic document extraction was performed."]}
                    result = handler(target, {
                        "activity_id": aid,
                        "file_id": fid,
                        "file_name": name,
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
                    warning = " ".join(str(w) for w in result["warnings"])
                    status = "needs_review" if result["records"] else ("saved" if ALLOWED[ext] == "document" else "needs_setup" if result.get("survey_sheets") else "no_records" if ALLOWED[ext] == "excel" else "awaiting_adapter")
                except Exception:
                    if db.in_transaction:
                        try:
                            db.execute("ROLLBACK TO imported_records")
                            db.execute("RELEASE imported_records")
                        except sqlite3.OperationalError:
                            pass
                    status, warning = "error", "Processing failed. The original file is saved; no partial records were imported."
                db.execute("UPDATE files SET status=?,warning=? WHERE id=?", (status, warning, fid))
                return get_activity(db, aid)
            if action == "report" and method == "GET":
                return (a_excel_report.render_report(activity, activity["records"]).encode(), "text/html; charset=utf-8", [])
            if action == "export" and method == "GET":
                return (json.dumps(activity, ensure_ascii=False, indent=2).encode(), "application/json", [("Content-Disposition", 'attachment; filename="activity.json"')])
        match = re.fullmatch(r"/api/records/(rec_[a-f0-9]+)(?:/(confirm|reopen|evidence|keep-separate))?", path)
        if match:
            rid, action = match.groups()
            row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
            if not row:
                raise RequestError("Record not found.", 404)
            if action == "confirm" and method == "POST":
                check_confirmation(db, row["activity_id"], [rid])
                db.execute("UPDATE records SET review_status='confirmed',updated_at=? WHERE id=?", (now(), rid))
                record_event(db, row["activity_id"], rid, "confirmed")
                return get_activity(db, row["activity_id"])
            if action == "reopen" and method == "POST":
                db.execute("UPDATE records SET review_status='pending_review',updated_at=? WHERE id=?", (now(), rid))
                record_event(db, row["activity_id"], rid, "returned_to_review")
                return get_activity(db, row["activity_id"])
            if action == "evidence" and method == "POST":
                file_ids = body.get("file_ids")
                if not isinstance(file_ids, list) or len(file_ids) > 100 or any(not isinstance(fid, str) for fid in file_ids) or len(file_ids) != len(set(file_ids)):
                    raise RequestError("Provide up to 100 distinct file IDs.")
                for fid in file_ids:
                    if not db.execute("SELECT 1 FROM files WHERE id=? AND activity_id=?", (fid, row["activity_id"])).fetchone():
                        raise RequestError("Evidence must belong to this activity.")
                db.execute("DELETE FROM evidence_links WHERE record_id=?", (rid,))
                db.executemany("INSERT INTO evidence_links VALUES (?,?)", [(rid, fid) for fid in file_ids])
                db.execute("UPDATE records SET review_status='pending_review',updated_at=? WHERE id=?", (now(), rid))
                record_event(db, row["activity_id"], rid, "evidence_updated")
                return get_activity(db, row["activity_id"])
            if action == "keep-separate" and method == "POST":
                db.execute("INSERT OR IGNORE INTO review_decisions VALUES (?, 'duplicate')", (rid,))
                record_event(db, row["activity_id"], rid, "kept_separate")
                return get_activity(db, row["activity_id"])
            if not action and method == "DELETE":
                db.execute("DELETE FROM records WHERE id=?", (rid,))
                db.execute("DELETE FROM evidence_links WHERE record_id=?", (rid,))
                db.execute("DELETE FROM review_decisions WHERE record_id=?", (rid,))
                record_event(db, row["activity_id"], rid, "deleted")
                return get_activity(db, row["activity_id"])
            if not action and method == "PATCH":
                original = unpack(row)
                if isinstance(body.get("fields"), dict):
                    changed = {key: value for key, value in body["fields"].items() if value != original["fields"].get(key)}
                    body = {**body, "fields": calculate_person_hours(original["category"], dict(body["fields"]), changed)}
                title, fields, source = validate_record({**original, **body, "source": original["source"], "category": original["category"]})
                db.execute("UPDATE records SET title=?,fields_json=?,review_status='pending_review',updated_at=? WHERE id=?", (title, json.dumps(fields, ensure_ascii=False), now(), rid))
                db.execute("DELETE FROM review_decisions WHERE record_id=?", (rid,))
                record_event(db, row["activity_id"], rid, "edited")
                return get_activity(db, row["activity_id"])
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/survey", path)
        if match and method in ("GET", "POST"):
            file = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not file:
                raise RequestError("File not found.", 404)
            if not file["stored_name"].endswith(".xlsx"):
                raise RequestError("Questionnaire setup is available for .xlsx files.")
            try:
                sheets = a_excel_report._read_sheets(DATA / "uploads" / file["stored_name"])
            except Exception:
                raise RequestError("Cannot read this workbook. The original remains available.")
            imported = {r["source"].get("sheet_name") for r in get_activity(db, file["activity_id"])["records"] if r["source"].get("file_id") == file["id"] and "survey" in r["source"]}
            if method == "GET":
                proposals = [{"name": name, "imported": name in imported, **proposal} for name, rows in sheets.items() if (proposal := survey.propose_sheet(rows))]
                return {"file_id": file["id"], "file_name": file["name"], "sheets": proposals}
            sheet_name = body.get("sheet_name")
            if not isinstance(sheet_name, str) or sheet_name not in sheets:
                raise RequestError("Choose an existing worksheet.")
            if sheet_name in imported:
                raise RequestError("Records from this worksheet already exist. Delete them before importing it again.")
            proposal = survey.propose_sheet(sheets[sheet_name])
            if not proposal:
                raise RequestError("No header row was found in this worksheet.")
            warnings = []
            try:
                config = survey.validate_config(proposal, body)
                records = survey.build_records(sheet_name, sheets[sheet_name], config, file["id"], file["name"], warnings)
            except survey.SurveyConfigError as error:
                raise RequestError(str(error))
            db.execute("SAVEPOINT survey_records")
            try:
                for record in records:
                    add_record(db, file["activity_id"], record)
            except Exception:
                db.execute("ROLLBACK TO survey_records")
                db.execute("RELEASE survey_records")
                raise
            db.execute("RELEASE survey_records")
            db.execute("UPDATE files SET status='needs_review',warning=? WHERE id=?", (" ".join(dict.fromkeys(warnings)), file["id"]))
            return get_activity(db, file["activity_id"])
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/(preview|map)", path)
        if match and method == "POST" and match[2] == "map":
            file = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not file:
                raise RequestError("File not found.", 404)
            if not file["stored_name"].endswith(".xlsx"):
                raise RequestError("Mapping is available for .xlsx files.")
            category, mapping, numbers = body.get("category"), body.get("mapping"), body.get("row_numbers")
            if category not in CATEGORIES or not isinstance(mapping, dict) or not mapping or len(mapping) > 40:
                raise RequestError("Choose a category and at least one field mapping.")
            if not isinstance(numbers, list) or not 1 <= len(numbers) <= 500 or any(type(n) is not int for n in numbers) or len(set(numbers)) != len(numbers):
                raise RequestError("Choose 1 to 500 distinct source rows.")
            if any(not isinstance(key, str) or type(column) is not int or column < 0 for key, column in mapping.items()):
                raise RequestError("Invalid column mapping.")
            sheets = a_excel_report._read_sheets(DATA / "uploads" / file["stored_name"])
            sheet_name = body.get("sheet_name")
            if not isinstance(sheet_name, str) or sheet_name not in sheets:
                raise RequestError("Choose an existing worksheet.")
            rows = dict(sheets[sheet_name])
            existing = {(r["category"], r["source"].get("sheet_name"), r["source"].get("row_number")) for r in get_activity(db, file["activity_id"])["records"] if r["source"].get("file_id") == file["id"]}
            for number in numbers:
                if number not in rows or (category, sheet_name, number) in existing:
                    raise RequestError("A selected row is missing or already mapped into this category.")
                fields = {key: rows[number].get(column) if rows[number].get(column) != "" else None for key, column in mapping.items()}
                for key, value in fields.items():
                    if key in ("personnel_count", "participant_count", "working_hours", "total_person_hours", "resource_quantity", "activity_duration_hours"):
                        warnings = []
                        parsed = a_excel_report._number(value, warnings, key, integer=key in ("personnel_count", "participant_count"))
                        if warnings:
                            raise RequestError(f"Cannot map row {number}: {key} must be numeric or blank.")
                        fields[key] = parsed
                add_record(db, file["activity_id"], {"category": category, "title": f"{sheet_name} — row {number}", "fields": fields,
                           "source": {"kind": "excel", "file_id": file["id"], "sheet_name": sheet_name, "row_number": number, "label": f"{sheet_name}, row {number}", "mapping": mapping, "original_values": rows[number]}})
            db.execute("UPDATE files SET status='needs_review' WHERE id=?", (file["id"],))
            return get_activity(db, file["activity_id"])
        if match and method == "GET" and match[2] == "preview":
            row = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not row:
                raise RequestError("File not found.", 404)
            if not row["stored_name"].endswith(".xlsx"):
                raise RequestError("Raw table preview is available for .xlsx files.")
            try:
                sheets = a_excel_report._read_sheets(DATA / "uploads" / row["stored_name"])
                display_sheets = a_excel_report._read_sheets(DATA / "uploads" / row["stored_name"], display_dates=True)
            except Exception:
                raise RequestError("Cannot read this workbook. The original remains available.")
            references = {(r["source"].get("sheet_name"), r["source"].get("row_number")) for r in get_activity(db, row["activity_id"])["records"] if r["source"].get("file_id") == row["id"]}
            display_rows = {name: dict(rows) for name, rows in display_sheets.items()}
            return {"file_id": row["id"], "sheets": [{"name": name, "rows": [{"row_number": number, "values": values, "display_values": display_rows.get(name, {}).get(number, values), "mapped": (name, number) in references} for number, values in rows]} for name, rows in sheets.items()]}
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)(/content)?", path)
        if match and method == "GET":
            row = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not row:
                raise RequestError("File not found.", 404)
            if match[2]:
                mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".mp4": "video/mp4", ".mov": "video/quicktime", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}.get(Path(row["stored_name"]).suffix)
                if not mime:
                    raise RequestError("Inline preview is not supported for this file type.")
                return ((DATA / "uploads" / row["stored_name"]).read_bytes(), mime, [])
            return ((DATA / "uploads" / row["stored_name"]).read_bytes(), "application/octet-stream", [("Content-Disposition", f'attachment; filename="{row["stored_name"]}"')])
        raise RequestError("Endpoint not found.", 404)


def application(environ, start_response):
    method, path = environ["REQUEST_METHOD"], environ.get("PATH_INFO", "/")
    extra = []
    try:
        host = environ.get("HTTP_HOST", "")
        if host.split(":")[0] not in ("127.0.0.1", "localhost"):
            raise RequestError("Only local connections are accepted.", 403)
        if method not in ("GET", "HEAD"):
            origin = environ.get("HTTP_ORIGIN")
            if origin and urlparse(origin).netloc != host:
                raise RequestError("Cross-origin requests are not allowed.", 403)
        if path.startswith("/api/"):
            body = {}
            if method in ("POST", "PATCH"):
                if environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
                    raise RequestError("Content type must be application/json.", 415)
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if length < 0 or length > 18 * 1024 * 1024:
                    raise RequestError("Request is too large.", 413)
                try:
                    body = json.loads(environ["wsgi.input"].read(length) or b"{}")
                except (ValueError, UnicodeDecodeError):
                    raise RequestError("Invalid JSON.")
                if not isinstance(body, dict):
                    raise RequestError("JSON must be an object.")
            result = dispatch(method, path, body)
            if isinstance(result, tuple):
                content, mime, extra = result
                if "/report" in path and "download=1" in environ.get("QUERY_STRING", ""):
                    extra.append(("Content-Disposition", 'attachment; filename="activity-report.html"'))
            else:
                content, mime = json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8"
        elif method == "GET" and path in ("/", "/app.js", "/workspace.js", "/style.css", "/workspace.css", "/zh.css"):
            name = "index.html" if path == "/" else path[1:]
            content = (ROOT / "static" / name).read_bytes()
            mime = ("text/html" if name.endswith(".html") else "text/javascript" if name.endswith(".js") else "text/css") + "; charset=utf-8"
        else:
            raise RequestError("Page not found.", 404)
        status = "200 OK"
    except RequestError as error:
        status = f"{error.status} Error"
        content, mime = json.dumps({"error": str(error)}).encode(), "application/json"
    except Exception:
        import traceback
        traceback.print_exc()
        status, content, mime = "500 Internal Server Error", json.dumps({"error":"Server error. Previously saved data has been retained."}, ensure_ascii=False).encode(), "application/json"
    headers = [("Content-Type", mime), ("Content-Length", str(len(content))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "SAMEORIGIN"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'")]
    start_response(status, headers + extra)
    return [content]


# Browsers (and VS Code port forwarding) keep idle connections open; a single-threaded
# server would wait on them and stop answering other requests.
class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    init_db()
    print(f"Fieldnote local demo: http://127.0.0.1:{args.port}", flush=True)
    print("Local-only demo. No authentication; do not expose this server to a network.", flush=True)
    with make_server("127.0.0.1", args.port, application, server_class=ThreadingWSGIServer) as httpd:
        httpd.serve_forever()
