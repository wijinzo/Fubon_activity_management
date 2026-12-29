"""Read-only summaries and review hints. These are presentation rules, not SROI rules."""
import json
import math
import document_report

from localization import field_label, localize_text, t

REPORT_CATEGORIES = ("stakeholders", "inputs", "outputs", "impact")


def present(value):
    return value is not None and value != ""


# A reviewed count answers three questions: what was counted, how repeat visits count, and over what span.
COUNT_KINDS = ("attended", "online", "registered", "responses")
PARTICIPATION_KINDS = ("attended", "online")
COUNT_REPEATS = ("each", "once")
COUNT_SPANS = ("whole", "session")
# Decisions saved before the three questions existed used one combined definition.
LEGACY_COUNT_BASIS = {"attendances": ("attended", "each", "whole"), "unique_people": ("attended", "once", "whole"),
                      "session": ("attended", "each", "session")}


def count_basis(spec):
    """(kind, repeat, span) of a manual count decision or its record source."""
    spec = spec or {}
    if spec.get("measure") in LEGACY_COUNT_BASIS:
        return LEGACY_COUNT_BASIS[spec["measure"]]
    return spec.get("measure"), spec.get("repeat"), spec.get("span")


def count_field(kind, repeat):
    """Only attendance (in person or online) counted per visit adds to participant attendances."""
    if kind == "registered":
        return "registration_count"
    if kind == "responses":
        return "response_count"
    return "unique_participant_count" if repeat == "once" else "participant_count"


def count_report_line(record, lang=None):
    """One report sentence for a confirmed manual count, naming what was counted."""
    source, fields = record.get("source") or {}, record["fields"]
    kind, repeat, span = count_basis(source)
    date = fields.get("activity_date") if span == "session" else None
    return str(t("count_fix.report_line", lang, scope=source.get("activity_name") or record.get("title", ""),
                 date=f"（{date}）" if date else "", approx=t("count_fix.approx", lang) if source.get("approx") else "",
                 value=fields.get(count_field(kind, repeat)), unit=t(f"count_unit.{kind}.{repeat}", lang),
                 basis=fields.get("notes") or ""))


def suggested_fields(record):
    fields = record["fields"]
    if record['category'] == 'inputs' and present(fields.get('financial_amount')):
        return ['financial_amount', 'currency']
    if record['category'] == 'outputs' and present(fields.get('output_item')):
        return ['output_item', 'output_quantity', 'output_unit']
    if document_report.links(record) or record.get('source', {}).get('kind') == 'document_report':
        if record['category'] == 'stakeholders':
            return [k for k in ('organization_name', 'audience', 'participant_group', 'personnel_role') if present(fields.get(k))] or ['content_description']
        if record['category'] == 'outputs':
            return [k for k in ('participant_count', 'unique_participant_count', 'registration_count', 'response_count', 'session_count', 'activity_duration_hours') if present(fields.get(k))] or ['content_description']
        if record['category'] == 'inputs' and not any(present(fields.get(k)) for k in ('resource_item', 'personnel_count', 'working_hours', 'total_person_hours')):
            return ['content_description']
    if record.get('source',{}).get('kind')=='manual_count':
        kind, repeat, span = count_basis(record['source'])
        return ['participant_group','notes',count_field(kind, repeat)]+(['activity_date'] if span=='session' else [])
    return {
        "stakeholders": ["participant_group", "organization_name"],
        "inputs": (["resource_item", "resource_quantity", "resource_unit"]
                   if present(fields.get("resource_item")) else
                   ["personnel_type", "personnel_count", "working_hours"]),
        "outputs": ["participant_group", "organization_name", "participant_count"],
        "impact": ["evaluation_method", "quantitative_results"],
        "observations": ["content_description"],
    }[record["category"]]


