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

Clues (layer 2) come from clues.py: only verified clues of confirmed preparations at their current revision.
"""
import hashlib
import json
import re
import document_report

from localization import field_label, t

TOLERANCE = 0.10
VALUE_FIELDS = {
    "outputs": ("participant_count", "activity_duration_hours"),
    "inputs": ("personnel_count", "working_hours", "total_person_hours"),
}
# Counts compared by same_field, never part of a row's identity.
COUNT_FIELDS = {"participant_count", "activity_duration_hours", "personnel_count", "working_hours", "total_person_hours",
                "unique_participant_count"}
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


def _descriptor(record):
    """What the row describes: every non-count field (school, notes, type...), who is counted, and where it sits."""
    source = record.get("source") or {}
    fields = {k: _text(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else _fmt(v)
              for k, v in record["fields"].items() if k not in COUNT_FIELDS}
    people = source.get("people_keys")
    desc = {"fields": {k: v for k, v in fields.items() if v},
            "people": json.dumps(sorted(people) if isinstance(people, list) else people, ensure_ascii=False, sort_keys=True) if people else None,
            "row": (source.get("file_id"), source.get("sheet_name"), source.get("row_number")) if source.get("file_id") and source.get("row_number") else None}
    return desc


def _same_row(a, b):
    """Two records describe the same thing (so different counts need a look) only when:
    - their people lists match: one naming people and the other not is different;
    - no other field filled in on both differs (a blank school or note is unknown, not different)."""
    if (a["people"] or b["people"]) and a["people"] != b["people"]:
        return False
    return all(a["fields"][k] == b["fields"][k] for k in a["fields"].keys() & b["fields"].keys())


def _same_rows(records):
    """Split records into clusters whose rows all describe the same thing (first fit, in record order)."""
    clusters = []
    for record in records:
        desc = _descriptor(record)
        home = next((c for c in clusters if all(_same_row(desc, d) for _, d in c)), None)
        (home.append((record, desc)) if home else clusters.append([(record, desc)]))
    return [[r for r, _ in c] for c in clusters]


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
    return [r for r in activity["records"] if r["review_status"] != "excluded" and r["fields"].get("data_nature", "actual") == "actual"]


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
        if record["category"] not in VALUE_FIELDS or document_report.links(record):
            continue
        source = record.get("source") or {}
        label = _text(fields.get("participant_group") if record["category"] == "outputs" else fields.get("personnel_role"))
        key = (record["category"], _text(source.get("activity_name")), source.get("activity_date"), label)
        groups.setdefault(key, []).append(record)
    for (category, name, date, label), group in groups.items():
        # Rows of one group that differ in another field (a different school, notes, people) are different rows.
        for records in _same_rows(group):
            if len(records) < 2:
                continue
            # One card per row: all differing counts of the same records together.
            differing, legacy = [], []
            for field in VALUE_FIELDS[category]:
                present = [(r, _number(r["fields"].get(field))) for r in records if _number(r["fields"].get(field)) is not None]
                if len({v for _, v in present}) > 1:
                    differing.append(field)
                    legacy.append(_key("same_field", [json.dumps({"record_id": r["id"]}, sort_keys=True) + "=" + _fmt(v) for r, v in present]))
            if not differing:
                continue
            involved = [r for r in records if any(_number(r["fields"].get(f)) is not None for f in differing)]
            items = []
            for r in involved:
                item = _record_item(r, differing[0])
                item["value"] = " · ".join(f"{field_label(f)} {_fmt(r['fields'][f])}" if len(differing) > 1 else _fmt(r["fields"][f])
                                           for f in differing if _number(r["fields"].get(f)) is not None)
                items.append(item)
            fields_text = "、".join(str(field_label(f)) for f in differing)
            subject = " · ".join(x for x in (name, date, label) if x)
            places = {(r.get("source") or {}).get("file_id") and ((r["source"]["file_id"], r["source"].get("sheet_name"))) for r in involved}
            rows = sorted({(r.get("source") or {}).get("row_number") for r in involved} - {None})
            if len(places) == 1 and None not in places and len(rows) == len(involved):
                # Rows of one worksheet alike except for the counts: separate entries or a typing mistake? Both
                # still count; a person confirms. The rule name stays same_field so decision keys are unchanged.
                kind, message = "row", t("conflict.same_sheet_rows", rows="、".join(str(n) for n in rows), field=fields_text, subject=subject)
            else:
                kind, message = "value", t("conflict.same_field", field=fields_text, subject=subject)
            out.append({"kind": kind, "rule": "same_field", "field": differing[0], "fields": differing, "legacy_keys": legacy,
                        "message": message, "items": items})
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
    # Unverified clues (value only from the model's reading of the wording) are shown for review, never compared.
    clues = [c for c in clues if c['id'] not in rejected and c.get('verified', 1)]
    found = _value_conflicts(activity, clues) + _logic_conflicts(activity, clues) + _name_conflicts(activity, clues) + document_report.comparisons(activity)
    decisions = {row["conflict_key"]: dict(row) for row in db.execute("SELECT * FROM conflict_decisions WHERE activity_id=?", (activity["id"],))}
    for conflict in found:
        refs = [json.dumps({k:v for k,v in i["ref"].items() if k != "record_id" or not i["ref"].get("document_key")}, sort_keys=True) + "=" + i["value"] for i in conflict["items"]]
        conflict["key"] = _key(conflict["rule"], refs)
        decision = decisions.get(conflict["key"]) or _legacy_decision(conflict, decisions)
        conflict["decision"] = {"decision": decision["decision"], "choice": decision["choice"], "note": decision["note"],
                                "updated_at": decision["updated_at"]} if decision else None
        conflict["open"] = conflict["kind"] != "approx" and not decision
    found = _merge_shared(found, decisions)
    for override in overrides:
        saved = override['conflict']
        saved.update(open=False,decision={**override['decision'],'updated_at':override['timestamp']})
        if not any(c['key']==saved['key'] for c in found):found.append(saved)
    return found


def _legacy_decision(conflict, decisions):
    """Decisions made before same_field cards were merged per row: reused when every old card agreed."""
    old = [decisions.get(k) for k in conflict.get("legacy_keys") or []]
    if not old or None in old or len({(d["decision"], d["choice"], d["note"]) for d in old}) != 1:
        return None
    if old[0]["decision"] == "adopt":
        return None   # an adopted choice indexed the old card's items; ask again rather than guess
    return old[0]


def _merge_shared(found, decisions):
    """One card per item: conflicts about the same field that share a value (e.g. the 76 from a recording compared
    with the records' total and with the questionnaire responses) are shown together. Earlier decisions on the separate
    cards are kept: when every part was decided, the merged card shows them all."""
    mergeable = [c for c in found if c["kind"] in ("value", "logic", "row") and not c.get("document_report")]
    parent = {id(c): id(c) for c in mergeable}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    owner = {}
    for c in mergeable:
        for item in c["items"]:
            ref = (c["field"], json.dumps(item["ref"], sort_keys=True), item["value"])   # the same value of the same item
            if ref in owner:
                parent[root(id(c))] = root(owner[ref])
            else:
                owner[ref] = id(c)
    groups = {}
    for c in mergeable:
        groups.setdefault(root(id(c)), []).append(c)
    merged_ids, out = set(), []
    for c in found:
        group = groups.get(root(id(c))) if id(c) in parent else None
        if not group or len(group) < 2:
            out.append(c); continue
        if id(c) in merged_ids:
            continue
        merged_ids.update(id(x) for x in group)
        items, seen = [], {}
        for part in group:
            for item in part["items"]:
                ref = json.dumps(item["ref"], sort_keys=True)
                if ref not in seen:
                    seen[ref] = len(items); items.append(item)
        parts = [x["key"] for x in group]
        legacy = [k for x in group for k in [x["key"]] + (x.get("legacy_keys") or [])]
        merged = {"kind": "value" if any(x["kind"] == "value" for x in group) else group[0]["kind"], "rule": "merged",
                  "field": c["field"], "fields": sorted({f for x in group for f in (x.get("fields") or [x["field"]])}),
                  "message": " ".join(dict.fromkeys(x["message"] for x in group)), "items": items,
                  "key": _key("merged", parts), "legacy_keys": legacy}
        decision = decisions.get(merged["key"])
        if decision:
            merged["decision"] = {"decision": decision["decision"], "choice": decision["choice"], "note": decision["note"],
                                  "updated_at": decision["updated_at"]}
        elif all(x["decision"] for x in group):
            # Keep what was decided on each separate card: every value adopted there is adopted here.
            adopted = sorted({seen[json.dumps(x["items"][x["decision"]["choice"]]["ref"], sort_keys=True)]
                              for x in group if x["decision"]["decision"] == "adopt"})
            notes = "；".join(dict.fromkeys(x["decision"]["note"] for x in group if x["decision"]["note"]))
            merged["decision"] = {"decision": "adopt" if adopted else "both", "choice": adopted[0] if adopted else None,
                                  "choices": adopted, "note": notes, "updated_at": max(x["decision"]["updated_at"] for x in group)}
        else:
            merged["decision"] = None
        merged["open"] = not merged["decision"]
        out.append(merged)
    return out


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
    overridden = db.execute('SELECT 1 FROM conflict_overrides WHERE activity_id=? AND conflict_key=?', (activity['id'], key)).fetchone()
    if decision in ('reject','manual') or (decision is None and overridden):
        return resolve_counts(db,activity,known[key],body,api)
    # Adopting one of two or more records leaves only that record counted: the others are excluded (undo restores them).
    if decision == 'adopt' and not overridden and _adopt_excludes(activity, known[key], body.get('choice')):
        return resolve_counts(db,activity,known[key],body,api)
    if previous_count_decision(known[key]):raise api.RequestError('count_fix.undo_first',409)

    def log(action, after):
        api.record_event(db, activity["id"], key, action, {"message": known[key]["message"],
                         "values": [i["value"] for i in known[key]["items"]],
                         "changes": [{"field": "decision", "before": previous, "after": after}]}, entity="conflict", label=known[key]["message"])
    if decision is None:
        for old_key in [key] + (known[key].get("legacy_keys") or []):
            db.execute("DELETE FROM conflict_decisions WHERE activity_id=? AND conflict_key=?", (activity["id"], old_key))
        log("conflict_undone", None)
        return api.get_activity(db, activity["id"])
    note = body.get("note") or ""
    if known[key].get("document_report") and decision == "both" and not str(note).strip():
        raise api.RequestError("document_report.err.note")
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
    if decision=='adopt':
        note=api.clean_text(body.get('note') or '','basis',500)
        spec={'decision':'adopt','choice':body['choice'],'note':note}
        keep=conflict['items'][body['choice']]['ref']['record_id']
        originals=[]
        for rid in dict.fromkeys(i['ref']['record_id'] for i in conflict['items']):
            row=db.execute('SELECT * FROM records WHERE id=? AND activity_id=?',(rid,activity['id'])).fetchone()
            if rid!=keep and row and row['review_status']!='excluded':
                originals.append({k:row[k] for k in ('id','fields_json','source_json','review_status')})
        return _save_override(db,activity,conflict,spec,originals,note,api)
    if 'participant_count' not in (conflict.get('fields') or [conflict['field']]):raise api.RequestError('conflict.err.invalid')
    note=api.clean_text(body.get('note',''),'basis',500,True)
    spec={'decision':decision,'note':note}
    if decision=='manual':
        from workspace import COUNT_KINDS, COUNT_REPEATS, COUNT_SPANS
        kind=body.get('measure');repeat=body.get('repeat');span=body.get('span');value=body.get('value');approx=body.get('approx',False)
        if repeat is None and span is None:
            from workspace import count_basis
            kind,repeat,span=count_basis(body)
        if (kind not in COUNT_KINDS or repeat not in COUNT_REPEATS or span not in COUNT_SPANS or type(approx) is not bool
                or type(value) is not int or not 0<=value<=100000000):
            raise api.RequestError('count_fix.invalid')
        scope=api.clean_text(body.get('scope',''),'scope',160,True)
        date=api.clean_text(body.get('date',''),'date',10)
        if span=='session':
            import datetime
            try:
                if datetime.date.fromisoformat(date).isoformat()!=date:raise ValueError()
            except ValueError:raise api.RequestError('count_fix.date')
        else:date=''
        spec.update(measure=kind,repeat=repeat,span=span,approx=approx,value=value,scope=scope,date=date)
    originals=[]
    for rid in {i['ref']['record_id'] for i in conflict['items'] if i['ref'].get('record_id')}:
        row=db.execute('SELECT * FROM records WHERE id=? AND activity_id=?',(rid,activity['id'])).fetchone()
        if row and row['category']=='outputs' and row['review_status']!='excluded':
            originals.append({k:row[k] for k in ('id','fields_json','source_json','review_status')})
    if not originals and not any(i['ref'].get('clue_id') for i in conflict['items']):raise api.RequestError('count_fix.no_outputs')
    return _save_override(db,activity,conflict,spec,originals,note,api,body)


def _adopt_excludes(activity, conflict, choice):
    """An adopted value excludes the other records when every value on the card is a record of the same Data category."""
    items = conflict.get('items') or []
    if conflict.get('kind') != 'value' or not isinstance(choice, int) or not 0 <= choice < len(items):
        return False
    ids = [i['ref'].get('record_id') for i in items]
    if not all(ids) or any(i['ref'].get('clue_id') or i['ref'].get('document_key') for i in items) or len(set(ids)) < 2:
        return False
    records = {r['id']: r for r in activity['records']}
    return len({records[r]['category'] for r in ids if r in records}) == 1 and all(r in records for r in ids)


def _save_override(db,activity,conflict,spec,originals,note,api,body=None):
    key=conflict['key'];decision=spec['decision']
    for original in originals:
        db.execute('UPDATE records SET review_status="excluded",updated_at=? WHERE id=?',(api.now(),original['id']))
        api.record_event(db,activity['id'],original['id'],'count_not_adopted',{'basis':note},label=conflict['message'])
    saved={'conflict':conflict,'decision':spec,'originals':originals,'timestamp':api.now(),'record_id':None}
    if decision=='manual':
        from workspace import count_field
        kind,repeat,scope,date,value=spec['measure'],spec['repeat'],spec['scope'],spec['date'],spec['value']
        span,approx=spec['span'],spec['approx']
        target=count_field(kind,repeat)
        fields={'participant_group':scope,'activity_name':scope,'notes':note,'activity_date':date or None,
                **{k:(value if k==target else None) for k in ('participant_count','unique_participant_count','registration_count','response_count')}}
        rid=api.add_record(db,activity['id'],{'category':'outputs','title':str(t('count_fix.title',scope=scope))[:180],
            'fields':fields,'source':{'kind':'manual_count','label':str(t('count_fix.source')),'activity_name':scope,
                                    'activity_date':date or None,'measure':kind,'repeat':repeat,'span':span,'approx':approx,'conflict_key':key,'basis':note}})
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
