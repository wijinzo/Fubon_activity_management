# Fieldnote — Activity Manager (local demo)

Import, review and report activity data in four categories: Stakeholders, Inputs, Outputs and Impact. Python backend and plain HTML/CSS/JavaScript frontend, served by one Python process. Python 3.10+; no pip packages or npm. Optional AI Impact drafting, photo/attendance recognition and planning-document extraction use `OPENAI_API_KEY`; audio transcription uses `GROQ_API_KEY`. Keys are read from environment variables or a git-ignored `.env`.

## Start

```sh
python server.py
```

Each person starts the server on their own port with `python server.py --port <port>` (wijinzo 8765, Sonia 8766, Yeo 8767) and opens http://127.0.0.1:<port>. The stable shared testing server is on port 8770. On Windows, `./start-demo.ps1` also works.

This is a **loopback-only demo server**: no accounts, malware scanning, background jobs or multi-user support. Do not expose it to a network. Restart Python after updating; startup adds new tables and columns without deleting existing data.

## What it does

- **Additional formats**: JPEG (`.jpg` / `.jpeg`) uses the existing image workflows. PPTX uploads support ordered slide-text preview and per-slide SROI extraction (1–10 slides; blank slides retain their page positions). Layouts, pictures and speaker notes are not analyzed. HEIC/HEIF images are converted locally to PNG for previews, photo descriptions, document extraction and attendance recognition; multi-image containers use the declared primary image. Original downloads remain unchanged. HEIC needs `heif-convert` and its libheif library, configured via `FIELDNOTE_HEIF_CONVERT` or the `heif-convert` entry in ignored `data/tool_paths.json`; the local installation is under `data/tools/heif/`. No extra Python packages are required.

- **Update questionnaire settings**: reopen an imported worksheet's setup to edit question types, rating order,
  positive options or multiple-choice separators. Save with Update questionnaire settings to recalculate in place;
  no manual deletion or new copy is required. Settings are remembered. Generated fields are refreshed, custom fields
  retained, and results no longer produced by the settings are excluded. Recheck any manual edits to generated fields.

- **Documents → report data**: scan once to prepare stakeholders (organizations, audience, roles), inputs
  (people, materials, money/currency) and outputs (attendance, sessions, deliverables), with original quotations and
  pages. Review actual/planned nature, use the existing Data conflicts cards, then choose destinations, preview and
  confirm adoption. New or updated items remain pending review. Planning references stay separate from actual totals.
  Existing documents need an explicit new scan or manual preparation. The Excel purpose is now **Input statistics table**.

- **Planning documents**: purpose Brief / document can automatically prepare PDF, DOCX, TXT and image content after
  upload. Review goals, planned participants/dates/resources, activities and expected outcomes against source quotations.
  Extracted dates, times and locations automatically fill empty activity fields without per-field Apply actions,
  with pending source review. Existing values stay intact; differences require confirmation. Date ranges or multiple
  dates use the earliest day: “2026 年 8 月 4 日至 8 月 7 日” becomes `2026-08-04`. Missing years are not guessed;
  the full period, original quotation and page remain linked. Planned participants, inputs and outcomes stay planning
  references, never actual results. Code updates do not re-extract existing documents; request extraction separately.
  Requires `OPENAI_API_KEY`;
  optional `OPENAI_DOCUMENT_MODEL` defaults to `gpt-4.1-mini`. PDF uses the same Poppler setup and 10-page limit.

- **Evidence preparation**: choose a file purpose, review the original, manually prepare text,
  questionnaire answers or attendance rows, and save/confirm. Attendance image recognition and
  audio transcription are optional API integrations; attendance counts are calculated by the application.
- **Activity photos**: purpose Photo offers automatic OpenAI description after upload (can be unchecked). Review the
  original next to an editable caption, visible text and limitations, save a draft or confirm as evidence. Existing photos
  can be generated again. Uses `OPENAI_API_KEY`; optional `OPENAI_PHOTO_MODEL` defaults to `gpt-4.1-mini`. No automatic
  attendance count or Impact conclusion is produced.
