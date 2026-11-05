# Change report: questionnaire processing for impact reporting

Branch `sonia`, not committed yet. All 30 automated tests pass (`python3 -m unittest discover -s tests`). The tests use synthetic data only and call no paid service. The full rules are in PROJECT_SPEC §5–§12.

## What changed

### 1. Calculation fixes

| Problem | Fix |
|---|---|
| Multiple choice: options chosen by one respondent were summed into `其他` as selections | `其他` now counts **respondents** who chose at least one rare option. Each percentage is respondents choosing the option ÷ respondents who answered (n). The text states that totals can exceed 100 %. No single percentage can exceed 100 %. |
| Questions were treated as multiple choice when ≥ 30 % of answers contained commas | Removed. A question is proposed as multiple choice only when its header says `複選`/`multiple`. Otherwise the user chooses the type in Questionnaire setup. |
| Report summary added the duration of one session once per participant group (2 h students + 2 h teachers = 4 h) | Records with the same activity name and date **and** the same duration count once (labelled "counted once"). The same activity and date with different durations, or with no date, are left out of the total and flagged with ⚠ instead of guessed. |

The rating calculation (distribution and positive share) is unchanged. The positive options now come from the user's confirmation.

### 2. Provenance for open-ended answers

Every answer to a text question is kept in the observation record's `source.responses`: anonymous respondent ID (`R001…`), sheet row, column, cell (e.g. `G5`) and the exact text. The record also keeps the question text, file name and sheet. `content_description` shows the answers as readable lines (cut at 10,000 characters; the full list stays in the source). Names, accounts and other identity columns are used only to drop repeated responses and are never stored. The uploaded workbook is only read (the test checks its hash before and after import).

### 3. Upload choice and Questionnaire setup screen

- The Excel upload dialog asks for the file type: *Activity workbook (detect automatically)* or *Questionnaire responses*. A questionnaire no longer needs a timestamp column or a known rating scale.
- A questionnaire upload, or a normal upload where a sheet looks like a questionnaire, creates **no records**. The file gets the status *Questionnaire setup needed*. The setup screen opens right after the upload and is also on the Evidence tab.
- The screen shows each column's suggested type (Rating, Single choice, Multiple choice, Text, Metadata, Excluded), the reason for the suggestion, and answer counts and samples (hidden for identity columns). The user can change every type.
- Rating questions require the user to order the options (best first), tick the positive options and tick "I confirm this order and the positive options". The server rejects an import without that confirmation.
- Identity columns can only be Metadata or Excluded. A worksheet cannot be imported twice.

### 4. Inferences and suggestions kept apart from facts

- Keyword rules no longer create impact records. Stated intention (`接下來/想做什麼/打算`) and "found something new" (`好奇/沒注意到`) become a **suggestion** (`source.suggestion`) on the observation that holds the facts. They appear in the new **Suggestions** review queue.
- Values the importer derives are listed in `source.inferred` with an explanation, and they appear in the new **Inferred values** review queue:
  - survey date from the most common submission date;
  - activity name from 「…」 in a header;
  - speakers, their personnel count and stage taken from rating headers;
  - Excel activity names filled down from the row above;
  - lecturer names taken from a name list.
- The report summary labels inferred numbers: distinct people counted from name lists, and series that group several activity names (Day 1 … Day N).

### 5. AI impact module (standalone, not connected)

`adapters/ai_impact.py` is still not wired into the server or UI, and it is still not called in tests. The payload now holds original evidence only:
- each confirmed record is marked `basis: fact` or `basis: inferred`;
- AI-generated records, observations (open answers, comments), stakeholder and input titles (which can contain names) and person keys are left out;
- e-mail addresses and phone numbers are masked.

Drafts store the AI conclusion separately from the evidence (`source.generated = "ai_conclusion"`, the cited record IDs and their basis).

## Files

| File | Change |
|---|---|
| `adapters/survey.py` (new) | Header detection, type proposals, configuration validation, aggregation, provenance, inferences, suggestions |
| `adapters/a_excel_report.py` | Survey sheets left for setup (`survey_sheets`); inference labels; session-hour rule in the report summary. The parsing of the three Excel layouts is unchanged |
| `server.py` | `file_type` on upload, status `needs_setup`, `GET`/`POST /api/files/{id}/survey` |
| `workspace.py` | Review hints `inferred` and `suggestion` |
| `static/workspace.js`, `static/workspace.css` | File-type choice, Questionnaire setup screen, new review queues and status badge |
| `adapters/ai_impact.py` | Evidence payload rules described above |
| `tests/test_survey.py` (new), `tests/test_app.py` | 13 new tests; one existing test replaced (survey sheets now wait for setup) and one updated (inference labels) |
| `PROJECT_SPEC.md`, guides, `AI_IMPACT_PROPOSAL.md` | Updated |

## Behaviour changes to know about

- Questionnaire sheets in a normal Excel upload are **no longer imported automatically**. Re-upload such files, or open Questionnaire setup on files already uploaded.
- Rating impact titles now read `評分結果 - …` (was `課程收穫 - …`), because a rating question is not always about learning gain.
- Records imported by the earlier version are not changed or migrated.

## Not supported yet

- CSV questionnaires (Google Forms CSV export); only `.xlsx` is parsed. Legacy `.xls` is not parsed.
- Saving a questionnaire configuration for reuse; each import is configured again.
- Re-importing a sheet without first deleting its records; reprocessing a file.
- Choosing the header row by hand (the first row with two or more text cells is used).
- Grid questions with several rating rows are handled column by column only.
- Turning a suggestion into an impact record with one click; the reviewer creates it manually.
- Statistical tests, pre/post comparison, follow-up surveys, monetary valuation or SROI ratios.
- Live AI drafting in the app (the module is standalone and needs a team decision).
- The Questionnaire setup screen has no automated browser test; it was checked through the API and a JavaScript syntax check only.
