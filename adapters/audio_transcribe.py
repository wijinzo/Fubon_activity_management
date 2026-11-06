"""Audio transcription for Evidence preparation (Groq Whisper, OpenAI-compatible endpoint).

Standard library only. The API key is read through env_config and is never logged, stored or
returned. The result is a pending_review preparation: a person must check and confirm it.

Limits (Groq docs, 2026-11): direct uploads 25 MB (free tier) / 100 MB (dev tier); the app's own
12 MiB upload limit is lower. The Whisper `prompt` is limited to 224 tokens; we keep it well below
(PROMPT_MAX_CHARS). The prompt is a style/vocabulary prior (a sample sentence), not an instruction.
"""
import json
import math
import re
import time
import urllib.error
import urllib.request
import uuid

import env_config

ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = "whisper-large-v3-turbo"
SERVICE = "groq"
TIMEOUT_SECONDS = 180
PROMPT_MAX_CHARS = 110          # CJK text: roughly 1-2 tokens per character, Groq limit is 224 tokens
MAX_SEGMENTS = 3000
MAX_SEGMENT_TEXT = 2000
MAX_SECONDS = 24 * 3600
UNIT_MAX_CHARS = 300            # consecutive segments are joined into Impact source units up to this size
MAX_TERMS = 20
MAX_TERM_CHARS = 40
CONTENT_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
CJK = "㐀-䶿一-鿿豈-﫿"
_HALF_TO_FULL = {",": "，", ".": "。", "?": "？", "!": "！", ":": "：", ";": "；"}
# Characters that exist only in Simplified Chinese (a hint, not a converter; no OpenCC).
SIMPLIFIED_ONLY = set("这们说时会个来对还没为么发现实学经过问题动关开进让给应该样种头电钟着见长东业师")
_TITLE_SUFFIX = ("老師", "講師", "導演", "教授", "主任", "校長", "執行長", "董事長", "老师", "讲师")
_STOP_CHARS = set("請問您對的與和是在本位此該各這那哪有沒不了嗎呢及或給讓被把從向")


def available():
    return env_config.enabled("GROQ_API_KEY")


def model_name():
    return env_config.get("GROQ_MODEL") or DEFAULT_MODEL


# ---------------------------------------------------------------- text helpers

def normalise_text(text):
    """Full-width punctuation between CJK characters (or at the end after a CJK character)."""
    text = (text or "").strip()
    pattern = re.compile(rf"(?<=[{CJK}])\s*([,.?!:;])(?=\s*(?:[{CJK}]|$))")
    text = pattern.sub(lambda m: _HALF_TO_FULL[m.group(1)], text)
    # Drop stray spaces Whisper leaves around the converted punctuation.
    return re.sub(rf"\s*([，。？！：；])\s*(?=[{CJK}]|$)", r"\1", text)


def simplified_hint_count(text):
    return sum(1 for ch in text or "" if ch in SIMPLIFIED_ONLY)


def clock(seconds):
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# ---------------------------------------------------------------- prompt

def proper_nouns(activity):
    """Proper nouns from the activity's own records: names, organisations, quoted titles, people before titles."""
    found = []

    def add(value):
        value = str(value or "").strip()
        if 2 <= len(value) <= MAX_TERM_CHARS and value not in found:
            found.append(value)

    def scan(text):
        text = str(text or "")
        for m in re.finditer(r"[《「『“\"]([^》」』”\"]{2,30})[》」』”\"]", text):
            add(m.group(1))
        for m in re.finditer(rf"([{CJK}]{{2,3}})(?:{'|'.join(_TITLE_SUFFIX)})", text):
            name = m.group(1)
            if not set(name) & _STOP_CHARS:
                add(name + m.group(0)[len(name):])

    for key in ("activity_name", "project_name", "organization_name"):
        add(activity.get(key))
    for file in activity.get("files") or []:
        for sheet in file.get("survey_stats") or []:
            for column in sheet.get("columns") or []:
                scan(column.get("header"))
    for record in activity.get("records") or []:
        fields, source = record.get("fields") or {}, record.get("source") or {}
        add(fields.get("organization_name"))
        add(source.get("activity_name"))
        scan(record.get("title"))
        scan((source.get("survey") or {}).get("question"))
    return found


def build_prompt(activity, extra_terms=()):
    """A short Traditional Chinese sample sentence with full-width punctuation and the known proper nouns."""
    name = str(activity.get("activity_name") or "").strip()
    terms = [t for t in [*(str(t).strip() for t in extra_terms), *proper_nouns(activity)] if t and t != name]
    terms = list(dict.fromkeys(terms))
    head = f"這是「{name}」活動的工作紀錄錄音" if name else "這是活動的工作紀錄錄音"
    prompt, used = head + "。", []
    for term in terms:
        candidate = head + "，內容提到" + "、".join(used + [term]) + "。"
        if len(candidate) > PROMPT_MAX_CHARS:
            continue
        used.append(term)
        prompt = candidate
    return prompt[:PROMPT_MAX_CHARS]


