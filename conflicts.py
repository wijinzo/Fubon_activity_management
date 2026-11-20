"""Data conflicts: places where the activity's data disagree with themselves. Program rules only (no AI here).

Kinds:
- value: the same thing has different values in different places (records describing the same activity /
  date / group, or a clue taken from a transcript or document versus the records).
- logic: numbers that cannot all be true together (questionnaire responses > attendance, person-hours ≠ people ×
  hours, a lecturer's hours > the activity's hours, questionnaire filled before the activity date, an activity
  date outside the reporting period).
- name: two names that differ in one character (e.g. 林志文 / 林治文), probably the same person or organisation.

A value that a source marks as approximate ("大概", "約") and that is within 10% of the other value is shown as
"approx" (information, not a conflict). The program never picks a value: a person adopts one, says both are right
(with a note), or edits the data; every decision can be undone. Decisions are keyed by the conflict's content, so
when the data change the conflict (and its decision) disappear or come back as a new conflict.

Clues (layer 2) come from clues.py: only those of confirmed preparations at their current revision.
"""
import hashlib
import json
import re

from localization import field_label, t

TOLERANCE = 0.10
VALUE_FIELDS = {
    "outputs": ("participant_count", "activity_duration_hours"),
    "inputs": ("personnel_count", "working_hours", "total_person_hours"),
}
_DATE = re.compile(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})")


def init_db(db):
    db.execute("CREATE TABLE IF NOT EXISTS conflict_decisions (activity_id TEXT NOT NULL, conflict_key TEXT NOT NULL, "
               "decision TEXT NOT NULL, choice INTEGER, note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL, "
               "PRIMARY KEY(activity_id, conflict_key))")
    db.execute('CREATE TABLE IF NOT EXISTS conflict_overrides (activity_id TEXT NOT NULL, conflict_key TEXT NOT NULL, payload_json TEXT NOT NULL, PRIMARY KEY(activity_id,conflict_key))')


def _text(value):
    return str(value).strip() if value is not None and str(value).strip() else ""


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _fmt(value):
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _key(rule, refs):
    return hashlib.sha1(json.dumps([rule, sorted(refs)], ensure_ascii=False).encode()).hexdigest()[:16]


def _close(a, b):
    return abs(a - b) <= TOLERANCE * max(abs(a), abs(b))


def _record_item(record, field=None, value=None):
    source = record.get("source") or {}
    return {"value": _fmt(value) if value is not None else "", "field": field, "title": record.get("title") or "",
            "ref": {"record_id": record["id"]}, "file_id": source.get("file_id"),
            "location": " › ".join(x for x in (source.get("file_name"), source.get("sheet_name"),
                                               t("conflict.row", n=source["row_number"]) if source.get("row_number") else "") if x)}


def _clue_item(clue):
    return {"value": clue.get("value_text") or _fmt(clue.get("value")), "field": clue["type"], "title": clue.get("quote") or "",
            "ref": {"clue_id": clue["id"]}, "file_id": clue.get("file_id"), "location": clue.get("location") or "",
            "quote": clue.get("quote"), "approx": bool(clue.get("approx")), "measure": clue.get("measure")}


def load_clues(db, activity_id):
    """Clues of confirmed preparations at their current revision (see clues.current)."""
    import clues
    return clues.current(db, activity_id)


def _active(activity):
    return [r for r in activity["records"] if r["review_status"] != "excluded"]


def _lecturer_name(record):
    match = re.search(r" - 講師 - (.+?)(?: \(\d{4}-\d{2}-\d{2}\))?$", record.get("title") or "")
    return match.group(1).strip() if match else None


def _period(text):
    dates = [(int(y), int(m), int(d)) for y, m, d in _DATE.findall(text or "")]
    if len(dates) >= 2:
        start, end = min(dates), max(dates)
        return f"{start[0]:04d}-{start[1]:02d}-{start[2]:02d}", f"{end[0]:04d}-{end[1]:02d}-{end[2]:02d}"
    years = re.fullmatch(r"\s*(\d{4})\s*(?:年)?\s*", text or "")
    return (f"{years.group(1)}-01-01", f"{years.group(1)}-12-31") if years else None


