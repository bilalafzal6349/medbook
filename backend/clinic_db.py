"""Clinic schedule (PostgreSQL in deployment, SQLite for tests and the laptop demo): departments, doctors, weekly duty hours and appointments.

Free slots are not stored. They are computed from each doctor's duty hours minus the
appointments already booked, so the bot can never offer a slot that does not exist and
two patients can never get the same slot (UNIQUE index on doctor + date + time).

    python clinic_db.py --reset      # rebuild the demo database with seed bookings
"""
import argparse
import os
import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "data_gen"))
from lexicons import DOCTORS  # noqa: E402

from db import INTEGRITY_ERRORS, Database  # noqa: E402
import directory  # noqa: E402
from directory import MAIN_HOSPITAL_ID  # noqa: E402

DB_PATH = Path(os.environ.get("MEDBOOK_DB", HERE / "data" / "clinic.db"))
PKT = timezone(timedelta(hours=5))   # Pakistan has no daylight saving
SLOT_MIN = 20
BOOKING_WINDOW_DAYS = 60

DEPARTMENTS = {
    # key: (English name, Roman Urdu name, Urdu name, fee in PKR)
    "general_physician": ("General Physician", "General Physician (aam doctor)", "جنرل فزیشن", 1500),
    "cardiology": ("Cardiology", "Cardiology (dil ke mahir)", "امراض قلب", 3000),
    "dermatology": ("Dermatology", "Dermatology (jild ke mahir)", "جلد کے ماہر", 2500),
    "ent": ("ENT", "ENT (naak kaan gala)", "ناک کان گلا", 2000),
    "gastroenterology": ("Gastroenterology", "Gastroenterology (pait aur maiday ke mahir)", "معدہ و جگر", 2500),
    "orthopedics": ("Orthopedics", "Orthopedics (haddi jor ke mahir)", "ہڈی جوڑ", 2500),
    "gynecology": ("Gynecology", "Gynecology (lady doctor)", "گائنی", 2500),
    "pediatrics": ("Pediatrics", "Pediatrics (bachon ke doctor)", "بچوں کے ماہر", 2000),
}

# Duty pattern per doctor: (weekdays Mon=0, start hour, end hour). Two doctors per department,
# one morning and one evening, so most requests have an answer and some do not (for the demo).
SHIFTS = [
    ([0, 1, 2, 3, 4, 5], 10, 14),   # first doctor of each department: Mon-Sat morning
    ([0, 2, 4], 17, 21),            # second doctor: Mon/Wed/Fri evening
]
GP_EXTRA = ([1, 3, 5], 16, 20)      # second GP also Tue/Thu/Sat evening

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (
    key TEXT PRIMARY KEY, name_en TEXT, name_roman TEXT, name_urdu TEXT, fee INTEGER);
CREATE TABLE IF NOT EXISTS hospitals (
    id INTEGER PRIMARY KEY, name_roman TEXT, name_urdu TEXT, area TEXT, address TEXT, lat REAL, lon REAL,
    phone TEXT, rating REAL);
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY, name_roman TEXT, name_urdu TEXT, department TEXT REFERENCES departments(key),
    hospital_id INTEGER DEFAULT 1, rating REAL, experience_years INTEGER, fee INTEGER);
CREATE TABLE IF NOT EXISTS duty (
    doctor_id INTEGER REFERENCES doctors(id), weekday INTEGER, start_min INTEGER, end_min INTEGER);
