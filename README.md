# Mini Clinical Data Platform (Dumroo Hackathon, Problem 3)

Turns raw synthetic patient CSVs into a pseudonymised dataset and answers:
how many patients aged 18+ at their first metformin date, with type 2 diabetes,
had at least one HbA1c above 5.7% on a later day?

**Answer: 66** (unchanged after date shifting).

## Run

```bash
python src/pipeline.py --data <folder-with-4-csvs> --out output

python src/pipeline.py --data "C:\Users\Baba\Downloads\coherent-clinical-data-csv\coherent-clinical-data-csv" --out output

```

Needs Python 3 only. Writes:
- `output/result.json`: count and row statistics
- `output/audit.json`: rejected rows with reasons
- `output/clean.db`: pseudonymised, date-shifted dataset

## Query API (counts only)

```bash
python src/query_api.py --data <folder-with-4-csvs> --port 8000
# GET /count?diagnosis=44054006
# GET /count?drug=metformin
# GET /count?lab=4548-4&above=5.7&unit=%
```

Individual records are never returned and counts under 10 are refused.
Counts on the real data: diabetes 382, metformin 215, HbA1c > 5.7% 1,400.

## Tests

```bash
python tests/test_bad_inputs.py
python tests/test_query_api.py
```

Covers wrong HbA1c unit, impossible date, unknown patient, duplicate row,
identifiers in output and a rare-diagnosis query.

## Rules and results

- Rejected rows are logged with file, row number and reason.
- Calendar dates are used as written (YYYY-MM-DD).
- Exact duplicates are removed: 1,249 rows, all in observations.
- Records for unknown patients and unreadable key dates are rejected.
- HbA1c must be in `%`; other units are rejected, not converted.
- Drug names in `clean.db` are reduced to the ingredient name.

## Privacy

Names, addresses and ID numbers are not copied to `clean.db`. Patient IDs are
replaced with HMAC-based IDs using a random key in `output/.secret` (stable while
that file is kept). Each patient's dates are shifted back 1 to 180 days,
the same across all files. `clean.db` is pseudonymised, not guaranteed anonymous,
so researchers should use the query API rather than the file.

## Combined queries (not implemented)

Subtracting two large counts can reveal one person. I would allow only approved
filters, refuse results that differ from earlier ones by fewer than 10 patients,
round counts, and log and limit queries.

## Limits

- Unit checks cover HbA1c only; other labs are not normalised.
- Not every field is checked for blank or impossible values.
- The query API reads the raw CSVs, not `clean.db`.
- Built for this data size, not hospital scale.

## AI log

Used Muse to compare the problems, draft the pipeline, query API, tests and docs,
and Claude to review the pipeline and write `src/export.py` (clean dataset and date
shifting). Mistakes caught: the first drug parser read "24 HR Metformin" as "24",
now fixed with a test; an early data download was truncated and re-downloaded;
Claude's first scripts did not fit this project and were not used.
