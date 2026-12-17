import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
W, H = 1500, 500
d = D(W, H, "Booking an appointment: simple workflow",
      "Four steps from the patient's own words to a confirmed booking. Code checks every step; nothing is written without a yes.")
BW, BH, Y = 300, 160, 200
xs = [190, 540, 890, 1240]
steps = [("patient", "1. Patient writes", "\"Mujhe kal skin specialist\nko dikhana hai\"\nText or voice, any script"),
         ("llm", "2. AI agent understands", "Intent: book\nDepartment: dermatology\nDate: tomorrow"),
         ("db", "3. Real free slots", "Shows up to 4 free slots\nPatient picks one, gives\nname and phone, says \"haan\""),
         ("bot", "4. Booked + reminded", "Booking number MB-xxxx\nSMS reminder before the visit\nDoctor sees it in the portal")]
for i, (k, head, body) in enumerate(steps):
    f, s_, tc = STYLE[k]
    d.rect(xs[i] - BW / 2, Y - BH / 2, BW, BH, f, s_, 2, 12)
    d.text(xs[i], Y - 48, head, 18, "bold", tc)
    d.text(xs[i], Y + 18, body, 14, color=tc)
    d.nodes[f"b{i}"] = (xs[i], Y, BW, BH, "box")
for i in range(3):
    d.arrow(f"b{i}", f"b{i+1}")
d.box("em", xs[1], 410, "Emergency words?\nFixed Rescue 1122 advice,\nnothing is booked", "alert", w=280, h=86, size=14)
d.arrow("b1", "em", "b", "t", lab="emergency", lpos=0.5)
d.box("tk", xs[2], 410, "Slot taken meanwhile?\nShows other free slots", "guard", w=280, h=86, size=14)
d.arrow("b2", "tk", "b", "t", lab="taken", lpos=0.5)
print(d.save("09_booking_simple_workflow", OUT), d.w, d.h)
