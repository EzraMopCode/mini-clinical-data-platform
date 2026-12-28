import hashlib, hmac, json, os, re, secrets, sqlite3
from datetime import timedelta
from pipeline import read_csv, parse_date

def get_secret(out):
    path = os.path.join(out, ".secret")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().encode()

def generic(text):
    text = re.sub(r"\[.*?\]", "", (text or "").lower())
    text = re.sub(r"^\d+ (hr|day|ml|actuat) ", "", text)
    return " / ".join(re.split(r"\d", p)[0].strip() for p in text.split(" / "))

def export(data, out):
    secret = get_secret(out)
    with open(os.path.join(out, "audit.json")) as f:
        bad = {(r["file"], r["row"]) for r in json.load(f)["rejected_rows"]}
    ids, blank = {}, 0

    def rows(name):
        for n, r in read_csv(os.path.join(data, name)):
            if (name, n) not in bad:
                yield r

    def move(value, delta):
        d = parse_date(value or "")
        return (d + delta).isoformat() if d else None

    db = sqlite3.connect(os.path.join(out, "clean.db"))
    for t, cols in [("patients", "id, birthdate, deathdate, gender"),
                    ("conditions", "patient, start, stop, code, description"),
                    ("medications", "patient, start, stop, code, generic"),
                    ("observations", "patient, date, code, value, units")]:
        db.execute(f"drop table if exists {t}")
        db.execute(f"create table {t} ({cols})")

    for r in rows("patients.csv"):
        pid = r["Id"].strip()
        h = hmac.new(secret, pid.encode(), hashlib.sha256).hexdigest()
        ids[pid] = ("P-" + h[:16], timedelta(days=-(int(h[16:24], 16) % 180 + 1)))
        new, delta = ids[pid]
        db.execute("insert into patients values (?,?,?,?)",
                   (new, move(r["BIRTHDATE"], delta), move(r.get("DEATHDATE"), delta), r.get("GENDER")))

    for t in ["conditions", "medications", "observations"]:
        for r in rows(t + ".csv"):
            who = ids.get(r["PATIENT"].strip())
            if not who:
                continue
            new, delta = who
            if t == "observations":
                if not (r.get("VALUE") or "").strip():
                    blank += 1
                    continue
                v = (new, move(r["DATE"], delta), r["CODE"], r["VALUE"], r.get("UNITS"))
            else:
                last = r.get("DESCRIPTION") if t == "conditions" else generic(r.get("DESCRIPTION"))
                v = (new, move(r["START"], delta), move(r.get("STOP"), delta), r["CODE"], last)
            db.execute(f"insert into {t} values (?,?,?,?,?)", v)
    db.commit()

    count = db.execute("""
      with m as (select patient, min(start) d from medications
                 where generic like '%metformin%' group by patient)
      select count(*) from m join patients p on p.id = m.patient
      where date(p.birthdate, '+18 years') <= m.d
        and exists (select 1 from conditions c where c.patient = m.patient and c.code = '44054006')
        and exists (select 1 from observations o where o.patient = m.patient and o.code = '4548-4'
                    and o.date > m.d and cast(o.value as real) > 5.7)""").fetchone()[0]
    db.close()
    print("Blank observation values removed:", blank)
    print("Count after date shifting:", count if count >= 10 else "refused (under 10)")
