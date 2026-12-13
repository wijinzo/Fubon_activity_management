# Activity Manager Development Guide

## Current handoff baseline — 2026-11-20

This section supersedes the historical status and A/B/C ownership notes below. Work by the requested
feature without the former file-ownership restrictions. Use the latest PROJECT_SPEC.md updates and
IMPACT_WORKFLOW_SPEC.md for detailed contracts.

- AI Impact drafting/integration, photo descriptions, image/PDF attendance recognition, Groq audio
  transcription and planning-document extraction are integrated. Older claims that AI is disconnected
  or documents are only stored are historical. Questionnaire setup can update and recalculate an
  imported sheet in place without prior deletion.
- Document extraction automatically fills blank activity date, time and location fields; no per-field
  Apply action is needed. Existing values are preserved; differences require human confirmation.
- Date ranges or multiple activity dates use the earliest day: “2026 年 8 月 4 日至 8 月 7 日” becomes
  `2026-08-04`. The full period, original quotation and page remain available. Missing years are not guessed.
- Automatically filled fields remain marked pending source review. Planning does not establish that
  an activity happened; planned participants, inputs and outcomes are not actual results.
- User-reported prior validation covered automatic filling, existing-value preservation, provenance
  and earliest dates. The latest full regression was 162 tests with 1 skipped; subsequent earliest-date
  changes passed document and browser tests separately. These are historical results, not a fresh run
  whenever this document is read or edited.
- Restart Python and refresh the browser after changes. Existing documents are not re-extracted by a
  code update; extraction must be requested separately.
- Recheck branch, commit and working-tree state with Git at each handoff; snapshot names/counts are
  not live state. Preserve uncommitted and untracked files. Review which tests belong in a commit.
- Commit only on request and never push without an explicit request. Do not commit real questionnaires,
  uploads, databases or API keys.

The sections below are historical records; their gaps, test counts, UI names and ownership may be outdated.

## Evidence drawer, file deletion and source tree — 2026-11-06

- Evidence: clicking a file row opens a side drawer (file details, purpose, preparation/review status,
  processing warnings, questionnaire column statistics, related records, actions). Files can be hard
  deleted after a confirmation that lists imported records by category, evidence links, workbook-review
  decisions, preparation and the Impact drafts citing the file (`GET /api/files/{id}/deletion`,
  `DELETE /api/files/{id}`). Citing drafts are kept but become stale and cannot be confirmed until reviewed.
- The upload purpose "Supporting evidence only" is now labelled "Other" (stored value still `evidence`).
- Purpose "Questionnaire responses" with an `.xlsx` opens Sonia's Questionnaire setup; `.csv` stays manual.
- Questionnaire setup proposes `multiple`/`single` when answer pieces recur across respondents, with a
  per-column separator (`,` `、` `;` `；` `/` line break; never inside parentheses) that can be changed.
  Commas alone still never make a column multiple choice.
- Column statistics are stored at import (`survey_column_stats`) and shown in the drawer; text lists get
  frequent items labelled 約略統計.
- Impact sources add one unit per open-ended answer cell, computed summaries per file/category and the
  column statistics; every unit has `group` metadata for the writing desk's collapsible tri-state tree
  (file › category › question › source). Fingerprints are unchanged.
- Tests: `tests/test_evidence_integration.py`. See PROJECT_SPEC.md §7 and IMPACT_WORKFLOW_SPEC.md.

## Merge update — 2026-11-06

Sonia's questionnaire setup and workbook review are integrated with Projects, shared
custom fields and the Impact writing desk. Excel import offers a questionnaire type;
confirm column types and resolve required worksheet review items before import.
Row exclusions do not recompute existing imported statistics; reimport requires deleting
the old survey records. AI/RAG remains disconnected. See PROJECT_SPEC.md and
IMPACT_WORKFLOW_SPEC.md for the combined contracts.

## Evidence / Impact update — 2026-11-05

