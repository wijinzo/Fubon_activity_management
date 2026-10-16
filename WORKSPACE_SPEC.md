# Activity Manager workspace specification

Version 0.1 · 2026-10-16

This is a proposed product design, not confirmed client requirements. It extends PROJECT_SPEC.md. The human's current implementation request authorizes these shared application changes.

## Purpose and screens

Import, preserve, review and present activity data for internal staff and impact specialists. Professional SROI methodology and valuation remain outside this release.

| Page | Implemented behavior |
|---|---|
| Activities | Clickable rows, search, status filter, organization, period, file/record counts and update date |
| Overview | Active/confirmed scope switch, category counts, review progress, field coverage, attendance/person-hour summaries and two charts |
| Data | Category tabs, editable cells, detail drawer, configurable columns, search, filter, sort, table/grouped views and 50-row pages |
| Evidence | Original uploads/downloads, media previews, record links, human descriptions, raw Excel values and manual column mapping |
| Review | Pending, missing-field, duplicate, conflict, media-extraction and missing-evidence queues; file issues in Evidence |
| Report | Confirmed four-category records, summaries, charts, calculations, evidence/source names, limitations, HTML download and browser printing |

Data actions: confirm, return to review, edit selected, exclude, restore through return to review, and delete with confirmation. Select page selects only the current filtered page. Changing search/filter/page clears selection. Excluded records remain stored and are omitted from summaries and reports.

Grouped summaries describe the current page. Groups close when their last pending record is confirmed. Returning records to review opens their group. Confirmed groups can still be manually expanded.

## Data meanings

- One workspace is an analysis scope. A workbook may contain several source activities. Filenames and workspace titles never filter source rows.
- Activity metadata adds `organization_name` and free-text `reporting_period`.
- Attendance measures belong to Outputs. Person-hours belong to Inputs. Stakeholder copies do not own attendance totals.
- Attendances are not unique people. Record counts are not session counts. Resource quantities with different units are not summed.
- Overview defaults to all active records, including pending review, with a confirmed-only option. Reports always include only confirmed records in the four report categories.
- Missing values remain null; genuine zero stays zero.
- `field_coverage` = populated suggested fields / suggested fields across active records. Rules in `workspace.py` are provisional presentation hints, not client-required completeness or evidence quality.
- Duplicate hints compare category, all fields including notes, source activity and source date. They never merge records. Keep as a separate record dismisses that record's hint; editing clears that decision.
- Editing personnel count/hours recalculates person-hours if both factors are present. Missing factors produce null. Imported reported totals remain available in original source values.
- Impact confirmation requires linked evidence or an explicit evidence reference. Confirmation records local human acceptance; it does not establish causal impact.

## Sources and mapping

Automatic Excel parsing keeps the existing supported layouts. Imported records add `source.original_values`, containing original cell values by zero-based column index. Original uploads are retained. Unsupported sheets and unmapped columns remain inspectable through raw preview.

Manual mapping requires explicit worksheet, selected row numbers, category and field-to-column mapping. Users exclude headers and totals. It does not infer merged-cell inheritance, units or activity associations. Invalid batches fail atomically. A source row cannot be mapped twice into the same category while its record exists, including an excluded record.

Raw preview supports `.xlsx`. Legacy `.xls` remains unsupported. CSV/PDF/DOCX/TXT are saved as evidence without automatic extraction.

## Persistence and status

Startup upgrades SQLite additively:

- Activity columns: `organization_name`, `reporting_period`.
- `evidence_links`: record-to-file relationships validated to the same activity.
- `review_events`: creation/import, editing, confirmation, return, exclusion, evidence changes, deletion and keep-separate actions.
- `review_decisions`: per-record dismissed duplicate hints.

No authentication is introduced. History identifies the local workspace, not individual reviewers. Previous historical actions cannot be reconstructed. Editing a record or changing evidence links resets confirmation. Deletion retains originals and the deletion history event.

Record states: `pending_review`, `confirmed`, `excluded`. Missing/conflict/duplicate/evidence issues are separate hints. File states: `processing`, `needs_review`, `no_records` (Excel), `saved` (documents), `awaiting_adapter` (media), `error`.

## Integration

Public functions are unchanged:

```python
parse_excel(file_path, context) -> {"records": [...], "warnings": [...]}
extract_media(file_path, context) -> {"records": [...], "warnings": [...]}
render_report(activity, records) -> str
```

C owns actual media extraction. The workspace displays observation records as extracted descriptions requiring human review. No API key, live AI call or model configuration is added. Human descriptions use `source.kind = manual`. Real AI generation remains a C integration deliverable.

Additional B-owned JSON routes:

| Route | Contract |
|---|---|
| `POST /api/activities/{id}/batch-edit` | `record_ids`, `fields`; atomic validation and confirmation reset |
| `POST /api/activities/{id}/exclude` | `record_ids`; reversible exclusion |
| `POST /api/records/{id}/evidence` | `file_ids`; replaces links, checks ownership, resets confirmation |
| `POST /api/records/{id}/keep-separate` | `{}`; dismisses that record's duplicate hint |
| `GET /api/files/{id}/preview` | Raw `.xlsx` sheets, row numbers, values and mapped-row flags |
| `POST /api/files/{id}/map` | `sheet_name`, `category`, `row_numbers`, `mapping` |
| `GET /api/files/{id}/content` | Typed inline image/audio/video preview; other types rejected |

Existing upload, review, delete, report and export routes remain supported. Responses include the refreshed activity. Source objects allow 100,000 JSON characters for original cells. Fields remain scalar English snake_case keys, limited to 40 fields.

## Verification

Run `python -m unittest discover -s tests -v` and JS syntax checks. `tests/test_workspace.py` adds isolated workflow tests; `tests/workbook_fixture.py` generates a synthetic workbook without client data.

`tests/browser_server.py` starts a disposable database on port 8777. `tests/browser_workspace.cjs` accepts the bundled Node modules directory, browser executable and optional Python executable. Supplying Python starts and stops the fixture automatically. Browser tests cover pagination/visible selection, review, exclusion/restoration, editing, evidence, raw Excel mapping, reports and mobile layout. Screenshots live under ignored `.test-runs/`.

## Remaining decisions

Client interviews must confirm hierarchy, required fields, person/attendance definitions, aggregation periods, review responsibilities and formal report format. Automatic merging, professional impact assessment, authentication/cloud hosting, server-side PDF/Word generation and long-running AI jobs are not implemented. A/C extraction accuracy requires agreed client examples.