def _value_conflicts(activity, clues):
    out = []
    groups = {}
    for record in _active(activity):
        fields = record["fields"]
        if record["category"] not in VALUE_FIELDS:
            continue
        source = record.get("source") or {}
        label = _text(fields.get("participant_group") if record["category"] == "outputs" else fields.get("personnel_role"))
        key = (record["category"], _text(source.get("activity_name")), source.get("activity_date"), label)
        groups.setdefault(key, []).append(record)
    for (category, name, date, label), records in groups.items():
        if len(records) < 2:
            continue
        for field in VALUE_FIELDS[category]:
            present = [(r, _number(r["fields"].get(field))) for r in records if _number(r["fields"].get(field)) is not None]
            if len({v for _, v in present}) > 1:
                out.append({"kind": "value", "rule": "same_field", "field": field,
                            "message": t("conflict.same_field", field=field_label(field), subject=" · ".join(x for x in (name, date, label) if x)),
                            "items": [_record_item(r, field, v) for r, v in present]})
    # Clues versus records: attendance, hours and dates of this activity.
    outputs = [r for r in _active(activity) if r["category"] == "outputs"]
    attendance = sum(_number(r["fields"].get("participant_count")) or 0 for r in outputs) if any(
        _number(r["fields"].get("participant_count")) is not None for r in outputs) else None
    hours = [_number(r["fields"].get("activity_duration_hours")) for r in outputs if _number(r["fields"].get("activity_duration_hours")) is not None]
    dates = sorted({(r.get("source") or {}).get("activity_date") for r in outputs} - {None})
    for clue in clues:
        value = clue.get("value")
        if clue["type"] == "participant_count" and clue.get("measure") in ("attendance", "online") and attendance is not None and value is not None:
            other = [_record_item(r, "participant_count", _number(r["fields"].get("participant_count"))) for r in outputs
                     if _number(r["fields"].get("participant_count")) is not None]
            out += _compare(clue, value, attendance, "participant_count", other)
        if clue["type"] == "duration_hours" and hours and value is not None:
            other = [_record_item(r, "activity_duration_hours", _number(r["fields"].get("activity_duration_hours"))) for r in outputs
                     if _number(r["fields"].get("activity_duration_hours")) is not None]
            out += _compare(clue, value, sum(hours), "activity_duration_hours", other)
        if clue["type"] == "date" and dates and clue.get("value_text") and clue["value_text"] not in dates:
            out.append({"kind": "value", "rule": "clue_date", "field": "activity_date",
                        "message": t("conflict.clue_date", date=clue["value_text"], dates="、".join(dates)),
                        "items": [_clue_item(clue)] + [_record_item(r, "activity_date", (r.get("source") or {}).get("activity_date")) for r in outputs]})
    # Clues that disagree with each other (e.g. one says online, another on site).
    modes = [c for c in clues if c["type"] == "mode" and c.get("value_text")]
    if len({c["value_text"] for c in modes}) > 1:
        out.append({"kind": "value", "rule": "clue_mode", "field": "mode", "message": t("conflict.clue_mode"),
                    "items": [_clue_item(c) for c in modes]})
    return out


def _compare(clue, value, total, field, record_items):
    if value == total:
        return []
    approx = bool(clue.get("approx")) and _close(value, total)
    return [{"kind": "approx" if approx else "value", "rule": "clue_" + field, "field": field,
             "message": t("conflict.approx" if approx else "conflict.clue_value", field=field_label(field), clue=_fmt(value), total=_fmt(total)),
             "items": [_clue_item(clue)] + record_items}]