The A/B/C split in the historical sections below is obsolete. Follow feature scope instead.
Evidence preparation and the Data → Impact writing desk are implemented with persistence,
source snapshots and revision checks. AI extraction, embeddings, RAG and generation are
reserved interfaces, not working integrations. See [IMPACT_WORKFLOW_SPEC.md](IMPACT_WORKFLOW_SPEC.md)
for payloads, endpoints, limits and tests. No new packages or keys are needed. Restart
the backend, then refresh the browser. Existing data is preserved by additive tables.

Based on the code on branch `main`, commit `bfd6dc7` (2026-10-16). The full specification is [PROJECT_SPEC.md](PROJECT_SPEC.md). If this guide and the code differ, the code is authoritative; report the mismatch and update the documents.

The system organizes one analysis scope (one workspace) into Stakeholders, Inputs, Outputs and Impact, then produces a report after human review. UI, report labels and JSON keys are English; source data keeps its original language. This is the current implementation agreement, not finalized client requirements.

## 1 Start

Python 3.10+ only. No packages or npm. API keys are optional: without them everything works except AI Impact drafting (`OPENAI_API_KEY`) and audio transcription (`GROQ_API_KEY`). Put them in a git-ignored `.env` in the project root (`KEY=value` per line, `chmod 600`) or in environment variables; `env_config.py` reads them. From the project root (the folder with `server.py`):

```sh
python server.py
```

Each person starts the server on their own port with `python server.py --port <port>` (wijinzo 8765, Sonia 8766, Yeo 8767) and opens http://127.0.0.1:<port> . The stable shared testing server is on port 8770. On Windows try `py -3 server.py` or `.\start-demo.ps1`.

- Restart after Python changes; startup adds new tables and columns without deleting data.
- Refresh the browser after HTML/CSS/JS changes.
- Data lives in `data/activity.db` and `data/uploads/` (ignored by Git). `FIELDNOTE_DATA_DIR` selects another directory.
- Loopback only, no login. Do not expose it to a network.

## 2 What is implemented

| Area | Status |
|---|---|
| Workspace list, create, edit, search, status filter | Done |
| Projects: many activities per project, project-level shared custom fields (text/number), simple summary, project JSON export | Done |
| Overview: all/confirmed switch, category counts, review progress, field coverage, attendances and person-hours, two charts | Done |
| Data: category tabs, inline editing, detail drawer, configurable columns, search/filter/sort, grouped view, 50-row pages, bulk confirm/return/edit/exclude/delete | Done |
| Evidence: downloads, media preview, record–file links, human descriptions, workbook view (every row/column with cell colours, per-row exclude/restore with reason, 匿名化 per column, 待處理 checklist that blocks questionnaire import until duplicates and name-like columns are resolved; no automatic deduplication) and manual column mapping | Done |
| Review: pending, missing fields, duplicates, person-hour conflicts, media, missing impact evidence | Done |
| Report: summary cards, two charts, four columns, limitations, HTML download, print to PDF; JSON export | Done |
| Automatic Excel parsing (three header layouts, see §5) | Done (A) |
| Image/audio/video extraction | Not done; `extract_media` returns no records (C) |
| PDF/DOCX/TXT/CSV | Saved as evidence only |

## 3 Files and ownership

| Owner | Files | Content |
|---|---|---|
| B | `server.py` | API, validation, database, upload dispatch, Excel preview and manual mapping |
| B | `workspace.py` | Summaries and review hints |
| B | `static/app.js`, `static/workspace.js`, CSS, `index.html` | UI; `app.js` base pages and labels, `workspace.js` the five workspace tabs |
| B | `localization.py` | English labels for backend and report |
| A | `adapters/a_excel_report.py` | `parse_excel`, `render_report`, and `_read_sheets` / `_number` used by B's preview and mapping |
| C | `adapters/c_media.py` | `extract_media` |
| All | `tests/test_app.py` | Automated tests |