CREATE TABLE IF NOT EXISTS appointments (
    ref TEXT PRIMARY KEY, doctor_id INTEGER REFERENCES doctors(id), day {DATE}, start_min INTEGER,
    patient_name TEXT, phone TEXT, age TEXT, reason TEXT,
    status TEXT DEFAULT 'booked', created_at {TS}, updated_at {TS}, session_id TEXT, lang TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_patient_per_slot
    ON appointments(doctor_id, day, start_min) WHERE status = 'booked';
CREATE INDEX IF NOT EXISTS appointments_by_day ON appointments(day, status);
CREATE INDEX IF NOT EXISTS appointments_by_phone ON appointments(phone, status);
CREATE TABLE IF NOT EXISTS leave (
    doctor_id INTEGER REFERENCES doctors(id), day {DATE}, note TEXT, PRIMARY KEY (doctor_id, day));
CREATE TABLE IF NOT EXISTS accounts (
    username TEXT PRIMARY KEY, role TEXT, doctor_id INTEGER, password_hash TEXT, created_at {TS});
CREATE TABLE IF NOT EXISTS reminders (
    ref TEXT REFERENCES appointments(ref), kind TEXT, channel TEXT, status TEXT, detail TEXT,
    message TEXT, created_at {TS}, PRIMARY KEY (ref, kind))
"""
TABLES = ["reminders", "accounts", "leave", "appointments", "duty", "doctors", "hospitals", "departments"]   # drop order (foreign keys)
TYPES = {"sqlite": {"DATE": "TEXT", "TS": "TEXT"}, "postgres": {"DATE": "DATE", "TS": "TIMESTAMP"}}

# Bookings that exist before the demo starts, so cancel / check / reschedule can be shown
# with the booking numbers used in the dataset (MB-1042 and so on).
SEED_BOOKINGS = [
    ("MB-1042", "Dr. Ahmed Raza", 2, 11 * 60, "Ali Raza", "03001234567"),
    ("MB-2210", "Dr. Nadia Hussain", 3, 12 * 60, "Ayesha", "03211234567"),
    ("MB-0087", "Dr. Rabia Aslam", 1, 10 * 60 + 20, "Hamza", "03337654321"),
    ("MB-3315", "Dr. Kamran Shah", 4, 13 * 60, "Fatima Noor", "03459876543"),
    ("MB-4521", "Dr. Usman Ghani", 2, 10 * 60, "Bilal Ahmed", "03134567890"),
    ("MB-7781", "Dr. Farhan Butt", 5, 11 * 60 + 40, "Sana Khan", "03125556677"),
]


def now_pkt():
    fixed = os.environ.get("MEDBOOK_NOW")   # e.g. 2026-11-23T09:00 for repeatable tests
    if fixed:
        return datetime.fromisoformat(fixed)
    return datetime.now(PKT).replace(tzinfo=None)


def _now():
    return now_pkt().replace(microsecond=0)


def _as_date(v):
    return v if isinstance(v, date) and not isinstance(v, datetime) else date.fromisoformat(str(v)[:10])


def connect(path=None, url=None):
    """Open the database, create tables, seed if empty. An explicit SQLite `path` (tests, simulations) wins;
    otherwise PostgreSQL if DATABASE_URL is set, else the SQLite file at MEDBOOK_DB."""
    if path is not None and url is None:
        url = ""
    database = Database(url=url, sqlite_path=path or DB_PATH)
    create_schema(database)
    if not database.one("SELECT 1 AS x FROM doctors LIMIT 1"):
        seed(database)
    if not database.one("SELECT 1 AS x FROM hospitals LIMIT 1"):
        seed_directory(database)   # databases made before the hospital directory existed get it added
    if not database.one("SELECT 1 AS x FROM accounts LIMIT 1"):
        seed_accounts(database)    # one admin + one login per doctor (portal.py)
    return database


def create_schema(database):
    database.script(SCHEMA.format(**TYPES[database.kind]))
    if database.kind == "sqlite":   # demo databases made before the lang column existed
        cols = {r["name"] for r in database.q("PRAGMA table_info(appointments)")}
        if "lang" not in cols:
            database.run("ALTER TABLE appointments ADD COLUMN lang TEXT")
    new_cols = [("hospital_id", "INTEGER DEFAULT 1"), ("rating", "REAL"), ("experience_years", "INTEGER"),
                ("fee", "INTEGER"), ("active", "INTEGER DEFAULT 1")]   # doctors tables made before these existed
    if database.kind == "sqlite":
        have = {r["name"] for r in database.q("PRAGMA table_info(doctors)")}
        for c, t in new_cols:
            if c not in have:
                database.run(f"ALTER TABLE doctors ADD COLUMN {c} {t}")
    else:
        for c, t in new_cols:
            database.run(f"ALTER TABLE doctors ADD COLUMN IF NOT EXISTS {c} {t}")


def seed(database):
    with database.transaction() as tx:
        for k, (en, ro, ur, fee) in DEPARTMENTS.items():
            tx.run("INSERT INTO departments VALUES (?,?,?,?,?) ON CONFLICT (key) DO NOTHING", (k, en, ro, ur, fee))
        seen = {}
        for i, (names, dept) in enumerate(DOCTORS, start=1):
            tx.run("INSERT INTO doctors (id, name_roman, name_urdu, department, hospital_id) VALUES (?,?,?,?,?)",
                   (i, names["roman"], names["urdu"], dept, MAIN_HOSPITAL_ID))
            n = seen.get(dept, 0)
            seen[dept] = n + 1
            shifts = [SHIFTS[min(n, 1)]] + ([GP_EXTRA] if dept == "general_physician" and n == 1 else [])
            for days, a, b in shifts:
                for wd in days:
                    tx.run("INSERT INTO duty VALUES (?,?,?,?)", (i, wd, a * 60, b * 60))
        today = now_pkt().date()
        for ref, doc, plus, start, name, phone in SEED_BOOKINGS:
            did = tx.one("SELECT id FROM doctors WHERE name_roman=?", (doc,))["id"]
            day = today + timedelta(days=plus)
            while not tx.one("SELECT 1 AS x FROM duty WHERE doctor_id=? AND weekday=? AND start_min<=? AND end_min>?",
                             (did, day.weekday(), start, start)):
                day += timedelta(days=1)
            tx.run("INSERT INTO appointments (ref, doctor_id, day, start_min, patient_name, phone, status,"
                   " created_at, session_id, lang) VALUES (?,?,?,?,?,?,'booked',?,'seed','roman')",
                   (ref, did, day, start, name, phone, _now()))


def seed_directory(database):
    """Hospitals, MedBook doctors' ratings, and the synthetic doctors of the other hospitals (directory.py)."""
    with database.transaction() as tx:
        for h in directory.hospitals():
            tx.run("INSERT INTO hospitals (id, name_roman, name_urdu, area, address, lat, lon, phone, rating)"
                   " VALUES (?,?,?,?,?,?,?,?,?)", (h["id"], h["name_roman"], h["name_urdu"], h["area"],
                                                   h["address"], h["lat"], h["lon"], h["phone"], h["rating"]))
        clinic_docs = tx.q("SELECT id, name_roman FROM doctors WHERE id < ?", (directory.DIRECTORY_FIRST_DOCTOR_ID,))
        for d in clinic_docs:
            x = directory.clinic_doctor_extras(d["id"])
            tx.run("UPDATE doctors SET hospital_id=?, rating=?, experience_years=? WHERE id=?",
                   (MAIN_HOSPITAL_ID, x["rating"], x["experience_years"], d["id"]))
        fees = {k: v[3] for k, v in DEPARTMENTS.items()}
        for d in directory.directory_doctors(fees, [d["name_roman"] for d in clinic_docs]):
            tx.run("INSERT INTO doctors (id, name_roman, name_urdu, department, hospital_id, rating,"
                   " experience_years, fee) VALUES (?,?,?,?,?,?,?,?)",
                   (d["id"], d["name_roman"], d["name_urdu"], d["department"], d["hospital_id"], d["rating"],
                    d["experience_years"], d["fee"]))
            for wd, a, b in d["duty"]:
                tx.run("INSERT INTO duty VALUES (?,?,?,?)", (d["id"], wd, a, b))


def seed_accounts(database):
    """Demo logins: 'admin' and one username per doctor (portal.username_for). password_hash NULL means the
    role's default demo password (portal.DEFAULT_PASSWORDS), so seeding needs no slow hashing."""
    import portal
    with database.transaction() as tx:
        if not tx.one("SELECT 1 AS x FROM accounts WHERE username='admin'"):
            tx.run("INSERT INTO accounts (username, role, doctor_id, password_hash, created_at) VALUES (?,?,?,?,?)",
                   ("admin", "admin", None, None, _now()))
        taken = {r["username"] for r in tx.q("SELECT username FROM accounts")}
        have = {r["doctor_id"] for r in tx.q("SELECT doctor_id FROM accounts WHERE role='doctor'")}
        for d in tx.q("SELECT id, name_roman FROM doctors ORDER BY id"):
            if d["id"] in have:
                continue
            u = portal.username_for(d["name_roman"], d["id"], taken)
            taken.add(u)
            tx.run("INSERT INTO accounts (username, role, doctor_id, password_hash, created_at) VALUES (?,?,?,?,?)",
                   (u, "doctor", d["id"], None, _now()))


class Clinic:
    """All schedule reads and writes the dialogue manager is allowed to do.

    Every method takes an optional `tx`, so several calls can share one transaction (Clinic.book)."""

    def __init__(self, path=None, url=None):
        self.db = connect(path, url)

    def _d(self, tx):
        return tx or self.db

    def reset(self):
        """Delete everything and rebuild the demo data (doctors, duty hours, seed bookings)."""
        self.db.drop_all(TABLES)
        create_schema(self.db)
        seed(self.db)
        seed_directory(self.db)
        seed_accounts(self.db)

    def close(self):
        self.db.close()

    # ---------------------------------------------------------------- lookups
    def departments(self):
        return self.db.q("SELECT * FROM departments ORDER BY key")

    def department(self, key):
        return self.db.one("SELECT * FROM departments WHERE key=?", (key,))

    def doctors(self, department=None, hospital_id=MAIN_HOSPITAL_ID, include_inactive=False):
        """MedBook Clinic's doctors by default; hospital_id=<id> for another hospital, "all" for every hospital.
        Doctors an admin switched off (active = 0) are left out unless include_inactive."""
        where, params = [], []
        if not include_inactive:
            where.append("COALESCE(active, 1) = 1")
        if department:
            where.append("department=?")
            params.append(department)
        if hospital_id != "all":
            where.append("hospital_id=?")
            params.append(hospital_id)
        q = "SELECT * FROM doctors" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id"
        return self.db.q(q, tuple(params))

    def hospitals(self):
        return self.db.q("SELECT * FROM hospitals ORDER BY id")

    def hospital(self, hospital_id):
        return self.db.one("SELECT * FROM hospitals WHERE id=?", (hospital_id,))

    def find_hospitals(self, name):
        """Hospitals whose name matches what the patient typed ('johar town medical', 'گلبرگ کیئر', 'medbook').
        Exact or contained name first; else every hospital sharing the most significant words."""
        t = directory._norm(name)
        if not t:
            return []
        rows = self.hospitals()
        exact = [h for h in rows if t in (directory._norm(h["name_roman"]), directory._norm(h["name_urdu"]))
                 or directory._norm(h["name_roman"]) in t or directory._norm(h["name_urdu"]) in t]
        if exact:
            return exact
        generic = {"hospital", "medical", "centre", "center", "clinic", "complex", "general", "health", "and",
                   "ہسپتال", "میڈیکل", "سینٹر", "کلینک", "the", "wala", "wali", "mein", "ka", "ke", "ki"}
        words = {w for w in t.split() if w not in generic and len(w) > 2}
        if not words:
            return []
        scored = []
        for h in rows:
            hw = set(directory._norm(h["name_roman"]).split()) | set(directory._norm(h["name_urdu"]).split())
            hw |= set(directory._norm(directory.AREAS[h["area"]][0]).split())
            n = len(words & hw)
            if n:
                scored.append((n, h))
        if not scored:
            return []
        top = max(n for n, _ in scored)
        return [h for n, h in scored if n == top]

    def doctor(self, doctor_id):
        return self.db.one("SELECT * FROM doctors WHERE id=?", (doctor_id,))

    def duty(self, doctor_id, tx=None):
        return self._d(tx).q(
            "SELECT weekday, start_min, end_min FROM duty WHERE doctor_id=? ORDER BY weekday, start_min",
            (doctor_id,))

    # ---------------------------------------------------------------- slots
    def free_slots(self, doctor_ids, start_day, end_day, t_start=0, t_end=24 * 60, limit=50, tx=None):
        """Free slots as dicts {doctor_id, day (date), start_min}, sorted by day then time."""
        d = self._d(tx)
        now = now_pkt()
        start_day = max(start_day, now.date())
        end_day = min(end_day, now.date() + timedelta(days=BOOKING_WINDOW_DAYS))
        if start_day > end_day or not doctor_ids:
            return []
        inactive = {r["id"] for r in d.q("SELECT id FROM doctors WHERE active = 0")}
        doctor_ids = [x for x in doctor_ids if x not in inactive]
        duty = {did: self.duty(did, tx) for did in doctor_ids}
        off = {(r["doctor_id"], _as_date(r["day"])) for r in d.q(
            "SELECT doctor_id, day FROM leave WHERE day>=? AND day<=?", (start_day, end_day))}
        booked = {(r["doctor_id"], _as_date(r["day"]), r["start_min"]) for r in d.q(
            "SELECT doctor_id, day, start_min FROM appointments WHERE day>=? AND day<=? AND status='booked'",
            (start_day, end_day))}
        out = []
        day = start_day
        while day <= end_day and len(out) < limit:
            for did in doctor_ids:
                for x in duty[did]:
                    if x["weekday"] != day.weekday() or (did, day) in off:
                        continue
                    for m in range(x["start_min"], x["end_min"], SLOT_MIN):
                        if not (t_start <= m < t_end) or (did, day, m) in booked:
                            continue
                        if day == now.date() and m <= now.hour * 60 + now.minute + 30:
                            continue   # need 30 minutes notice for same-day slots
                        out.append({"doctor_id": did, "day": day, "start_min": m})
            day += timedelta(days=1)
        out.sort(key=lambda s: (s["day"], s["start_min"], s["doctor_id"]))
        return out[:limit]

    def is_free(self, doctor_id, day, start_min, tx=None):
        return any(s["doctor_id"] == doctor_id and s["start_min"] == start_min
                   for s in self.free_slots([doctor_id], day, day, tx=tx))

    def _lock_doctor(self, tx, doctor_id):
        """Row-level lock: concurrent bookings for the same doctor queue up here until COMMIT.
        (SQLite has no row locks; BEGIN IMMEDIATE already serialises every writer.)"""
        if self.db.kind == "postgres":
            tx.one("SELECT id FROM doctors WHERE id=? FOR UPDATE", (doctor_id,))

    # ---------------------------------------------------------------- appointments
    def _new_ref(self, tx):
        rng = random.SystemRandom()
        while True:
            ref = f"MB-{rng.randint(1000, 9999)}"
            if not tx.one("SELECT 1 AS x FROM appointments WHERE ref=?", (ref,)):
                return ref

    def book(self, doctor_id, day, start_min, patient_name, phone, age=None, reason=None, session_id=None,
             lang=None):
        """Insert a booking. Returns the appointment, or None if the slot was taken meanwhile.

        Check and insert run in one transaction with the doctor's row locked, and the partial UNIQUE index
        on (doctor, day, time) is a second guard, so two patients can never hold the same slot."""
        try:
            with self.db.transaction() as tx:
                self._lock_doctor(tx, doctor_id)
                if not self.is_free(doctor_id, day, start_min, tx=tx):
                    return None
                ref = self._new_ref(tx)
                tx.run("INSERT INTO appointments (ref, doctor_id, day, start_min, patient_name, phone, age, reason,"
                       " status, created_at, session_id, lang) VALUES (?,?,?,?,?,?,?,?,'booked',?,?,?)",
                       (ref, doctor_id, day, start_min, patient_name, phone, age, reason, _now(), session_id, lang))
        except INTEGRITY_ERRORS:
            return None
        return self.appointment(ref)

    def appointment(self, ref):
        a = self.db.one(
            "SELECT a.*, d.name_roman AS doctor_roman, d.name_urdu AS doctor_urdu, d.department "
            "FROM appointments a JOIN doctors d ON d.id = a.doctor_id WHERE upper(a.ref)=upper(?)",
            (normalize_ref(ref),))
        if not a:
            return None
        a["day"] = _as_date(a["day"])
        return a

    def appointments_by_phone(self, phone):
        rows = self.db.q(
            "SELECT ref FROM appointments WHERE phone=? AND status='booked' AND day>=? ORDER BY day, start_min",
            (normalize_phone(phone), now_pkt().date()))
        return [self.appointment(r["ref"]) for r in rows]

    def cancel(self, ref):
        return self.db.run("UPDATE appointments SET status='cancelled', updated_at=? "
                           "WHERE upper(ref)=upper(?) AND status='booked'", (_now(), normalize_ref(ref))) == 1

    def reschedule(self, ref, doctor_id, day, start_min):
        try:
            with self.db.transaction() as tx:
                self._lock_doctor(tx, doctor_id)
                if not self.is_free(doctor_id, day, start_min, tx=tx):
                    return None
                n = tx.run("UPDATE appointments SET doctor_id=?, day=?, start_min=?, updated_at=? "
                           "WHERE upper(ref)=upper(?) AND status='booked'",
                           (doctor_id, day, start_min, _now(), normalize_ref(ref)))
                if n == 1:   # a moved appointment gets fresh reminders for its new time
                    tx.run("DELETE FROM reminders WHERE ref=?", (normalize_ref(ref),))
        except INTEGRITY_ERRORS:
            return None
        return self.appointment(ref) if n == 1 else None

    def all_appointments(self):
        return self._appointments("SELECT ref FROM appointments ORDER BY day, start_min")

    def appointments_on(self, day):
        return self._appointments("SELECT ref FROM appointments WHERE day=? ORDER BY start_min", (day,))

    def _appointments(self, sql, params=()):
        return [self.appointment(r["ref"]) for r in self.db.q(sql, params)]

    # ---------------------------------------------------------------- staff view
    def day_schedule(self, day, hospital_id=MAIN_HOSPITAL_ID, doctor_ids=None):
        """Every doctor on duty that day with every 20-minute slot: free, booked (with patient) or past.
        A doctor on leave that day keeps the column with on_leave set and booked slots only."""
        now = now_pkt()
        day_appts = self.appointments_on(day)
        booked = {(a["doctor_id"], a["start_min"]): a for a in day_appts if a["status"] == "booked"}
        done = {(a["doctor_id"], a["start_min"]): a for a in day_appts if a["status"] in ("completed", "no_show")}
        cancelled = [a for a in day_appts if a["status"] == "cancelled"]
        on_leave = {r["doctor_id"]: r["note"] for r in self.db.q("SELECT doctor_id, note FROM leave WHERE day=?", (day,))}
        docs = [self.doctor(i) for i in doctor_ids] if doctor_ids else self.doctors(hospital_id=hospital_id)
        out = []
        for doc in docs:
            shifts = [x for x in self.duty(doc["id"]) if x["weekday"] == day.weekday()]
            if not shifts:
                continue
            slots = []
            for x in shifts:
                for m in range(x["start_min"], x["end_min"], SLOT_MIN):
                    a = booked.get((doc["id"], m)) or done.get((doc["id"], m))
                    past = datetime.combine(day, datetime.min.time()) + timedelta(minutes=m) < now
                    state = a["status"] if a and a["status"] != "booked" else "booked" if a else \
                        "past" if past else "leave" if doc["id"] in on_leave else "free"
                    slots.append({"start_min": m, "state": state, "appointment": a})
            out.append({"doctor": doc, "shifts": shifts, "slots": slots, "on_leave": doc["id"] in on_leave,
                        "leave_note": on_leave.get(doc["id"]),
                        "cancelled": [a for a in cancelled if a["doctor_id"] == doc["id"]]})
        return out


    # ---------------------------------------------------------------- management (admin + doctor portal)
    def search_appointments(self, doctor_id=None, hospital_id=None, status=None, day_from=None, day_to=None,
                            q=None, limit=500):
        """Bookings joined with doctor and hospital, newest day first unless a range is given."""
        where, params = [], []
        for col, v in (("a.doctor_id", doctor_id), ("d.hospital_id", hospital_id), ("a.status", status)):
            if v not in (None, ""):
                where.append(f"{col}=?")
                params.append(v)
        if day_from:
            where.append("a.day>=?")
            params.append(day_from)
        if day_to:
            where.append("a.day<=?")
            params.append(day_to)
        if q:
            where.append("(upper(a.ref) LIKE ? OR lower(a.patient_name) LIKE ? OR a.phone LIKE ? "
                         "OR lower(d.name_roman) LIKE ?)")
            like = f"%{q.strip().lower()}%"
            params += [f"%{q.strip().upper()}%", like, f"%{q.strip()}%", like]
        sql = ("SELECT a.*, d.name_roman AS doctor_roman, d.name_urdu AS doctor_urdu, d.department, "
               "d.hospital_id, h.name_roman AS hospital FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
               "LEFT JOIN hospitals h ON h.id = d.hospital_id"
               + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY a.day, a.start_min LIMIT " + str(int(limit)))
        rows = self.db.q(sql, tuple(params))
        for r in rows:
            r["day"] = _as_date(r["day"])
        return rows

    def set_status(self, ref, status):
        """Doctor/admin outcome of a visit: completed or no_show (only for today or earlier), or back to booked."""
        a = self.appointment(ref)
        if not a or status not in ("completed", "no_show", "booked"):
            return False
        if status != "booked" and a["day"] > now_pkt().date():
            return False
        if status == "booked" and a["status"] not in ("completed", "no_show"):
            return False
        return self.db.run("UPDATE appointments SET status=?, updated_at=? WHERE ref=?",
                           (status, _now(), a["ref"])) == 1

    def save_hospital(self, h, hospital_id=None):
        cols = ["name_roman", "name_urdu", "area", "address", "lat", "lon", "phone", "rating"]
        vals = [h.get(c) for c in cols]
        with self.db.transaction() as tx:
            if hospital_id is None:
                hospital_id = (tx.one("SELECT MAX(id) AS m FROM hospitals")["m"] or 0) + 1
                tx.run(f"INSERT INTO hospitals (id, {', '.join(cols)}) VALUES (?{', ?' * len(cols)})",
                       (hospital_id, *vals))
            else:
                tx.run(f"UPDATE hospitals SET {', '.join(c + '=?' for c in cols)} WHERE id=?", (*vals, hospital_id))
        return self.hospital(hospital_id)

    def delete_hospital(self, hospital_id):
        """Only an empty hospital (no doctors, active or not) can be removed; MedBook Clinic never."""
        if hospital_id == MAIN_HOSPITAL_ID or self.db.one("SELECT 1 AS x FROM doctors WHERE hospital_id=?",
                                                          (hospital_id,)):
            return False
        return self.db.run("DELETE FROM hospitals WHERE id=?", (hospital_id,)) == 1

    def save_doctor(self, d, doctor_id=None):
        cols = ["name_roman", "name_urdu", "department", "hospital_id", "rating", "experience_years", "fee", "active"]
        vals = [d.get(c) for c in cols]
        with self.db.transaction() as tx:
            if doctor_id is None:
                doctor_id = (tx.one("SELECT MAX(id) AS m FROM doctors")["m"] or 0) + 1
                tx.run(f"INSERT INTO doctors (id, {', '.join(cols)}) VALUES (?{', ?' * len(cols)})",
                       (doctor_id, *vals))
            else:
                tx.run(f"UPDATE doctors SET {', '.join(c + '=?' for c in cols)} WHERE id=?", (*vals, doctor_id))
        seed_accounts(self.db)   # a new doctor gets a login
        return self.doctor(doctor_id)

    def set_duty(self, doctor_id, rows):
        """Replace a doctor's weekly hours: rows of {weekday, start_min, end_min}. Booked visits are kept."""
        with self.db.transaction() as tx:
            tx.run("DELETE FROM duty WHERE doctor_id=?", (doctor_id,))
            for r in rows:
                tx.run("INSERT INTO duty VALUES (?,?,?,?)", (doctor_id, r["weekday"], r["start_min"], r["end_min"]))
        return self.duty(doctor_id)

    def leaves(self, doctor_id, from_day=None):
        rows = self.db.q("SELECT day, note FROM leave WHERE doctor_id=? AND day>=? ORDER BY day",
                         (doctor_id, from_day or now_pkt().date()))
        return [{"day": _as_date(r["day"]), "note": r["note"]} for r in rows]

    def add_leave(self, doctor_id, day, note=None):
        """Mark a day off. Bookings already on that day are not touched (returned so staff can call patients)."""
        self.db.run("INSERT INTO leave (doctor_id, day, note) VALUES (?,?,?) ON CONFLICT (doctor_id, day) "
                    "DO UPDATE SET note=excluded.note", (doctor_id, day, note))
        return self.search_appointments(doctor_id=doctor_id, status="booked", day_from=day, day_to=day)

    def remove_leave(self, doctor_id, day):
        return self.db.run("DELETE FROM leave WHERE doctor_id=? AND day=?", (doctor_id, day)) == 1

    def account(self, username):
        return self.db.one("SELECT * FROM accounts WHERE lower(username)=lower(?)", ((username or "").strip(),))

    def account_for_doctor(self, doctor_id):
        return self.db.one("SELECT * FROM accounts WHERE role='doctor' AND doctor_id=?", (doctor_id,))

    def set_password_hash(self, username, password_hash):
        return self.db.run("UPDATE accounts SET password_hash=? WHERE username=?", (password_hash, username)) == 1


def normalize_ref(ref):
    """'mb 6610', 'MB6610', 'mb-6610' -> 'MB-6610'."""
    import re
    m = re.search(r"(\d{3,5})", ref or "")
    return f"MB-{m.group(1)}" if m else (ref or "").upper()


def normalize_phone(phone):
    """'+92 300 1234567', '0300-1234567' -> '03001234567'."""
    import re
    digits = re.sub(r"\D", "", (phone or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
    if digits.startswith("92") and len(digits) == 12:
        digits = "0" + digits[2:]
    return digits


def valid_phone(phone):
    p = normalize_phone(phone)
    return len(p) == 11 and p.startswith("03")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="delete and rebuild the demo database")
    a = ap.parse_args()
    c = Clinic()
    if a.reset:
        c.reset()
    print(f"{c.db.describe()}: {len(c.doctors())} doctors, {len(c.all_appointments())} appointments")
    for ap_ in c.all_appointments():
        print(f"  {ap_['ref']}  {ap_['day']}  {ap_['start_min'] // 60:02d}:{ap_['start_min'] % 60:02d}  "
              f"{ap_['doctor_roman']}  {ap_['patient_name']}  {ap_['status']}")
