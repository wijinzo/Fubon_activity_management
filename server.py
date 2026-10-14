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
from urllib.parse import urlparse
from wsgiref.simple_server import make_server

from adapters import a_excel_report, c_media
from localization import field_label

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("FIELDNOTE_DATA_DIR", ROOT / "data"))
CATEGORIES = {"stakeholders", "inputs", "outputs", "impact", "observations"}
ALLOWED = {".xlsx": "excel", ".xls": "excel", ".png": "media", ".jpg": "media", ".jpeg": "media", ".webp": "media", ".mp3": "media", ".wav": "media", ".m4a": "media", ".mp4": "media", ".mov": "media"}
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
        ''')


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
    if not isinstance(source, dict) or len(json.dumps(source)) > 5000:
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
    return result


def add_record(db, activity_id, body, status="pending_review"):
    title, fields, source = validate_record(body)
    file_id = source.get("file_id")
    if file_id and not db.execute("SELECT 1 FROM files WHERE id=? AND activity_id=?", (file_id, activity_id)).fetchone():
        raise RequestError("The source file does not belong to this activity.")
    record_id = "rec_" + uuid.uuid4().hex
    db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,?,?)", (record_id, activity_id, body["category"], title, json.dumps(fields, ensure_ascii=False), json.dumps(source, ensure_ascii=False), status, now()))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (now(), activity_id))
    return record_id


def demo_activity(db):
    existing = db.execute("SELECT id FROM activities WHERE is_demo=1 LIMIT 1").fetchone()
    if existing:
        return get_activity(db, existing["id"])
    aid = "act_" + uuid.uuid4().hex
    db.execute("INSERT INTO activities VALUES (?,?,?,?,?,?,?,?)", (aid, "Film & Storytelling Workshop", "Youth Learning · Sample project", "", "Synthetic sample for interface testing. Not based on the supplied workbook.", 1, now(), now()))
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
            return [dict(r) for r in rows]
        if path == "/api/activities" and method == "POST":
            aid = "act_" + uuid.uuid4().hex
            db.execute("INSERT INTO activities VALUES (?,?,?,?,?,?,?,?)", (aid, *activity_values(body), 0, now(), now()))
            return get_activity(db, aid)
        if path == "/api/demo" and method == "POST":
            return demo_activity(db)
        match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)(?:/(records|files|report|export))?", path)
        if match:
            aid, action = match.groups()
            activity = get_activity(db, aid)
            if not action and method == "GET":
                return activity
            if not action and method == "PATCH":
                db.execute("UPDATE activities SET activity_name=?,project_name=?,activity_date=?,notes=?,updated_at=? WHERE id=?", (*activity_values(body), now(), aid))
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
                    raise RequestError("Choose a supported Excel, image, audio or video format.")
                try:
                    content = base64.b64decode(body.get("content", ""), validate=True)
                except (ValueError, TypeError):
                    raise RequestError("Invalid file encoding. Upload the file again.")
                if not content or len(content) > MAX_FILE:
                    raise RequestError("File must not be empty and must not exceed 12 MB.")
                fid = "file_" + uuid.uuid4().hex
                stored = fid + ext
                target = DATA / "uploads" / stored
                target.write_bytes(content)
                db.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?)", (fid, aid, name, ALLOWED[ext], len(content), stored, "processing", "", now()))
                try:
                    handler = a_excel_report.parse_excel if ALLOWED[ext] == "excel" else c_media.extract_media
                    result = handler(target, {"activity_id": aid, "file_id": fid, "file_name": name, "activity_name": activity["activity_name"]})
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
                    status = "needs_review" if result["records"] else "awaiting_adapter"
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
        match = re.fullmatch(r"/api/records/(rec_[a-f0-9]+)(?:/(confirm))?", path)
        if match:
            rid, action = match.groups()
            row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
            if not row:
                raise RequestError("Record not found.", 404)
            if action == "confirm" and method == "POST":
                db.execute("UPDATE records SET review_status='confirmed',updated_at=? WHERE id=?", (now(), rid))
                return get_activity(db, row["activity_id"])
            if not action and method == "PATCH":
                original = unpack(row)
                title, fields, source = validate_record({**original, **body, "source": original["source"], "category": original["category"]})
                db.execute("UPDATE records SET title=?,fields_json=?,review_status='pending_review',updated_at=? WHERE id=?", (title, json.dumps(fields, ensure_ascii=False), now(), rid))
                return get_activity(db, row["activity_id"])
        match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)", path)
        if match and method == "GET":
            row = db.execute("SELECT * FROM files WHERE id=?", (match[1],)).fetchone()
            if not row:
                raise RequestError("File not found.", 404)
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
        elif method == "GET" and path in ("/", "/app.js", "/style.css", "/zh.css"):
            name = "index.html" if path == "/" else path[1:]
            content = (ROOT / "static" / name).read_bytes()
            mime = {"index.html": "text/html", "app.js": "text/javascript", "style.css": "text/css", "zh.css": "text/css"}[name] + "; charset=utf-8"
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    init_db()
    print(f"Fieldnote local demo: http://127.0.0.1:{args.port}", flush=True)
    print("Local-only demo. No authentication; do not expose this server to a network.", flush=True)
    with make_server("127.0.0.1", args.port, application) as httpd:
        httpd.serve_forever()