After the UI rewrite, review, evidence, manual mapping and summaries are B's scope. A must coordinate with B before changing `_read_sheets` or `_number`, because `server.py` calls them directly.

## 4 Data flow

```text
Upload → save original
   ├─ .xlsx / .xls              → A.parse_excel
   ├─ image / audio / video     → C.extract_media (returns nothing yet)
   └─ PDF / DOCX / TXT / CSV    → saved only
              ↓
   records + warnings → check shape and file_id → store as pending_review
              ↓                       (one invalid record rejects the batch)
   Evidence: map unrecognized Excel rows manually
              ↓
   Data / Review: edit, link evidence, confirm, exclude
              ↓
   A.render_report → confirmed four-category records only
```

Record states: `pending_review`, `confirmed`, `excluded`. Editing, batch editing and changing evidence links return a record to `pending_review`. Impact records need a linked file or `evidence_reference` before confirmation. Excluded records stay stored but are left out of summaries and reports.

File states: `needs_review`, `no_records` (Excel with nothing extracted), `saved` (documents), `awaiting_adapter` (media), `error`.

## 5 Supported Excel layouts

`parse_excel` scans the first 10 rows of each worksheet for a header and imports it only if exactly one layout matches:

| Layout | Required headers | Produces |
|---|---|---|
| Personnel input | 人力類別, 人員名稱, 人數, 工時 | `inputs` (person-hours = count × hours) |
| Capital input | 數量 and a header starting with 製造資本 | `inputs` (resource and quantity) |
| Activity output | 活動時數, 參與人數, 參與對象 (所屬單位/學校 optional) | `stakeholders`, `outputs`; `impact` when 量化評估結果 or 評估特殊事項 is present |
| Questionnaire responses | Uploaded as "Questionnaire responses", or auto-detected (時間戳記 and a rating column) | Nothing until a person confirms question types in Questionnaire setup; then aggregated records, open answers with provenance, inferences and suggestions labelled. Repeated responses are only flagged; a person excludes rows in the workbook view (see PROJECT_SPEC §7) |

- The whole workbook is one analysis scope. Every recognized row is imported with its activity name, date, worksheet, row number and original cell values. A blank activity name inherits the row above.
- Sheets named with 選項 or `list` are skipped silently; other unrecognized sheets are listed in a warning.
- An evaluation method without results does not create an Impact record.
- `.xls` is not supported; resave as `.xlsx`.
- Other table layouts can be imported through manual mapping on the Evidence page.

## 6 Field conventions

| Category | Fields |
|---|---|
| `stakeholders` | `personnel_type`, `personnel_role`, `participant_group`, `organization_name` |
| `inputs` | `contribution_stage`, `personnel_type`, `personnel_role`, `personnel_count`, `working_hours`, `total_person_hours`, `resource_item`, `resource_quantity`, `resource_unit`, `notes` |
| `outputs` | `participant_group`, `organization_name`, `participant_count`, `activity_duration_hours` |
| `impact` | `evaluation_method`, `quantitative_results`, `evaluation_notes`, `evidence_reference` |
| `observations` | `content_description`; workspace only, never in the report |

- Keys are lowercase snake_case; values may be Chinese. 1–40 fields per record; text, numbers, booleans or `null` only.
- `personnel_count` and `participant_count` are non-negative integers; hours, person-hours, quantity and duration are non-negative numbers.
- Unknown is `null`, not 0. Attendances are not unique people; record count is not session count.
- Quantities with different units are not summed. Attendance counts only in Outputs; person-hours only in Inputs.
- New fields need B: form labels, `localization.py` and hint rules in `workspace.py`.

## 7 Next work

### C: media extraction (largest gap)

