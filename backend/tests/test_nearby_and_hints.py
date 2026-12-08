"""XLM-R as a hint (never a gate) and the hospital directory tools (find_nearby_doctors, hospital_doctors).
Scripted fake LLM from test_llm_agent.py, so no API key and no cost. Clock: Mon 23 Nov 2026 09:00."""
import json
import sqlite3

import pytest

import directory
from clinic_db import Clinic
from llm_agent import LLMDialogueManager
from nlu import NLU
from test_llm_agent import Scripted, booked, last_context


class ForcedNLU:
    """The real NLU, but with XLM-R's intent forced (to play a wrong or unsure model)."""

    def __init__(self, real):
        self.real, self.force = real, None
        self.engine_name = real.engine_name

    def parse(self, text):
        p = self.real.parse(text)
        if self.force:
            p["intent"], p["intent_conf"] = self.force
            p["department"], p["department_conf"] = None, 0.0
        return p

    def department_of(self, text):
        return self.real.department_of(text)


@pytest.fixture(scope="module")
def real_nlu():
    return NLU(Clinic().doctors())


@pytest.fixture()
def dm(real_nlu, tmp_path):
    return LLMDialogueManager(ForcedNLU(real_nlu), Clinic(tmp_path / "c.db"), Scripted())


# ---------------------------------------------------------------- XLM-R is a hint, not a gate
def test_wrong_xlmr_intent_still_reaches_llm_and_is_logged(dm, tmp_path, monkeypatch):
    log = tmp_path / "dis.jsonl"
    monkeypatch.setenv("MEDBOOK_DISAGREEMENT_LOG", str(log))
    dm.nlu.force = ("greet", 0.97)    # XLM-R is wrong (and sure of it)
    dm.provider.add(("tools", [("search_slots", {"department": "orthopedics", "date_from": "2026-11-24"})]),
                    ("final", "Ye slots hain", "book", "slot_choice"))
    r = dm.handle("s", "mere ghutne mein dard hai kal ka time chahiye")
    ctx = last_context(dm)
    assert "mere ghutne mein dard hai kal ka time chahiye" in ctx       # raw words always go to the LLM
    assert "routing hint: orthopedics" in ctx                           # symptom not hidden by the wrong intent
    assert "XLM-R hint (may be wrong): intent=greet" in ctx
    assert r["disagreement"]["intent"] == {"xlmr": "greet", "conf": 0.97, "llm_task": "book"}
    row = json.loads(log.read_text(encoding="utf-8").strip())
    assert row["intent"]["llm_task"] == "book" and row["text"].startswith("mere ghutne")


def test_low_confidence_is_marked_in_context(dm):
    dm.nlu.force = ("book_appointment", 0.41)
    dm.provider.add(("final", "Kis department mein?", "book", "DEPARTMENT"))
    r = dm.handle("s", "appointment chahiye")
    assert "low confidence" in last_context(dm) and r["disagreement"] is None


def test_xlmr_confirm_counts_as_yes_only_when_very_sure(dm):
    p = dm.provider
    for conf, should_book in ((0.60, False), (0.95, True)):
        dm.nlu.force = None
        p.add(("tools", [("search_slots", {"department": "ent", "date_from": "2026-11-24"})]),
              ("final", "1, 2, 3", "book", "slot_choice"))
        dm.handle(f"s{conf}", "kal ENT")
        p.add(("tools", [("propose_booking", {"slot_id": "S1", "patient_name": "Sara", "phone": "03211234567"})]),
              ("final", "Theek?", "book", "confirm"))
        dm.handle(f"s{conf}", "pehla, Sara 03211234567")
        dm.nlu.force = ("confirm", conf)
        p.add(("tools", [("confirm_pending", {})]), ("final", "ok", "none", "none"))
        dm.handle(f"s{conf}", "chalo phir")            # no yes word: only XLM-R says "confirm"
        assert (len(booked(dm)) == 1) == should_book, conf


# ---------------------------------------------------------------- directory data
def test_directory_seed():
    c = Clinic(":memory:")
    assert len(c.hospitals()) == len(directory.HOSPITALS) and len(c.doctors()) == 16
    every = c.doctors(hospital_id="all")
    assert len(every) > 100 and len({d["name_roman"] for d in every}) == len(every)
    assert all(d["rating"] for d in every) and all(c.duty(d["id"]) for d in every)
    assert all(d["name_urdu"].startswith("ڈاکٹر") for d in every)
    gyn = [d for d in every if d["department"] == "gynecology" and d["hospital_id"] != 1]
    assert gyn and all(d["name_roman"].split()[1] in {f for f, _ in directory.FEMALE} for d in gyn)


