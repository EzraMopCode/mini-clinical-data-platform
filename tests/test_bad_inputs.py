#!/usr/bin/env python3
"""Bad-input tests: break our own pipeline on purpose (Problem 3 requirement).
Run: python3 tests/test_bad_inputs.py
Creates a tiny synthetic dataset with 4 attacks and checks the response.
"""

import csv, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from pipeline import run

def write(folder, name, header, rows):
    with open(os.path.join(folder, name), "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

def main():
    folder = tempfile.mkdtemp()
    out = tempfile.mkdtemp()
    # 12 good adult diabetic patients on metformin with high HbA1c after start
    patients, conditions, meds, obs = [], [], [], []
    for i in range(1, 13):
        pid = f"patient-{i}"
        patients.append([pid, "1980-01-01", "Secret Name", "Secret Street"])
        conditions.append([pid, "44054006", "Diabetes", "2019-01-01", ""])
        meds.append([pid, "2020-01-01T00:00:00Z", "", "860975",
                     "Metformin hydrochloride 500 MG Oral Tablet"])
        obs.append([pid, "2020-06-01T00:00:00Z", "4548-4", "HbA1c", "7.0", "%"])
    # ATTACK 1: HbA1c in wrong unit (mmol/mol) - must be rejected, not counted
    obs.append(["patient-1", "2020-07-01T00:00:00Z", "4548-4", "HbA1c", "53", "mmol/mol"])
    # ATTACK 2: impossible date - must be rejected
    obs.append(["patient-2", "2020-02-30T00:00:00Z", "4548-4", "HbA1c", "9.0", "%"])
    # ATTACK 3: record for unknown patient - must be rejected
    obs.append(["ghost-patient", "2020-06-01T00:00:00Z", "4548-4", "HbA1c", "9.0", "%"])
    conditions.append(["ghost-patient", "44054006", "Diabetes", "2019-01-01", ""])
    # ATTACK 4: exact duplicate row - removed once, recorded
    obs.append(obs[0][:])

    write(folder, "patients.csv", ["Id", "BIRTHDATE", "FIRST", "ADDRESS"], patients)
    write(folder, "conditions.csv", ["PATIENT", "CODE", "DESCRIPTION", "START", "STOP"], conditions)
    write(folder, "medications.csv", ["PATIENT", "START", "STOP", "CODE", "DESCRIPTION"], meds)
    write(folder, "observations.csv", ["PATIENT", "DATE", "CODE", "DESCRIPTION", "VALUE", "UNITS"], obs)

    result = run(folder, out)
    audit = result["audit_summary"]
    checks = [
        ("count is 12 good patients", result["count"] == 12),
        ("wrong unit rejected", audit.get("observations.csv:hba1c_wrong_unit") == 1),
        ("impossible date rejected", audit.get("observations.csv:bad_date") == 1),
        ("unknown patient rejected", audit.get("observations.csv:unknown_patient") == 1),
        ("duplicate removed", audit.get("observations.csv:duplicate_row") == 1),
        ("no identifiers in result", "Secret" not in str(result)),
    ]
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(("PASS " if ok else "FAIL ") + name)
    shutil.rmtree(folder); shutil.rmtree(out)
    print("ALL PASS" if not failed else f"FAILED: {failed}")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
