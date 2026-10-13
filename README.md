# Fieldnote — local activity reporting demo

Python backend + HTML/CSS/JavaScript frontend, served by **one Python process**. Python 3.10+; no pip packages, npm installation, API key, or internet required.

The interface and HTML report use English. API routes, JSON keys and raw source data remain unchanged. `localization.py` contains report labels; `static/app.js` contains UI labels. The simplified interface uses blue `#0095b8` and teal `#00a29d`.

## Before development

Read [AI Development Instructions](AI_DEVELOPMENT_GUIDE.md) and [Project Specification](PROJECT_SPEC.md) before making changes.

If you use an AI coding assistant, ask it to read both files first. Tell it your assigned role (A, B or C) and the specific task. It should preserve the existing interfaces, ask about unclear requirements, and coordinate shared-file changes with B before editing them.

## Development guides

- [中文開發指南](DEVELOPMENT_GUIDE_ZH.md)
- [English development guide](DEVELOPMENT_GUIDE_EN.md)

## Start

From this folder:

```sh
python server.py
```

Open http://127.0.0.1:8765. To change the port: `python server.py --port 8766`.

On this Windows machine, `./start-demo.ps1` also locates the bundled Python runtime automatically. It does not change execution policy. If a script policy blocks it, use the Python command above instead.

This is a **loopback-only development/demo server**, not a production server. It has no accounts, permissions, malware scanning, background jobs or multi-user concurrency support. Do not bind it to a public address. The native file chooser accepts one file at a time, up to 12 MB. Media processing is not implemented.

## What works

- Create activities; edit project, date and notes; search activities.
- SQLite persistence in `data/activity.db` and original uploads in `data/uploads/`.
- Add/edit records in Stakeholders, Inputs, Outputs and Impact; keep media observations separate.
- Review/confirm records. Editing returns a record to pending review; source references remain intact.
- Report preview and downloadable HTML share the same renderer and include only confirmed report records.
- Download all activity data as JSON; download original source files.
- Explicit synthetic sample, loaded only on request. It is **not** derived from the user's workbook. Real uploads never generate sample values.

## Scope and deliberate limits

The earlier Excel has several activities; it is **not parsed or automatically grouped** by this prototype. First select one activity and provide matching source records. Missing fields remain null. Row counts are not session counts; participant counts are not automatically unique people. No cross-record attendance/hour totals, monetary valuation or SROI ratio are inferred. Human confirmation is not a causal-impact assessment.

The four category records are a flexible **proposed presentation contract**, not the final normalized database model. Data fields remain editable in code while client requirements are unresolved. The SQLite tables are `activities`, `records`, and `files`. Do not duplicate numeric measures across categories and then sum both copies. A may emit a stakeholder record and an input/output record referencing the same source, but each numeric measure should have one owning record.

## Team boundaries

| Owner | File | Responsibility |
|---|---|---|
| B | `server.py`, `static/` | Activity/file management, UI, persistence, validation and integration |
| A | `adapters/a_excel_report.py` | `parse_excel(file_path, context)` and `render_report(activity, records)` |
| C | `adapters/c_media.py` | `extract_media(file_path, context)` |

A and C do **not** need separate servers. B calls their Python functions. Their parsing functions currently return no records with an honest warning. A's HTML report renderer is already functional and may be extended. A and C must agree with B before changing this contract.

### Adapter input

`file_path`: a pathlib.Path pointing to the locally saved source file.

`context`:

```json
{"activity_id":"act_...","file_id":"file_...","file_name":"source.xlsx"}
```

### Adapter output

```json
{
  "records": [
    {
      "category": "outputs",
      "title": "Student participation",
      "fields": {
        "participant_group": "High school students",
        "participant_count": 20,
        "activity_duration_hours": 2
      },
      "source": {
        "kind": "excel",
        "file_id": "file_...",
        "label": "Activity Outputs, row 2",
        "sheet_name": "Activity Outputs",
        "row_number": 2
      }
    }
  ],
  "warnings": []
}
```

The values above are illustrative only. Categories: `stakeholders`, `inputs`, `outputs`, `impact`, `observations`. `fields` is an object with English snake_case keys and scalar values (text, finite number, boolean or null). Missing value = null, no extracted records = []. Every imported record must reference the current `file_id`. For media, use `kind: image/audio/video`, the actual `file_id`, a readable `label`, and actual `start_seconds`/`end_seconds` or image location when available. Never invent source positions.

C's descriptive content belongs to `observations`; visible activity is not proof of impact. Documented attendance/evaluation fields may enter corresponding categories when explicitly supported. Keep raw text/source references. Ambiguous activity associations must be reported in warnings, not guessed. All extracted records enter pending review regardless of the adapter's claims. Invalid batches are rejected atomically; originals remain saved and the file shows a processing error.

Do not place Gemini keys in frontend code, commit secrets or send real personal data without authorization. Integration status text in the frontend must be updated honestly when real adapters are connected; the current badges explicitly state they are not connected.

## API surface (B owns)

- `GET/POST /api/activities`
- `GET/PATCH /api/activities/{activity_id}`
- `POST /api/activities/{activity_id}/records`
- `PATCH /api/records/{record_id}` (always resets confirmation)
- `POST /api/records/{record_id}/confirm`
- `POST /api/activities/{activity_id}/files` with `{name, content}`; content is base64. Extension selects A or C.
- `GET /api/files/{file_id}` (original download)
- `GET /api/activities/{activity_id}/report` (HTML); append `?download=1` to download
- `GET /api/activities/{activity_id}/export` (JSON)
- `POST /api/demo` (idempotent sample creation)

Run tests: `python -m unittest discover -s tests -v`. Tests use a temporary database, not demo/user data. Keep `data/` out of Git. The app ships without destructive record/activity deletion controls.
