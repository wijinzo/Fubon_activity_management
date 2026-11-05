"""Draft impact statements from confirmed records with the OpenAI API (standalone; not wired into the server or UI).

Uses only the standard library, so the demo still needs no pip packages. The feature is optional:
without OPENAI_API_KEY nothing is sent anywhere.

Preview from the command line (reads the local database, writes nothing):
    OPENAI_API_KEY=... python3 -m adapters.ai_impact act_xxxxxxxx
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

from adapters.a_excel_report import _column_summary

API_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-4o-mini"
_REPORT_CATEGORIES = ("stakeholders", "inputs", "outputs", "impact")
_MAX_CLAIMS = 3

SYSTEM_PROMPT = """你是基金會專案的社會影響（SROI）報告撰寫助理。
根據使用者提供的「已確認紀錄」，為該活動草擬 1 到 3 項「衝擊」（impact）敘述，供人工審閱。

規則：
- 只能使用輸入中出現的事實與數字，不得推測或補充任何未提供的數字、人名、單位或成果。
- 每項衝擊必須列出支持它的紀錄 ID（supporting_record_ids），只能使用輸入中的 ID。
- 問卷「意向」只代表參與者自述的打算，不可寫成已發生的行為改變；在 limitations 中說明證據的限制。
- basis 為 "inferred" 的紀錄含有系統推估的值（inferred_values），引用時須在 limitations 說明。
- 若證據不足以支持任何衝擊，回傳空的 claims 陣列。
- 使用繁體中文。heading 不超過 20 字，explanation 不超過 120 字，語氣與下列範例一致。