def clean_terms(value, api):
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = re.split(r"[,，、\n]", value)
    if not isinstance(value, list) or len(value) > MAX_TERMS or not all(isinstance(t, str) for t in value):
        raise api.RequestError(f"Vocabulary hints: at most {MAX_TERMS} terms.")
    terms = [t.strip() for t in value if t.strip()]
    if any(len(t) > MAX_TERM_CHARS for t in terms):
        raise api.RequestError(f"Each vocabulary hint can have at most {MAX_TERM_CHARS} characters.")
    return terms


# ---------------------------------------------------------------- HTTP

def multipart_body(fields, file_field, filename, content_type, data, boundary=None):
    """Build multipart/form-data by hand. Returns (body bytes, Content-Type header value)."""
    boundary = boundary or "----fieldnote" + uuid.uuid4().hex
    parts = []
    for key, value in fields:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8"))
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
                 f"Content-Type: {content_type}\r\n\r\n".encode("utf-8") + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class TranscriptionError(Exception):
    pass


def _service_message(raw, key):
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        message = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else data.get("error")
    except (ValueError, AttributeError):
        message = None
    message = str(message or raw.decode("utf-8", "replace") or "no details").strip()
    if key:
        message = message.replace(key, "[redacted]")
    return re.sub(r"\s+", " ", message)[:300]


def request_params(prompt):
    return {"model": model_name(), "language": "zh", "response_format": "verbose_json", "temperature": 0, "prompt": prompt}


def transcribe(path, prompt, opener=None, clock_fn=time.monotonic):
    """Send one audio file. Returns {"segments": [...], "duration", "request_id", "elapsed"}. Raises TranscriptionError."""
    key = env_config.get("GROQ_API_KEY")
    if not key:
        raise TranscriptionError("Transcription is not configured.")
    params = request_params(prompt)
    ext = path.suffix.lower()
    body, content_type = multipart_body([(k, v) for k, v in params.items()], "file", "audio" + ext,
                                        CONTENT_TYPES.get(ext, "application/octet-stream"), path.read_bytes())
    request = urllib.request.Request(ENDPOINT, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": content_type, "Accept": "application/json",
        "User-Agent": "fieldnote-local/1.0"})
    started = clock_fn()
    try:
        with (opener or urllib.request.urlopen)(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = _service_message(error.read() or b"", key)
        raise TranscriptionError(f"Transcription service error {error.code}: {detail}")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise TranscriptionError(f"Could not reach the transcription service ({type(reason).__name__}). Try again later.")
    elapsed = round(clock_fn() - started, 2)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise TranscriptionError("The transcription service returned an unreadable response.")
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise TranscriptionError("The transcription service returned no segments.")
    segments = []
    for item in data["segments"]:
        if not isinstance(item, dict):
            continue
        try:
            start, end = float(item.get("start")), float(item.get("end"))
        except (TypeError, ValueError):
            continue
        text = normalise_text(str(item.get("text") or ""))
        if not text or not (math.isfinite(start) and math.isfinite(end)):
            continue
        start = max(0.0, round(start, 2))
        segments.append({"start": start, "end": max(start, round(end, 2)), "text": text[:MAX_SEGMENT_TEXT]})
    if len(segments) > MAX_SEGMENTS:
        raise TranscriptionError(f"The transcript has more than {MAX_SEGMENTS} segments; split the recording.")
    duration = data.get("duration")
    return {"segments": segments, "elapsed": elapsed,
            "duration": round(float(duration), 2) if isinstance(duration, (int, float)) else (segments[-1]["end"] if segments else 0),
            "request_id": str((data.get("x_groq") or {}).get("id") or "")[:100], "params": params}


# ---------------------------------------------------------------- payload schema

def validate_segments(rows, purpose, api):
    """Validate payload.transcript_segments: [{start, end, text}] in seconds, audio purpose only."""
    if rows in (None, []):
        return []
    if not isinstance(rows, list) or len(rows) > MAX_SEGMENTS or purpose != "audio":
        raise api.RequestError(f"Invalid transcript_segments; use the audio purpose and at most {MAX_SEGMENTS} segments.")
    result, previous = [], 0.0
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"start", "end", "text"}:
            raise api.RequestError("Each transcript segment needs start, end and text.")
        start, end = row.get("start"), row.get("end")
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (start, end)) or not 0 <= start <= end <= MAX_SECONDS:
            raise api.RequestError("Transcript segment times must be seconds with start ≤ end.")
        if start < previous:
            raise api.RequestError("Transcript segments must be in time order.")
        previous = start
        text = normalise_text(api.clean_text(row.get("text", ""), "Segment text", MAX_SEGMENT_TEXT))
        result.append({"start": round(float(start), 2), "end": round(float(end), 2), "text": text})
    return result


