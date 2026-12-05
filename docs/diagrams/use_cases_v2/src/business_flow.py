import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
LW, CW, LH = 170, 186, 156
lanes = [("Patient", "web chat / mic", "patient"), ("MedBook bot", "chat UI, XLM-R, Claude agent", "bot"),
         ("Code guards +\nclinic DB", "tools, checks, SQLite / Postgres", "db"), ("Reminder service", "worker + SMS gateway", "ext"),
         ("Hospital / doctor", "17 hospitals, 115 doctors", "ext"), ("Clinic admin /\nreceptionist", "staff page /admin", "admin")]
W = LW + 110 + 14 * CW + 110
d = D(W, 0, "MedBook: end-to-end business process flow",
      "One patient journey from first message to the visit. Only health and clinic requests are served. Book, cancel and reschedule share the same propose -> yes -> write steps.")
T = d.top + 12
d.h = T + len(lanes) * LH + 70
x = lambda c: LW + 110 + c * CW
y = lambda l: T + l * LH + LH / 2
bg = ["#F7FAFF", "#F5FBF8", "#FFFCF5", "#F8F8F8", "#FAFAFA", "#FBF7F2"]
for i, (n, sub, k) in enumerate(lanes):
    d.rect(10, T + i * LH, W - 20, LH, bg[i], "#9AA5B1", 1.2)
    d.rect(10, T + i * LH, LW, LH, STYLE[k][0], "#9AA5B1", 1.2)
    d.text(10 + LW / 2, y(i) - 8, n, 15, "bold", STYLE[k][2])
    d.text(10 + LW / 2, y(i) + (26 if "\n" in n else 18), sub, 11, color="#555")

B = lambda id, c, l, t, k, **kw: d.box(id, x(c), y(l), t, k, **kw)
d.start("s", x(0), y(0))
B("p1", 1, 0, "Types or speaks a\nmessage (Urdu, Roman\nUrdu, English, mixed)", "patient")
B("b1", 1, 1, "Voice -> text (Whisper)\nXLM-R hints +\nemergency keywords", "bot")
d.dec("em", x(2), y(1), "Emergency?\nkeyword, XLM-R\nor Claude", w=172, h=100)
B("e1", 2, 0, "Fixed Rescue 1122\nadvice; patient calls\n1122 / goes to ER", "alert")
d.end("ee", x(3) - 40, y(0))
B("b2", 3, 1, "Claude agent reads\nmessage + hints and\ndecides the task", "llm")
d.dec("sc", x(4), y(1), "Health or\nclinic related?", w=150, h=92)
B("ot", 4, 0, "Fixed polite refusal:\nonly health & clinic\nhelp; booking kept", "guard")
d.dec("task", x(5), y(1), "Task?", w=120, h=80, size=13)
B("info", 5, 0, "Gets clinic info\n(address, hours, fee)\nfrom clinic_info", "patient")
d.end("ie", x(6) - 40, y(0))
B("fa", 5, 2, "find_appointment\nby MB-xxxx or phone", "db")
B("b3", 6, 1, "Routes symptom to\ndepartment; asks day,\ntime (area + radius)", "llm")
B("s1", 6, 2, "Search real free slots:\nclinic, nearby (rating\n- 0.1/km) or hospital", "db")
B("b4", 7, 1, "Offers up to 4\nnumbered slots\n(real slot_ids only)", "llm")
B("p2", 7, 0, "Picks a slot, gives\nname + phone", "patient")
B("b5", 8, 1, "propose_*: fixed\nsummary shown,\nasks for a yes", "bot")
B("p3", 9, 0, "Replies\n\"ji / haan\" or \"nahi\"", "patient")
d.dec("yes", x(9), y(2), "Next message\nis a yes?\nYES_RE / NO_RE", w=190, h=108)
d.dec("free", x(10), y(2), "Slot still free?\nrow lock +\nUNIQUE index", w=172, h=104)
B("w", 11, 2, "Write booking /\ncancel / move\n-> MB-xxxx", "db")
B("b6", 11, 1, "Shows result in the\npatient's script", "bot")
B("p4", 11, 0, "Gets booking\nnumber MB-xxxx", "patient")
B("r1", 12, 3, "Every 5 min: SMS a day\nbefore (3-24 h) and\nsame day (< 3 h)", "ext")
B("p5", 12, 0, "Gets SMS reminder\nin own language", "patient")
d.dec("pl", x(13), y(0), "Plans\nchanged?", w=120, h=80)
B("h1", 13, 4, "Doctor sees patient\nat the booked slot", "ext")
d.end("he", x(14), y(4))
B("a1", 11, 5, "Sees booking on the\ndaily schedule:\nfree / booked / past", "admin")
B("a2", 12, 5, "Cancels for a phone\ncaller; presses \"send\ndue reminders now\"", "admin")

