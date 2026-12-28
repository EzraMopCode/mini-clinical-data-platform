#!/usr/bin/env python3
"""Count-only Query API for the Mini Clinical Data Platform.

Loads the 4 CSVs once into pseudonymised indexes, then answers counts
by diagnosis code, generic drug name, or lab threshold. Individual
records are never returned. Counts under 10 are refused (returned as
None with refused=True), which also blocks queries built to single out
one patient.

Run the HTTP API (Python standard library only):
    python3 src/query_api.py --data <folder-with-4-csvs> --port 8000
    GET /health
    GET /count?diagnosis=44054006
    GET /count?drug=metformin
    GET /count?lab=4548-4&above=5.7&unit=%25

Or use it as a library:
    from query_api import ClinicalStore
    store = ClinicalStore(data_dir)
    store.count_by_diagnosis("44054006")
"""
import argparse, json, os
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

from pipeline import MIN_COUNT, generic_drug, parse_date, pseudonym, read_csv


def _answer(patient_ids):
    """Count-only answer with the minimum-count privacy rule."""
    n = len(patient_ids)
    if n < MIN_COUNT:
        return {"count": None, "refused": True,
                "reason": f"count under {MIN_COUNT} refused"}
    return {"count": n, "refused": False}


class ClinicalStore:
    """Pseudonymised in-memory indexes. Original IDs/names never stored
    in any index value that can be returned; only pseudonyms are kept."""

    def __init__(self, data_dir):
        self.patients = {}                       # original Id -> pseudonym
        for _, row in read_csv(os.path.join(data_dir, "patients.csv")):
            pid = (row.get("Id") or "").strip()
            if pid and parse_date(row.get("BIRTHDATE") or ""):
                self.patients[pid] = pseudonym(pid)

        self.by_diagnosis = defaultdict(set)     # SNOMED code -> pseudonyms
        seen = set()
        for _, row in read_csv(os.path.join(data_dir, "conditions.csv")):
            key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
            if key in seen:
                continue
            seen.add(key)
            pseudo = self.patients.get((row.get("PATIENT") or "").strip())
            code = (row.get("CODE") or "").strip()
            if pseudo and code:
                self.by_diagnosis[code].add(pseudo)

        self.by_drug = defaultdict(set)          # generic name -> pseudonyms
        seen = set()
        for _, row in read_csv(os.path.join(data_dir, "medications.csv")):
            key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
            if key in seen:
                continue
            seen.add(key)
            pseudo = self.patients.get((row.get("PATIENT") or "").strip())
            drug = generic_drug(row.get("DESCRIPTION") or "")
            if pseudo and drug and parse_date(row.get("START") or ""):
                self.by_drug[drug].add(pseudo)

        # lab code -> list of (pseudonym, value, unit); HbA1c wrong units dropped
        self.labs = defaultdict(list)
        seen = set()
        for _, row in read_csv(os.path.join(data_dir, "observations.csv")):
            key = tuple(sorted((k, (v or "").strip()) for k, v in row.items()))
            if key in seen:
                continue
            seen.add(key)
            pseudo = self.patients.get((row.get("PATIENT") or "").strip())
            code = (row.get("CODE") or "").strip()
            if not pseudo or not code or not parse_date(row.get("DATE") or ""):
                continue
            try:
                value = float(row.get("VALUE") or "")
            except ValueError:
                continue
            unit = (row.get("UNITS") or "").strip()
            if code == "4548-4" and unit != "%":
                continue  # wrong-unit HbA1c: rejected, never converted
            self.labs[code].append((pseudo, value, unit))

    def count_by_diagnosis(self, code):
        return {"query": {"diagnosis": code},
                **_answer(self.by_diagnosis.get(code.strip(), set()))}

    def count_by_drug(self, name):
        drug = generic_drug(name)
        return {"query": {"drug": drug},
                **_answer(self.by_drug.get(drug, set()))}

    def count_by_lab(self, code, above=None, below=None, unit=None):
        people = set()
        for pseudo, value, row_unit in self.labs.get(code.strip(), []):
            if unit and row_unit != unit:
                continue
            if above is not None and not value > above:
                continue
            if below is not None and not value < below:
                continue
            people.add(pseudo)
        return {"query": {"lab": code, "above": above, "below": below,
                          "unit": unit},
                **_answer(people)}


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            if parsed.path == "/health":
                body, status = {"status": "ok", "patients": len(store.patients)}, 200
            elif parsed.path == "/count" and "diagnosis" in q:
                body, status = store.count_by_diagnosis(q["diagnosis"]), 200
            elif parsed.path == "/count" and "drug" in q:
                body, status = store.count_by_drug(q["drug"]), 200
            elif parsed.path == "/count" and "lab" in q:
                try:
                    above = float(q["above"]) if "above" in q else None
                    below = float(q["below"]) if "below" in q else None
                except ValueError:
                    body, status = {"error": "above/below must be numbers"}, 400
                else:
                    body = store.count_by_lab(q["lab"], above, below, q.get("unit"))
                    status = 200
            else:
                body, status = {"error": "use /health or /count?diagnosis=|drug=|lab="}, 404
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass
    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="folder with the 4 CSV files")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    store = ClinicalStore(args.data)
    print(f"Loaded {len(store.patients)} patients. "
          f"Count API on http://localhost:{args.port}  (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", args.port), make_handler(store)).serve_forever()


if __name__ == "__main__":
    main()
