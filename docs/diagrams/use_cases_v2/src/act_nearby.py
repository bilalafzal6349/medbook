import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from lib import D
d = D(1230, 1240, "MedBook: nearby doctor and hospital search (activity diagram)",
      "17 Lahore hospitals, 115 doctors (MedBook Clinic 16 + 99 in the synthetic directory). Ranking: score = rating - 0.1 x km; doctors with a free slot in 7 days first.")
o = d.top - 40
M, R, L = 560, 950, 185
d.start("s", M, o + 110)
d.box("m1", M, o + 180, "Patient: \"ghar ke paas acha\nskin doctor chahiye\"", "patient", w=250, h=56)
d.dec("d0", M, o + 285, "Named a\nhospital?", w=160, h=84)
d.box("h1", R, o + 285, "hospital_doctors(name, dept):\naddress, phone, each doctor's\nrating, fee, days, 3 free slots", "db", w=280, h=72)
d.box("h2", R, o + 400, "Name matches several or\nnone: list hospitals, ask", "ext", w=250, h=56)
d.dec("d1", M, o + 400, "Area and radius\nknown?", w=180, h=88)
d.box("a1", L, o + 400, "Ask in one question:\n\"Kis area mein hain, kitne km\ntak ja sakte hain (3, 5, 10)?\"", "llm", w=250, h=72)
d.box("a2", L, o + 520, "Patient gives area (Johar Town,\nDHA, ماڈل ٹاؤن) or presses\n\"share location\" (GPS)", "patient", w=250, h=72)
d.box("t1", M, o + 520, "find_nearby_doctors(area or\nlat/lon, radius_km, department)", "llm", w=270, h=56)
d.box("t2", M, o + 625, "Code: area -> coordinates; haversine\nkm to each hospital; keep doctors\ninside radius (radius 0-50 km)", "db", w=300, h=72)
d.dec("d2", M, o + 745, "Anyone inside\nthe radius?", w=180, h=88)
d.box("o1", R, o + 745, "Return nearest 3 outside the\nradius; Claude offers them or\na bigger radius", "ext", w=270, h=72)
d.box("t3", M, o + 860, "Rank: rating - 0.1 x km;\nfree slot in next 7 days first;\nreturn top 5 with next_free slot_id", "db", w=300, h=72)
d.box("t4", M, o + 970, "Claude recommends #1 (name, hospital,\nkm, rating, next free time) and\nnames 1-2 others", "llm", w=310, h=72)
d.box("t5", M, o + 1080, "Patient picks one -> booking continues:\nname + phone -> propose_booking -> yes", "patient", w=320, h=56)
d.end("e", M, o + 1165)
A = d.arrow
A("s", "m1", "b", "t"); A("m1", "d0", "b", "t")
A("d0", "h1", lab="yes", lpos=0.4); A("h1", "h2", "b", "t", dash="6 4", lab="not found", lpos=0.5, loff=(40, 0))
A("h1", "t4", "r", "r", via=[(R + 190, o + 285), (R + 190, o + 970)], lab="show list", lpos=(1, 0.5), loff=(0, 0))
A("d0", "d1", "b", "t", lab="no", lpos=0.45, loff=(16, 0))
A("d1", "a1", "l", "r", lab="no", lpos=0.5); A("a1", "a2", "b", "t"); A("a2", "t1", "r", "l")
A("d1", "t1", "b", "t", lab="yes", lpos=0.45, loff=(18, 0))
A("t1", "t2", "b", "t"); A("t2", "d2", "b", "t")
A("d2", "o1", lab="no", lpos=0.4); A("d2", "t3", "b", "t", lab="yes", lpos=0.45, loff=(18, 0))
A("o1", "t4", "b", "r", mode="vh", toff=-10)
A("t3", "t4", "b", "t"); A("t4", "t5", "b", "t"); A("t5", "e", "b", "t")
print(d.save("05_activity_nearby_doctor", sys.argv[1]), d.w, d.h)
