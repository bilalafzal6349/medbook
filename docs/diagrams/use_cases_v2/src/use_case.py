import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D
OUT = sys.argv[1]
d = D(1900, 1530, "MedBook: UML use case diagram",
      "Solid ovals are implemented in the current code; dashed ovals are proposed future work. Claude agent supports every chat use case (UC-01 to UC-13, UC-23).")
T = d.top
d.rect(280, T + 20, 1300, 1365, "#FCFDFF", "#2E4A6B", 2, 14)
d.text(300, T + 44, "MedBook system", 17, "bold", "#2E4A6B", anchor="start")
A, B, C = 560, 960, 1340
W = 250
pat = [("u01", "UC-01 Book appointment"), ("u05", "UC-05 Cancel appointment"), ("u06", "UC-06 Reschedule appointment"),
       ("u07", "UC-07 Check appointment"), ("u08", "UC-08 Ask clinic information"), ("u09", "UC-09 Find nearby doctor"),
       ("u10", "UC-10 See a hospital's\ndoctors and free slots"), ("u11", "UC-11 Talk by voice,\nhear the reply"), ("u13", "UC-13 Stop or restart chat")]
pat_p = [("u24", "UC-24 Upload reports /\nprescriptions"), ("u25", "UC-25 Record and check\nBP and sugar")]
y0 = T + 110
for i, (id, t) in enumerate(pat):
    d.oval(id, A, y0 + i * 74, t, W, 56)
for i, (id, t) in enumerate(pat_p):
    d.oval(id, A, y0 + (len(pat) + i) * 74, t, W, 56, kind="proposed")
adm = [("u15", "UC-15 View daily schedule", "usecase"), ("u16", "UC-16 Cancel booking\nfor a patient", "usecase"),
       ("u17", "UC-17 Reminder log /\nsend due reminders now", "usecase"), ("u18", "UC-18 Reset demo database", "usecase"),
       ("u22", "UC-22 Manage doctors,\nhospitals, duty hours", "proposed"), ("u21", "UC-21 Mark leave /\nblock slots", "proposed")]
ya = T + 940
for i, (id, t, k) in enumerate(adm):
    d.oval(id, A, ya + i * 74, t, W, 56, kind=k)
d.oval("u02", B, T + 110, "UC-02 Route symptom\nto department", W, 56, kind="inc")
d.oval("u03", B, T + 290, "UC-03 Search free slots", W, 56, kind="inc")
d.oval("u04", B, T + 440, "UC-04 Confirm with\nyes / no", W, 56, kind="inc")
d.oval("u12", B, T + 640, "UC-12 Detect emergency,\nshow Rescue 1122 advice", W + 20, 60)
d.oval("u20", B, T + 1190, "UC-20 Doctor views\nown appointments", W, 56, kind="proposed")
d.oval("u23", C, T + 755, "UC-23 Refuse off-topic request,\nsteer back to health help", W + 20, 58)
d.oval("u19", C, T + 640, "UC-19 Log XLM-R vs\nClaude disagreements", W, 56)
d.oval("u14", C, T + 870, "UC-14 Send appointment\nreminders (SMS)", W, 56)

d.actor("pat", 130, y0 + 5 * 74, "Patient", sub="text or voice\nUrdu / Roman / English")
d.actor("adm", 130, ya + 2.5 * 74, "Clinic admin /", sub="receptionist")
d.sysbox("llm", 1750, T + 300, "Claude agent", "Haiku, tools", 150, 70)
d.sysbox("xl", 1750, T + 640, "XLM-R NLU", "hint only", 150, 64)
d.sysbox("rem", 1750, T + 820, "Reminder", "every 5 min", 150, 64)
d.sysbox("sms", 1750, T + 930, "SMS gateway", "log / webhook / Twilio", 150, 64)
d.actor("doc", 1750, T + 1210, "Doctor")

for id, _ in pat + pat_p: d.line("pat", id, "c", "l")
for id, _, _ in adm: d.line("adm", id, "c", "l")
for id in ["u02", "u03", "u04", "u12", "u19", "u23"]: d.line("llm", id, "l", "r")
d.line("xl", "u19", "l", "r"); d.line("xl", "u02", "l", "r")
d.line("rem", "u14", "l", "r"); d.line("sms", "u14", "l", "r")
d.line("doc", "u20", "c", "r"); d.line("doc", "u21", "c", "r")

def rel(a, b, t, fs="r", ts="l", lpos=0.5, loff=(0, 0)):
    d.arrow(a, b, fs, ts, mode="s", dash="6 4", head="aho", lab=t, lpos=lpos, loff=loff, lsize=11)
rel("u01", "u02", "«include»", lpos=0.55)
rel("u01", "u03", None)
rel("u01", "u04", None)
rel("u05", "u04", None)
rel("u06", "u03", None)
rel("u06", "u04", None)
rel("u09", "u03", None)
rel("u10", "u03", None)
rel("u12", "u01", "«extend»", "t", "r", lpos=0.12, loff=(0, 0))
rel("u17", "u14", "«include»", lpos=0.6)
d.text(B, T + 720, "every dashed arrow into UC-02, UC-03, UC-04 is «include»", 11.5, color="#555", italic=True)
# legend
ly = T + 1415
d.add(f'<ellipse cx="320" cy="{ly}" rx="26" ry="13" fill="#EAF3FF" stroke="#2E4A6B" stroke-width="1.5"/>'); d.text(354, ly, "Patient or staff goal", 12.5, anchor="start")
d.add(f'<ellipse cx="560" cy="{ly}" rx="26" ry="13" fill="#FFF4DD" stroke="#2E4A6B" stroke-width="1.5"/>'); d.text(594, ly, "Included step", 12.5, anchor="start")
d.add(f'<ellipse cx="760" cy="{ly}" rx="26" ry="13" fill="#fff" stroke="#2E4A6B" stroke-width="1.5" stroke-dasharray="6 4"/>'); d.text(794, ly, "Proposed (not built)", 12.5, anchor="start")
d.path([(990, ly), (1040, ly)], "6 4", head="aho"); d.text(1050, ly, "«include» / «extend»", 12.5, anchor="start")
print(d.save("02_use_case_diagram", OUT), d.w, d.h)