def test_old_database_gets_the_directory(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE departments (key TEXT PRIMARY KEY, name_en TEXT, name_roman TEXT, name_urdu TEXT, fee INTEGER);
        CREATE TABLE doctors (id INTEGER PRIMARY KEY, name_roman TEXT, name_urdu TEXT, department TEXT);
        INSERT INTO departments VALUES ('ent', 'ENT', 'ENT', 'ای این ٹی', 2000);
        INSERT INTO doctors VALUES (9, 'Dr. Tariq Mehmood', 'ڈاکٹر طارق محمود', 'ent');""")
    con.commit()
    con.close()
    c = Clinic(path)
    assert c.doctor(9)["hospital_id"] == 1 and c.doctor(9)["rating"]
    assert len(c.hospitals()) == len(directory.HOSPITALS) and len(c.doctors(hospital_id="all")) >= 100


def test_find_area():
    assert directory.find_area("main joher town mein rehta hoon") == "johar_town"
    assert directory.find_area("DHA phase 5") == "dha"
    assert directory.find_area("ماڈل ٹاؤن کے پاس") == "model_town"
    assert directory.find_area("I cant come today") is None


def test_find_hospitals_by_name(tmp_path):
    c = Clinic(tmp_path / "h.db")
    assert [h["id"] for h in c.find_hospitals("johar town medical wala")] == [3]
    assert [h["id"] for h in c.find_hospitals("ڈیفنس فیملی ہسپتال")] == [4]
    assert len(c.find_hospitals("gulberg")) == 2          # MedBook Clinic and Gulberg Care Hospital


# ---------------------------------------------------------------- find_nearby_doctors
def nearby(dm, sid="s", **args):
    dm.provider.add(("tools", [("find_nearby_doctors", args)]), ("final", "Ye doctor qareeb hain", "book", "slot_choice"))
    return dm.handle(sid, "mujhe nazdeek koi achha doctor chahiye")["tool_calls"][0]


def test_nearby_ranked_best_first_within_radius(dm):
    c = nearby(dm, area="Johar Town", radius_km=6, department="cardiology")
    out = c["output"]
    assert not c["error"] and out["doctors"] and out["recommended"] == out["doctors"][0]
    assert all(d["distance_km"] <= 6 and d["department"] == "cardiology" for d in out["doctors"])
    with_slot = [d for d in out["doctors"] if d["next_free"]]
    assert [d["score"] for d in with_slot] == sorted((d["score"] for d in with_slot), reverse=True)
    for d in out["doctors"]:   # score = rating - 0.1 per km
        assert d["score"] == pytest.approx(d["rating"] - 0.1 * d["distance_km"], abs=0.06)
    assert dm.sessions.get("s").location["label"] == "Johar Town"


def test_nearby_slot_can_be_booked_and_summary_names_the_hospital(dm):
    out = nearby(dm, area="DHA", radius_km=5, department="dermatology")["output"]
    rec = out["recommended"]
    assert rec and rec["hospital_id"] != 1 and rec["next_free"]["slot_id"].startswith("S")
    dm.provider.add(("tools", [("propose_booking", {"slot_id": rec["next_free"]["slot_id"], "patient_name": "Hira",
                                                    "phone": "03001112233"})]), ("final", "Theek?", "book", "confirm"))
    r = dm.handle("s", "pehla wala theek hai, Hira 03001112233")
    assert rec["hospital"] in r["reply"]                   # the fixed summary says which hospital
    dm.provider.add(("tools", [("confirm_pending", {})]), ("final", "Ho gaya", "none", "none"))
    r = dm.handle("s", "ji haan")
    b = booked(dm)
    assert len(b) == 1 and b[0]["doctor_id"] == rec["id"] and rec["hospital"] in r["reply"]


def test_nearby_nothing_in_radius_gives_nearest_outside(dm):
    out = nearby(dm, area="Bahria Town", radius_km=1, department="ent")["output"]
    assert out["doctors"] == [] and out["recommended"] is None and "within 1 km" in out["note"]
    outside = out["nearest_outside_radius"]
    assert outside and [d["distance_km"] for d in outside] == sorted(d["distance_km"] for d in outside)


def test_nearby_without_department_lists_hospitals(dm):
    out = nearby(dm, area="Model Town", radius_km=3)["output"]
    kms = [h["distance_km"] for h in out["hospitals_in_radius"]]
    assert kms and kms == sorted(kms) and max(kms) <= 3


def test_nearby_unknown_area_and_bad_radius(dm):
    c = nearby(dm, area="Timbuktu", radius_km=5, department="ent")
    assert c["error"] and "Johar Town" in c["output"]["known_areas"]
    c = nearby(dm, area="DHA", radius_km=500, department="ent")
    assert c["error"] and "radius_km" in c["output"]["error"]


def test_shared_location_from_api_is_used(dm):
    dm.provider.add(("tools", [("find_nearby_doctors", {"radius_km": 4, "department": "pediatrics"})]),
                    ("final", "ok", "book", "slot_choice"))
    r = dm.handle("s", "bachay ke liye nazdeek doctor", location={"lat": 31.4690, "lon": 74.2730})
    assert "patient location: shared location" in last_context(dm)
    assert not r["tool_calls"][0]["error"] and r["tool_calls"][0]["output"]["doctors"]


def test_nearby_without_any_location_asks(dm):
    c = nearby(dm, radius_km=5, department="ent")
    assert c["error"] and "location unknown" in c["output"]["error"]


# ---------------------------------------------------------------- hospital_doctors, search_slots per hospital
def hospital(dm, **args):
    dm.provider.add(("tools", [("hospital_doctors", args)]), ("final", "Ye doctor hain", "book", "slot_choice"))
    return dm.handle("s", "Johar Town Medical Complex mein kaun kaun se doctor hain")["tool_calls"][0]


def test_hospital_doctors_all_with_availability(dm):
    out = hospital(dm, hospital="Johar Town Medical Complex")["output"]
    ids = {d["id"] for d in out["doctors"]}
    assert out["hospital_id"] == 3 and ids == {d["id"] for d in dm.clinic.doctors(hospital_id=3)}
    for d in out["doctors"]:
        assert d["days"] and d["hours"] and d["rating"]
        assert len(d["free_slots"]) <= 3 and all(s["slot_id"] in dm.sessions.get("s").offered for s in d["free_slots"])
    assert any(d["free_slots"] for d in out["doctors"])


def test_hospital_doctors_department_and_ambiguous_name(dm):
    out = hospital(dm, hospital="johar town medical", department="pediatrics")["output"]
    assert out["doctors"] and all(d["department"] == "pediatrics" for d in out["doctors"])
    c = hospital(dm, hospital="gulberg")
    assert c["error"] and len(c["output"]["hospitals"]) == 2
    c = hospital(dm, hospital="Mayo")
    assert c["error"] and len(c["output"]["hospitals"]) == len(directory.HOSPITALS)


def test_search_slots_defaults_to_medbook_clinic(dm):
    dm.provider.add(("tools", [("search_slots", {"department": "ent", "date_from": "2026-11-24"}),
                               ("search_slots", {"department": "ent", "date_from": "2026-11-24", "hospital_id": 4})]),
                    ("final", "ok", "book", "slot_choice"))
    r = dm.handle("s", "kal ENT")
    clinic_ids = {d["id"] for d in dm.clinic.doctors()}
    assert {s["doctor_id"] for s in r["tool_calls"][0]["output"]["slots"]} <= clinic_ids
    other = r["tool_calls"][1]["output"]["slots"]
    assert other and all(dm.clinic.doctor(s["doctor_id"])["hospital_id"] == 4 for s in other)
    assert all("Defence Family Hospital" in s["doctor"] for s in other)


# ---------------------------------------------------------------- the LLM's own emergency check
def test_llm_flags_emergency_without_keyword(dm, tmp_path, monkeypatch):
    """No keyword and XLM-R says something else, but Claude judges an emergency: 1122 advice in code, task stopped,
    mismatch logged."""
    log = tmp_path / "dis.jsonl"
    monkeypatch.setenv("MEDBOOK_DISAGREEMENT_LOG", str(log))
    dm.nlu.force = ("book_appointment", 0.93)
    msg = "ammi ka chehra ek taraf latak gaya hai aur bol nahi pa rahi, doctor ka time chahiye"
    dm.provider.add(("final", "Ye stroke ho sakta hai, foran hospital jayen.", "none", "none", True))
    r = dm.handle("s", msg)
    assert r["reply"].startswith("Ye emergency lag rahi hai") and "1122" in r["reply"]
    assert "foran hospital" in r["reply"] and r["state"]["task"] is None
    assert r["disagreement"]["emergency"] == {"keyword": None, "xlmr": None, "llm": True}
    assert json.loads(log.read_text(encoding="utf-8").strip())["emergency"]["llm"] is True


def test_llm_emergency_drops_a_proposal_in_the_same_turn(dm):
    p = dm.provider
    p.add(("tools", [("search_slots", {"department": "ent", "date_from": "2026-11-24"})]),
          ("final", "1, 2, 3", "book", "slot_choice"))
    dm.handle("s", "kal ENT")
    p.add(("tools", [("propose_booking", {"slot_id": "S1", "patient_name": "Sara", "phone": "03211234567"})]),
          ("final", "Pehle hospital jayen", "none", "none", True))
    r = dm.handle("s", "pehla wala, Sara 03211234567, aur bache ne galti se dawai ki puri sheeshi pee li")
    assert "Book kar doon?" not in r["reply"] and r["state"]["pending"] is None and "1122" in r["reply"]
    p.add(("tools", [("confirm_pending", {})]), ("final", "ok", "none", "none"))
    dm.handle("s", "ji haan")
    assert not booked(dm)


def test_keyword_alert_stays_when_llm_disagrees(dm):
    """Safety net: a keyword hit keeps the 1122 advice even if Claude says it is not an emergency (logged)."""
    dm.provider.add(("final", "Ye purani baat lagti hai, follow-up ke liye time dekh leta hoon.", "book", "DATE", False))
    r = dm.handle("s", "abbu pichle mahine behosh ho gaye thay, ab checkup chahiye")
    assert "1122" in r["reply"] and r["disagreement"]["emergency"]["llm"] is False
    assert r["disagreement"]["emergency"]["keyword"]


def test_no_emergency_anywhere_no_alert(dm):
    dm.nlu.force = ("book_appointment", 0.95)
    dm.provider.add(("final", "Kis din?", "book", "DATE", False))
    r = dm.handle("s", "skin specialist ka time chahiye")
    assert "1122" not in r["reply"] and (r["disagreement"] or {}).get("emergency") is None


# ---------------------------------------------------------------- scope: health and the clinic only
def test_off_topic_gets_fixed_refusal_roman_and_urdu(dm):
    dm.provider.add(("final", "def add(a, b): return a + b", "none", "none", False, True))
    r = dm.handle("s", "python mein do numbers add karne ka code likh do")
    assert "def add" not in r["reply"] and r["reply"].startswith("Maaf kijiye, main sirf sehat")
    assert any("off topic" in t for t in r["trace"])
    dm.provider.add(("final", "پاکستان کا دارالحکومت اسلام آباد ہے", "none", "none", False, True))
    r = dm.handle("u", "پاکستان کا دارالحکومت کیا ہے؟")
    assert "اسلام آباد" not in r["reply"] and r["reply"].startswith("معذرت، میں صرف صحت")


def test_off_topic_mid_booking_keeps_the_booking(dm):
    dm.provider.add(("final", "Patient ka naam bata dein.", "book", "PATIENT_NAME"))
    dm.handle("s", "kal skin specialist ko dikhana hai")
    dm.provider.add(("final", "Kal cricket match Pakistan jeeta", "none", "none", False, True))
    r = dm.handle("s", "kal ka match kaun jeeta?")
    assert "cricket" not in r["reply"] and "appointment book kar raha hoon" in r["reply"]
    assert r["state"]["task"] == "book" and r["state"]["awaiting"] == "PATIENT_NAME"


def test_emergency_beats_off_topic_and_health_questions_pass(dm):
    dm.provider.add(("final", "Foran 1122 par call karein", "none", "none", True, True))
    r = dm.handle("s", "dost ne bohat saari neend ki goliyan kha li hain")
    assert "1122" in r["reply"] and "main sirf sehat" not in r["reply"]
    dm.provider.add(("final", "Ji, blood test se pehle 8 se 10 ghante kuch na khayen.", "none", "none", False, False))
    r = dm.handle("t", "blood test se pehle khali pait aana hai?")
    assert "8 se 10 ghante" in r["reply"]
