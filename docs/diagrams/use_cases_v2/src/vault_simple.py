import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
W, H = 1500, 560
d = D(W, H, "MedBook Health Vault: simple workflow",
      "Report patient ki hai. Doctor ko sirf appointment ke waqt, patient ki ijazat se, thori der ke liye milti hai.")
BW, BH, Y = 300, 150, 230
xs = [190, 540, 890, 1240]
steps = [("patient", "1. Account banao", "Phone number daalo\nSMS mein OTP code aata hai\nCode sahi = account ban gaya"),
         ("patient", "2. Reports upload karo", "Lab report, prescription, X-ray\n(photo ya PDF)\nSirf patient khud dekh sakta hai"),
         ("bot", "3. Booking + sharing", "Chatbot se doctor book karo\nBot poochta hai: \"Dr Ahmed ke\nsaath history share karein?\""),
         ("db", "4. Doctor dekhta hai", "Portal par \"Patient file\" button\nSaari history ek jagah\nPatient ko SMS: \"Dr ne dekhi\"")]
for i, (k, head, body) in enumerate(steps):
    f, s_, tc = STYLE[k]
    d.rect(xs[i] - BW / 2, Y - BH / 2, BW, BH, f, s_, 2, 12)
    d.text(xs[i], Y - 44, head, 18, "bold", tc)
    d.text(xs[i], Y + 18, body, 14, color=tc)
    d.nodes[f"b{i}"] = (xs[i], Y, BW, BH, "box")
for i in range(3):
    d.arrow(f"b{i}", f"b{i+1}", lab="haan" if i == 2 else None, lpos=0.5, loff=(0, -14))
d.box("no", xs[2], 440, "Nahi kaha:\nkuch share nahi hota,\nbooking phir bhi qaim", "ext", w=260, h=86, size=14)
d.arrow("b2", "no", "b", "t", lab="nahi", lpos=0.5)
d.box("end", xs[3], 440, "Waqt khatam (visit ke 3 din baad)\nya patient \"revoke\" kare:\naccess foran band", "alert", w=300, h=86, size=14)
d.arrow("b3", "end", "b", "t")
print(d.save("08_vault_simple_workflow", OUT), d.w, d.h)