A = d.arrow
A("s", "p1")
A("p1", "b1", "b", "t")
A("b1", "em")
A("em", "e1", "t", "b", lab="yes", lpos=0.45)
A("e1", "ee")
A("em", "b2", lab="no", lpos=0.45)
A("b2", "sc")
A("sc", "ot", "t", "b", lab="no: off-topic", lpos=0.45)
A("sc", "task", lab="yes", lpos=0.5)
A("ot", "p1", "t", "t", via=[(x(4), T + 30), (x(1) + 30, T + 30)], toff=30, dash="6 4", lab="asks again", lpos=(1, 0.5))
A("task", "info", "t", "b", lab="info", lpos=0.45)
A("info", "ie")
A("task", "fa", "b", "t", lab="cancel /\nreschedule /\ncheck", lpos=0.5)
A("task", "b3", lab="book", lpos=0.5)
A("b3", "s1", "b", "t")
A("s1", "b4", "r", "b", mode="hv", toff=-30)
A("b4", "p2", "t", "b")
A("p2", "b5", "r", "t", mode="hv", toff=-30)
A("b5", "p3", "r", "b", mode="hv", toff=-40)
A("p3", "yes", "b", "t", via=[(x(9), y(1) - 20), (x(9) + 0.0, y(1) + 20)])  # straight down through lane 1 gap
A("fa", "b5", "b", "b", via=[(x(5), y(2) + 50), (x(8) + 30, y(2) + 50)], toff=30, lab=None)
A("yes", "b4", "l", "b", via=[(x(7) + 30, y(2))], toff=30, lab="no / change", lpos=(0, 0.45), loff=(0, -12))
A("yes", "free", lab="yes", lpos=0.5)
A("free", "s1", "b", "b", via=[(x(10), y(2) + 66), (x(6), y(2) + 66)], lab="taken: search again", lpos=(1, 0.3), loff=(0, 0))
A("free", "w", lab="free", lpos=0.5)
A("w", "b6", "t", "b")
A("b6", "p4", "t", "b")
A("w", "r1", "r", "t", mode="hv", toff=-40)
A("w", "a1", "b", "t", dash="6 4")
A("r1", "p5", "t", "b", foff=40, toff=40)
A("p5", "pl")
A("pl", "p1", "t", "t", via=[(x(13), T + 14), (x(1), T + 14)], lab="yes: cancel / reschedule in chat (same yes-check)", lpos=(1, 0.5))
A("pl", "h1", "b", "t", lab="no: visits", lpos=0.62)
A("h1", "he")
A("a2", "r1", "t", "b", dash="6 4", lab="send now", lpos=0.5, foff=30, toff=30)
A("a2", "w", "t", "b", via=[(x(12) - 50, y(4) + 50), (x(11) + 50, y(4) + 50)], dash="6 4", foff=-50, toff=50, lab="cancel", lpos=(1, 0.5))

# legend
ly = T + len(lanes) * LH + 34
items = [("patient", "Patient action"), ("bot", "Bot / code step"), ("llm", "Claude agent decision"), ("db", "Guard or database"),
         ("ext", "Outside the chat"), ("alert", "Safety alert"), ("admin", "Staff action")]
lx = 30
for k, t in items:
    f, s_, tc = STYLE[k]; d.rect(lx, ly - 11, 26, 22, f, s_, 1.4, 5); d.text(lx + 34, ly, t, 12.5, anchor="start"); lx += 46 + len(t) * 7.4
d.path([(lx, ly), (lx + 40, ly)], "6 4"); d.text(lx + 48, ly, "Staff / background link", 12.5, anchor="start")
print(d.save("01_business_process_flow", OUT), d.w, d.h)
