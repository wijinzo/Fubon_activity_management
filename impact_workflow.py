"""Evidence preparation and human-authored Impact drafts. No model or network calls."""
import hashlib
import json
import re

PURPOSES = {
    "photo": {".png", ".jpg", ".jpeg", ".webp"},
    "audio": {".mp3", ".wav", ".m4a"},
    "document": {".pdf", ".txt", ".docx", ".png", ".jpg", ".jpeg", ".webp"},
    "attendance": {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".xlsx", ".csv"},
    "survey": {".xlsx", ".csv"},
    "excel": {".xlsx", ".xls"},
    "evidence": set(),
}


def init_db(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS file_preparations (
      file_id TEXT PRIMARY KEY, purpose TEXT NOT NULL, payload_json TEXT NOT NULL,
      review_status TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS impact_drafts (
      record_id TEXT PRIMARY KEY, citations_json TEXT NOT NULL, version INTEGER NOT NULL);
    ''')


def validate_purpose(purpose, ext, api):
    if not isinstance(purpose, str) or purpose not in PURPOSES:
        raise api.RequestError("Choose a valid file purpose.")
    if PURPOSES[purpose] and ext not in PURPOSES[purpose]:
        raise api.RequestError("This file format does not match the selected purpose.")
    return purpose


def create_preparation(db, fid, purpose, timestamp):
    db.execute("INSERT INTO file_preparations VALUES (?,?,?,?,?,?)",
               (fid, purpose, json.dumps({"text": "", "location": "", "attendance_rows": [], "survey_rows": []}),
                "pending_review", 1, timestamp))


def preparation(row):
    data = json.loads(row["payload_json"])
    return {"purpose": row["purpose"], "payload": data,
            "review_status": row["review_status"], "revision": row["revision"], "updated_at": row["updated_at"],
            "processing_status": "manual_ready" if data["text"] or data["attendance_rows"] or data["survey_rows"] else
            "not_requested" if row["purpose"] in ("evidence", "excel") else "awaiting_integration",
            "index_status": "not_connected"}


def attendance_summary(rows):
    counts = dict(present=0, absent=0, needs_review=0, ignored=0)
    for row in rows:
        if row["name_unclear"] or row["signature"] == "unclear":
            state = "needs_review"
        elif row["name"]:
            state = "present" if row["signature"] == "present" else "absent"
        else:
            state = "needs_review" if row["signature"] == "present" else "ignored"
        counts[state] += 1
    return counts


def sources(activity):
    """Return source units, not a RAG index. Only same-activity, non-Impact content."""
    result = []

    def add(key, title, text, location, status, file_id, purpose, revision):
        if not text.strip():
            return
        item = dict(key=key, title=title, text=text, location=location, review_status=status,
                    file_id=file_id, purpose=purpose, revision=revision)
        item["fingerprint"] = hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        result.append(item)

    for file in activity["files"]:
        p = file.get("preparation")
        if not p:
            continue
        data = p["payload"]
        add("file:" + file["id"], file["name"], data["text"], data["location"], p["review_status"],
            file["id"], p["purpose"], p["revision"])
        for index, row in enumerate(data["survey_rows"]):
            if not row["answer"].strip():
                continue
            add(f"survey:{file['id']}:{index}", file["name"], f"Question: {row['question']}\nAnswer: {row['answer']}",
                row["response_ref"] or f"Response row {index + 1}", p["review_status"], file["id"], "survey", p["revision"])
        if data["attendance_rows"]:
            summary = attendance_summary(data["attendance_rows"])
            add("attendance:" + file["id"], file["name"], "Attendance review: " + ", ".join(f"{k}: {v}" for k, v in summary.items()),
                "Attendance rows", p["review_status"], file["id"], "attendance", p["revision"])
    for r in activity["records"]:
        if r["category"] == "impact" or r["review_status"] == "excluded":
            continue
        text = "\n".join(f"{activity.get('field_labels', {}).get(k, k)}: {v}" for k, v in r["fields"].items() if v not in (None, ""))
        add("record:" + r["id"], r["title"], text, r["source"].get("label", "Activity record"),
            r["review_status"], r["source"].get("file_id"), "record", r["updated_at"])
    return result


def enrich(db, activity):
    for file in activity["files"]:
        row = db.execute("SELECT * FROM file_preparations WHERE file_id=?", (file["id"],)).fetchone()
        file["preparation"] = preparation(row) if row else None
        if file["preparation"]:
            file["preparation"]["attendance_summary"] = attendance_summary(file["preparation"]["payload"]["attendance_rows"])
    current = {s["key"]: s for s in sources(activity)}
    drafts = {r["record_id"]: r for r in db.execute("SELECT d.* FROM impact_drafts d JOIN records r ON r.id=d.record_id WHERE r.activity_id=?", (activity["id"],))}
    for record in activity["records"]:
        draft = drafts.get(record["id"])
        if draft:
            record["draft_version"] = draft["version"]
            record["citations"] = [{**c, "stale": c["key"] not in current or current[c["key"]]["fingerprint"] != c["fingerprint"]}
                                   for c in json.loads(draft["citations_json"])]
            record["citations_stale"] = any(c["stale"] for c in record["citations"])
            if record["citations_stale"] and record["review_status"] == "confirmed":
                # Effective review status also protects reports after ordinary record edits.
                record["review_status"] = "pending_review"
    activity["ai_capabilities"] = dict(extraction=False, retrieval=False, generation=False, indexing=False)
    return activity


def validate_payload(body, purpose, api):
    payload = body.get("payload")
    if not isinstance(payload, dict) or set(payload) - {"text", "location", "attendance_rows", "survey_rows"}:
        raise api.RequestError("Provide a valid preparation payload.")
    result = {"text": api.clean_text(payload.get("text", ""), "Prepared text", 50000),
              "location": api.clean_text(payload.get("location", ""), "Source location", 300),
              "attendance_rows": [], "survey_rows": []}
    for key, required_purpose in (("attendance_rows", "attendance"), ("survey_rows", "survey")):
        rows = payload.get(key, [])
        if not isinstance(rows, list) or len(rows) > 500 or rows and purpose != required_purpose:
            raise api.RequestError(f"Invalid {key}; use the matching purpose and at most 500 rows.")
        for row in rows:
            if not isinstance(row, dict):
                raise api.RequestError("Each prepared row must be an object.")
            if key == "attendance_rows":
                if row.get("signature") not in ("present", "blank", "unclear") or type(row.get("name_unclear", False)) is not bool:
                    raise api.RequestError("Choose a valid signature and name recognition state.")
                result[key].append(dict(name=api.clean_text(row.get("name", ""), "Name", 160),
                                        signature=row["signature"], name_unclear=row.get("name_unclear", False)))
            else:
                result[key].append({k: api.clean_text(row.get(k, ""), k, limit, True if k == "question" else False)
                                    for k, limit in (("question", 2000), ("answer", 10000), ("response_ref", 160))})
    if len(json.dumps(result, ensure_ascii=False)) > 500000:
        raise api.RequestError("Preparation is too large; split the source into smaller files.")
    return result


def dispatch(db, method, path, body, api):
    match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/(preparation|process|index)", path)
    if match:
        fid, action = match.groups()
        file = db.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        if not file:
            raise api.RequestError("File not found.", 404)
        existing = db.execute("SELECT * FROM file_preparations WHERE file_id=?", (fid,)).fetchone()
        if action in ("process", "index") and method == "POST":
            return {"available": False, "status": "not_connected", "message":
                    "Automatic processing is not connected. Add or review content manually." if action == "process" else
                    "Embedding and indexing are not connected. Evidence can still be selected manually."}
        if action == "preparation" and method == "GET":
            return {"file_id": fid, "preparation": preparation(existing) if existing else None}
        if action == "preparation" and method == "PATCH":
            revision = existing["revision"] if existing else 0
            if type(body.get("revision")) is not int or body["revision"] != revision:
                raise api.RequestError("This source changed. Reopen it before saving.", 409)
            purpose = validate_purpose(body.get("purpose"), api.Path(file["name"]).suffix.lower(), api)
            data = validate_payload(body, purpose, api)
            status = body.get("review_status", "pending_review")
            if status not in ("pending_review", "confirmed"):
                raise api.RequestError("Unknown preparation review state.")
            if status == "confirmed" and not (data["text"] or data["attendance_rows"] or data["survey_rows"]):
                raise api.RequestError("Add content before confirming this source.")
            if status == "confirmed" and attendance_summary(data["attendance_rows"])["needs_review"]:
                raise api.RequestError("Resolve uncertain attendance rows before confirming.")
            timestamp = api.now()
            db.execute("INSERT OR REPLACE INTO file_preparations VALUES (?,?,?,?,?,?)",
                       (fid, purpose, json.dumps(data, ensure_ascii=False), status, revision + 1, timestamp))
            db.execute("UPDATE activities SET updated_at=? WHERE id=?", (timestamp, file["activity_id"]))
            updated = api.get_activity(db, file["activity_id"])
            for record in updated["records"]:
                if record.get("citations_stale"):
                    db.execute("UPDATE records SET review_status='pending_review' WHERE id=? AND review_status='confirmed'", (record["id"],))
            return api.get_activity(db, file["activity_id"])
        raise api.RequestError("Method not supported.", 405)

    match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/(impact-sources|impact-drafts|impact-generate)", path)
    record_match = re.fullmatch(r"/api/records/(rec_[a-f0-9]+)/impact-draft", path)
    if not match and not record_match:
        return None
    record = None
    if record_match:
        row = db.execute("SELECT * FROM records WHERE id=? AND category='impact'", (record_match[1],)).fetchone()
        if not row:
            raise api.RequestError("Impact record not found.", 404)
        aid, action = row["activity_id"], "impact-drafts"
        record = api.unpack(row)
    else:
        aid, action = match.groups()
    activity = api.get_activity(db, aid)
    candidates = sources(activity)
    if action == "impact-sources" and method == "GET":
        return {"activity_id": aid, "sources": candidates, "retrieval_available": False}
    if action == "impact-generate" and method == "POST":
        return {"available": False, "status": "not_connected", "message": "AI generation and RAG are not connected. Write a draft and select evidence manually."}
    if action != "impact-drafts" or method != ("PATCH" if record else "POST"):
        raise api.RequestError("Method not supported.", 405)
    draft = db.execute("SELECT * FROM impact_drafts WHERE record_id=?", (record["id"],)).fetchone() if record else None
    version = draft["version"] if draft else 0
    if type(body.get("version")) is not int or body["version"] != version:
        raise api.RequestError("This draft changed. Reopen it before saving.", 409)
    selections = body.get("selected_sources", [])
    if not isinstance(selections, list) or len(selections) > 100:
        raise api.RequestError("Choose at most 100 evidence sources.")
    by_key, citations, used = {s["key"]: s for s in candidates}, [], set()
    for selection in selections:
        if not isinstance(selection, dict) or not isinstance(selection.get("key"), str):
            raise api.RequestError("Invalid evidence selection.")
        source = by_key.get(selection["key"])
        if not source or source["fingerprint"] != selection.get("fingerprint"):
            raise api.RequestError("Selected evidence changed or is unavailable. Refresh and review it.", 409)
        if source["key"] in used:
            raise api.RequestError("Evidence cannot be selected twice.")
        used.add(source["key"])
        citations.append(source)
    fields = body.get("fields")
    if not isinstance(fields, dict):
        raise api.RequestError("Provide Impact fields.")
    fields = {**(record["fields"] if record else {}), **fields}
    fields["evidence_reference"] = "\n".join(f"[{i}] {c['title']} — {c['location']}\n{c['text']}" for i, c in enumerate(citations, 1)) or fields.get("evidence_reference", "")
    # Keep the existing per-field bound explicit rather than silently truncating citations.
    if len(fields["evidence_reference"]) > 10000:
        raise api.RequestError("Selected evidence is too long. Use fewer sources per Impact record.")
    title = body.get("title", record["title"] if record else "")
    api.validate_record({"category": "impact", "title": title, "fields": fields}, activity["custom_fields"])
    if record:
        rid = record["id"]
        db.execute("UPDATE records SET title=?, fields_json=?, review_status='pending_review',updated_at=? WHERE id=?",
                   (title.strip(), json.dumps(fields, ensure_ascii=False), api.now(), rid))
        api.record_event(db, aid, rid, "edited")
    else:
        rid = api.add_record(db, aid, {"category": "impact", "title": title, "fields": fields,
                                    "source": {"kind": "manual", "label": "Impact workspace"}})
    db.execute("INSERT OR REPLACE INTO impact_drafts VALUES (?,?,?)", (rid, json.dumps(citations, ensure_ascii=False), version + 1))
    db.execute("DELETE FROM evidence_links WHERE record_id=?", (rid,))
    for fid in {c["file_id"] for c in citations if c["file_id"]}:
        db.execute("INSERT INTO evidence_links VALUES (?,?)", (rid, fid))
    return {"record_id": rid, "activity": api.get_activity(db, aid)}
