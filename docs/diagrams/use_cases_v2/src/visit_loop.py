import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
W, H = 1500, 830
d = D(W, H, "The visit loop: the medical history updates itself after every visit",
      "Each prescription and report goes into the patient's profile, so the next doctor already has it and the patient carries no papers.")
BW, BH = 330, 112
pos = {"book": (750, 190), "open": (1200, 330), "rx": (1200, 560), "up": (750, 700), "ai": (300, 560), "next": (300, 330)}
cards = {"book": ("patient", "1. Book with the AI agent", "Patient books in the chat and\nshares the profile with the doctor"),
         "open": ("ext", "2. Doctor opens the profile", "AI summary + old reports and\nprescriptions on one screen"),
         "rx": ("ext", "3. Doctor gives a prescription", "New prescription, test report\nor X-ray after the check-up"),
         "up": ("patient", "4. Patient uploads it", "Photo or PDF into the profile;\nSMS reminder if they forget"),
         "ai": ("llm", "5. AI reads it", "Diagnosis, medicines, allergies,\nlab values; patient confirms"),
         "next": ("db", "6. History is up to date", "Next visit, any doctor: everything\nis already there, no papers")}
for k, (kind, head, body) in cards.items():
    cx, cy = pos[k]; f, s_, tc = STYLE[kind]
    d.rect(cx - BW / 2, cy - BH / 2, BW, BH, f, s_, 2, 12)
    d.text(cx, cy - 28, head, 17, "bold", tc)
    d.text(cx, cy + 16, body, 14, color=tc)
    d.nodes[k] = (cx, cy, BW, BH, "box")
hw, hh = BW / 2, BH / 2
d.path([(750 + hw, 190), (1200, 190), (1200, 330 - hh)])
d.path([(1200, 330 + hh), (1200, 560 - hh)])
d.path([(1200, 560 + hh), (1200, 700), (750 + hw, 700)])
d.path([(750 - hw, 700), (300, 700), (300, 560 + hh)])
d.path([(300, 560 - hh), (300, 330 + hh)])
d.path([(300, 330 - hh), (300, 190), (750 - hw, 190)])
d.label(1200, 445, "visit day", 13)
d.label(300, 445, "saved in profile", 13)
d.label(470, 190, "next booking", 13)
d.rect(520, 340, 460, 200, "#FFF8E6", "#C27C0E", 2.5, 16)
d.text(750, 395, "AI Patient Profile", 21, "bold", "#5A3B0A")
d.text(750, 465, "Grows after every visit\nThe patient never has to remember\nor carry old reports", 15, color="#5A3B0A")
print(d.save("10_visit_loop", OUT), d.w, d.h)
