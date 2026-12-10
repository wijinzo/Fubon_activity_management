# Evidence preparation and Impact workspace

Implementation agreement, 2026-11-05. The historical A/B/C ownership split no longer
restricts development. This document supplements PROJECT_SPEC.md and takes precedence
for the new workflow. It is not a statement of confirmed client requirements.

## Implemented boundary

- Evidence: upload purpose, original preview/download, manually entered prepared text,
  location, attendance rows or questionnaire answers; revisioned save and confirmation.
- Impact tab: activity-scoped draft list, writing desk, manual keyword source filter,
  source selection, original-text inspection, citation snapshots, save, confirm/reopen.
- Reports use the existing confirmed-record renderer; evidence_reference includes the
  source names, locations and quoted content. JSON exports include the full snapshots.
- Apart from audio transcription (see *Audio transcription*) and AI-assisted Impact drafting (see *AI-assisted Impact drafting and integration*), no external APIs, keys or dependencies were added. No OCR, AI-based question interpretation, semantic retrieval, embeddings, RAG,
  background worker or generated Impact prose is implemented. Disabled controls and
  explicit capability responses represent these boundaries; no synthetic output is
  returned to real workspaces.

## Upload and source preparation

`POST /api/activities/{id}/files` accepts the existing name/content plus optional
`purpose`: photo, audio, document, attendance, survey, excel, evidence.
The stored value `evidence` is kept for compatibility; the UI labels it **Other** (files kept only as
supporting evidence, including videos).

The new frontend always specifies purpose. `excel` retains the existing parser;
The Excel import dialog additionally accepts `file_type: questionnaire`, which saves the original and opens Sonia's questionnaire setup before any import. For ordinary Excel uploads, detected questionnaire sheets also require setup. Purpose `survey` with an `.xlsx`
file uses the same questionnaire flow (status needs_setup → Questionnaire setup) and creates no manual
preparation; its purpose is shown from that flow. A `.csv` survey keeps the manual preparation. Other explicit purposes save originals and create empty preparation metadata, without
calling extraction services. Upload without purpose retains legacy dispatch for
compatibility. Limits remain 12 MiB/file and 18 MiB/request, one file per upload.
Purpose/extension compatibility is enforced before saving. Videos remain supporting
evidence only in this workflow. There is no automatic duration measurement or 5-minute
audio enforcement; the existing file-size limit is enforced instead.

New table `file_preparations`:
`file_id PRIMARY KEY, purpose, payload_json, review_status, revision, updated_at`.
Startup creates it additively without rewriting existing file or record rows.

Every activity file gains `preparation` (null for legacy files). A preparation includes:

```json
{
  "purpose": "survey",
  "revision": 2,
  "review_status": "confirmed",
  "processing_status": "manual_ready",
  "index_status": "not_connected",
  "payload": {
    "text": "",
    "location": "Responses worksheet",
    "attendance_rows": [],
    "survey_rows": [
      {"question": "What did you learn?", "answer": "Synthetic example answer", "response_ref": "R001"}
    ]
  }
}
```

The example is synthetic, not inserted by the application. Payload text is max 50,000
characters; location 300; structured rows max 500; total payload max 500,000 JSON
characters. Questionnaire question/answer/reference limits are 2,000/10,000/160.
Blank answers are retained but not exposed as Impact evidence units.

- `GET /api/files/{id}/preparation`: returns file_id + preparation or null.
- `PATCH /api/files/{id}/preparation`: full replacement with purpose, payload,
  review_status and expected revision (0 when none exists). Returns updated activity.
  Conflicting revisions return 409. Save for review is pending_review; Save and confirm
  is an explicit human action. Editing does not silently preserve confirmation.
- `POST /api/files/{id}/process`: reserved extraction boundary. Returns
  `{available:false,status:"not_connected",message:...}` without changing content.
- `POST /api/files/{id}/index`: same capability contract for future indexing.

Preparation processing_status is derived: transcribed if an automatic transcript is stored, manual_ready if content exists,
not_requested for empty excel/evidence, otherwise awaiting_integration. It is separate
from review status and the legacy file adapter status. No pretend queued/running job.

### Attendance

Rows: `{name: string<=160, signature: "present"|"blank"|"unclear", name_unclear: boolean}`.
Signature presence is a human-entered state now, not OCR output or identity verification.
The rule applies to a pre-filled roster, not an unrestricted walk-in list:

