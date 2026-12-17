import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
LW, CW, LH = 170, 186, 156
lanes = [("Patient", "web page / chat", "patient"), ("MedBook bot +\nweb app", "chat UI, My Health page", "bot"),
         ("Code guards +\nvault DB", "can_read, consents, access_log", "db"), ("SMS service", "reminders.py gateway", "ext"),
         ("Doctor", "doctor portal /doctor", "ext")]
W = LW + 110 + 14 * CW + 110
d = D(W, 0, "MedBook AI Patient Profile: business process flow",
      "Patient signs up, keeps their whole medical history in one profile and shares it with the doctor they booked. Code checks consent on every doctor click; "
      "access ends on revoke or 72 h after the visit.")
T = d.top + 12
d.h = T + len(lanes) * LH + 70
x = lambda c: LW + 110 + c * CW
y = lambda l: T + l * LH + LH / 2
bg = ["#F7FAFF", "#F5FBF8", "#FFFCF5", "#F8F8F8", "#FAFAFA"]
for i, (n, sub, k) in enumerate(lanes):
    d.rect(10, T + i * LH, W - 20, LH, bg[i], "#9AA5B1", 1.2)
    d.rect(10, T + i * LH, LW, LH, STYLE[k][0], "#9AA5B1", 1.2)
    d.text(10 + LW / 2, y(i) - 8, n, 15, "bold", STYLE[k][2])
    d.text(10 + LW / 2, y(i) + (26 if "\n" in n else 18), sub, 11, color="#555")

B = lambda id, c, l, t, k, **kw: d.box(id, x(c), y(l), t, k, **kw)
d.start("s", x(0), y(0))
B("p1", 1, 0, "Signs up on web:\nphone + name", "patient")
B("g1", 1, 2, "Sends 6-digit OTP\nby SMS (5 min,\n5 tries)", "db")
d.dec("otp", x(2), y(2), "OTP\ncorrect?", w=130, h=84)
B("g2", 3, 2, "Creates patient profile;\nlinks old bookings\nwith same phone", "db")
B("p2", 3, 0, "Logged in:\nMy Health page", "patient")
B("p3", 4, 0, "Uploads report /\nprescription / lab\n(PDF, JPG, PNG)", "patient")
d.dec("file", x(4), y(1), "File OK? type,\nunder 10 MB,\nnot a duplicate", w=176, h=100)
B("b1", 5, 1, "Shows the reason:\nduplicate, wrong type\nor too big", "bot")
B("g3", 4, 2, "Encrypts + stores file;\nrecord row; upload\nwritten to access_log", "db")
B("p4", 6, 0, "Books a doctor in chat\n(existing flow)\n-> MB-xxxx", "patient")
B("b2", 7, 1, "Bot asks once: \"Dr X\nke saath history share\nkarein?\" + fixed summary", "bot", w=180, h=70)
B("p5", 8, 0, "Replies\n\"haan\" or \"nahi\"", "patient")
d.dec("yes", x(8), y(2), "Yes + patient\nlogged in?", w=160, h=92)
B("s1", 8, 3, "Nothing shared, booking\nkept; SMS login link\nif not logged in", "ext")
d.end("se", x(9) - 20, y(3))
B("g4", 9, 2, "Creates consent: Dr X,\nMB-xxxx, 24 h before\nto 72 h after visit", "db")
B("dr1", 10, 4, "Opens Patient file\nfrom today's list", "ext")
d.dec("can", x(11), y(2), "can_read?\nconsent, window,\nnot revoked", w=176, h=100)
B("dr2", 11, 4, "403, logged as denied.\nEmergency access: reason,\nsummary only, 4 h", "alert", w=184, h=70)
B("g5", 12, 2, "Returns summary +\nrecords; view written\nto access_log", "db")
B("dr3", 12, 4, "Reads full history at\nthe visit, no papers", "ext")
d.end("de", x(13), y(4))
B("s2", 13, 3, "SMS: \"Dr X ne aapki\nreport dekhi, 3:42 PM\"", "ext")
B("p6", 13, 0, "Sees who opened\nwhat (access log);\ncan revoke any time", "patient")
B("g6", 14, 2, "Revoke or 72 h after\nvisit: consent ends;\nnext click = 403", "alert")

A = d.arrow
A("s", "p1")
A("p1", "g1", "b", "t")
A("g1", "otp")
A("otp", "p1", "t", "t", via=[(x(2), T + 26), (x(1), T + 26)], dash="6 4", lab="no: asks again", lpos=(1, 0.5))
A("otp", "g2", lab="yes", lpos=0.45)
A("g2", "p2", "t", "b")
A("p2", "p3")
A("p3", "file", "b", "t")
A("file", "g3", "b", "t", lab="yes", lpos=0.5)
A("file", "b1", lab="no", lpos=0.45)
A("b1", "p3", "t", "t", via=[(x(5), T + 26), (x(4), T + 26)], dash="6 4", lab="tries again", lpos=(1, 0.5))
A("g3", "p4", "r", "b", mode="hv", lab="later", lpos=(0, 0.6))
A("p4", "b2", "r", "t", mode="hv")
A("b2", "p5", "r", "b", mode="hv", toff=-40)
A("p5", "yes", "b", "t", foff=40, via=[(x(8) + 40, y(2) - 72), (x(8), y(2) - 72)])
A("yes", "s1", "b", "t", lab="no", lpos=0.5)
A("s1", "se")
A("yes", "g4", lab="yes", lpos=0.5)
A("g4", "dr1", "r", "t", mode="hv", toff=-40, lab="visit day", lpos=(1, 0.4))
A("dr1", "can", "t", "l", foff=40, mode="vh")
A("can", "dr2", "b", "t", lab="no", lpos=0.5)
A("can", "g5", lab="yes", lpos=0.45)
A("g5", "dr3", "b", "t")
A("dr3", "de")
A("g5", "s2", "r", "t", mode="hv", toff=-40)
A("s2", "p6", "t", "b", foff=40, toff=40)
A("p6", "g6", "r", "t", mode="hv", lab="revoke", lpos=(0, 0.5))

ly = T + len(lanes) * LH + 34
items = [("patient", "Patient action"), ("bot", "Bot / web step"), ("db", "Guard or database"),
         ("ext", "Outside the chat"), ("alert", "Access blocked / ended")]
lx = 30
for k, t in items:
    f, s_, tc = STYLE[k]; d.rect(lx, ly - 11, 26, 22, f, s_, 1.4, 5); d.text(lx + 34, ly, t, 12.5, anchor="start"); lx += 46 + len(t) * 7.4
d.path([(lx, ly), (lx + 40, ly)], "6 4"); d.text(lx + 48, ly, "Retry loop", 12.5, anchor="start")
print(d.save("07_business_process_vault", OUT), d.w, d.h)
