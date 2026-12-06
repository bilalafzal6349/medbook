"""Logins, doctor portal and admin management routes (portal.py). No API key needed."""
from datetime import date

import pytest


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    import main
    main.clinic.reset()
    return TestClient(main.app)


def login(client, user, pw, role=None):
    r = client.post("/api/auth/login", json={"username": user, "password": pw, "role": role})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_username_and_password_helpers():
    import portal
    assert portal.username_for("Dr. Ahmed Raza", 1) == "ahmed.raza"
    assert portal.username_for("Dr. Ahmed Raza", 7, {"ahmed.raza"}) == "ahmed.raza7"
    h = portal.hash_password("s3cret!")
    assert portal.check_password({"role": "doctor", "password_hash": h}, "s3cret!")
    assert not portal.check_password({"role": "doctor", "password_hash": h}, "wrong")
    assert portal.check_password({"role": "doctor", "password_hash": None}, portal.DEFAULT_PASSWORDS["doctor"])
    tok = portal.make_token({"username": "admin", "role": "admin"})
    assert portal.read_token(tok)["r"] == "admin"
    assert portal.read_token(tok[:-2] + "00") is None                  # tampered signature
    assert portal.read_token(portal.make_token({"username": "a", "role": "admin"}, ttl=-1)) is None   # expired


def test_login_rules(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "ahmed.raza", "password": "doctor123",
                                                "role": "admin"}).status_code == 403
    h = login(client, "Ahmed.Raza", "doctor123", "doctor")
    me = client.get("/api/auth/me", headers=h).json()
    assert me["role"] == "doctor" and me["doctor"]["name"] == "Dr. Ahmed Raza"
    assert client.get("/api/auth/me").status_code == 401


def test_doctor_sees_only_own_bookings(client):
    h = login(client, "ahmed.raza", "doctor123", "doctor")
    rows = client.get("/api/doctor/appointments", headers=h).json()
    assert [a["ref"] for a in rows] == ["MB-1042"]
    assert rows[0]["phone"] == "03001234567"                         # the doctor sees the full number
    ov = client.get("/api/doctor/overview", headers=h).json()
    assert ov["counts"]["upcoming"] == 1 and ov["next"]["ref"] == "MB-1042"
    assert ov["doctor"]["username"] == "ahmed.raza" and ov["doctor"]["duty"]
    sched = client.get("/api/doctor/schedule", params={"day": rows[0]["day"]}, headers=h).json()
    assert any(s["state"] == "booked" for s in sched[0]["slots"])
    # another doctor's booking: not found; a future visit cannot be marked done yet
    assert client.post("/api/doctor/appointments/MB-7781/status", json={"status": "completed"},
                       headers=h).status_code == 404
    assert client.post("/api/doctor/appointments/MB-1042/status", json={"status": "completed"},
                       headers=h).status_code == 400
    # doctor routes need a doctor login, not an admin one
    assert client.get("/api/doctor/overview", headers=login(client, "admin", "admin123")).status_code == 401


def test_leave_blocks_new_slots(client):
    import main
    h = login(client, "ahmed.raza", "doctor123", "doctor")
    day = date(2026, 11, 26)   # Thursday, Dr Ahmed Raza works Mon-Sat mornings
    assert main.clinic.free_slots([1], day, day)
    r = client.post("/api/doctor/leave", json={"day": day.isoformat(), "note": "conference"}, headers=h).json()
    assert r["ok"] and r["affected"] == []
    assert main.clinic.free_slots([1], day, day) == []
    assert client.get("/api/doctor/overview", headers=h).json()["leave"][0]["note"] == "conference"
    col = client.get("/api/doctor/schedule", params={"day": day.isoformat()}, headers=h).json()[0]
    assert col["on_leave"] and {s["state"] for s in col["slots"]} == {"leave"}
    assert client.delete(f"/api/doctor/leave/{day.isoformat()}", headers=h).json()["ok"]
    assert main.clinic.free_slots([1], day, day)


def test_admin_routes_need_admin_login(client):
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/doctors",
                      headers=login(client, "ahmed.raza", "doctor123")).status_code == 401
    h = login(client, "admin", "admin123", "admin")
    ov = client.get("/api/admin/overview", headers=h).json()
    assert ov["totals"]["hospitals"] == 17 and ov["totals"]["doctors"] == 115 and ov["totals"]["upcoming"] == 6
    assert len(ov["next_7_days"]) == 7
    assert len(client.get("/api/admin/bookings", params={"q": "sana"}, headers=h).json()) == 1
    assert len(client.get("/api/admin/bookings", params={"hospital_id": 2}, headers=h).json()) == 0
    day = client.get("/api/admin/day", params={"day": "2026-11-24", "hospital_id": 3}, headers=h).json()
    assert day["doctors"] and all(c["doctor"]["hospital_id"] == 3 for c in day["doctors"])


