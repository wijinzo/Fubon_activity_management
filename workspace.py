"""Read-only summaries and review hints. These are presentation rules, not SROI rules."""
import json
import math

from localization import field_label, localize_text, t

REPORT_CATEGORIES = ("stakeholders", "inputs", "outputs", "impact")


def present(value):
    return value is not None and value != ""


def suggested_fields(record):
    fields = record["fields"]
    if record.get('source',{}).get('kind')=='manual_count':
        return ['participant_group','notes','unique_participant_count' if record['source'].get('measure')=='unique_people' else 'participant_count']+(['activity_date'] if record['source'].get('measure')=='session' else [])
    return {
        "stakeholders": ["participant_group", "organization_name"],
        "inputs": (["resource_item", "resource_quantity", "resource_unit"]
                   if present(fields.get("resource_item")) else
                   ["personnel_type", "personnel_count", "working_hours"]),
        "outputs": ["participant_group", "organization_name", "participant_count", "activity_duration_hours"],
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
                                    record["source"].get("activity_name"),
                                    record["source"].get("activity_date")], sort_keys=True, ensure_ascii=False)
            signatures.setdefault(signature, []).append(record["id"])
    duplicate_ids = {rid for ids in signatures.values() if len(ids) > 1 for rid in ids}
    custom_labels = activity.get("field_labels") or {}
    for record in records:
        fields = record["fields"]
        issues = []
        for key in suggested_fields(record):
            if not present(fields.get(key)):
                issues.append({"kind": "missing", "field": key, "message": t("issue.missing", field=custom_labels.get(key) or field_label(key))})
        if record["id"] in duplicate_ids:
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
        record["issues"] = [issue for issue in issues if issue["kind"] not in record.get("dismissed_issue_kinds", [])]
    active = [r for r in records if r["review_status"] != "excluded"]
    confirmed = [r for r in active if r["review_status"] == "confirmed" and r["category"] in REPORT_CATEGORIES]
    def metric(category, key, selected=None):
        values = [r["fields"].get(key) for r in (confirmed if selected is None else selected) if r["category"] == category]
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
