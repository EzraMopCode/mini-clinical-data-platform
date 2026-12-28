#!/usr/bin/env python3
"""Query API tests, including the single-out-one-patient attack.
Run: python3 tests/test_query_api.py"""
import csv, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from query_api import ClinicalStore

def write(folder, name, header, rows):
    with open(os.path.join(folder, name), "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

def main():
    folder = tempfile.mkdtemp()
    patients, conditions, meds, obs = [], [], [], []
    for i in range(1, 13):  # 12 diabetic patients on metformin, HbA1c 7.0%
        pid = f"patient-{i}"
        patients.append([pid, "1980-01-01", "Secret Name"])
        conditions.append([pid, "44054006", "Diabetes", "2019-01-01", ""])
        meds.append([pid, "2020-01-01T00:00:00Z", "", "860975",
                     "24 HR Metformin hydrochloride 500 MG Oral Tablet"])
        obs.append([pid, "2020-06-01T00:00:00Z", "4548-4", "HbA1c", "7.0", "%"])
    # one rare diagnosis: a query for it must be refused, not answered "1"
    conditions.append(["patient-1", "999999", "Rare thing", "2019-01-01", ""])
    write(folder, "patients.csv", ["Id", "BIRTHDATE", "FIRST"], patients)
    write(folder, "conditions.csv", ["PATIENT", "CODE", "DESCRIPTION", "START", "STOP"], conditions)
    write(folder, "medications.csv", ["PATIENT", "START", "STOP", "CODE", "DESCRIPTION"], meds)
    write(folder, "observations.csv", ["PATIENT", "DATE", "CODE", "DESCRIPTION", "VALUE", "UNITS"], obs)

    store = ClinicalStore(folder)
    checks = [
        ("diagnosis count 12", store.count_by_diagnosis("44054006")["count"] == 12),
        ("drug count 12 (24 HR prefix handled)", store.count_by_drug("metformin")["count"] == 12),
        ("lab count 12", store.count_by_lab("4548-4", above=5.7, unit="%")["count"] == 12),
        ("rare diagnosis refused", store.count_by_diagnosis("999999")["refused"] is True),
        ("rare count hidden", store.count_by_diagnosis("999999")["count"] is None),
        ("no identifiers returned", "Secret" not in str(store.count_by_drug("metformin"))),
    ]
    failed = [n for n, ok in checks if not ok]
    for name, ok in checks:
        print(("PASS " if ok else "FAIL ") + name)
    shutil.rmtree(folder)
    print("ALL PASS" if not failed else f"FAILED: {failed}")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
