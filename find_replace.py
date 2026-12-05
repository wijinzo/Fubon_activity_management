"""Find and replace text across one activity's SROI records (like Ctrl+F / Replace all).

POST /api/activities/{id}/replace
  {find, replace, match_case?, fields?}            → preview: every match as {key, record_id, title, field, before, after}
  {find, replace, match_case?, fields?, keys:[…], confirmed:true} → replaces only the chosen matches, in one transaction

Only text values are touched: the record title and string fields. Numbers, dates and stored codes (personnel type,
stage, currency, data nature) are never searched. Excluded and integrated records are left alone. Changed records
return to pending review and the change history keeps before/after per field, as for any edit.
"""
import json
import re

SKIP_FIELDS = {"data_nature", "personnel_type", "contribution_stage", "currency", "activity_date", "attendance_status"}
SKIP_STATUS = {"excluded", "integrated"}
MAX_FIND, MAX_REPLACE, MAX_MATCHES = 200, 500, 2000


def _pattern(body, api):
    find, replace = body.get("find"), body.get("replace", "")
    if not isinstance(find, str) or not find.strip() or len(find) > MAX_FIND:
        raise api.RequestError("replace.err.find")
    if not isinstance(replace, str) or len(replace) > MAX_REPLACE:
        raise api.RequestError("replace.err.replace")
    if type(body.get("match_case", False)) is not bool:
        raise api.RequestError("replace.err.find")
    return re.compile(re.escape(find), 0 if body.get("match_case") else re.IGNORECASE), replace


def _matches(db, aid, body, api):
    pattern, replace = _pattern(body, api)
    only = body.get("fields")
    if only is not None and (not isinstance(only, list) or any(not isinstance(k, str) for k in only)):
        raise api.RequestError("replace.err.fields")
    out = []
    for row in db.execute("SELECT * FROM records WHERE activity_id=? ORDER BY rowid", (aid,)):
        if row["review_status"] in SKIP_STATUS:
            continue
        record = api.unpack(row)
        values = {"title": record["title"], **record["fields"]}
        for field, value in values.items():
            if field in SKIP_FIELDS or not isinstance(value, str) or (only is not None and field not in only):
                continue
            if pattern.search(value):
                after = pattern.sub(lambda _: replace, value)
                out.append({"key": f"{row['id']}:{field}", "record_id": row["id"], "title": record["title"],
                            "category": record["category"], "status": row["review_status"], "field": field,
                            "before": value, "after": after})
    if len(out) > MAX_MATCHES:
        raise api.RequestError("replace.err.too_many")
    return out


def run(db, aid, body, api):
    matches = _matches(db, aid, body, api)
    if body.get("confirmed") is not True:
        return {"matches": matches}
    keys = body.get("keys")
    if not isinstance(keys, list) or not keys or any(not isinstance(k, str) for k in keys) or len(set(keys)) != len(keys):
        raise api.RequestError("replace.err.select")
    chosen = {m["key"]: m for m in matches}
    if any(k not in chosen for k in keys):
        raise api.RequestError("replace.err.changed", 409)  # text changed since the preview
    by_record = {}
    for key in keys:
        by_record.setdefault(chosen[key]["record_id"], []).append(chosen[key])
    custom_fields = api.activity_fields(db, aid)
    timestamp = api.now()
    for rid, items in by_record.items():
        row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
        record = api.unpack(row)
        title, fields = record["title"], dict(record["fields"])
        for item in items:
            if item["field"] == "title":
                title = item["after"]
            else:
                fields[item["field"]] = item["after"]
        title, fields, _ = api.validate_record({**record, "title": title, "fields": fields}, custom_fields)
        db.execute("UPDATE records SET title=?,fields_json=?,review_status='pending_review',updated_at=? WHERE id=?",
                   (title, json.dumps(fields, ensure_ascii=False), timestamp, rid))
        db.execute("DELETE FROM review_decisions WHERE record_id=?", (rid,))
        api.record_event(db, aid, rid, "replaced",
                         {"changes": api.field_changes({"title": record["title"], **record["fields"]}, {"title": title, **fields})},
                         label=title)
    return {"replaced": len(keys), "records": len(by_record), "activity": api.get_activity(db, aid)}