def _logic_conflicts(activity, clues):
    out, records = [], _active(activity)
    outputs = [r for r in records if r["category"] == "outputs"]
    # 1. Questionnaire responses > attendance (records, or attendance clues).
    surveys = [r for r in records if isinstance((r.get("source") or {}).get("survey"), dict) and isinstance(r["source"]["survey"].get("responses"), int)]
    if surveys:
        survey = max(surveys, key=lambda r: r["source"]["survey"]["responses"])
        responses = survey["source"]["survey"]["responses"]
        response_item = {**_record_item(survey, "responses", responses), "title": t("conflict.responses_title")}
        counted = [r for r in outputs if _number(r["fields"].get("participant_count")) is not None]
        if counted:
            attendance = sum(r["fields"]["participant_count"] for r in counted)
            if responses > attendance:
                out.append({"kind": "logic", "rule": "responses_over_attendance", "field": "participant_count",
                            "message": t("conflict.responses_over", responses=responses, attendance=_fmt(attendance)),
                            "items": [response_item] + [_record_item(r, "participant_count", r["fields"]["participant_count"]) for r in counted]})
        for clue in clues:
            if clue["type"] == "participant_count" and clue.get("measure") in ("attendance", "online") and clue.get("value") is not None and responses > clue["value"]:
                approx = bool(clue.get("approx")) and _close(responses, clue["value"])
                out.append({"kind": "approx" if approx else "logic", "rule": "responses_over_attendance", "field": "participant_count",
                            "message": t("conflict.responses_over", responses=responses, attendance=_fmt(clue["value"])),
                            "items": [response_item, _clue_item(clue)]})
    # 2. Person-hours ≠ people × hours.
    for record in records:
        f = record["fields"]
        people, each, total = (_number(f.get(k)) for k in ("personnel_count", "working_hours", "total_person_hours"))
        if None not in (people, each, total) and abs(people * each - total) > 1e-9:
            out.append({"kind": "logic", "rule": "person_hours", "field": "total_person_hours",
                        "message": t("conflict.person_hours", people=_fmt(people), hours=_fmt(each), total=_fmt(total)),
                        "items": [_record_item(record, "total_person_hours", total)]})
    # 3. A lecturer's hours > the activity's hours (same activity and date).
    durations = {}
    for record in outputs:
        hours = _number(record["fields"].get("activity_duration_hours"))
        if hours is not None:
            source = record.get("source") or {}
            durations.setdefault((_text(source.get("activity_name")), source.get("activity_date")), []).append((record, hours))
    for record in records:
        if record["category"] != "inputs" or "講師" not in _text(record["fields"].get("personnel_role")):
            continue
        hours = _number(record["fields"].get("working_hours"))
        source = record.get("source") or {}
        session = durations.get((_text(source.get("activity_name")), source.get("activity_date")))
        if hours is not None and session and hours > max(h for _, h in session):
            out.append({"kind": "logic", "rule": "lecturer_hours", "field": "working_hours",
                        "message": t("conflict.lecturer_hours", hours=_fmt(hours), total=_fmt(max(h for _, h in session))),
                        "items": [_record_item(record, "working_hours", hours)] + [_record_item(r, "activity_duration_hours", h) for r, h in session]})
    # 4. Questionnaire filled before the activity date.
    activity_date = _text(activity.get("activity_date")) or min(((r.get("source") or {}).get("activity_date") for r in outputs
                                                                  if not isinstance((r.get("source") or {}).get("survey"), dict)
                                                                  and (r.get("source") or {}).get("activity_date")), default="")
    for record in surveys:
        date = (record.get("source") or {}).get("activity_date")
        if activity_date and date and date < activity_date:
            out.append({"kind": "logic", "rule": "survey_before_activity", "field": "activity_date",
                        "message": t("conflict.survey_before", survey=date, activity=activity_date),
                        "items": [_record_item(record, "activity_date", date)]})
            break
    # 5. Activity dates outside the reporting period.
    period = _period(activity.get("reporting_period"))
    if period:
        outside = [r for r in records if (r.get("source") or {}).get("activity_date") and not period[0] <= r["source"]["activity_date"] <= period[1]]
        if outside:
            out.append({"kind": "logic", "rule": "outside_period", "field": "activity_date",
                        "message": t("conflict.outside_period", start=period[0], end=period[1]),
                        "items": [_record_item(r, "activity_date", r["source"]["activity_date"]) for r in outside[:20]]})
    return out


def _one_char_apart(a, b):
    return len(a) == len(b) and 2 <= len(a) <= 6 and sum(x != y for x, y in zip(a, b)) == 1


def _name_conflicts(activity, clues):
    names = {}
    for record in _active(activity):
        for name in (_lecturer_name(record), _text(record["fields"].get("organization_name"))):
            if name:
                names.setdefault(name, []).append(_record_item(record, "name", name))
    for clue in clues:
        if clue["type"] in ("person", "organization") and clue.get("value_text"):
            names.setdefault(clue["value_text"], []).append(_clue_item(clue))
    out, seen = [], set()
    for a in names:
        for b in names:
            if a < b and _one_char_apart(a, b) and (a, b) not in seen:
                seen.add((a, b))
                out.append({"kind": "name", "rule": "similar_name", "field": "name", "message": t("conflict.similar_name", a=a, b=b),
                            "items": names[a][:3] + names[b][:3]})
    return out