- Unclear name or signature → needs_review.
- Name + signature present → present; name + blank signature → absent.
- Blank name + signature present → needs_review; both blank → ignored.

Both browser and backend compute present/absent/needs_review/ignored. Source confirmation
is blocked while needs_review > 0. Counts remain source-preparation counts: they do
not automatically create Outputs records, deduplicate people or define beneficiaries.

### Audio transcription

Implemented 2026-11-06 in `adapters/audio_transcribe.py` (standard library, `urllib`). It is the one
automatic extraction step; everything else in this document stays manual.

- `POST /api/files/{id}/process` with `{revision, overwrite?, terms?}` transcribes a file whose
  preparation purpose is `audio` when `GROQ_API_KEY` is set (environment or `.env`, read through
  `env_config`; `GROQ_MODEL` optional, default `whisper-large-v3-turbo`). Otherwise, and for every
  other purpose, it returns the unchanged `{available:false,status:"not_connected",...}` response.
- Request: Groq's OpenAI-compatible `https://api.groq.com/openai/v1/audio/transcriptions`, multipart
  built by hand: `file, model, language=zh, response_format=verbose_json, temperature=0, prompt`.
  Groq accepts 25 MB (free tier) / 100 MB (dev tier) per upload; the app's 12 MiB upload limit applies first.
  Timeout 180 s, synchronous in the request (no background job). The key is never stored, logged or
  returned; service errors are returned as HTTP 502 `{error:"Transcription service error <code>: <message>"}`
  (key redacted), network failures as 502 with a readable message. Nothing is saved on error.
