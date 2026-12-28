# Mini Clinical Data Platform — Dumroo Hackathon Problem 3

Pipeline that turns raw synthetic patient CSVs into a clean, private,
queryable dataset and answers the research question:

> How many patients aged 18+ when they started metformin, with type 2
> diabetes, had at least one HbA1c above 5.7% after their first
> metformin date?

## Run (one command)

```bash
python3 src/pipeline.py --data <folder-with-4-csvs> --out output
```

No dependencies beyond Python 3. The data folder is an option; no patient
IDs or answers are hard-coded, so it runs on another folder with the same
layout. Output: `output/result.json` (count + stats) and
`output/audit.json` (every rejected/removed row with reason).

## Query API (counts only)

```bash
python3 src/query_api.py --data <folder-with-4-csvs> --port 8000
# GET /count?diagnosis=44054006
# GET /count?drug=metformin
# GET /count?lab=4548-4&above=5.7&unit=%
```

Counts patients by diagnosis code, generic drug name, or lab threshold.
Individual records are never returned and counts under 10 are refused.
Real-data checks: diabetes 382, metformin 215, HbA1c > 5.7% 1,400.

## Bad-input tests

```bash
python3 tests/test_bad_inputs.py
python3 tests/test_query_api.py
```

Attacks: HbA1c in wrong unit (mmol/mol), impossible date (2020-02-30),
record for unknown patient, exact duplicate row, and a rare-diagnosis
query that would single out one patient. Each is rejected, removed, or
refused and recorded where applicable; none changes the count.

## Design rules

- **Ingestion:** nothing is silently dropped. Every rejected or removed
  row is recorded with file, row number, and reason (no identifiers).
- **Normalization:** one date format (calendar date as written,
  YYYY-MM-DD); generic drug names (first word, lowercased, so
  "Metformin hydrochloride 500 MG" → `metformin`); one unit per lab —
  HbA1c must be `%`, other units are rejected rather than converted,
  because a silent conversion error is worse than a recorded rejection.
- **Duplicates:** exact duplicate rows removed once, recorded.
- **Blank/bad values:** blank codes, unparseable dates/values rejected.
- **Referential check:** records for unknown patients rejected.
- **Privacy:** names, addresses, and all ID numbers never reach output.
  Patient Id → stable pseudonym `P-<12 hex>` (salted SHA-256), so the
  same patient links across files but cannot be reversed from output.
- **Query safety:** counts only, never individual records. Counts under
  10 are refused. For differencing attacks (several queries that together
  isolate one person): a production version would add query auditing,
  rate limits, fixed query templates instead of free-form filters, and
  noise/rounding on small cohorts; here the minimum-count rule plus
  template-only queries is the first line of defence.

## Limits / left out

- In-memory, single pass; fine for ~2M rows, not for hospital scale.
- Only HbA1c unit rule is enforced; other labs pass through counted.
- Salt is a demo constant; production would use a secret from the
  environment and per-project pseudonyms.
- No date shifting (optional bonus) yet.

## AI log

Built with AI assistance (Muse) during the hackathon: comparing the
three problem statements, scaffolding pipeline/query API/tests, and
drafting documentation. What it got wrong: the first generic-drug parser
took the first word, so "24 HR Metformin..." became "24" and metformin
patients were missed; checking real drug names exposed it and the parser
now strips leading dose/form tokens, with a regression test. An early
data download was truncated (15 MB of ~45 MB), was re-downloaded and
size-checked, and the answer 66 was accepted only after a second
independent script agreed (diabetes 382, metformin 215, qualifying 66).
Rejected: converting wrong-unit HbA1c values, and any output containing
individual records. Full one-page design/limits/AI log:
`Design_Limits_AI_Log.pdf`.
