# Proposal: AI-drafted impact statements (OpenAI gpt-4o-mini)

Status: **proposal for team review**. The code runs on its own and is not connected to the server or UI yet.

## Why

The client's SROI slides end with 1–3 impact statements (a heading and a short explanation) that rest on evidence. Our importers already turn Excel and surveys into confirmed Stakeholders, Inputs, Outputs and survey-based Impact records. Writing the final statements is still manual. This proposal lets an LLM draft them from the confirmed records. A person always reviews and confirms the drafts.

## Decisions needed from the team

1. **Allow an external AI call.** README and PROJECT_SPEC currently say the demo needs no API key and no internet, and §12 lists AI as an open decision. With this proposal, AI is **optional**: without `OPENAI_API_KEY` nothing is sent and the app works offline as before.
2. **Data that may leave the machine.** The draft sends confirmed record fields and column summaries only, for example "96.7% positive (n=92)" or "531 person-hours". Each record is marked `basis: fact` or `basis: inferred`. It never sends AI-generated records, raw Excel rows, file contents, observations (open answers, comments), stakeholder or input titles (they can contain names) or person keys, and it masks e-mail addresses and phone numbers. We need the client (富邦) to agree before we use real data.
3. **Owner.** The new file is an adapter (`adapters/ai_impact.py`). Wiring it in needs B (route and UI). Decide who owns the adapter.
4. **API key handling.** We all share the Linux user `genai08`, so anyone can read a key placed in a shared shell profile. Export it per session, or use a project key with a spending limit. Never commit a key or paste it into an AI chat.

## How it works

```text
confirmed records of one activity
  → build_evidence(): original evidence only — fields, basis (fact/inferred), column summaries; no AI records, observations, names
  → OpenAI Chat Completions, model gpt-4o-mini, JSON schema output (strict)
  → checks: cited record IDs must exist; numbers not found in the evidence are flagged
  → impact records, review_status pending_review, source.kind "ai", evidence_reference = cited record IDs
```

The prompt (`SYSTEM_PROMPT`) asks for Traditional Chinese, 1–3 claims, and only facts and numbers present in the input. It tells the model that survey intentions must not be described as behaviour change, and it gives the client's own impact statements as style examples.

### Safeguards in code

| Risk | Handling |
|---|---|
| Invented numbers | Every number in the explanation is compared with the evidence; mismatches become a warning |
| Claims without evidence | Claims that cite no record from the activity are dropped with a warning |
| Bad or partial output | Strict JSON schema; refusal, truncation (`finish_reason: length`), HTTP and network errors raise `AIDraftError` with a readable message; nothing is saved |
| Unreviewed AI text in the report | Drafts are created `pending_review` and labelled `source.kind = "ai"`; the report shows confirmed records only |
| Cost or privacy surprise | No key means no call; no confirmed records means no call |

## Cost

Our largest real workspace (58 records) produces about 16,000 characters of prompt. That is roughly 10,000 tokens in and fewer than 1,000 tokens out per draft. At gpt-4o-mini list prices (check the current OpenAI pricing page), one draft costs a fraction of a US cent.

## Try it

```sh
export OPENAI_API_KEY=...          # your own session only
python3 -m adapters.ai_impact act_xxxxxxxx    # prints drafts as JSON; writes nothing
```

Optional: set `OPENAI_MODEL` to try another model without changing code.

Tests mock the API and need neither a key nor the network:

```sh
python3 -m unittest tests.test_ai_impact -v
```

## Proposed integration (after approval)

1. **B:** add `POST /api/activities/{id}/draft-impact`. It calls `draft_impact(activity, activity["records"])` and inserts the returned records like an adapter import. It returns the refreshed activity, plus warnings.
2. **B:** add a "Draft impact with AI" button on the Impact tab, shown only when the server has a key. Show a review hint for `source.kind = "ai"` (`workspace.py` already flags image, audio and video sources).
3. **All:** update PROJECT_SPEC (§1 scope, §7 adapter contract, §12 open decisions) in the same change.
4. **Quality check before real use:** run the drafts on the 臺史博 and 金馬 workspaces and compare them with the client's slides. Did every claim cite real records? Were any numbers wrong? Was the tone acceptable?

## Files in this proposal

| File | Content |
|---|---|
| `adapters/ai_impact.py` | `build_evidence`, `draft_impact`, command-line preview |
| `tests/test_ai_impact.py` | 4 tests with a mocked API: payload contents, draft shape, invented-number warning, errors |