- Prompt: Whisper's `prompt` is a spelling/style prior, not an instruction. It is a short Traditional
  Chinese sample sentence with full-width punctuation (≤ 110 characters, Groq limit 224 tokens):
  「這是「<activity>」活動的工作紀錄錄音，內容提到<terms>。」 Terms are the optional `terms`
  (≤ 20 × 40 characters, from the editor's vocabulary hints), then project and organisation names,
  record organisations and source activity names, quoted titles (《》「」『』) and names before
  老師/講師/導演/教授/… in record titles and questionnaire headers of this activity only.
- Overwrite: `revision` must equal the current preparation revision (409 otherwise). When the preparation
  already has text or segments, `overwrite:true` is required (409 otherwise); the UI asks the person first.
  The revision is checked again before writing.
- Result: preparation revision + 1, `review_status:"pending_review"` (never confirmed automatically),
  `processing_status:"transcribed"`. Payload additions:
  - `transcript_segments: [{start, end, text}]` — seconds (2 decimals), `0 ≤ start ≤ end ≤ 86,400`, starts in
    time order, text ≤ 2,000 characters, at most 3,000 segments; audio purpose only. Half-width `, . ? ! : ;`
    after a CJK character and before a CJK character / segment end become full-width. Simplified
    characters are not converted (no OpenCC); a count of Simplified-only characters is recorded and shown.
  - `text` — the segments joined with newlines. When segments are present, the server derives `text`
    from them on every save (the client's `text` is ignored).
  - `transcription` — provenance: `service, model, endpoint, language, response_format, temperature,
    prompt, processed_at, elapsed_seconds, duration, segment_count, simplified_hint_count, groq_request_id`.
    It is written only by the process route; PATCH keeps the stored value and ignores a client value.
- `PATCH /files/{id}/preparation` accepts `transcript_segments` (validated as above) so people can correct
  the text and remove segments; Save for review / Save and confirm work as for other purposes.
- Impact sources: with segments, the whole-file `file:<id>` unit is replaced by one unit per segment, or
  consecutive segments joined up to 300 characters: key `audio:<file_id>:<start>-<end>` (`%.2f`), title
  `<file name> — transcript`, location `<file name> › mm:ss–mm:ss`, purpose `audio`, extra `start`/`end`,
  group `{file_id, file_name, category:"observations", column:"transcript", column_label:"Transcript"}`.
  Fingerprints include the preparation revision, so re-transcription or any saved edit makes citing drafts
  stale and returns confirmed ones to pending_review (same mechanism as other preparations).
- UI (`static/audio.js`, loaded after `impact.js`, replaces the preparation editor for audio files only):
  audio player, optional vocabulary hints, **Transcribe** button with busy state and overwrite confirmation,
  editable segment rows (`mm:ss–mm:ss` button seeks the player, the playing row is highlighted, rows can be
  removed), provenance line, Save for review / Save and confirm (asks whether the recording was checked).
  The Evidence drawer shows the segment count, duration and provenance for audio files.
- Data sharing: the recording leaves the machine (sent to Groq). Only use it where the people recorded and
  the organisation have agreed. Transcripts need human proofreading, especially names.

## Source list and citations

`GET /api/activities/{id}/impact-sources` returns `{activity_id,sources,retrieval_available:false}`.
Sources contain `key,title,text,location,review_status,file_id,purpose,revision,fingerprint` and
`group` `{file_id,file_name,category,column,column_label}` (file is null for records not tied to an
existing file; category is a Data category, never impact). Survey response units also carry `respondent_id`.
They include prepared text, nonblank questionnaire Q+A, attendance count summaries and
non-excluded, non-Impact existing records from this activity only. In addition:

- `response:<file>:<sheet>:<cell>` — every open-ended answer in a survey record's `source.responses`,
  location `<file> › <sheet> › <cell>`, purpose `survey`, so a citation points to one cell.
- `summary:<file or activity>:<category>` — program-computed totals per file and category (stakeholder
  groups/organizations/roles, personnel hours by type and resources, participant counts by group), so numbers
  remain citable when individual records are many. Status is confirmed only when all contributing records are.
- `stats:<file>:<sheet>:<column>` — the questionnaire column statistics stored at import (rating
  distributions, option counts, text answered/average length and 約略統計 frequent items), purpose `statistics`,
  under Observations. Identity columns are never sources.

The existing record units remain. Fingerprints are computed over the eight listed keys before `fingerprint` only, so `group` and
`respondent_id` do not change existing fingerprints. Raw unprepared files
do not become textual evidence. Impact prose is never retrieved as evidence for itself.
The UI defaults to confirmed sources; including unconfirmed sources is opt-in for
drafting. A planning document is context, not verified outcome evidence.

Every selected citation is copied by the server from the current source list; clients
send only key + fingerprint, never authoritative quoted text. Foreign, missing,
duplicate or changed selections are rejected. SHA-256 fingerprints cover content,
location, title, review status and revision. They indicate source changes, not truth.

New `impact_drafts` table: `record_id PRIMARY KEY, citations_json, version`.

- `POST /api/activities/{id}/impact-drafts`: `{title,fields,selected_sources,version:0}`.
- `PATCH /api/records/{id}/impact-draft`: same body, expected current draft version.
- Both return `{record_id,activity}`. Save creates/updates an ordinary Impact record
  as pending_review, preserves its existing extra fields, replaces file evidence links
  with selected citation files, and increments draft version. Legacy Impact records
  begin at version 0. Fields follow existing scalar-value validation; narrative is
  evaluation_notes; limitations is an additional scalar field. Selected citations
  replace evidence_reference; with no citations the supplied/manual reference remains.
  Combined evidence_reference is limited to 10,000 characters; oversize saves fail
  explicitly rather than truncating quotations.
  Ordinary Data edits, batch edits and evidence-link edits also increment an existing
  draft version, preventing an older writing form from overwriting those changes.
- `POST /api/activities/{id}/impact-generate`: AI-assisted drafting (actions preview, draft, verify,
  integrate). See *AI-assisted Impact drafting and integration*. Without `OPENAI_API_KEY` only preview and
  verify work; draft/integrate return 503 and no model call occurs.

Activity records with drafts gain citations, draft_version and citations_stale.
Snapshots preserve original quoted content even when a source changes. The editor
shows stale references and requires explicit removal or use of the reviewed current
source. There is no silent snapshot refresh. Confirmation uses existing `/confirm`;
stale or unconfirmed selected sources block it. Legacy manual Impact references still
use the existing evidence gate, without asserting evidential validity.

Changed preparations persistently return dependent confirmed drafts to pending_review.
Ordinary record edits/exclusion/deletion are also checked dynamically when activities
are read: stale confirmed drafts have effective pending_review status, so summaries,
project exports and reports cannot include them as confirmed. Read operations do not
write to SQLite. Old citation text remains visible for auditing.

## UI and persistence

Impact is its own workspace tab (`#activity/{id}/impact`; old `#activity/{id}/data/impact…` links are rewritten,
and Data no longer lists impact records). The tab shows a 4-step progress bar (AI 草擬 → 審核草稿 → 整合成最終衝擊 →
確認進報告; step 3 is marked 選用 "optional") with one primary action for the current step; other actions (Draft
with AI, New Impact draft, Integrate, Example library) are in the "⋯" menu. When confirmed drafts are ready to
integrate, Integrate is a secondary button next to View report, because confirmed drafts already go into the report.
The list is grouped by what reaches the report: 待確認 (pending drafts and final impacts), 報告用的衝擊 (every
confirmed topic draft and final impact), 已併入最終衝擊的素材 (integrated drafts, collapsed) and Imported results
(collapsed); newest first with their created time. Each row says 會進報告 / 確認後才會進報告 / 不進報告：已併入「…」
(naming the final impacts). The slide table's Impact cell lists every confirmed Impact, final impacts first. A "新 / New" badge marks drafts this browser has not
opened yet (per viewer, `localStorage` `activity-manager-impact-seen`; the first visit marks everything seen).
Each row has Delete; a draft integrated into a final impact cannot be deleted (server: `err.record_integrated`).

The writing desk is one editor. The text (`evaluation_notes`) keeps `[n]` markers; the editor shows them as
clickable citation chips (citation popover) and highlights sentences that fail a check (click for reasons).
Checks run in the browser on the current text, so they follow edits: every sentence cites a source, quotes
(「…」/“…”) appear word for word in a cited source, numbers appear in a cited source; unchanged AI sentences that
still cite what the AI cited keep the AI-time checks (basis, rewrite size). When a quote is missing from the
cited sources but appears word for word in another source, the reason popover offers "改引用這段": it keeps the
sentence's citations that contain one of its quotes, drops the others and cites the suggested source. Nothing is
changed without that click. Numbers follow first appearance in the text. The right panel lists only the cited
sources (plus sources still selected but no longer cited, under "未在內文引用", until removed); "加入其他來源"
opens a dialog with the source tree (file › Data category › column › source, keyword filter) and inserts a
citation at the last cursor position. Evaluation method holds the real method (derived from the cited source
kinds, e.g. 問卷、錄音逐字稿); the AI model stays in `ai_draft`. The evidence-reference field is generated from
the citations on save and not shown. At most 100 sources can be saved per draft.

Contradicting evidence (prompt v4): the model must not pick one side; it states both with citations or writes the
contradiction into limitations, and lists it in `conflicts` (description + S labels). Entries without a real S label
are dropped; the rest are stored in `ai_draft.conflicts` and shown on the desk with the cited sources.

Draft with AI: topics dialog → full-width "確認要送出的資料" page (back button to the topics) where the person ticks
files or columns; nothing is ticked automatically. Drafting with AI starts only from the Impact tab and always
creates new drafts; it never overwrites an open draft (the desk has no AI button).
Send is disabled until a column is ticked. The page shows a read-only preview of what would be sent; program
statistics are always included. Technical details are collapsed.

Evidence: clicking a file row opens a side drawer (same pattern as the Data detail drawer) with file details,
purpose, preparation/review status, processing warnings, questionnaire column statistics, related records and
the actions open original, Questionnaire setup, workbook view, prepared content, download and delete.
Deleting a file is a hard delete after a confirmation listing imported records by category, evidence links,
workbook-review decisions, preparation and the Impact drafts citing it (`GET /api/files/{id}/deletion`,
`DELETE /api/files/{id}`; see PROJECT_SPEC.md §7). Drafts that cited the file are kept with their snapshots,
become stale, return to pending_review and cannot be confirmed until their citations are reviewed. The
source dialog says when a cited original was deleted.

Writing desk navigation: clicking (or Enter/Space on) a draft row opens it; there is no separate Open button. The
desk has a sticky header (prominent "返回草稿列表 / Back to drafts" button, draft title, save state, AI draft badge)
that stays visible while the form scrolls. Opening a draft changes the URL to
`#activity/{id}/impact/draft/{record_id}` (`.../impact/new` for an unsaved new draft, replaced by the record
URL after the first save), so browser Back returns to the list (`#activity/{id}/impact`) and reload reopens
the same draft. Leaving the desk by any hash change (Back, tabs, links) asks the same unsaved-changes question;
cancelling keeps the desk and restores its URL. The citation source dialog and citation popover show the source
file actions first, like the Data and Evidence drawers.

The workspace tabs are Overview, Data, Evidence, Impact, Review, Report (UI language: see PROJECT_SPEC.md §10
Interface language; AI prompts and AI-written text stay Traditional Chinese). The desk header holds the actions
(Save, Confirm; Add to example library and Return to review once confirmed). New work is not stored separately
from the reporting records.

Saving is explicit. Draft edits are kept in memory while switching Data categories and the UI language (leaving the desk URL asks first);
reload requires a save (beforeunload warns for unsaved changes). Source editor Cancel
and Escape ask before discarding unsaved changes. Narrow screens stack the evidence
pane beneath the writing area. Original-source dialogs do not replace the draft.

## Verification

`tests/test_evidence_integration.py` covers the survey upload purpose, grouped source units, unchanged
fingerprints and file deletion with stale drafts. `tests/test_impact_workflow.py` and `tests/browser_impact.cjs` (described below) are not present in this
branch. `tests/test_impact_workflow.py` uses temporary SQLite and synthetic fixtures, covering
scope, revision conflicts, unavailable capabilities, attendance classification,
confirmation gates, stale sources, persistence, report inclusion and escaping.
`tests/browser_impact.cjs` starts tests/browser_server.py and disposable Chrome, checks
uploads, questionnaire preparation, source inspection, draft save/reload/reopen,
attendance row editing and responsive widths. No real client data or live APIs.

Future workers must enforce purpose-specific result validation, record processing
provenance, invalidate citations on result changes and preserve human edits. Integrating
AI is a separate task requiring service, budget and data-sharing decisions.

## Sonia integration — 2026-11-06

The worksheet questionnaire setup and workbook review coexist with manual Evidence preparation.
Rule-based question-type suggestions, confirmed rating statistics, row decisions and column masking
are implemented in `adapters/survey.py` and `sheet_review.py`; they are not AI or RAG.
The standalone `adapters/ai_impact.py` is not connected to the authoring UI.
Workbook row decisions apply when importing a questionnaire; changing them alone does not
recompute already imported records. As of 2026-11-20, reopen Questionnaire setup and use
**Update questionnaire settings** to recalculate the same worksheet with its current settings/row decisions.
No prior deletion is required. Stable generated records retain IDs; obsolete generated results are excluded.
Saved configuration and an optimistic version check prevent accidental duplicate or stale updates.
Projects, shared custom fields, source-cell navigation and return-to-drawer behavior are retained.

## AI-assisted Impact drafting and integration — 2026-11-06

Implemented in `impact_ai.py` (standard library, `urllib`), UI in `static/impact.js` / `static/impact.css`.
Uses `env_config` for `OPENAI_API_KEY` and `OPENAI_MODEL` (default `gpt-4o-mini`); key values are never
logged or returned; the browser only receives `activity.ai_enabled` (boolean) and `ai_capabilities`.

**Context.** Sources are `impact_workflow.sources(activity)`, confirmed only unless "Include unconfirmed
sources" is ticked. Only the files / columns ticked on the "確認要送出的資料" page are sent as text (the client
sends `source_keys`; nothing is ticked automatically and Send is disabled until a column is ticked). Program-computed units (`summary:`, `stats:`,
`attendance:`) are always sent, even for unchecked columns. Open-text `record:` units are skipped when the
same answers are sent as individual `response:` units. When the rendered evidence fits `BUDGET_CHARS`
(temporarily 3,000 characters for the retrieval trial, previously 60,000) every selected unit is sent whole (mode `whole`); otherwise the
fixed units are sent and the rest are ranked per topic with a retriever interface (`RETRIEVERS`; built-in
BM25 over character bigrams, query = topic + expanded words) and added best-first up to the budget (mode
`retrieved`). The mode is shown in the preview, progress and draft view.

The 3,000-character value is a test setting, not the model's context limit. Restart the backend
after changing `impact_ai.BUDGET_CHARS`. Use the preview to compare `whole` and `retrieved`,
sent source counts and retrieval rankings before authorizing generation. Summaries, statistics
and attendance units are always retained, and can exceed this budget on their own; style examples
and other prompt text are additional. Final-impact integration retains its original sources and
does not apply topic retrieval, even when its context exceeds this value.

**Topics.** Built-in: 學習收穫, 興趣與好奇, 能力提升, 主動選片, 對影展的認識, 視野拓展 with expanded queries;
a custom direction can be typed, and "Expand with AI" (`POST /api/impact-topics/expand`) sends only the topic.

**Masking.** Before sending, names read live from the identity columns of every questionnaire workbook of the
activity (header-detected, name-like and anonymized columns from the workbook review) are replaced by
`[姓名]`, including the given name of 3-character Han names; regex patterns mask e-mail, URL, @handle, ID
numbers, phone numbers and 7+ digit runs. A missing or unreadable original produces a warning. The preview
lists files/sheets with counts per unit kind, the masked counts, mode, model and the style references. The
masked messages actually sent are stored per call in `impact_ai_runs` (audit); raw names are never stored.

**Style examples.** Table `impact_examples` (heading, explanation, tags, origin, record_id), seeded from
`impact_ai.SEED_EXAMPLES`: the two client examples (臺史博, 金馬) and two team examples (《理財學堂》,
《前進校園理財課》). Each seed is added once per database, tracked by heading in `impact_example_seeds`, so new
seeds reach existing databases on the next start and a seed a person deleted is not re-added. The 2–3 most similar (BM25 over heading/explanation/tags) are shown as
`EX` style references. Confirmed impacts can be added with one click; the library can be listed, added to and
deleted from (`GET/POST /api/impact-examples`, `DELETE /api/impact-examples/{id}`).

**Generation (step 4).** One request per topic (`action: draft`, requires `confirmed: true`), so progress is
real. Strict `json_schema` output: heading, sentences[{text, evidence, basis}], limitations. Verification per
sentence against the masked text sent: no valid S-label → sentence dropped; unknown labels removed
(warning); style example (`EX`) or draft (`D`) labels cited → error flag, label removed; numbers must
appear in the cited sources; 「」 quotes must be verbatim; basis must be verbatim in a cited source (a hint
names another sent source when it is found there); bigram share of the basis found in the sentence below
`REWRITE_THRESHOLD` (0.25) → large rewrite. Labels written into the prose are removed and treated as
citations. Each topic is saved through the existing impact_drafts route as a pending Impact draft whose
citations are the cited units (key + fingerprint snapshots, numbered by first appearance), so stale
detection and confirmation gates apply unchanged. Extras (sentences with basis/flags, dropped sentences,
mode, retrieval log, model, prompt version, payload hash, usage, topic) are stored in `impact_ai_drafts`
and returned as `record.ai_draft`. When the desk already has text the person must tick "Replace the text in
this desk"; the first topic then updates the open draft (draft version checked) and the others are new.

**Integration (step 5).** `action: integrate` with 1–12 confirmed, non-stale Impact drafts (not final
impacts). The drafts are given as material (`D` labels) but evidence is the ORIGINAL sources they cited
(re-read and re-masked) plus the program units; verification is the same. 1–3 final impacts are saved as
pending drafts (`ai_draft.kind = final`, `integrated_from`). Rule: while at least one final impact made from
a draft exists, that draft keeps its stored status but has the effective `review_status` `integrated`; it
stays visible for traceability and is excluded from summaries, reports and exports (which count confirmed
records only), so nothing is counted twice, and it cannot be integrated again. Deleting all final impacts of
a draft releases it.

**UI.** Desk: "Draft with AI" (disabled with an explanation without a key) → topic picker → preview →
progress (Preparing sources → Topic n/N → Verifying citations → Done; "Stop after this step"). Draft view:
sentences with numbered citation chips; a chip opens a popover (click again, outside or Escape closes)
with type-specific source info — questionnaire `file › sheet › cell` with "Open in workbook" (jumps to the
row and column), audio `file › mm:ss–mm:ss` with play-from-start, prepared documents with an excerpt,
records/summaries with their values — plus the sentence's basis. Flagged sentences are highlighted yellow
(errors red); clicking shows the reasons. Draft list: Draft with AI, Integrate confirmed drafts, Example
library. The Evidence drawer's header actions wrap.

Tests: `tests/test_impact_ai.py` (synthetic workbook, mocked opener, no network).


## Report document extension (2026-12-03)

`PROJECT_SPEC.md` > Document data for reports defines `report_items`, source snapshots, atomic adoption,
existing-conflict-card integration and planned/actual report separation. This extends document preparation for the
report's stakeholders, inputs and outputs; it does not change Impact drafting or final-impact integration.
The document process returns existing planning items and report candidates in the same page pass. Confirming the
source still creates no report records. Only explicit preview/confirmation adopts candidates as pending records.