def test_admin_manages_hospitals_doctors_hours(client):
    import main
    h = login(client, "admin", "admin123", "admin")
    hosp = client.post("/api/admin/hospitals", headers=h, json={"name_roman": "Test Hospital", "area": "shadman",
                                                                "rating": 4.1}).json()
    assert hosp["id"] == 18 and hosp["lat"] and hosp["doctors"] == 0
    assert client.post("/api/admin/hospitals", headers=h, json={"name_roman": "Xy", "area": "mars"}).status_code == 400
    doc = client.post("/api/admin/doctors", headers=h, json={
        "name_roman": "dr zainab ali", "department": "dermatology", "hospital_id": hosp["id"], "fee": 1800}).json()
    assert doc["name"] == "Dr. zainab ali" and doc["username"] == "zainab.ali" and doc["duty"] == []
    # hours: overlapping shifts refused, then Mon + Wed 10-12
    bad = [{"weekday": 0, "start_min": 600, "end_min": 720}, {"weekday": 0, "start_min": 700, "end_min": 800}]
    assert client.put(f"/api/admin/doctors/{doc['id']}/duty", headers=h, json={"duty": bad}).status_code == 400
    ok = [{"weekday": 0, "start_min": 600, "end_min": 720}, {"weekday": 2, "start_min": 600, "end_min": 720}]
    doc = client.put(f"/api/admin/doctors/{doc['id']}/duty", headers=h, json={"duty": ok}).json()
    assert len(doc["duty"]) == 2
    mon = date(2026, 11, 30)
    assert len(main.clinic.free_slots([doc["id"]], mon, mon)) == 6
    # the new doctor can log in, and the chat's name matcher knows them at once
    assert login(client, "zainab.ali", "doctor123", "doctor")
    assert main.nlu.doctors.find("Dr Zainab Ali se milna hai") is None   # clinic matcher: MedBook doctors only
    # switch off: no slots, no login, hospital cannot be deleted while it has a doctor
    off = {"name_roman": "Dr. zainab ali", "department": "dermatology", "hospital_id": hosp["id"], "active": False}
    assert client.put(f"/api/admin/doctors/{doc['id']}", headers=h, json=off).json()["active"] is False
    assert main.clinic.free_slots([doc["id"]], mon, mon) == []
    assert client.post("/api/auth/login", json={"username": "zainab.ali", "password": "doctor123"}).status_code == 403
    assert client.delete(f"/api/admin/hospitals/{hosp['id']}", headers=h).status_code == 400
    assert client.delete("/api/admin/hospitals/1", headers=h).status_code == 400
    # password reset
    assert client.post("/api/admin/doctors/1/password", headers=h, json={"password": "newpass1"}).json()["ok"]
    assert client.post("/api/auth/login", json={"username": "ahmed.raza", "password": "doctor123"}).status_code == 401
    assert login(client, "ahmed.raza", "newpass1")
    main.clinic.reset()


def test_admin_status_changes(client):
    import main
    h = login(client, "admin", "admin123", "admin")
    # a past visit can be marked done; afterwards the slot is no longer 'booked'
    past = main.clinic.book(1, date(2026, 11, 23), 10 * 60 + 40, "Test", "03001112223")
    assert past is not None
    import clinic_db
    main.clinic.db.run("UPDATE appointments SET day=? WHERE ref=?", (date(2026, 11, 21), past["ref"]))
    assert client.post(f"/api/admin/appointments/{past['ref']}/status", headers=h,
                       json={"status": "no_show"}).json()["status"] == "no_show"
    assert client.post("/api/admin/appointments/MB-1042/status", headers=h,
                       json={"status": "cancelled"}).json()["status"] == "cancelled"
    assert client.post("/api/admin/appointments/MB-1042/status", headers=h,
                       json={"status": "cancelled"}).status_code == 400
    assert clinic_db.now_pkt().date() == date(2026, 11, 23)
    main.clinic.reset()


def test_old_staff_routes_accept_admin_login(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "ADMIN_TOKEN", "s3cret")
    assert client.get("/api/admin/schedule").status_code == 401
    h = login(client, "admin", "admin123")
    assert client.get("/api/admin/schedule", headers=h).status_code == 200
    assert client.get("/api/appointments", headers=h).json()[0]["phone"].isdigit()
    assert client.get("/api/admin/overview", headers={"X-Admin-Token": "s3cret"}).status_code == 200
