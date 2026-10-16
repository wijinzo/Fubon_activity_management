# Fieldnote — local activity reporting demo

## Activity Manager workspace

The current UI has **Overview, Data, Evidence, Review and Report**. Read [WORKSPACE_SPEC.md](WORKSPACE_SPEC.md) for the latest behavior and API additions; it extends the original starter details below.

- Overview switches between all active data and confirmed-only summaries, with attendance/person-hour charts.
- Data uses a dense table, configurable columns, search/filter/sort, grouping, 50-row pages, editable cells and a detail drawer.
- Select page supports confirm, return to review, edit selected, exclude/restore and delete. Groups close when their remaining pending records are confirmed.
- Evidence retains originals, previews media, links files to records, and provides raw Excel rows plus explicit column mapping.
- Review collects missing-field, duplicate, conflict and evidence hints. These are provisional rules, not final client requirements.
- Report includes confirmed four-category records, summaries, charts and evidence. Download HTML or use Print / Save PDF. JSON exports all records and source metadata.

Restart Python after updating; startup adds metadata/evidence/history storage without deleting existing records. No new dependencies are required. AI media generation remains C's unconnected adapter. Documents/CSV are saved as evidence without automatic extraction.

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
- Import supported `.xlsx` worksheets into Stakeholders, Inputs, Outputs and Impact; keep media observations separate.
- Review grouped category summaries, then expand the source records only when details are needed.
- Add, edit and delete records. Deletion requires confirmation and leaves the original upload available.
- Review/confirm records. Editing returns a record to pending review; source references remain intact.
- Report preview and downloadable HTML share the same renderer and include only confirmed report records.
- Download all activity data as JSON; download original source files.
- Explicit synthetic sample, loaded only on request. It is **not** derived from the user's workbook. Real uploads never generate sample values.

## Scope and deliberate limits

One uploaded workbook is treated as one analysis scope. Every recognized data row is imported even when its activity name differs from the workspace title or file name. The supported layouts are header-based personnel input, capital input and activity output worksheets; option-list worksheets are not data and are skipped. The legacy `.xls` format is not parsed. Missing fields remain null. Row counts are not session counts, and participant counts are labelled as attendances rather than unique people. The workspace groups records for reading and sums recorded personnel hours and output measures, but it does not infer monetary valuation, causal impact or an SROI ratio. Human confirmation is not a causal-impact assessment.

The four category records are a flexible **proposed presentation contract**, not the final normalized database model. Data fields remain editable in code while client requirements are unresolved. The SQLite tables are `activities`, `records`, and `files`. Do not duplicate numeric measures across categories and then sum both copies. A may emit a stakeholder record and an input/output record referencing the same source, but each numeric measure should have one owning record.

## Team boundaries

| Owner | File | Responsibility |
|---|---|---|
| B | `server.py`, `static/` | Activity/file management, UI, persistence, validation and integration |
| A | `adapters/a_excel_report.py` | `parse_excel(file_path, context)` and `render_report(activity, records)` |
| C | `adapters/c_media.py` | `extract_media(file_path, context)` |

A and C do **not** need separate servers. B calls their Python functions. A's Excel parser and report renderer are connected. C's media extractor returns no records with an honest warning. A and C must agree with B before changing this contract.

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

Do not place Gemini keys in frontend code, commit secrets or send real personal data without authorization. Excel extraction is local and connected; media extraction is still a placeholder and the media upload notice states that limitation.

## API surface (B owns)

- `GET/POST /api/activities`
- `GET/PATCH /api/activities/{activity_id}`
- `POST /api/activities/{activity_id}/records`
- `PATCH /api/records/{record_id}` (always resets confirmation)
- `POST /api/records/{record_id}/confirm`
- `DELETE /api/records/{record_id}` (permanent record deletion; original upload remains)
- `POST /api/activities/{activity_id}/files` with `{name, content}`; content is base64. Extension selects A or C.
- `GET /api/files/{file_id}` (original download)
- `GET /api/activities/{activity_id}/report` (HTML); append `?download=1` to download
- `GET /api/activities/{activity_id}/export` (JSON)
- `POST /api/demo` (idempotent sample creation)

Run tests: `python -m unittest discover -s tests -v`. Tests use a temporary database, not demo/user data. Keep `data/` out of Git. Record deletion is available after a confirmation dialog; activity and source-file deletion are not implemented.
