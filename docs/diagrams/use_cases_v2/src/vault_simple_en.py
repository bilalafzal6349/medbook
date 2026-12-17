import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
W, H = 1500, 560
d = D(W, H, "AI Patient Profile: simple workflow",
      "The AI remembers the history so the patient does not have to. A doctor sees it only for a booked appointment, with the patient's consent, for a limited time.")
BW, BH, Y = 300, 150, 230
xs = [190, 540, 890, 1240]
steps = [("patient", "1. Create account", "Enter phone number\nOne-time code (OTP) by SMS\nCorrect code = account ready"),
         ("patient", "2. AI builds the history", "Photo of a prescription or report\nAI reads illnesses, medicines,\nallergies; patient confirms"),
         ("bot", "3. Book and share", "Book a doctor in the chat\nBot asks: \"Dr Ahmed ke saath\nhistory share karein?\""),
         ("db", "4. Doctor views", "AI summary + whole history\nin the doctor portal\nPatient gets an SMS each view")]
for i, (k, head, body) in enumerate(steps):
    f, s_, tc = STYLE[k]
    d.rect(xs[i] - BW / 2, Y - BH / 2, BW, BH, f, s_, 2, 12)
    d.text(xs[i], Y - 44, head, 18, "bold", tc)
    d.text(xs[i], Y + 18, body, 14, color=tc)
    d.nodes[f"b{i}"] = (xs[i], Y, BW, BH, "box")
for i in range(3):
    d.arrow(f"b{i}", f"b{i+1}", lab="yes" if i == 2 else None, lpos=0.5, loff=(0, -14))
d.box("no", xs[2], 440, "Nothing is shared;\nthe booking is kept", "ext", w=260, h=86, size=14)
d.arrow("b2", "no", "b", "t", lab="no", lpos=0.5)
d.box("end", xs[3], 440, "72 h after the visit, or when\nthe patient revokes:\naccess ends at once", "alert", w=300, h=86, size=14)
d.arrow("b3", "end", "b", "t")
print(d.save("08_vault_simple_workflow_en", OUT), d.w, d.h)
