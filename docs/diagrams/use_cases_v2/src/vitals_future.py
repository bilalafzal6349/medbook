import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE
OUT = sys.argv[1]
W, H = 1500, 560
d = D(W, H, "Future work: live vitals tracking with AI health suggestions",
      "BP and sugar readings flow into the profile; the AI explains what changed today and suggests walking, food and exercise within the doctor's limits.")
BW, BH, Y = 300, 170, 215
xs = [190, 540, 890, 1240]
steps = [("patient", "1. Readings come in", "BP machine, glucometer,\nsmartwatch (Bluetooth),\nphoto of the meter, or typed"),
         ("db", "2. Saved in the profile", "BP, sugar, pulse, weight\nwith time and context\n(fasting / after a meal)"),
         ("llm", "3. AI reads the trend", "\"Your sugar is higher than\nyesterday\"; compares with\nguideline and doctor targets"),
         ("bot", "4. AI suggests for today", "How many minutes to walk\nWhat to eat and avoid\nWhich exercises suit you")]
for i, (k, head, body) in enumerate(steps):
    f, s_, tc = STYLE[k]
    d.rect(xs[i] - BW / 2, Y - BH / 2, BW, BH, f, s_, 2, 12)
    d.text(xs[i], Y - 52, head, 18, "bold", tc)
    d.text(xs[i], Y + 18, body, 14, color=tc)
    d.nodes[f"b{i}"] = (xs[i], Y, BW, BH, "box")
for i in range(3):
    d.arrow(f"b{i}", f"b{i+1}")
d.box("crit", xs[2], 440, "Dangerous reading\n(BP over 180/120, sugar under 54):\nfixed 1122 advice + SMS to family", "alert", w=330, h=96, size=14)
d.arrow("b2", "crit", "b", "t", lab="critical", lpos=0.5)
d.box("doc", xs[3], 440, "Doctor sees the chart at the next\nvisit and sets personal targets;\nthe AI never changes medicines", "ext", w=330, h=96, size=14)
d.arrow("b3", "doc", "b", "t")
print(d.save("11_vitals_future", OUT), d.w, d.h)
