"""Evidence preparation and human-authored Impact drafts. No model or network calls."""
import hashlib
import json
import re

from localization import t

PURPOSES = {
    "photo": {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"},
    "audio": {".mp3", ".wav", ".m4a"},
    "document": {".pdf", ".txt", ".docx", ".pptx", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"},
    "attendance": {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif", ".xlsx", ".csv"},
    "survey": {".xlsx", ".csv"},
    "excel": {".xlsx", ".xls", ".csv"},
    "evidence": set(),
}


def init_db(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS file_preparations (
      file_id TEXT PRIMARY KEY, purpose TEXT NOT NULL, payload_json TEXT NOT NULL,
      review_status TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS file_preparation_modes (
      file_id TEXT NOT NULL, purpose TEXT NOT NULL, payload_json TEXT NOT NULL,
      PRIMARY KEY(file_id,purpose));
    CREATE TABLE IF NOT EXISTS impact_drafts (
      record_id TEXT PRIMARY KEY, citations_json TEXT NOT NULL, version INTEGER NOT NULL);
    ''')


def validate_purpose(purpose, ext, api):
    if not isinstance(purpose, str) or purpose not in PURPOSES:
        raise api.RequestError("prep.err.purpose")
    if PURPOSES[purpose] and ext not in PURPOSES[purpose]:
        raise api.RequestError("prep.err.purpose_format")
    return purpose


def create_preparation(db, fid, purpose, timestamp):
    db.execute("INSERT INTO file_preparations VALUES (?,?,?,?,?,?)",
               (fid, purpose, json.dumps({"text": "", "location": "", "attendance_rows": [], "survey_rows": []}),
                "pending_review", 1, timestamp))


def preparation(row):
    data = json.loads(row["payload_json"])
    return {"purpose": row["purpose"], "payload": data,
            "review_status": row["review_status"], "revision": row["revision"], "updated_at": row["updated_at"],
            "processing_status": "proposal_prepared" if data.get('proposal_extraction') else
            "photo_described" if data.get('photo_extraction') else
            "transcribed" if data.get("transcription") else
            "attendance_recognized" if data.get('attendance_extraction') else
            "manual_ready" if data["text"] or data["attendance_rows"] or data["survey_rows"] or data.get('attendance_table', {}).get('rows') else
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


FINGERPRINT_KEYS = ("key", "title", "text", "location", "review_status", "file_id", "purpose", "revision")
SUMMARY_CATEGORIES = ("stakeholders", "inputs", "outputs")


# Source units keep their original (English, key-based) wording because their fingerprints protect citations;
# what people and reports read is this translation, made after the fingerprint (and for older saved citations).
_PHRASES = [
    (r"^Records: (\d+)$", r"紀錄數：\1"), (r"^Personnel hours by type: ", "各類人力時數："),
    (r"^Personnel records without person-hours: (\d+)$", r"沒有人時的人力紀錄：\1 筆"), (r"^Resources: ", "物資："),
    (r"^Participant counts by group: ", "各對象參與人次："),
    (r"^Output records without a participant count: (\d+)$", r"沒有參與人數的產出紀錄：\1 筆"),
    (r"^Participant groups: ", "參與對象："), (r"^Organizations: ", "單位："), (r"^Roles: ", "角色："),
    (r"^Question: ", "題目："), (r"^Answer: ", "回答："), (r"^Attendance review: ", "簽到核對："),
    (r" \(total ([\d.]+) person-hours\)", r"（共 \1 人時）"), (r" \(total ([\d.]+) participant attendances\)", r"（共 \1 人次）"),
    (r"type not provided", "類別未填"), (r"group not provided", "對象未填"),
    (r"(：|; )internal ", r"\1內部人力 "), (r"(：|; )external ", r"\1外部人力 "),
]


def display(unit):
    """show_title / show_location / show_text: a source unit or citation in the reader's language (zh-TW only).
    The original title, location and text stay as they are (the fingerprint covers them)."""
    from localization import _lang, field_label, display_text
    if _lang(None) != "zh-TW":
        return {}
    def line(text):
        for pattern, repl in _PHRASES:
            text = re.sub(pattern, repl, text)
        match = re.fullmatch(r"([a-z][a-z0-9_]*): (.*)", text, re.S)
        return f"{field_label(match[1])}：{display_text(match[2], field=match[1])}" if match else text
    def place(text):
        text = re.sub(r" › (stakeholders|inputs|outputs|observations) \(computed\)$", lambda m: f" › {field_label(m[1])}（程式計算）", text)
        text = re.sub(r" › column ([A-Z]+) \(computed\)$", r" › \1 欄（程式計算）", text)
        text = re.sub(r"^Response row (\d+)$", r"第 \1 份回覆", text)
        return {"Activity records": "活動紀錄", "Activity record": "活動紀錄", "Attendance rows": "簽到列"}.get(text, re.sub(r"^Activity records › ", "活動紀錄 › ", text))
    title = re.sub(r"^Program summary — (\w+)$", lambda m: f"程式摘要 — {field_label(m[1])}", unit.get("title") or "")
    title = re.sub(r" — statistics$", " — 統計", title)
    return {"show_title": title, "show_location": place(unit.get("location") or ""),
            "show_text": "\n".join(line(x) for x in (unit.get("text") or "").split("\n"))}


def _number(value):
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _summary_text(category, records):
    """Program-computed totals so numbers survive when individual records are many. Not an interpretation."""
    def numeric(value):
        return type(value) in (int, float)
    lines = [f"Records: {len(records)}"]
    if category == "inputs":
        hours, missing = {}, 0
        for r in records:
            f = r["fields"]
            if not any(f.get(k) not in (None, "") for k in ("personnel_type", "personnel_role", "personnel_count", "working_hours", "total_person_hours")):
                continue
            if numeric(f.get("total_person_hours")):
                kind = f.get("personnel_type") or "type not provided"
                hours[kind] = hours.get(kind, 0) + f["total_person_hours"]
            else:
                missing += 1
        if hours:
            lines.append("Personnel hours by type: " + "; ".join(f"{k} {_number(v)}" for k, v in hours.items())
                         + f" (total {_number(sum(hours.values()))} person-hours)")
        if missing:
            lines.append(f"Personnel records without person-hours: {missing}")
        resources = {}
        for r in records:
            f = r["fields"]
            if f.get("resource_item") and numeric(f.get("resource_quantity")):
                key = (f["resource_item"], f.get("resource_unit") or "")
                resources[key] = resources.get(key, 0) + f["resource_quantity"]
        if resources:
            lines.append("Resources: " + "; ".join(f"{item} {_number(q)}{(' ' + unit) if unit else ''}" for (item, unit), q in resources.items()))
    elif category == "outputs":
        groups, missing = {}, 0
        for r in records:
            f = r["fields"]
            if numeric(f.get("participant_count")):
                kind = f.get("participant_group") or "group not provided"
                groups[kind] = groups.get(kind, 0) + f["participant_count"]
            else:
                missing += 1
        if groups:
            lines.append("Participant counts by group: " + "; ".join(f"{k} {_number(v)}" for k, v in groups.items())
                         + f" (total {_number(sum(groups.values()))} participant attendances)")
        if missing:
            lines.append(f"Output records without a participant count: {missing}")
    else:
        for key, title in (("participant_group", "Participant groups"), ("organization_name", "Organizations"), ("personnel_role", "Roles")):
            values = {}
            for r in records:
                value = r["fields"].get(key)
                if value not in (None, ""):
                    values[str(value)] = values.get(str(value), 0) + 1
            if values:
                lines.append(f"{title}: " + "; ".join(f"{k} ({v})" for k, v in values.items()))
    return "\n".join(lines) if len(lines) > 1 else ""


def sources(activity):
    """Return source units, not a RAG index. Only same-activity, non-Impact content.

    Every unit carries group metadata (file, category, column/question) for the source tree. The fingerprint
    covers only FINGERPRINT_KEYS, so the citation contract is unchanged by the extra metadata."""
    from adapters import survey
    result = []
    files = {f["id"]: f for f in activity["files"]}

    def group(file_id, category, column, column_label):
        file = files.get(file_id)
        return {"file_id": file_id if file else None, "file_name": file["name"] if file else None,
                "category": category, "column": column, "column_label": column_label}

    def add(key, title, text, location, status, file_id, purpose, revision, unit_group, **extra):
        if not text.strip():
            return
        item = dict(key=key, title=title, text=text, location=location, review_status=status,
                    file_id=file_id, purpose=purpose, revision=revision)
        item["fingerprint"] = hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        item.update(extra, group=unit_group)
        result.append(item)

    for file in activity["files"]:
        p = file.get("preparation")
        if not p:
            continue
        data = p["payload"]
        if data.get("transcript_segments"):
            # Audio transcription: one unit per segment (or a few consecutive ones) instead of the whole text.
            from adapters import audio_transcribe
            for unit in audio_transcribe.source_units(file, p):
                add(unit["key"], unit["title"], unit["text"], unit["location"], p["review_status"], file["id"], "audio",
                    p["revision"], group(file["id"], "observations", "transcript", t("group.transcript")), start=unit["start"], end=unit["end"])
        else:
            add("file:" + file["id"], file["name"], data["text"], data["location"], p["review_status"],
                file["id"], p["purpose"], p["revision"], group(file["id"], "observations", "prepared", t("group.prepared")))
        for index, row in enumerate(data["survey_rows"]):
            if not row["answer"].strip():
                continue
            add(f"survey:{file['id']}:{index}", file["name"], f"Question: {row['question']}\nAnswer: {row['answer']}",
                row["response_ref"] or f"Response row {index + 1}", p["review_status"], file["id"], "survey", p["revision"],
                group(file["id"], "observations", "question:" + row["question"][:200], row["question"][:200]))
        if data["attendance_rows"]:
            summary = attendance_summary(data["attendance_rows"])
            add("attendance:" + file["id"], file["name"], "Attendance review: " + ", ".join(f"{k}: {v}" for k, v in summary.items()),
                "Attendance rows", p["review_status"], file["id"], "attendance", p["revision"],
                group(file["id"], "outputs", "attendance", t("group.attendance")))
        if data.get('attendance_table'):
            import attendance
            stats = attendance.summary(data['attendance_table'])
            # Only computed statistics enter the Impact context, never names or signatures.
            text = json.dumps(stats, ensure_ascii=False)
            add('attendance:' + file['id'] + ':sessions', file['name'], text, data['location'] or file['name'],
                p['review_status'], file['id'], 'attendance', p['revision'],
                group(file['id'], 'outputs', 'attendance', t('group.attendance')))
    usable = [r for r in activity["records"] if r["category"] != "impact" and r["review_status"] != "excluded"]
    for r in usable:
        text = "\n".join(f"{activity.get('field_labels', {}).get(k, k)}: {v}" for k, v in r["fields"].items() if v not in (None, ""))
        source, file_id = r["source"], r["source"].get("file_id")
        question = source.get("survey", {}).get("question")
        if question:
            unit_group = group(file_id, r["category"], f"{source.get('sheet_name')}:{source['survey'].get('column')}", question[:200])
        elif source.get("sheet_name"):
            unit_group = group(file_id, r["category"], "sheet:" + source["sheet_name"], source["sheet_name"])
        else:
            unit_group = group(file_id, r["category"], "records", t("group.records"))
        add("record:" + r["id"], r["title"], text, source.get("label", "Activity record"),
            r["review_status"], file_id, "record", r["updated_at"], unit_group, review_ids=[r["id"]])
        file_name = files.get(file_id, {}).get("name", "Questionnaire")
        for response in source.get("responses") or []:
            if not isinstance(response, dict) or not str(response.get("text", "")).strip():
                continue
            add(f"response:{file_id}:{source.get('sheet_name')}:{response.get('cell')}",
                f"{response.get('respondent_id')} — {(question or r['title'])[:80]}",
                f"Question: {question or r['title']}\nAnswer: {response['text']}",
                f"{file_name} › {source.get('sheet_name')} › {response.get('cell')}",
                r["review_status"], file_id, "survey", r["updated_at"], unit_group,
                respondent_id=response.get("respondent_id"), review_ids=[r["id"]])
    # Program-computed summaries per file and category.
    buckets = {}
    for r in usable:
        if r["category"] in SUMMARY_CATEGORIES:
            buckets.setdefault((r["source"].get("file_id") if r["source"].get("file_id") in files else None, r["category"]), []).append(r)
    for (file_id, category), records in buckets.items():
        text = _summary_text(category, records)
        status = "confirmed" if all(r["review_status"] == "confirmed" for r in records) else "pending_review"
        place = files[file_id]["name"] if file_id else "Activity records"
        add(f"summary:{file_id or 'activity'}:{category}", f"Program summary — {category}", text, f"{place} › {category} (computed)",
            status, file_id, "summary", f"{len(records)}:{max(r['updated_at'] for r in records)}",
            group(file_id, category, "summary", t("group.summary")), review_ids=[r["id"] for r in records])
    # Column statistics stored with each questionnaire import.
    for file in activity["files"]:
        for sheet in file.get("survey_stats") or []:
            for item in sheet["columns"]:
                if item.get("identity") or not item.get("answered") or item.get("type") in ("metadata", "excluded"):
                    continue
                # Verify this question independently of inferred SROI uses and
                # other questions. Ratings are factual statistics here, not an
                # Impact narrative being used as evidence for itself.
                records = [r for r in activity['records'] if r['source'].get('file_id') == file['id']
                           and r['source'].get('sheet_name') == sheet['sheet_name']
                           and r['source'].get('survey', {}).get('column') == item['column']
                           and not r['source'].get('survey', {}).get('superseded_settings_version')
                           and r['source'].get('survey', {}).get('rule')]
                status = 'confirmed' if records and all(r['review_status'] == 'confirmed' for r in records) else 'pending_review'
                add(f"stats:{file['id']}:{sheet['sheet_name']}:{item['column']}", f"{item['header'][:80]} — statistics",
                    f"{item['header']}\n{survey.statistics_text(item)}",
                    f"{file['name']} › {sheet['sheet_name']} › column {item['letter']} (computed)", status, file["id"], "statistics",
                    sheet["updated_at"], group(file["id"], "observations", f"{sheet['sheet_name']}:{item['column']}", item["header"][:200]),
                    review_ids=[r["id"] for r in records])
    return result


def enrich(db, activity):
    for file in activity["files"]:
        row = db.execute("SELECT * FROM file_preparations WHERE file_id=?", (file["id"],)).fetchone()
        file["preparation"] = preparation(row) if row else None
        if file["preparation"]:
            # Older uploads recorded a generic "not connected" notice even for implemented handlers.
            status = file["preparation"]["processing_status"]
            notice = t("file.processing_pending" if status in ("awaiting_integration","not_requested") else "file.content_prepared")
            for item in file.get("warning_items", []):
                if item.get("code") in ("file.processing_not_connected","file.processing_pending"):
                    item.update(code=notice.key,message=str(notice))
            if "warning_items" in file:
                file["warning"] = " ".join(item["message"] for item in file["warning_items"])
            file["preparation"]["attendance_summary"] = attendance_summary(file["preparation"]["payload"]["attendance_rows"])
            table = file['preparation']['payload'].get('attendance_table')
            if table:
                import attendance
                file['preparation']['participation_summary'] = attendance.summary(table)
    current = {s["key"]: s for s in sources(activity)}
    drafts = {r["record_id"]: r for r in db.execute("SELECT d.* FROM impact_drafts d JOIN records r ON r.id=d.record_id WHERE r.activity_id=?", (activity["id"],))}
    for record in activity["records"]:
        draft = drafts.get(record["id"])
        if draft:
            record["draft_version"] = draft["version"]
            record["citations"] = [{**c, **display(c), "stale": c["key"] not in current or current[c["key"]]["fingerprint"] != c["fingerprint"]}
                                   for c in json.loads(draft["citations_json"])]
            record["citations_stale"] = any(c["stale"] for c in record["citations"])
            if record["citations_stale"] and record["review_status"] == "confirmed":
                # Effective review status also protects reports after ordinary record edits.
                record["review_status"] = "pending_review"
    activity["ai_capabilities"] = dict(extraction=False, retrieval=False, generation=False, indexing=False)
    return activity


def validate_payload(body, purpose, api):
    payload = body.get("payload")
    if not isinstance(payload, dict) or set(payload) - {"text", "location", "attendance_rows", "survey_rows",
                                                        "transcript_segments", "transcription", "attendance_table", "attendance_extraction", "photo_extraction", "proposal_items", "proposal_extraction", "report_items", "report_items_reviewed"}:
        raise api.RequestError("prep.err.payload")
    result = {"text": api.clean_text(payload.get("text", ""), "prepared_text", 50000),
              "location": api.clean_text(payload.get("location", ""), "source_location", 300),
              "attendance_rows": [], "survey_rows": []}
    for key, required_purpose in (("attendance_rows", "attendance"), ("survey_rows", "survey")):
        rows = payload.get(key, [])
        if not isinstance(rows, list) or len(rows) > 500 or rows and purpose != required_purpose:
            raise api.RequestError("prep.err.rows", column=key)
        for row in rows:
            if not isinstance(row, dict):
                raise api.RequestError("prep.err.row_object")
            if key == "attendance_rows":
                if row.get("signature") not in ("present", "blank", "unclear") or type(row.get("name_unclear", False)) is not bool:
                    raise api.RequestError("prep.err.signature")
                result[key].append(dict(name=api.clean_text(row.get("name", ""), "name", 160),
                                        signature=row["signature"], name_unclear=row.get("name_unclear", False)))
            else:
                result[key].append({k: api.clean_text(row.get(k, ""), k, limit, True if k == "question" else False)
                                    for k, limit in (("question", 2000), ("answer", 10000), ("response_ref", 160))})
    from adapters import audio_transcribe
    segments = audio_transcribe.validate_segments(payload.get("transcript_segments"), purpose, api)
    if segments:  # Transcript text is derived from the edited segments; provenance is kept by the server.
        result.update(text=audio_transcribe.joined_text(segments), transcript_segments=segments)
    if payload.get('attendance_table') is not None:
        import attendance
        if purpose != 'attendance' or result['attendance_rows']:
            raise api.RequestError('attendance.err.table')
        result['attendance_table'] = attendance.validate(payload['attendance_table'], api)
    if 'proposal_items' in payload:
        import proposal
        if purpose!='document':raise api.RequestError('proposal.err.items')
        result['proposal_items']=proposal.validate_items(payload['proposal_items'],api)
        result['text']=proposal.as_text(result['proposal_items'])
    if 'report_items' in payload:
        import document_report
        if purpose != 'document': raise api.RequestError('document_report.err.items')
        result['report_items'] = document_report.validate_items(payload['report_items'], api)
        result['text'] = '\n\n'.join(filter(None, (result['text'], document_report.as_text(result['report_items']))))
    if 'report_items_reviewed' in payload:
        if purpose != 'document' or type(payload['report_items_reviewed']) is not bool:
            raise api.RequestError('document_report.err.items')
        result['report_items_reviewed'] = payload['report_items_reviewed']
    if len(json.dumps(result, ensure_ascii=False)) > 500000:
        raise api.RequestError("prep.err.too_large")
    return result


def switch_preparation_purpose(db, fid, body, api):
    file=db.execute('SELECT * FROM files WHERE id=?',(fid,)).fetchone()
    if not file:raise api.RequestError('err.file_not_found',404)
    existing=db.execute('SELECT * FROM file_preparations WHERE file_id=?',(fid,)).fetchone()
    revision=existing['revision'] if existing else 0
    if type(body.get('revision')) is not int or body['revision']!=revision:
        raise api.RequestError('prep.err.changed',409)
    purpose=validate_purpose(body.get('purpose'),api.Path(file['name']).suffix.lower(),api)
    if existing and purpose==existing['purpose']:return api.get_activity(db,file['activity_id'])
    if body.get('confirmed') is not True:raise api.RequestError('prep.err.purpose_confirmation')
    if existing:
        db.execute('INSERT OR REPLACE INTO file_preparation_modes VALUES (?,?,?)',(fid,existing['purpose'],existing['payload_json']))
    saved=db.execute('SELECT payload_json FROM file_preparation_modes WHERE file_id=? AND purpose=?',(fid,purpose)).fetchone()
    payload=saved['payload_json'] if saved else json.dumps({'text':'','location':'','attendance_rows':[],'survey_rows':[]})
    timestamp=api.now()
    db.execute('INSERT OR REPLACE INTO file_preparations VALUES (?,?,?,?,?,?)',(fid,purpose,payload,'pending_review',revision+1,timestamp))
    import attendance
    attendance.invalidate(db,fid,api)
    import document_report
    document_report.invalidate(db,fid,api)
    api.record_event(db,file['activity_id'],fid,'preparation_saved',{'changes':[{'field':'purpose','before':existing['purpose'] if existing else None,'after':purpose}],
        'revision':revision+1,'restored':bool(saved)},entity='file',label=file['name'])
    db.execute('UPDATE activities SET updated_at=? WHERE id=?',(timestamp,file['activity_id']))
    updated=api.get_activity(db,file['activity_id'])
    for record in updated['records']:
        if record.get('citations_stale'):
            db.execute("UPDATE records SET review_status='pending_review' WHERE id=? AND review_status='confirmed'",(record['id'],))
    return api.get_activity(db,file['activity_id'])


def dispatch(db, method, path, body, api):
    purpose_match=re.fullmatch(r'/api/files/(file_[a-f0-9]+)/preparation-purpose',path)
    if purpose_match and method=='POST':
        db.execute('BEGIN IMMEDIATE')
        return switch_preparation_purpose(db,purpose_match[1],body,api)
    import document_report
    report_result = document_report.dispatch(db, method, path, body, api)
    if report_result is not None: return report_result
    apply_match = re.fullmatch(r'/api/files/(file_[a-f0-9]+)/document-apply', path)
    if apply_match:
        if method != 'POST': raise api.RequestError('err.method_not_supported', 405)
        import proposal
        return proposal.apply_to_activity(db, apply_match[1], body, api)
    document_match=re.fullmatch(r'/api/files/(file_[a-f0-9]+)/document-pages(?:/(\d{1,3}))?',path)
    if document_match:
        if method!='GET':raise api.RequestError('err.method_not_supported',405)
        import proposal
        return proposal.preview(db,document_match[1],int(document_match[2]) if document_match[2] else None,api)
    name_match = re.fullmatch(r'/api/files/(file_[a-f0-9]+)/attendance-names/([0-9]{1,2})', path)
    if name_match and method == 'POST':
        import attendance
        return attendance.pdf_preview(db, name_match[1], int(name_match[2]), api, body.get('boxes', []))
    pdf_match = re.fullmatch(r'/api/files/(file_[a-f0-9]+)/attendance-pages(?:/(\d{1,3}))?', path)
    if pdf_match:
        if method != 'GET':
            raise api.RequestError('err.method_not_supported', 405)
        import attendance
        return attendance.pdf_preview(db, pdf_match[1], int(pdf_match[2]) if pdf_match[2] else None, api)
    match = re.fullmatch(r"/api/files/(file_[a-f0-9]+)/(preparation|process|index|attendance-export)", path)
    if match:
        fid, action = match.groups()
        if method=='PATCH' and action=='preparation' and not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        file = db.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        if not file:
            raise api.RequestError("err.file_not_found", 404)
        existing = db.execute("SELECT * FROM file_preparations WHERE file_id=?", (fid,)).fetchone()
        if action == 'attendance-export' and method == 'POST':
            import attendance
            return attendance.export(db, file, existing, body, api)
        if action == "process" and method == "POST":
            import proposal
            handled=proposal.process(db,file,existing,body,api)
            if handled is not None:return handled
            import photo
            handled = photo.process(db, file, existing, body, api)
            if handled is not None:
                return handled
            import attendance
            handled = attendance.process(db, file, existing, body, api)
            if handled is not None:
                return handled
            from adapters import audio_transcribe
            handled = audio_transcribe.process(db, file, existing, body, api)
            if handled is not None:
                return handled
        if action in ("process", "index") and method == "POST":
            return {"available": False, "status": "not_connected", "message":
                    t("prep.process_not_connected") if action == "process" else t("prep.index_not_connected"),
                    "code": "prep.process_not_connected" if action == "process" else "prep.index_not_connected"}
        if action == "preparation" and method == "GET":
            return {"file_id": fid, "preparation": preparation(existing) if existing else None}
        if action == "preparation" and method == "PATCH":
            revision = existing["revision"] if existing else 0
            if type(body.get("revision")) is not int or body["revision"] != revision:
                raise api.RequestError("prep.err.changed", 409)
            purpose = validate_purpose(body.get("purpose"), api.Path(file["name"]).suffix.lower(), api)
            data = validate_payload(body, purpose, api)
            if purpose=='document' and existing and existing['purpose']=='document':
                provenance=json.loads(existing['payload_json']).get('proposal_extraction')
                if provenance:data['proposal_extraction']=provenance
            if purpose == 'photo' and existing and existing['purpose'] == 'photo':
                provenance = json.loads(existing['payload_json']).get('photo_extraction')
                if provenance:
                    data['photo_extraction'] = provenance
            if data.get("transcript_segments") and existing:
                previous = json.loads(existing["payload_json"]).get("transcription")
                if previous:
                    data["transcription"] = previous
            status = body.get("review_status", "pending_review")
            if status not in ("pending_review", "confirmed"):
                raise api.RequestError("prep.err.review_state")
            sheet = data.get('attendance_table', {})
            publish = body.get('publish_attendance') is True
            if publish and (purpose != 'attendance' or not sheet or status != 'confirmed'):
                raise api.RequestError('attendance.err.table')
            counted = sheet.get('rows') or 'total_count' in sheet or (sheet.get('sessions') and all('count' in s for s in sheet['sessions']))
            if status == "confirmed" and not (data["text"] or data["attendance_rows"] or data["survey_rows"] or counted):
                raise api.RequestError("prep.err.empty")
            if status == "confirmed" and attendance_summary(data["attendance_rows"])["needs_review"]:
                raise api.RequestError("prep.err.attendance_uncertain")
            if data.get('attendance_table'):
                import attendance
                if status == 'confirmed' and not publish and (not data['attendance_table']['columns_verified'] or attendance.summary(data['attendance_table'])['needs_review']):
                    raise api.RequestError('attendance.err.columns')
                if existing:
                    provenance = json.loads(existing['payload_json']).get('attendance_extraction')
                    if provenance:
                        data['attendance_extraction'] = provenance
            timestamp = api.now()
            db.execute("INSERT OR REPLACE INTO file_preparations VALUES (?,?,?,?,?,?)",
                       (fid, purpose, json.dumps(data, ensure_ascii=False), status, revision + 1, timestamp))
            if purpose == 'document' and data.get('proposal_extraction'):
                import proposal
                proposal.auto_fill_activity(db, file, data.get('proposal_items', []), revision + 1, api)
            old = json.loads(existing["payload_json"]) if existing else {}
            import attendance
            attendance.invalidate(db, fid, api)
            document_report.invalidate(db, fid, api)
            changes = api.field_changes({"status": existing["review_status"] if existing else None, "purpose": existing["purpose"] if existing else None,
                                         "text": old.get("text"), "location": old.get("location")},
                                        {"status": status, "purpose": purpose, "text": data.get("text"), "location": data.get("location")})
            if (old.get("attendance_rows") or []) != data["attendance_rows"]:
                changes.append({"field": "attendance_rows", "before": len(old.get("attendance_rows") or []), "after": len(data["attendance_rows"])})
            if (old.get("survey_rows") or []) != data["survey_rows"]:
                changes.append({"field": "survey_rows", "before": len(old.get("survey_rows") or []), "after": len(data["survey_rows"])})
            api.record_event(db, file["activity_id"], fid, "preparation_saved", {"changes": changes, "revision": revision + 1}, entity="file", label=file["name"])
            db.execute("UPDATE activities SET updated_at=? WHERE id=?", (timestamp, file["activity_id"]))
            if publish:
                prep = db.execute('SELECT * FROM file_preparations WHERE file_id=?',(fid,)).fetchone()
                attendance.export(db,file,prep,{'revision':revision+1},api,publish=True)
            updated = api.get_activity(db, file["activity_id"])
            for record in updated["records"]:
                if record.get("citations_stale"):
                    db.execute("UPDATE records SET review_status='pending_review' WHERE id=? AND review_status='confirmed'", (record["id"],))
            return api.get_activity(db, file["activity_id"])
        raise api.RequestError("err.method_not_supported", 405)

    match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/(impact-sources|impact-drafts|impact-generate)", path)
    record_match = re.fullmatch(r"/api/records/(rec_[a-f0-9]+)/impact-draft", path)
    if not match and not record_match:
        return None
    record = None
    if record_match:
        row = db.execute("SELECT * FROM records WHERE id=? AND category='impact'", (record_match[1],)).fetchone()
        if not row:
            raise api.RequestError("draft.err.impact_not_found", 404)
        aid, action = row["activity_id"], "impact-drafts"
        record = api.unpack(row)
    else:
        aid, action = match.groups()
    activity = api.get_activity(db, aid)
    candidates = sources(activity)
    if action == "impact-sources" and method == "GET":
        return {"activity_id": aid, "sources": [{**c, **display(c)} for c in candidates], "retrieval_available": False}
    if action == "impact-generate" and method == "POST":
        return {"available": False, "status": "not_connected", "message": t("prep.generate_not_connected"), "code": "prep.generate_not_connected"}
    if action != "impact-drafts" or method != ("PATCH" if record else "POST"):
        raise api.RequestError("err.method_not_supported", 405)
    draft = db.execute("SELECT * FROM impact_drafts WHERE record_id=?", (record["id"],)).fetchone() if record else None
    version = draft["version"] if draft else 0
    if type(body.get("version")) is not int or body["version"] != version:
        raise api.RequestError("draft.err.changed", 409)
    selections = body.get("selected_sources", [])
    if not isinstance(selections, list) or len(selections) > 100:
        raise api.RequestError("draft.err.too_many_sources")
    by_key, citations, used = {s["key"]: s for s in candidates}, [], set()
    for selection in selections:
        if not isinstance(selection, dict) or not isinstance(selection.get("key"), str):
            raise api.RequestError("draft.err.invalid_selection")
        source = by_key.get(selection["key"])
        if not source or source["fingerprint"] != selection.get("fingerprint"):
            raise api.RequestError("draft.err.source_changed", 409)
        if source["key"] in used:
            raise api.RequestError("draft.err.selected_twice")
        used.add(source["key"])
        citations.append(source)
    fields = body.get("fields")
    if not isinstance(fields, dict):
        raise api.RequestError("draft.err.fields")
    fields = {**(record["fields"] if record else {}), **fields}
    shown = [{**c, **{k[5:]: v for k, v in display(c).items()}} for c in citations]
    fields["evidence_reference"] = "\n".join(f"[{i}] {c['title']} — {c['location']}\n{c['text']}" for i, c in enumerate(shown, 1)) or fields.get("evidence_reference", "")
    # Keep the existing per-field bound explicit rather than silently truncating citations.
    if len(fields["evidence_reference"]) > 10000:
        raise api.RequestError("draft.err.evidence_too_long")
    title = body.get("title", record["title"] if record else "")
    api.validate_record({"category": "impact", "title": title, "fields": fields}, activity["custom_fields"])
    if record:
        rid = record["id"]
        db.execute("UPDATE records SET title=?, fields_json=?, review_status='pending_review',updated_at=? WHERE id=?",
                   (title.strip(), json.dumps(fields, ensure_ascii=False), api.now(), rid))
        old_keys = [c["key"] for c in json.loads(draft["citations_json"])] if draft else []
        new_keys = [c["key"] for c in citations]
        changes = api.field_changes({"title": record["title"], **{k: v for k, v in record["fields"].items() if k != "evidence_reference"}},
                                    {"title": title.strip(), **{k: v for k, v in fields.items() if k != "evidence_reference"}})
        if old_keys != new_keys:
            titles = {c["key"]: c["title"] for c in [*json.loads(draft["citations_json"] if draft else "[]"), *citations]}
            changes.append({"field": "citations", "before": [titles.get(k, k) for k in old_keys], "after": [titles.get(k, k) for k in new_keys]})
        api.record_event(db, aid, rid, "edited", {"changes": changes}, label=title.strip())
    else:
        rid = api.add_record(db, aid, {"category": "impact", "title": title, "fields": fields,
                                    "source": {"kind": "manual", "label": str(t("source.impact_workspace", "en"))}})
    db.execute("INSERT OR REPLACE INTO impact_drafts VALUES (?,?,?)", (rid, json.dumps(citations, ensure_ascii=False), version + 1))
    db.execute("DELETE FROM evidence_links WHERE record_id=?", (rid,))
    for fid in {c["file_id"] for c in citations if c["file_id"]}:
        db.execute("INSERT INTO evidence_links VALUES (?,?)", (rid, fid))
    return {"record_id": rid, "activity": api.get_activity(db, aid)}
