"""Logins and the staff pages' API: doctor portal (/doctor) and admin dashboard (/admin).

Demo-grade auth, enough for an FYP demo on a laptop or a small server:
    POST /api/auth/login {username, password} -> {token, role, doctor_id}
    The token is an HMAC-signed blob (no server-side session table): base64(json).hex(sha256), valid 12 h.
    Send it as `Authorization: Bearer <token>`.

Accounts (table `accounts`, seeded by clinic_db.seed_accounts):
    admin                      password MEDBOOK_ADMIN_PASSWORD   (default "admin123")
    one per doctor, e.g. ahmed.raza   password MEDBOOK_DOCTOR_PASSWORD (default "doctor123")
    A password an admin sets is stored as PBKDF2-SHA256 with a random salt; NULL means the default above.

Older staff routes in main.py (/api/admin/schedule, cancel, reminders, reset-db) still accept the
X-Admin-Token header, and are open when MEDBOOK_ADMIN_TOKEN is unset (laptop demo). They also accept an admin
login token. The management routes here (hospitals, doctors, hours, leave) always need an admin login, or the
X-Admin-Token when one is configured.

Doctor routes (/api/doctor/*) only ever return the logged-in doctor's own bookings.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

import clinic_db
import directory
from replies import fmt_time

TOKEN_TTL_S = 12 * 3600
DEFAULT_PASSWORDS = {"admin": os.environ.get("MEDBOOK_ADMIN_PASSWORD", "admin123"),
                     "doctor": os.environ.get("MEDBOOK_DOCTOR_PASSWORD", "doctor123")}
_SECRET = (os.environ.get("MEDBOOK_SECRET") or secrets.token_hex(32)).encode()


# ----------------------------------------------------------------------------- passwords and tokens
def username_for(name_roman, doctor_id, taken=()):
    """'Dr. Ahmed Raza' -> 'ahmed.raza' (or 'ahmed.raza<id>' if that name is already a login)."""
    base = re.sub(r"^dr\.?\s*", "", (name_roman or "").strip().lower())
    base = re.sub(r"[^a-z0-9]+", ".", base).strip(".") or "doctor"
    return base if base not in taken else f"{base}{doctor_id}"


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2${salt}${h}"


def check_password(account, pw):
    stored = account.get("password_hash")
    if not stored:
        return hmac.compare_digest(pw or "", DEFAULT_PASSWORDS.get(account["role"], secrets.token_hex(8)))
    _, salt, _h = stored.split("$", 2)
    return hmac.compare_digest(hash_password(pw or "", salt), stored)


def make_token(account, ttl=TOKEN_TTL_S):
    payload = {"u": account["username"], "r": account["role"], "d": account.get("doctor_id"),
               "e": int(time.time()) + ttl}
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    return body + "." + hmac.new(_SECRET, body.encode(), hashlib.sha256).hexdigest()


def read_token(token):
    try:
        body, sig = (token or "").split(".", 1)
        if not hmac.compare_digest(sig, hmac.new(_SECRET, body.encode(), hashlib.sha256).hexdigest()):
            return None
        p = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return p if p.get("e", 0) > time.time() else None
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def bearer_user(authorization: str = Header(default="")):
    if authorization.lower().startswith("bearer "):
        return read_token(authorization[7:].strip())
    return None


# ----------------------------------------------------------------------------- router
def make_router(clinic, legacy_token=lambda: os.environ.get("MEDBOOK_ADMIN_TOKEN", ""), on_change=None):
    """on_change(): called after hospitals/doctors change (main.py refreshes the NLU doctor-name list)."""
    r = APIRouter()
    changed = on_change or (lambda: None)

    def require_admin(user=Depends(bearer_user), x_admin_token: str = Header(default="")):
        tok = legacy_token()
        if user and user["r"] == "admin":
            return user
        if tok and hmac.compare_digest(x_admin_token, tok):
            return {"u": "token", "r": "admin", "d": None}
        raise HTTPException(401, "Admin login needed.")

    def require_doctor(user=Depends(bearer_user)):
        if not user or user["r"] != "doctor" or not user.get("d"):
            raise HTTPException(401, "Doctor login needed.")
        doc = clinic.doctor(user["d"])
        if not doc:
            raise HTTPException(401, "This doctor no longer exists.")
        return doc

    # ------------------------------------------------------------------ auth
    class LoginIn(BaseModel):
        username: str
        password: str
        role: str | None = None   # "admin" / "doctor": the page the user logged in from

    @r.post("/api/auth/login")
    def login(body: LoginIn):
        acc = clinic.account(body.username)
        if not acc or not check_password(acc, body.password):
            raise HTTPException(401, "Wrong username or password.")
        if body.role and acc["role"] != body.role:
            raise HTTPException(403, f"This is a {acc['role']} account. Use the {acc['role']} login page.")
        if acc["role"] == "doctor":
            doc = clinic.doctor(acc["doctor_id"])
            if not doc or doc.get("active") == 0:
                raise HTTPException(403, "This doctor account is switched off. Ask the admin.")
        return {"token": make_token(acc), "role": acc["role"], "username": acc["username"],
                "doctor_id": acc.get("doctor_id"), "expires_in": TOKEN_TTL_S}

    @r.get("/api/auth/me")
    def me(user=Depends(bearer_user)):
        if not user:
            raise HTTPException(401, "Not logged in.")
        out = {"username": user["u"], "role": user["r"], "doctor_id": user.get("d")}
        if user.get("d"):
            out["doctor"] = doctor_json(clinic.doctor(user["d"]))
        return out

    class PasswordIn(BaseModel):
        old_password: str
        new_password: str = Field(min_length=6, max_length=100)

    @r.post("/api/auth/password")
    def change_password(body: PasswordIn, user=Depends(bearer_user)):
        acc = clinic.account(user["u"]) if user else None
        if not acc:
            raise HTTPException(401, "Not logged in.")
        if not check_password(acc, body.old_password):
            raise HTTPException(400, "Old password is wrong.")
        clinic.set_password_hash(acc["username"], hash_password(body.new_password))
        return {"ok": True}

    # ------------------------------------------------------------------ shared views
    hospital_names = {}

    def hosp_name(hid):
        if hid not in hospital_names:
            h = clinic.hospital(hid)
            hospital_names[hid] = h["name_roman"] if h else "?"
        return hospital_names[hid]

    def dept_name(key):
        d = clinic.department(key)
        return d["name_en"] if d else key

    def doctor_json(d, with_duty=False):
        out = {"id": d["id"], "name": d["name_roman"], "name_urdu": d["name_urdu"], "department": d["department"],
               "department_name": dept_name(d["department"]), "hospital_id": d["hospital_id"],
               "hospital": hosp_name(d["hospital_id"]), "rating": d.get("rating"),
               "experience_years": d.get("experience_years"),
               "fee": d.get("fee") or (clinic.department(d["department"]) or {}).get("fee"),
               "active": d.get("active") != 0}
        if with_duty:
            out["duty"] = [{"weekday": x["weekday"], "start_min": x["start_min"], "end_min": x["end_min"],
                            "label": f"{fmt_time(x['start_min'], 'roman')} - {fmt_time(x['end_min'], 'roman')}"}
                           for x in clinic.duty(d["id"])]
            acc = clinic.account_for_doctor(d["id"])
            out["username"] = acc["username"] if acc else None
        return out

    def appt_row(a):
        return {"ref": a["ref"], "doctor": a["doctor_roman"], "doctor_id": a["doctor_id"],
                "department": a["department"], "department_name": dept_name(a["department"]),
                "hospital": a.get("hospital") or hosp_name(a.get("hospital_id") or 1),
                "day": a["day"].isoformat(), "weekday": a["day"].strftime("%a"), "start_min": a["start_min"],
                "time": fmt_time(a["start_min"], "roman"), "patient": a["patient_name"], "phone": a["phone"],
                "age": a.get("age"), "reason": a.get("reason"), "status": a["status"], "lang": a.get("lang"),
                "source": "seed" if a.get("session_id") == "seed" else "chat"}

    def schedule_json(cols):
        return [{"doctor": doctor_json(c["doctor"]), "on_leave": c["on_leave"], "leave_note": c["leave_note"],
                 "shifts": [f"{fmt_time(x['start_min'], 'roman')} - {fmt_time(x['end_min'], 'roman')}"
                            for x in c["shifts"]],
                 "slots": [{"start_min": s["start_min"], "time": fmt_time(s["start_min"], "roman"), "state": s["state"],
                            "appointment": appt_row(s["appointment"]) if s["appointment"] else None}
                           for s in c["slots"]],
                 "cancelled": [appt_row(a) for a in c["cancelled"]]} for c in cols]

    def parse_day(s, default=None):
        if not s:
            return default
        try:
            return date.fromisoformat(s)
        except ValueError:
            raise HTTPException(400, f"Bad date {s!r}, use YYYY-MM-DD.")

    # ------------------------------------------------------------------ doctor portal
    @r.get("/api/doctor/overview")
    def doctor_overview(doc=Depends(require_doctor)):
        today = clinic_db.now_pkt().date()
        now_min = clinic_db.now_pkt().hour * 60 + clinic_db.now_pkt().minute
        upcoming = clinic.search_appointments(doctor_id=doc["id"], status="booked", day_from=today,
                                              day_to=today + timedelta(days=60))
        todays = clinic.search_appointments(doctor_id=doc["id"], day_from=today, day_to=today)
        week = [a for a in upcoming if a["day"] <= today + timedelta(days=6)]
        nxt = next((a for a in upcoming if a["day"] > today or a["start_min"] >= now_min), None)
        done = clinic.search_appointments(doctor_id=doc["id"], status="completed")
        return {"doctor": doctor_json(doc, with_duty=True), "today": today.isoformat(),
                "now": clinic_db.now_pkt().isoformat(timespec="minutes"),
                "counts": {"today": sum(1 for a in todays if a["status"] in ("booked", "completed", "no_show")),
                           "week": len(week), "upcoming": len(upcoming), "completed": len(done)},
                "next": appt_row(nxt) if nxt else None,
                "leave": [{"day": x["day"].isoformat(), "note": x["note"]} for x in clinic.leaves(doc["id"])]}

    @r.get("/api/doctor/appointments")
    def doctor_appointments(scope: str = "upcoming", doc=Depends(require_doctor)):
        today = clinic_db.now_pkt().date()
        if scope == "past":
            rows = clinic.search_appointments(doctor_id=doc["id"], day_to=today - timedelta(days=1))[::-1]
        elif scope == "all":
            rows = clinic.search_appointments(doctor_id=doc["id"])
        else:
            rows = [a for a in clinic.search_appointments(doctor_id=doc["id"], day_from=today)
                    if a["status"] != "cancelled" or scope == "upcoming_all"]
        return [appt_row(a) for a in rows]

    @r.get("/api/doctor/schedule")
    def doctor_schedule(day: str | None = None, days: int = 1, doc=Depends(require_doctor)):
        start = parse_day(day, clinic_db.now_pkt().date())
        out = []
        for i in range(max(1, min(days, 14))):
            d = start + timedelta(days=i)
            cols = schedule_json(clinic.day_schedule(d, doctor_ids=[doc["id"]]))
            out.append({"day": d.isoformat(), "weekday": d.strftime("%A"), **(cols[0] if cols else
                        {"on_leave": False, "shifts": [], "slots": [], "cancelled": []})})
        return out

    class StatusIn(BaseModel):
        status: str

    @r.post("/api/doctor/appointments/{ref}/status")
    def doctor_set_status(ref: str, body: StatusIn, doc=Depends(require_doctor)):
        a = clinic.appointment(ref)
        if not a or a["doctor_id"] != doc["id"]:
            raise HTTPException(404, f"No booking {ref} for you.")
        if not clinic.set_status(a["ref"], body.status):
            raise HTTPException(400, "Can only mark a visit done / missed on its day or later.")
        return appt_row({**clinic.appointment(a["ref"]), "hospital_id": doc["hospital_id"]})

    class LeaveIn(BaseModel):
        day: str
        note: str | None = None

    @r.post("/api/doctor/leave")
    def doctor_add_leave(body: LeaveIn, doc=Depends(require_doctor)):
        d = parse_day(body.day)
        if d < clinic_db.now_pkt().date():
            raise HTTPException(400, "That day is already past.")
        affected = clinic.add_leave(doc["id"], d, (body.note or "")[:120] or None)
        return {"ok": True, "affected": [appt_row(a) for a in affected]}

    @r.delete("/api/doctor/leave/{day}")
    def doctor_remove_leave(day: str, doc=Depends(require_doctor)):
        return {"ok": clinic.remove_leave(doc["id"], parse_day(day))}

    # ------------------------------------------------------------------ admin dashboard
    @r.get("/api/admin/overview", dependencies=[Depends(require_admin)])
    def admin_overview():
        today = clinic_db.now_pkt().date()
        allr = clinic.search_appointments(limit=100000)
        by_day = {}
        for i in range(7):
            by_day[(today + timedelta(days=i)).isoformat()] = 0
        by_dept, by_hosp, by_status, by_source = {}, {}, {}, {}
        for a in allr:
            by_status[a["status"]] = by_status.get(a["status"], 0) + 1
            if a["status"] != "booked":
                continue
            k = a["day"].isoformat()
            if k in by_day:
                by_day[k] += 1
            if a["day"] >= today:
                by_dept[a["department"]] = by_dept.get(a["department"], 0) + 1
                by_hosp[a.get("hospital") or "?"] = by_hosp.get(a.get("hospital") or "?", 0) + 1
                src = "seed" if a["session_id"] == "seed" else "chat"
                by_source[src] = by_source.get(src, 0) + 1
        recent = sorted([a for a in allr if a["session_id"] != "seed"],
                        key=lambda a: str(a.get("created_at") or ""), reverse=True)[:8]
        docs = clinic.doctors(hospital_id="all", include_inactive=True)
        return {"today": today.isoformat(), "now": clinic_db.now_pkt().isoformat(timespec="minutes"),
                "totals": {"hospitals": len(clinic.hospitals()), "doctors": sum(1 for d in docs if d.get("active") != 0),
                           "doctors_off": sum(1 for d in docs if d.get("active") == 0),
                           "today": sum(1 for a in allr if a["day"] == today and a["status"] == "booked"),
                           "upcoming": sum(1 for a in allr if a["day"] >= today and a["status"] == "booked"),
                           "cancelled": by_status.get("cancelled", 0), "completed": by_status.get("completed", 0)},
                "next_7_days": [{"day": k, "weekday": date.fromisoformat(k).strftime("%a"), "booked": v}
                                for k, v in by_day.items()],
                "by_department": sorted([{"key": k, "name": dept_name(k), "booked": v} for k, v in by_dept.items()],
                                        key=lambda x: -x["booked"]),
                "by_hospital": sorted([{"name": k, "booked": v} for k, v in by_hosp.items()], key=lambda x: -x["booked"]),
                "by_source": by_source, "recent": [appt_row(a) for a in recent]}

    @r.get("/api/admin/bookings", dependencies=[Depends(require_admin)])
    def admin_bookings(status: str | None = None, hospital_id: int | None = None, doctor_id: int | None = None,
                       day_from: str | None = None, day_to: str | None = None, q: str | None = None):
        rows = clinic.search_appointments(doctor_id=doctor_id, hospital_id=hospital_id, status=status or None,
                                          day_from=parse_day(day_from), day_to=parse_day(day_to), q=q)
        return [appt_row(a) for a in rows]

    @r.get("/api/admin/day", dependencies=[Depends(require_admin)])
    def admin_day(day: str | None = None, hospital_id: int = directory.MAIN_HOSPITAL_ID):
        d = parse_day(day, clinic_db.now_pkt().date())
        cols = schedule_json(clinic.day_schedule(d, hospital_id=hospital_id))
        return {"day": d.isoformat(), "weekday": d.strftime("%A"), "hospital_id": hospital_id, "doctors": cols,
                "totals": {"booked": sum(1 for c in cols for s in c["slots"] if s["state"] == "booked"),
                           "free": sum(1 for c in cols for s in c["slots"] if s["state"] == "free"),
                           "doctors_on_duty": sum(1 for c in cols if not c["on_leave"])}}

    @r.post("/api/admin/appointments/{ref}/status", dependencies=[Depends(require_admin)])
    def admin_set_status(ref: str, body: StatusIn):
        a = clinic.appointment(ref)
        if not a:
            raise HTTPException(404, f"No booking {ref}")
        if body.status == "cancelled":
            ok = clinic.cancel(a["ref"])
        else:
            ok = clinic.set_status(a["ref"], body.status)
        if not ok:
            raise HTTPException(400, f"Cannot change {a['ref']} from {a['status']} to {body.status}.")
        return {"ok": True, "status": clinic.appointment(a["ref"])["status"]}

    # hospitals
    class HospitalIn(BaseModel):
        name_roman: str = Field(min_length=2, max_length=120)
        name_urdu: str = Field(default="", max_length=120)
        area: str
        address: str | None = None
        phone: str | None = None
        rating: float | None = Field(default=None, ge=0, le=5)

    def hospital_values(body):
        if body.area not in directory.AREAS:
            raise HTTPException(400, f"Unknown area {body.area!r}.")
        a = directory.AREAS[body.area]
        return {**body.model_dump(), "name_urdu": body.name_urdu or body.name_roman, "lat": a[2], "lon": a[3],
                "address": body.address or f"{body.name_roman}, {a[0]}, Lahore"}

    def hospital_json(h):
        docs = clinic.doctors(hospital_id=h["id"], include_inactive=True)
        return {**h, "area_name": directory.AREAS.get(h["area"], (h["area"],))[0],
                "doctors": sum(1 for d in docs if d.get("active") != 0),
                "departments": sorted({d["department"] for d in docs if d.get("active") != 0})}

    @r.get("/api/admin/areas", dependencies=[Depends(require_admin)])
    def admin_areas():
        return [{"key": k, "name": v[0], "name_urdu": v[1]} for k, v in directory.AREAS.items()]

    @r.get("/api/admin/departments", dependencies=[Depends(require_admin)])
    def admin_departments():
        return [{"key": d["key"], "name": d["name_en"], "name_urdu": d["name_urdu"], "fee": d["fee"]}
                for d in clinic.departments()]

    @r.get("/api/admin/hospitals", dependencies=[Depends(require_admin)])
    def admin_hospitals():
        return [hospital_json(h) for h in clinic.hospitals()]

    @r.post("/api/admin/hospitals", dependencies=[Depends(require_admin)])
    def admin_add_hospital(body: HospitalIn):
        h = clinic.save_hospital(hospital_values(body))
        hospital_names.clear()
        changed()
        return hospital_json(h)

    @r.put("/api/admin/hospitals/{hid}", dependencies=[Depends(require_admin)])
    def admin_edit_hospital(hid: int, body: HospitalIn):
        if not clinic.hospital(hid):
            raise HTTPException(404, "No such hospital.")
        h = clinic.save_hospital(hospital_values(body), hid)
        hospital_names.clear()
        changed()
        return hospital_json(h)

    @r.delete("/api/admin/hospitals/{hid}", dependencies=[Depends(require_admin)])
    def admin_delete_hospital(hid: int):
        if not clinic.delete_hospital(hid):
            raise HTTPException(400, "Only an empty hospital can be removed (move or remove its doctors first).")
        hospital_names.clear()
        changed()
        return {"ok": True}

    # doctors
    class DoctorIn(BaseModel):
        name_roman: str = Field(min_length=3, max_length=80)
        name_urdu: str = Field(default="", max_length=80)
        department: str
        hospital_id: int
        fee: int | None = Field(default=None, ge=0, le=100000)
        experience_years: int | None = Field(default=None, ge=0, le=70)
        rating: float | None = Field(default=None, ge=0, le=5)
        active: bool = True

    def doctor_values(body):
        if not clinic.department(body.department):
            raise HTTPException(400, f"Unknown department {body.department!r}.")
        if not clinic.hospital(body.hospital_id):
            raise HTTPException(400, "Unknown hospital.")
        name = "Dr. " + re.sub(r"^(dr\.?|doctor)\s+", "", " ".join(body.name_roman.split()), flags=re.I)
        urdu = " ".join(body.name_urdu.split())
        if urdu and not urdu.startswith("ڈاکٹر"):
            urdu = "ڈاکٹر " + urdu
        return {**body.model_dump(), "name_roman": name, "name_urdu": urdu or name,
                "active": 1 if body.active else 0}

    @r.get("/api/admin/doctors", dependencies=[Depends(require_admin)])
    def admin_doctors(hospital_id: int | None = None):
        docs = clinic.doctors(hospital_id=hospital_id if hospital_id else "all", include_inactive=True)
        return [doctor_json(d, with_duty=True) for d in docs]

    @r.post("/api/admin/doctors", dependencies=[Depends(require_admin)])
    def admin_add_doctor(body: DoctorIn):
        d = clinic.save_doctor(doctor_values(body))
        changed()
        return doctor_json(d, with_duty=True)

    @r.put("/api/admin/doctors/{did}", dependencies=[Depends(require_admin)])
    def admin_edit_doctor(did: int, body: DoctorIn):
        if not clinic.doctor(did):
            raise HTTPException(404, "No such doctor.")
        d = clinic.save_doctor(doctor_values(body), did)
        changed()
        return doctor_json(d, with_duty=True)

    class DutyRow(BaseModel):
        weekday: int = Field(ge=0, le=6)
        start_min: int = Field(ge=0, le=24 * 60)
        end_min: int = Field(ge=0, le=24 * 60)

    class DutyIn(BaseModel):
        duty: list[DutyRow]

    @r.put("/api/admin/doctors/{did}/duty", dependencies=[Depends(require_admin)])
    def admin_set_duty(did: int, body: DutyIn):
        if not clinic.doctor(did):
            raise HTTPException(404, "No such doctor.")
        rows = [x.model_dump() for x in body.duty]
        for x in rows:
            if x["end_min"] - x["start_min"] < clinic_db.SLOT_MIN:
                raise HTTPException(400, "Each shift must end after it starts (at least one 20-minute slot).")
        by_day = {}
        for x in sorted(rows, key=lambda x: (x["weekday"], x["start_min"])):
            prev = by_day.get(x["weekday"])
            if prev and x["start_min"] < prev["end_min"]:
                raise HTTPException(400, "Two shifts on the same day overlap.")
            by_day[x["weekday"]] = x
        clinic.set_duty(did, rows)
        return doctor_json(clinic.doctor(did), with_duty=True)

    @r.get("/api/admin/doctors/{did}/leave", dependencies=[Depends(require_admin)])
    def admin_leaves(did: int):
        return [{"day": x["day"].isoformat(), "note": x["note"]} for x in clinic.leaves(did)]

    @r.post("/api/admin/doctors/{did}/leave", dependencies=[Depends(require_admin)])
    def admin_add_leave(did: int, body: LeaveIn):
        if not clinic.doctor(did):
            raise HTTPException(404, "No such doctor.")
        affected = clinic.add_leave(did, parse_day(body.day), (body.note or "")[:120] or None)
        return {"ok": True, "affected": [appt_row(a) for a in affected]}

    @r.delete("/api/admin/doctors/{did}/leave/{day}", dependencies=[Depends(require_admin)])
    def admin_remove_leave(did: int, day: str):
        return {"ok": clinic.remove_leave(did, parse_day(day))}

    class ResetPwIn(BaseModel):
        password: str = Field(min_length=6, max_length=100)

    @r.post("/api/admin/doctors/{did}/password", dependencies=[Depends(require_admin)])
    def admin_reset_password(did: int, body: ResetPwIn):
        acc = clinic.account_for_doctor(did)
        if not acc:
            raise HTTPException(404, "This doctor has no login.")
        clinic.set_password_hash(acc["username"], hash_password(body.password))
        return {"ok": True, "username": acc["username"]}

    r.require_admin = require_admin
    return r