def joined_text(segments):
    return "\n".join(s["text"] for s in segments if s["text"])


# ---------------------------------------------------------------- Impact source units

def source_units(file, prep):
    """One unit per segment, or consecutive segments joined up to UNIT_MAX_CHARS.

    Returns dicts with key/title/text/location/start/end; impact_workflow.sources adds review state,
    fingerprint and group metadata."""
    segments = (prep.get("payload") or {}).get("transcript_segments") or []
    units, current = [], []

    def flush():
        if not current:
            return
        start, end = current[0]["start"], current[-1]["end"]
        units.append({"key": f"audio:{file['id']}:{start:.2f}-{end:.2f}", "title": f"{file['name']} — transcript",
                      "text": "".join(s["text"] for s in current), "location": f"{file['name']} › {clock(start)}–{clock(end)}",
                      "start": start, "end": end})
        current.clear()

    for segment in segments:
        if not segment.get("text", "").strip():
            continue
        if current and sum(len(s["text"]) for s in current) + len(segment["text"]) > UNIT_MAX_CHARS:
            flush()
        current.append(segment)
    flush()
    seen = {}
    for unit in units:
        if unit["key"] in seen:
            seen[unit["key"]] += 1
            unit["key"] += f":{seen[unit['key']]}"
        else:
            seen[unit["key"]] = 0
    return units


# ---------------------------------------------------------------- route

def process(db, file, existing, body, api):
    """POST /api/files/{id}/process for audio preparations. Returns None when not applicable or not configured,
    so the caller keeps its available:false capability response."""
    if not existing or existing["purpose"] != "audio" or not available():
        return None
    if type(body.get("revision")) is not int or body["revision"] != existing["revision"]:
        raise api.RequestError("This source changed. Reopen it before transcribing.", 409)
    payload = json.loads(existing["payload_json"])
    if (payload.get("text") or payload.get("transcript_segments")) and body.get("overwrite") is not True:
        raise api.RequestError("This file already has a transcript. Confirm that it may be replaced.", 409)
    terms = clean_terms(body.get("terms"), api)
    activity = api.get_activity(db, file["activity_id"])
    prompt = build_prompt(activity, terms)
    path = api.DATA / "uploads" / file["stored_name"]
    try:
        result = transcribe(path, prompt)
    except TranscriptionError as error:
        raise api.RequestError(str(error), 502)
    except OSError:
        raise api.RequestError("The stored original could not be read.", 500)
    segments = result["segments"]
    text = joined_text(segments)
    if len(text) > 50000:
        raise api.RequestError("The transcript is longer than 50,000 characters; split the recording.", 502)
    params = result["params"]
    provenance = {"service": SERVICE, "model": params["model"], "endpoint": ENDPOINT, "language": params["language"],
                  "response_format": params["response_format"], "temperature": params["temperature"], "prompt": params["prompt"],
                  "processed_at": api.now(), "elapsed_seconds": result["elapsed"], "duration": result["duration"],
                  "segment_count": len(segments), "simplified_hint_count": simplified_hint_count(text),
                  "groq_request_id": result["request_id"]}
    data = {"text": text, "location": payload.get("location", ""), "attendance_rows": [], "survey_rows": [],
            "transcript_segments": segments, "transcription": provenance}
    if len(json.dumps(data, ensure_ascii=False)) > 500000:
        raise api.RequestError("The transcript is too large; split the recording.", 502)
    current = db.execute("SELECT revision FROM file_preparations WHERE file_id=?", (file["id"],)).fetchone()
    if not current or current["revision"] != existing["revision"]:
        raise api.RequestError("This source changed while transcribing. Reopen it and try again.", 409)
    timestamp = api.now()
    db.execute("INSERT OR REPLACE INTO file_preparations VALUES (?,?,?,?,?,?)",
               (file["id"], "audio", json.dumps(data, ensure_ascii=False), "pending_review", existing["revision"] + 1, timestamp))
    db.execute("UPDATE activities SET updated_at=? WHERE id=?", (timestamp, file["activity_id"]))
    updated = api.get_activity(db, file["activity_id"])
    for record in updated["records"]:
        if record.get("citations_stale"):
            db.execute("UPDATE records SET review_status='pending_review' WHERE id=? AND review_status='confirmed'", (record["id"],))
    warning = f" {provenance['simplified_hint_count']} Simplified Chinese characters detected; check them." if provenance["simplified_hint_count"] else ""
    return {"available": True, "status": "transcribed", "file_id": file["id"],
            "message": f"Transcribed {len(segments)} segments in {result['elapsed']} s. Review and confirm the transcript.{warning}",
            "activity": api.get_activity(db, file["activity_id"])}