def compute(db, activity):
    clues = activity["clues"] if "clues" in activity else load_clues(db, activity["id"])
    overrides = [json.loads(r['payload_json']) for r in db.execute('SELECT payload_json FROM conflict_overrides WHERE activity_id=?',(activity['id'],))]
    rejected = {i['ref']['clue_id'] for o in overrides for i in o['conflict']['items'] if i['ref'].get('clue_id')}
    clues = [c for c in clues if c['id'] not in rejected]
    found = _value_conflicts(activity, clues) + _logic_conflicts(activity, clues) + _name_conflicts(activity, clues)
    decisions = {row["conflict_key"]: dict(row) for row in db.execute("SELECT * FROM conflict_decisions WHERE activity_id=?", (activity["id"],))}
    for conflict in found:
        refs = [json.dumps(i["ref"], sort_keys=True) + "=" + i["value"] for i in conflict["items"]]
        conflict["key"] = _key(conflict["rule"], refs)
        decision = decisions.get(conflict["key"])
        conflict["decision"] = {"decision": decision["decision"], "choice": decision["choice"], "note": decision["note"],
                                "updated_at": decision["updated_at"]} if decision else None
        conflict["open"] = conflict["kind"] != "approx" and not decision
    for override in overrides:
        saved = override['conflict']
        saved.update(open=False,decision={**override['decision'],'updated_at':override['timestamp']})
        if not any(c['key']==saved['key'] for c in found):found.append(saved)
    return found


def dispatch(db, method, path, body, api):
    match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/conflicts", path)
    if not match or method != "PATCH":
        return None
    activity = api.get_activity(db, match[1])
    key, decision = body.get("key"), body.get("decision")
    known = {c["key"]: c for c in activity.get("conflicts", [])}
    if key not in known:
        raise api.RequestError("conflict.err.unknown")
    previous = known[key].get("decision")
    if decision in ('reject','manual') or (decision is None and previous and previous['decision'] in ('reject','manual')):
        return resolve_counts(db,activity,known[key],body,api)
    if previous_count_decision(known[key]):raise api.RequestError('count_fix.undo_first',409)

    def log(action, after):
        api.record_event(db, activity["id"], key, action, {"message": known[key]["message"],
                         "values": [i["value"] for i in known[key]["items"]],
                         "changes": [{"field": "decision", "before": previous, "after": after}]}, entity="conflict", label=known[key]["message"])
    if decision is None:
        db.execute("DELETE FROM conflict_decisions WHERE activity_id=? AND conflict_key=?", (activity["id"], key))
        log("conflict_undone", None)
        return api.get_activity(db, activity["id"])
    note = body.get("note") or ""
    choice = body.get("choice")
    if decision not in ("adopt", "both") or not isinstance(note, str) or len(note) > 500:
        raise api.RequestError("conflict.err.invalid")
    if decision == "adopt" and not (isinstance(choice, int) and 0 <= choice < len(known[key]["items"])):
        raise api.RequestError("conflict.err.invalid")
    db.execute("INSERT OR REPLACE INTO conflict_decisions VALUES (?,?,?,?,?,?)",
               (activity["id"], key, decision, choice if decision == "adopt" else None, note.strip(), api.now()))
    log("conflict_decided", {"decision": decision, "adopted": known[key]["items"][choice]["value"] if decision == "adopt" else None, "note": note.strip()})
    return api.get_activity(db, activity["id"])