1. Start with a single image. Keep the signature and return shape; descriptions go to `observations` with `source.kind = "image"`.
2. Build a human-checked baseline from synthetic or authorized material.
3. Keep the service client separate so tests use fake responses. Cover timeouts, service errors and malformed JSON. Never produce fake data on failure.
4. Read API keys through `env_config.get()` (environment variable, else the git-ignored `.env`). Never log key values or send them to the browser; expose only booleans such as `env_config.enabled()`. Audio transcription already uses this (`adapters/audio_transcribe.py`, `GROQ_API_KEY`).
5. Agree on the service, SDK, model, budget and privacy approval first. Uploads are processed synchronously; long video needs a background design.

### A: Excel and report

1. When real client workbooks are available, check whether the three layouts are enough. Document `sheet / source column → category → key → type` before adding a layout.
2. Provide a fixture and expected output for each supported layout.
3. Adjust the report after the client confirms the format.
4. Implemented: automatic import matches project custom-field labels, preserves typed values and source labels; reports display configured labels. Missing template columns and unmatched extra columns open an upload review dialog. Values remain user-entered, not restricted to example choices. See PROJECT_SPEC.md for exact matching and validation rules.

### B: application

1. Add automated tests for manual mapping, preview, evidence links, batch edit, exclusion, keep-separate, and `workspace.py` hints and summaries (none exist yet).
2. Update upload notices and file states when C's extractor is connected.
3. Open: deduplication on re-upload, reprocessing files, deleting workspaces. (File deletion is implemented.)

### Everyone: client confirmation needed

Hierarchy, required fields, person vs attendance definitions, aggregation periods, review responsibility and formal report format. Until confirmed, the hint rules in `workspace.py` are provisional.

## 8 Collaboration

### Folders on the shared server

We share one login (genai08), so each person has their own folder and branch (git worktree) to avoid overwriting each other:

| Folder | Branch | Run the server |
|---|---|---|
| `/workspace/users/genai08/Fubon-wijinzo` | `wijinzo` | `python server.py --port 8765` |
| `/workspace/users/genai08/Fubon-sonia` | `sonia` | `python server.py --port 8766` |
| `/workspace/users/genai08/Fubon-yeo` | `yeo` | `python server.py --port 8767` |
| `/workspace/users/genai08/Fubon` | `main` | View only, do not edit |

- In VS Code, use File → Open Folder on your own folder, not the whole `genai08` folder. Start Claude Code inside your own folder too.
- Each folder has its own `data/`. Use different ports when running at the same time.
- Do not check out someone else's branch in your folder.

### Daily flow

```sh
# save and upload
git add -A
git commit --author="Your Name <your@email>" -m "what you did"
git push

# get the latest main
git fetch
git merge origin/main
```

- Always add `--author`. The login is shared and has no author configured, so commits fail without it.
- The server reaches GitHub through a repo-only deploy key, not a personal account. Do not store personal tokens on this machine.
- main changes only through Pull Requests on GitHub: push your branch, then open a PR.

### Commit rules

- Commit small, verifiable changes.
- Each commit explains what changed, how it was tested, and any new packages, environment variables or known limits.
- A and C mainly edit their adapters. B integrates `server.py`, `static/`, `workspace.py`, shared fields and states. Interface changes update `PROJECT_SPEC.md` and the tests together.
- Never commit `data/`, personal data or API keys.

## 9 Verification

```sh
python -m unittest discover -s tests -v
```

Tests use temporary data and do not touch `data/`. Run the complete suite, including questionnaire/workbook review, Projects, custom Excel fields and Impact workflow tests. Passing tests verify behavior, not Excel or AI accuracy.

Manual acceptance checklist:

- Imported values, categories and sources trace back to the original file.
- Blanks stay blank; 0 is not treated as unknown.
- New records are pending; edits require reconfirmation.
- Reports contain only confirmed four-category records; observations and excluded records never appear.
- Failed parsing shows an error, the original remains downloadable, and nothing is partially imported.
- Data survives a restart; JSON export includes all records and sources.