- **Attendance participation statistics**: upload a sign-in image with purpose Attendance, open its prepared content,
  recognize session columns and marks, review/correct the table and create pending Outputs. OpenAI image recognition
  requires `OPENAI_API_KEY` and explicit consent to send the original (including names/signatures);
  `OPENAI_ATTENDANCE_MODEL` defaults to `gpt-4.1-mini`. Manual entry works without a key. Automatic recognition currently
  supports JPG/PNG/WebP and PDF (up to 10 pages). PDF requires Poppler's `pdfinfo` and `pdftoppm` on PATH,
  or executable paths in `FIELDNOTE_PDFINFO` / `FIELDNOTE_PDFTOPPM`. Each distinct PDF page is sent separately;
  local tool paths can also be kept in ignored `data/tool_paths.json` (`pdfinfo` / `pdftoppm` absolute paths).
  identical rendered pages are excluded and pages without a detected table are listed for review.
  Spreadsheet attendance data can be entered manually. Counts are computed
  by the program, with no automatic Impact or cross-file person deduplication. Restart Python and refresh after updating.
- **Impact**: create/edit drafts, select activity evidence, inspect source quotations, save citations,
  confirm or return to review. Optional OpenAI drafting and final-impact integration include citation checks;
  longer selected evidence uses BM25 retrieval. Changed sources require rechecking.
  See [IMPACT_WORKFLOW_SPEC.md](IMPACT_WORKFLOW_SPEC.md).

- **Activities**: create, edit, search and filter workspaces. One workspace is one analysis scope.
- **Upload**: one file at a time, up to 12 MB. `.xlsx` is parsed automatically for three header layouts; other worksheets can be mapped manually, and questionnaires require setup. Purpose-specific optional extraction supports photos, attendance, audio and planning documents as described above. CSV supports table import with Input statistics table purpose; video remains stored/manual evidence. `.xls` is not parsed.
- **Overview / SROI data / Uploaded data / Impact / Review / Report** tabs: summaries and charts, an editable data table with bulk actions, evidence links, Impact authoring, review queues for missing fields, duplicates, conflicts and missing impact evidence, and the report.
- **Review**: every imported or edited record is pending until a person confirms it. Records can be excluded without deleting them. Impact records need linked evidence before confirmation.
- **Report**: confirmed four-category records only, with summaries, charts and data limitations. Download HTML or print to PDF. JSON export contains all records and sources.
- **Sample**: a synthetic sample workspace, created only on request and labelled as synthetic.

The system does not compute monetary valuation, causal impact or SROI ratios. Attendance counts are not unique people.

## Documents

| Document | Read it for |
|---|---|
| [PROJECT_SPEC.md](PROJECT_SPEC.md) | Current specification: data model, states, Excel layouts, adapter contract, API, open decisions |
| [DEVELOPMENT_GUIDE_ZH.md](DEVELOPMENT_GUIDE_ZH.md) / [DEVELOPMENT_GUIDE_EN.md](DEVELOPMENT_GUIDE_EN.md) | Current handoff baseline, prior validation, collaboration and historical development notes |
| [AI_DEVELOPMENT_GUIDE.md](AI_DEVELOPMENT_GUIDE.md) | Rules for AI coding assistants working on this repo |

If you use an AI coding assistant, ask it to read `AI_DEVELOPMENT_GUIDE.md`,
`PROJECT_SPEC.md` and `IMPACT_WORKFLOW_SPEC.md` first, and specify the requested feature.
The old A/B/C responsibility split is no longer used.

## Historical file ownership

The former A/B/C split is no longer a development constraint. Work by feature and follow
the current task; the table below is retained only as a historical file map.

| Owner | Files | Responsibility |
|---|---|---|
| A | `adapters/a_excel_report.py` | `parse_excel`, `render_report` |
| B | `server.py`, `workspace.py`, `localization.py`, `static/` | API, persistence, validation, review hints, mapping, UI, integration |
| C | `adapters/c_media.py` | `extract_media` (placeholder) |

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use a temporary database. Keep `data/` out of Git.
