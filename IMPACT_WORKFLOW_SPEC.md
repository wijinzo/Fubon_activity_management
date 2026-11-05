# Evidence preparation and Impact workspace

Implementation agreement, 2026-11-05. The historical A/B/C ownership split no longer
restricts development. This document supplements PROJECT_SPEC.md and takes precedence
for the new workflow. It is not a statement of confirmed client requirements.

## Implemented boundary

- Evidence: upload purpose, original preview/download, manually entered prepared text,
  location, attendance rows or questionnaire answers; revisioned save and confirmation.
- Data → Impact: activity-scoped draft list, writing desk, manual keyword source filter,
  source selection, original-text inspection, citation snapshots, save, confirm/reopen.
- Reports use the existing confirmed-record renderer; evidence_reference includes the
  source names, locations and quoted content. JSON exports include the full snapshots.
- No external APIs, keys or dependencies were added. No OCR, audio transcription,
  AI-based question interpretation, semantic retrieval, embeddings, RAG,
  background worker or generated Impact prose is implemented. Disabled controls and
  explicit capability responses represent these boundaries; no synthetic output is
  returned to real workspaces.

## Upload and source preparation

`POST /api/activities/{id}/files` accepts the existing name/content plus optional
`purpose`: photo, audio, document, attendance, survey, excel, evidence.

The new frontend always specifies purpose. `excel` retains the existing parser;
The Excel import dialog additionally accepts `file_type: questionnaire`, which saves the original and opens Sonia's questionnaire setup before any import. For ordinary Excel uploads, detected questionnaire sheets also require setup. Other explicit purposes save originals and create empty preparation metadata, without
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

Preparation processing_status is derived: manual_ready if content exists,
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

## Source list and citations

`GET /api/activities/{id}/impact-sources` returns `{activity_id,sources,retrieval_available:false}`.
Sources contain `key,title,text,location,review_status,file_id,purpose,revision,fingerprint`.
They include prepared text, nonblank questionnaire Q+A, attendance count summaries and
non-excluded, non-Impact existing records from this activity only. Raw unprepared files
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
- `POST /api/activities/{id}/impact-generate`: reserved generation/RAG boundary,
  returns available:false/not_connected. No prose, retrieval or model call occurs.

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

The five main workspace tabs and English UI remain. Data → Impact replaces only that
category's body with a draft list / two-column writing desk. Other categories retain
their original tables and bulk actions. Other Impact fields remain accessible through
the existing All records view and record editing. New work is not stored separately
from the reporting records.

Saving is explicit. Draft edits are kept in memory while switching workspace tabs;
reload requires a save (beforeunload warns for unsaved changes). Source editor Cancel
and Escape ask before discarding unsaved changes. Narrow screens stack the evidence
pane beneath the writing area. Original-source dialogs do not replace the draft.

## Verification

`tests/test_impact_workflow.py` uses temporary SQLite and synthetic fixtures, covering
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
Workbook row decisions apply when importing a questionnaire; changing them does not
recompute already imported records. Delete the old survey records before reimporting.
Projects, shared custom fields, source-cell navigation and return-to-drawer behavior are retained.