def enrich_activity(activity):
    records = activity["records"]
    signatures = {}
    for record in records:
        if record["review_status"] != "excluded":
            # Ignore upload IDs, retain activity/date and all values including notes.
            signature = json.dumps([record["category"], record["fields"],
                                    record["title"] if record["source"].get("survey") else None,
                                    record["source"].get("activity_name"),
                                    record["source"].get("activity_date")], sort_keys=True, ensure_ascii=False)
            signatures.setdefault(signature, []).append(record["id"])
    duplicate_ids = {rid: ids for ids in signatures.values() if len(ids) > 1 for rid in ids}
    separate = {r["id"] for r in records if "duplicate" in r.get("dismissed_issue_kinds", [])}
    custom_labels = activity.get("field_labels") or {}
    for record in records:
        fields = record["fields"]
        issues = []
        for key in suggested_fields(record):
            if not present(fields.get(key)):
                issues.append({"kind": "missing", "field": key, "message": t("issue.missing", field=custom_labels.get(key) or field_label(key))})
        record["report_actual"] = document_report.report_actual(record)
        peers = duplicate_ids.get(record["id"], [])
        record["duplicate_group"] = peers[0] if len(peers)>1 else None
        if record["duplicate_group"] and any(i != record["id"] and i not in separate for i in peers):
            issues.append({"kind": "duplicate", "message": t("issue.duplicate")})
        if record["category"] == "impact" and not record.get("evidence_ids") and not present(fields.get("evidence_reference")):
            issues.append({"kind": "evidence", "message": t("issue.evidence")})
        if record["source"].get("kind") in ("image", "video", "audio"):
            issues.append({"kind": "ai", "message": t("issue.ai")})
        # Importer inferences and keyword suggestions stay visible apart from the facts they accompany.
        inferred = record["source"].get("inferred")
        if isinstance(inferred, dict) and inferred:
            # Notes are stored by the importers (catalog text in either language); translate known ones.
            issues.append({"kind": "inferred", "message": t("issue.inferred", details=" ".join(
                f"{custom_labels.get(key) or field_label(key)}: {localize_text(str(note))}" for key, note in inferred.items()))})
        suggestion = record["source"].get("suggestion")
        if isinstance(suggestion, dict):
            issues.append({"kind": "suggestion", "message": t("issue.suggestion", note=localize_text(str(suggestion.get("note", ""))))})
        factors = [fields.get(key) for key in ("personnel_count", "working_hours", "total_person_hours")]
        if all(type(value) in (int, float) for value in factors) and not math.isclose(factors[0] * factors[1], factors[2]):
            issues.append({"kind": "conflict", "message": t("issue.conflict")})
        if record.get('document_sources_stale'):
            issues.append({'kind': 'evidence', 'message': t('document_report.err.stale')})
        elif record.get('report_blocked'):
            issues.append({'kind': 'conflict', 'message': t('document_report.err.conflicts')})
        record["issues"] = [issue for issue in issues if issue["kind"] not in record.get("dismissed_issue_kinds", [])]
    active = [r for r in records if r["review_status"] != "excluded"]
    confirmed = [r for r in active if r["review_status"] == "confirmed" and r["category"] in REPORT_CATEGORIES and document_report.report_actual(r)]
    def metric(category, key, selected=None):
        # An approximate reviewed count is reported on its own line, never summed with exact counts.
        values = [r["fields"].get(key) for r in (confirmed if selected is None else selected) if r["category"] == category
                  and document_report.report_actual(r)
                  and not (r.get("source", {}).get("kind") == "manual_count" and r["source"].get("approx"))]
        numbers = [v for v in values if type(v) in (int, float)]
        return sum(numbers) if numbers else None
    populated = sum(present(r["fields"].get(k)) for r in active for k in suggested_fields(r))
    expected = sum(len(suggested_fields(r)) for r in active)
    activity["summary"] = {
        "record_count": len(records), "confirmed_count": len(confirmed),
        "pending_count": sum(r["review_status"] == "pending_review" for r in active),
        "excluded_count": len(records) - len(active),
        "missing_field_count": sum(i["kind"] == "missing" for r in active for i in r["issues"]),
        "attention_count": sum(bool(r["issues"]) for r in active),
        "field_coverage": round(100 * populated / expected) if expected else None,
        "field_coverage_basis": t("summary.coverage_basis"),
        "participant_attendances": metric("outputs", "participant_count"),
        "reviewed_unique_counts": [{"scope":r['source'].get('activity_name'),"value":r['fields']['unique_participant_count']}
            for r in confirmed if r.get('source',{}).get('kind')=='manual_count' and type(r['fields'].get('unique_participant_count')) is int],
        # Registrations and questionnaire responses are kept apart; they are not participation.
        "reviewed_other_counts": [{"scope":r['source'].get('activity_name'),"kind":count_basis(r['source'])[0],
                                   "value":r['fields'].get(count_field(*count_basis(r['source'])[:2]))}
            for r in confirmed if r.get('source',{}).get('kind')=='manual_count' and count_basis(r['source'])[0] in ('registered','responses')],
        "personnel_hours": metric("inputs", "total_person_hours"),
        "recorded_participant_attendances": metric("outputs", "participant_count", active),
        "recorded_personnel_hours": metric("inputs", "total_person_hours", active),
        "recorded_organization_count": len({r["fields"]["organization_name"] for r in active if r["category"] in REPORT_CATEGORIES and present(r["fields"].get("organization_name"))}),
        "organization_count": len({r["fields"]["organization_name"] for r in confirmed if present(r["fields"].get("organization_name"))}),
        "stakeholder_groups": len({r["fields"]["participant_group"] for r in confirmed if r["category"] == "stakeholders" and present(r["fields"].get("participant_group"))}),
        "categories": {c: {"total": sum(r["category"] == c for r in active),
                            "confirmed": sum(r["category"] == c for r in confirmed)} for c in REPORT_CATEGORIES},
    }
    return activity