範例（來自客戶既有報告，僅示範語氣與長度）：
heading：連結個人與歷史，深化理解公共事務的能力
explanation：從運動特展與自身經驗出發，理解運動員的生命選擇及臺灣參與世界的歷史處境，建立個人與公共議題的連結。
heading：青少年能力提升
explanation：針對青少年族群的引導，對於影像內容有積極參與的可能，從被動觀影到主動選擇和親近影展。"""

RESPONSE_SCHEMA = {
    "name": "impact_draft",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["claims"],
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["heading", "explanation", "supporting_record_ids", "limitations"],
                    "properties": {
                        "heading": {"type": "string"},
                        "explanation": {"type": "string"},
                        "supporting_record_ids": {"type": "array", "items": {"type": "string"}},
                        "limitations": {"type": "string"},
                    },
                },
            },
        },
    },
}


class AIDraftError(Exception):
    """The API call failed or returned something unusable; the message is safe to show."""


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\d[\d\s-]{7,}\d")
# Titles of these categories can contain people's names (lecturers, staff); they are not sent.
_TITLE_CATEGORIES = ("outputs", "impact")


def _scrub(value):
    if isinstance(value, str):
        return _PHONE.sub("[phone removed]", _EMAIL.sub("[email removed]", value))
    return value


def build_evidence(activity, records):
    """Payload of original evidence only.

    Sent: confirmed report records written by people or importers (category, fields, basis), and the
    column summaries. Not sent: AI-generated records, observations (open answers, comments), record
    titles that may name people, raw rows, answer texts, pseudonymous person keys, file contents.
    Each record says whether it is a plain "fact" or contains "inferred" values the reviewer accepted.
    """
    evidence_records = [
        record for record in records
        if record.get("review_status") == "confirmed" and record.get("category") in _REPORT_CATEGORIES
        and (record.get("source") or {}).get("kind") != "ai"
    ]
    items = []
    for record in evidence_records:
        inferred = (record.get("source") or {}).get("inferred") or {}
        item = {
            "id": record["id"],
            "category": record["category"],
            "basis": "inferred" if inferred else "fact",
            "fields": {k: _scrub(v) for k, v in (record.get("fields") or {}).items() if v is not None},
        }
        if inferred:
            item["inferred_values"] = sorted(inferred)
        if record["category"] in _TITLE_CATEGORIES:
            item["title"] = _scrub(record.get("title"))
        items.append(item)
    return {
        "activity": {key: _scrub(activity.get(key)) or None for key in (
            "activity_name", "project_name", "activity_date", "organization_name", "reporting_period",
        )},
        "summaries": {
            category: [_scrub(line) for line in _column_summary(category, [r for r in evidence_records if r["category"] == category])]
            for category in _REPORT_CATEGORIES
        },
        "records": items,
    }


def _call_api(messages, api_key, model, opener, timeout):
    body = json.dumps({
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "response_format": {"type": "json_schema", "json_schema": RESPONSE_SCHEMA},
    }).encode()
    request = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })
    try:
        with opener(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read()).get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        raise AIDraftError(f"OpenAI API returned HTTP {error.code}. {detail}".strip()) from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise AIDraftError(f"Could not reach the OpenAI API: {error}") from None


def _parse_claims(payload):
    choice = (payload.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    if message.get("refusal"):
        raise AIDraftError(f"The model declined: {message['refusal']}")
    if choice.get("finish_reason") == "length":
        raise AIDraftError("The model response was cut off; no draft was saved.")
    try:
        return json.loads(message.get("content") or "")["claims"]
    except (ValueError, KeyError, TypeError):
        raise AIDraftError("The model response was not valid JSON.") from None


def draft_impact(activity, records, api_key=None, model=None, opener=urllib.request.urlopen, timeout=60):
    """Return {"records": [...], "warnings": [...]} with pending impact drafts; never confirms anything."""
    api_key = api_key or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise AIDraftError("OPENAI_API_KEY is not set; AI drafting is disabled.")
    model = model or os.environ.get("OPENAI_MODEL", DEFAULT_MODEL)
    evidence = build_evidence(activity, records)
    if not evidence["records"]:
        return {"records": [], "warnings": ["No confirmed records; confirm records before drafting impact."]}

    evidence_text = json.dumps(evidence, ensure_ascii=False)
    payload = _call_api([
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "已確認紀錄（JSON）：\n" + evidence_text},
    ], api_key, model, opener, timeout)
    claims = _parse_claims(payload)

    known_ids = {record["id"] for record in evidence["records"]}
    basis = {record["id"]: record["basis"] for record in evidence["records"]}
    known_numbers = set(re.findall(r"\d+(?:\.\d+)?", evidence_text))
    drafts, warnings = [], []
    for claim in claims[:_MAX_CLAIMS]:
        heading = (claim.get("heading") or "").strip()
        explanation = (claim.get("explanation") or "").strip()
        support = [rid for rid in dict.fromkeys(claim.get("supporting_record_ids") or []) if rid in known_ids]
        if not heading or not explanation:
            continue
        if not support:
            warnings.append(f"Dropped “{heading}”: it cited no record from this activity.")
            continue
        # Guard against invented figures: every number in the text must appear in the evidence.
        unverified = sorted(set(re.findall(r"\d+(?:\.\d+)?", explanation)) - known_numbers)
        if unverified:
            warnings.append(f"“{heading}” contains numbers not found in the records: {', '.join(unverified)}. Check before confirming.")
        limitations = (claim.get("limitations") or "").strip()
        drafts.append({
            "category": "impact",
            "title": f"{activity.get('activity_name') or 'Activity'} - AI 衝擊草稿 - {heading}"[:180],
            "fields": {
                "evaluation_method": "other",
                "evaluation_notes": f"{heading}\n{explanation}" + (f"\n（證據限制：{limitations}）" if limitations else ""),
                "evidence_reference": "AI draft based on records: " + ", ".join(support),
            },
            # The conclusion is AI-generated; the evidence stays in the cited records.
            "source": {
                "kind": "ai",
                "label": f"AI draft ({model})",
                "model": payload.get("model") or model,
                "generated": "ai_conclusion",
                "supporting_record_ids": support,
                "supporting_basis": {rid: basis[rid] for rid in support},
            },
        })
    if len(claims) > _MAX_CLAIMS:
        warnings.append(f"The model returned {len(claims)} claims; only the first {_MAX_CLAIMS} were kept.")
    if not drafts:
        warnings.append("The model found no impact supported by the confirmed records.")
    return {"records": drafts, "warnings": warnings}


def main(argv):
    if len(argv) != 2:
        print("Usage: python3 -m adapters.ai_impact <activity_id>", file=sys.stderr)
        return 2
    import server
    with server.connect() as db:
        activity = server.get_activity(db, argv[1])
    try:
        result = draft_impact(activity, activity["records"])
    except AIDraftError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
