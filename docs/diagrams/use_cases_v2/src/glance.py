import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
W, H = 1600, 1040
d = D(W, H, "MedBook at a glance",
      "An AI agent that remembers each patient's medical history for them, and books the right doctor through a conversation.")
def card(x, y, w, h, k, head, body, hs=18, bs=14, dash=None):
    f, s_, tc = STYLE[k]
    d.rect(x, y, w, h, "#FFFFFF" if dash else f, s_, 2, 12, dash)
    d.text(x + w / 2, y + 30, head, hs, "bold", tc)
    d.text(x + w / 2, y + 30 + (h - 30) / 2, body, bs, color=tc)
# patient profile band (main feature)
f, s_, tc = STYLE["patient"]
d.rect(40, 110, 1520, 150, "#FFF8E6", "#C27C0E", 3, 14)
d.text(800, 142, "AI Patient Profile: the patient never has to remember their history", 22, "bold", "#5A3B0A")
cols = [("Builds itself (proposed)", "AI reads uploaded prescriptions and reports\nand saves what the patient tells the agent"),
        ("Never forgotten, never lost", "Old illnesses, allergies, medicines and\nreports stay in one place, no papers"),
        ("AI summary for the doctor (proposed)", "Shared with the booked doctor only with\nconsent; every view is logged")]
for i, (h_, b_) in enumerate(cols):
    cx = 300 + i * 500
    d.text(cx, 180, h_, 16, "bold", "#5A3B0A"); d.text(cx, 222, b_, 14, color="#5A3B0A")
d.add('<g transform="translate(0,180)">')
card(40, 170, 330, 330, "patient", "Patient", "Types or speaks in\nUrdu script, Roman Urdu,\nEnglish or a mix\n\n\"mujhe kal skin\nspecialist ko\ndikhana hai\"\n\nWeb chat or microphone")
# MedBook core container
d.rect(450, 130, 640, 410, "#F5FBF8", STYLE["bot"][1], 2, 14)
d.text(770, 160, "MedBook AI agent", 20, "bold", STYLE["bot"][2])
card(480, 185, 580, 100, "llm", "1. Understands any language", "Claude AI agent reads Urdu, Roman Urdu, English or a mix,\ntyped or spoken, and asks for what is missing", hs=16, bs=13.5)
card(480, 300, 580, 100, "alert", "2. AI triage and safety", "Symptom -> right department (8 departments)\nEmergency (\"seene mein dard\") -> fixed Rescue 1122 advice", hs=16, bs=13.5)
card(480, 415, 580, 100, "db", "3. Acts only on real data", "Offers only real free slots from the database\nWrites a booking only after the patient says \"haan\"", hs=16, bs=13.5)
# outcomes
ox, ow, oh = 1170, 390, 88
outs = [("Book, cancel, reschedule", "Booking number MB-xxxx"),
        ("Right department", "AI triage from the symptom"),
        ("Nearby doctors", "17 hospitals in Lahore, by distance"),
        ("SMS reminders", "A day before and on the day")]
for i, (h_, b_) in enumerate(outs):
    y = 140 + i * 100
    card(ox, y, ow, oh, "patient", h_, b_, hs=16, bs=13.5)
d.text(ox + ow / 2, 128, "What the patient gets", 14, "bold", "#444")
# arrows
d.path([(370, 335), (450, 335)])
d.path([(1090, 335), (1170, 335)])
d.path([(1365, 540), (1365, 600)], head="ah")
d.path([(600, 540), (600, 600)], head="ah")
d.path([(940, 540), (940, 600)], head="ah")
d.label(770, 570, "same database", 13)
d.label(1365, 570, "profile shared at booking", 13)
# bottom row: staff + proposed
by, bh = 600, 150
card(450, by, 300, bh, "ext", "Doctor portal", "Doctor profile: qualifications,\nexperience, specialty, fee\nOpens the patient profile", hs=16, bs=13.5)
card(790, by, 300, bh, "admin", "Admin dashboard", "Hospitals, doctors, hours\nAll bookings, by status\nSends reminders now", hs=16, bs=13.5)
card(1170, by, 390, bh, "ext", "Doctor sees the profile", "AI summary + whole history on one screen\nOnly with the patient's consent\nPatient gets an SMS for each view", hs=16, bs=13.5)
d.add("</g>")
d.path([(205, 260), (205, 350)], head="ah", tail=True)
d.label(205, 300, "uploads history", 13)
# legend
ly = 990
items = [("patient", "Patient side"), ("bot", "MedBook AI agent"), ("llm", "AI models"), ("alert", "Safety"),
         ("db", "Database and guards"), ("ext", "Doctor"), ("admin", "Clinic admin")]
lx = 40
for k, t in items:
    f, s_, tc = STYLE[k]; d.rect(lx, ly - 11, 26, 22, f, s_, 1.4, 5); d.text(lx + 34, ly, t, 13, anchor="start"); lx += 50 + len(t) * 7.6
d.rect(lx, ly - 11, 26, 22, "#FFF8E6", "#C27C0E", 2, 5); d.text(lx + 34, ly, "AI Patient Profile", 13, anchor="start")
print(d.save("00_medbook_at_a_glance", OUT), d.w, d.h)