def resolve_counts(db,activity,conflict,body,api):
    key=conflict['key'];decision=body.get('decision')
    old=db.execute('SELECT payload_json FROM conflict_overrides WHERE activity_id=? AND conflict_key=?',(activity['id'],key)).fetchone()
    if decision is None:
        saved=json.loads(old['payload_json']) if old else None
        if not saved:raise api.RequestError('conflict.err.unknown')
        for original in saved['originals']:
            row=db.execute('SELECT * FROM records WHERE id=?',(original['id'],)).fetchone()
            if not row or row['review_status']!='excluded' or row['fields_json']!=original['fields_json'] or row['source_json']!=original['source_json']:
                raise api.RequestError('count_fix.changed',409)
        rid=saved.get('record_id')
        if rid:
            row=db.execute('SELECT * FROM records WHERE id=?',(rid,)).fetchone()
            if not row or row['fields_json']!=saved['correction_fields'] or row['source_json']!=saved['correction_source']:
                raise api.RequestError('count_fix.changed',409)
            db.execute('DELETE FROM evidence_links WHERE record_id=?',(rid,))
            db.execute('DELETE FROM review_decisions WHERE record_id=?',(rid,))
            db.execute('DELETE FROM records WHERE id=?',(rid,))
        for original in saved['originals']:
            db.execute('UPDATE records SET review_status="pending_review",updated_at=? WHERE id=?',(api.now(),original['id']))
        db.execute('DELETE FROM conflict_overrides WHERE activity_id=? AND conflict_key=?',(activity['id'],key))
        api.record_event(db,activity['id'],key,'count_resolution_undone',{},entity='conflict',label=conflict['message'])
        return api.get_activity(db,activity['id'])
    if old or previous_count_decision(conflict):raise api.RequestError('count_fix.undo_first',409)
    if conflict['field']!='participant_count':raise api.RequestError('conflict.err.invalid')
    note=api.clean_text(body.get('note',''),'basis',500,True)
    spec={'decision':decision,'note':note}
    if decision=='manual':
        measure=body.get('measure');value=body.get('value')
        if measure not in ('attendances','unique_people','session') or type(value) is not int or not 0<=value<=100000000:
            raise api.RequestError('count_fix.invalid')
        scope=api.clean_text(body.get('scope',''),'scope',160,True)
        date=api.clean_text(body.get('date',''),'date',10)
        if measure=='session':
            import datetime
            try:
                if datetime.date.fromisoformat(date).isoformat()!=date:raise ValueError()
            except ValueError:raise api.RequestError('count_fix.date')
        spec.update(measure=measure,value=value,scope=scope,date=date)
    originals=[]
    for rid in {i['ref']['record_id'] for i in conflict['items'] if i['ref'].get('record_id')}:
        row=db.execute('SELECT * FROM records WHERE id=? AND activity_id=?',(rid,activity['id'])).fetchone()
        if row and row['category']=='outputs' and row['review_status']!='excluded':
            originals.append({k:row[k] for k in ('id','fields_json','source_json','review_status')})
    if not originals and not any(i['ref'].get('clue_id') for i in conflict['items']):raise api.RequestError('count_fix.no_outputs')
    for original in originals:
        db.execute('UPDATE records SET review_status="excluded",updated_at=? WHERE id=?',(api.now(),original['id']))
        api.record_event(db,activity['id'],original['id'],'count_not_adopted',{'basis':note},label=conflict['message'])
    saved={'conflict':conflict,'decision':spec,'originals':originals,'timestamp':api.now(),'record_id':None}
    if decision=='manual':
        fields={'participant_group':scope,'activity_name':scope,'participant_count':value if measure!='unique_people' else None,
                'unique_participant_count':value if measure=='unique_people' else None,
                'activity_date':date if measure=='session' else None,'notes':note}
        rid=api.add_record(db,activity['id'],{'category':'outputs','title':str(t('count_fix.title',scope=scope))[:180],
            'fields':fields,'source':{'kind':'manual_count','label':str(t('count_fix.source')),'activity_name':scope,
                                    'activity_date':date if measure=='session' else None,'measure':measure,'conflict_key':key,'basis':note}})
        row=db.execute('SELECT fields_json,source_json FROM records WHERE id=?',(rid,)).fetchone()
        saved.update(record_id=rid,correction_fields=row['fields_json'],correction_source=row['source_json'])
        spec['record_id']=rid
    db.execute('INSERT INTO conflict_overrides VALUES (?,?,?)',(activity['id'],key,json.dumps(saved,ensure_ascii=False)))
    db.execute('DELETE FROM conflict_decisions WHERE activity_id=? AND conflict_key=?',(activity['id'],key))
    api.record_event(db,activity['id'],key,'count_resolved',spec,entity='conflict',label=conflict['message'])
    db.execute('UPDATE activities SET updated_at=? WHERE id=?',(api.now(),activity['id']))
    return api.get_activity(db,activity['id'])


def previous_count_decision(conflict):
    return (conflict.get('decision') or {}).get('decision') in ('reject','manual')
