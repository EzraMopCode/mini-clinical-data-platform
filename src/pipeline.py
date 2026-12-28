#!/usr/bin/env python3
"""Mini Clinical Data Platform pipeline (Dumroo Hackathon Problem 3).

One command:
    python3 src/pipeline.py --data <folder-with-4-csvs> --out <output-folder>

Rules (explained in README):
- Ingestion: every rejected/removed row is recorded with a reason.
- Normalization: dates -> YYYY-MM-DD (calendar date as written),
  drug names -> generic lowercase name before any bracket/dose text,
  HbA1c unit must be % (other units rejected, recorded).
- Duplicates: exact duplicate rows removed, recorded.
- Blank required fields: row rejected, recorded.
- Unknown patient: row rejected, recorded.
- Privacy: names/addresses/IDs never written to output; patient Id is
  replaced by a stable pseudonym (salted SHA-256, first 12 hex chars).
- Query: counts only; counts under 10 are refused.
"""
import argparse, csv, hashlib, json, os, re, sys
from collections import Counter
from datetime import date

DIABETES_CODE = "44054006"      # SNOMED type 2 diabetes, shown as "Diabetes"
HBA1C_CODE = "4548-4"           # LOINC HbA1c, %
MIN_COUNT = 10
SALT = "dumroo-clinical-v1"     # demo salt; production: secret from env

def pseudonym(patient_id: str) -> str:
    return "P-" + hashlib.sha256((SALT + patient_id).encode()).hexdigest()[:12]

def parse_date(value: str):
    """Calendar date as written. Accepts YYYY-MM-DD and ISO timestamps."""
    if not value:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", value.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None

def generic_drug(description: str) -> str:
    """'24 HR Metformin hydrochloride 500 MG...' -> 'metformin'.
    Strip leading dose/form tokens (numbers, HR, ER...) then take first word."""
    words = [w for w in re.split(r"[^a-z0-9]+", (description or "").strip().lower()) if w]
    skip = {"hr", "er", "xr", "sr", "24", "12"}
    for w in words:
        if w in skip or w.isdigit():
            continue
        return w
    return ""

def age_years(born: date, on: date) -> int:
    years = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    return years

class Audit:
    def __init__(self):
        self.rejected = []          # {file, reason, row_number} - no identifiers
        self.counts = Counter()
    def reject(self, file, reason, row_number):
        self.rejected.append({"file": file, "reason": reason, "row": row_number})
        self.counts[f"{file}:{reason}"] += 1

def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        yield from enumerate(csv.DictReader(f), start=2)  # row 1 = header

def run(data_dir: str, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    audit = Audit()
    stats = {}

    # --- patients: keep only pseudonym + birth date ---
    patients = {}   # original Id -> (pseudonym, birthdate)  [Id never output]
    seen = set()
    total = 0
    for row_no, row in read_csv(os.path.join(data_dir, "patients.csv")):
        total += 1
        key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
        if key in seen:
            audit.reject("patients.csv", "duplicate_row", row_no); continue
        seen.add(key)
        pid = (row.get("Id") or "").strip()
        born = parse_date(row.get("BIRTHDATE") or "")
        if not pid:
            audit.reject("patients.csv", "blank_patient_id", row_no); continue
        if born is None:
            audit.reject("patients.csv", "bad_birthdate", row_no); continue
        patients[pid] = (pseudonym(pid), born)
    stats["patients"] = {"rows": total, "kept": len(patients)}

    # --- conditions: diabetes flag per patient ---
    diabetes = set()
    seen = set(); total = kept = 0
    for row_no, row in read_csv(os.path.join(data_dir, "conditions.csv")):
        total += 1
        key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
        if key in seen:
            audit.reject("conditions.csv", "duplicate_row", row_no); continue
        seen.add(key)
        pid = (row.get("PATIENT") or "").strip()
        if pid not in patients:
            audit.reject("conditions.csv", "unknown_patient", row_no); continue
        if not (row.get("CODE") or "").strip():
            audit.reject("conditions.csv", "blank_code", row_no); continue
        kept += 1
        if (row.get("CODE") or "").strip() == DIABETES_CODE:
            diabetes.add(pid)
    stats["conditions"] = {"rows": total, "kept": kept}

    # --- medications: first metformin date per patient ---
    first_metformin = {}
    seen = set(); total = kept = 0
    for row_no, row in read_csv(os.path.join(data_dir, "medications.csv")):
        total += 1
        key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
        if key in seen:
            audit.reject("medications.csv", "duplicate_row", row_no); continue
        seen.add(key)
        pid = (row.get("PATIENT") or "").strip()
        if pid not in patients:
            audit.reject("medications.csv", "unknown_patient", row_no); continue
        start = parse_date(row.get("START") or "")
        if start is None:
            audit.reject("medications.csv", "bad_start_date", row_no); continue
        kept += 1
        if generic_drug(row.get("DESCRIPTION") or "") == "metformin":
            if pid not in first_metformin or start < first_metformin[pid]:
                first_metformin[pid] = start
    stats["medications"] = {"rows": total, "kept": kept}

    # --- observations: HbA1c above 5.7 after first metformin ---
    qualifying = set()
    seen = set(); total = kept = 0
    for row_no, row in read_csv(os.path.join(data_dir, "observations.csv")):
        total += 1
        key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
        if key in seen:
            audit.reject("observations.csv", "duplicate_row", row_no); continue
        seen.add(key)
        pid = (row.get("PATIENT") or "").strip()
        if pid not in patients:
            audit.reject("observations.csv", "unknown_patient", row_no); continue
        if (row.get("CODE") or "").strip() != HBA1C_CODE:
            kept += 1; continue
        if (row.get("UNITS") or "").strip() != "%":
            audit.reject("observations.csv", "hba1c_wrong_unit", row_no); continue
        when = parse_date(row.get("DATE") or "")
        if when is None:
            audit.reject("observations.csv", "bad_date", row_no); continue
        try:
            value = float(row.get("VALUE") or "")
        except ValueError:
            audit.reject("observations.csv", "bad_value", row_no); continue
        kept += 1
        start = first_metformin.get(pid)
        if start and when > start and value > 5.7:
            qualifying.add(pid)
    stats["observations"] = {"rows": total, "kept": kept}

    # --- research question ---
    answer_ids = []
    for pid in qualifying:
        if pid not in diabetes:
            continue
        born = patients[pid][1]
        if age_years(born, first_metformin[pid]) >= 18:
            answer_ids.append(patients[pid][0])   # pseudonym only
    count = len(answer_ids)

    result = {
        "question": ("Patients aged 18+ at first metformin, with type 2 diabetes, "
                     "with HbA1c > 5.7% on a later day than first metformin"),
        "count": count if count >= MIN_COUNT else None,
        "refused_small_count": count < MIN_COUNT,
        "min_count_rule": MIN_COUNT,
        "stats": stats,
        "audit_summary": dict(sorted(audit.counts.items())),
    }
    with open(os.path.join(out_dir, "result.json"), "w") as f:
        json.dump(result, f, indent=2)
    with open(os.path.join(out_dir, "audit.json"), "w") as f:
        json.dump({"rejected_rows": audit.rejected,
                   "summary": dict(sorted(audit.counts.items()))}, f, indent=2)
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="folder with the 4 CSV files")
    ap.add_argument("--out", default="output")
    args = ap.parse_args()
    result = run(args.data, args.out)
    print(json.dumps(result, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
