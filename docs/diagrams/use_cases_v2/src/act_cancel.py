import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from lib import D
d = D(1180, 1130, "MedBook: cancel and reschedule (activity diagram)",
      "Both need the booking first, then the same propose -> fixed summary -> yes -> write steps as a booking.")
o = d.top - 70
M, R, L = 560, 950, 185
d.start("s", M, o + 110)
d.box("m1", M, o + 180, "Patient: \"meri appointment\ncancel / change karni hai\"", "patient", w=260, h=56)
d.dec("d0", M, o + 285, "MB-xxxx\ngiven?", w=150, h=84)
d.box("a1", L, o + 285, "Ask for the booking number,\nor the phone used to book", "llm", w=250, h=56)
d.box("f1", M, o + 395, "find_appointment(ref or phone)", "db", w=270, h=50)
d.box("f2", R, o + 395, "Not found: say so, offer to\nbook; invented MB numbers\nare stripped from replies", "ext", w=270, h=72)
d.dec("d1", M, o + 500, "Cancel or\nreschedule?", w=170, h=88)
d.box("c1", L, o + 610, "propose_cancel(ref):\nfixed summary (doctor, day,\ntime, name)", "bot", w=250, h=72)
d.box("r1", R, o + 610, "search_slots in the SAME\ndepartment; patient picks a slot", "llm", w=280, h=56)
d.box("r2", R, o + 715, "propose_reschedule(ref, slot_id):\nfixed summary", "bot", w=280, h=56)
d.dec("y", M, o + 800, "Next message\nis a yes?", w=170, h=88)
d.box("n", L, o + 800, "Nothing changes;\nask what to change", "ext", w=220, h=56)
d.box("w", M, o + 915, "Write: status = cancelled, or move to\nnew slot (old reminders deleted,\nnew time gets fresh reminders)", "db", w=330, h=72)
d.box("ok", M, o + 1020, "Reply with the result", "bot", w=220, h=46)
d.end("e", M + 190, o + 1020)
A = d.arrow
A("s", "m1", "b", "t"); A("m1", "d0", "b", "t")
A("d0", "a1", "l", "r", lab="no", lpos=0.5); A("a1", "f1", "b", "l", mode="vh")
A("d0", "f1", "b", "t", lab="yes", lpos=0.45, loff=(18, 0))
A("f1", "f2", dash="6 4", lab="none", lpos=0.5)
A("f1", "d1", "b", "t", lab="found", lpos=0.45, loff=(24, 0))
A("d1", "c1", "l", "t", mode="hv", lab="cancel", lpos=0.5); A("d1", "r1", "r", "t", mode="hv", lab="reschedule", lpos=0.5)
A("r1", "r2", "b", "t")
A("c1", "y", "b", "t", via=[(L, o + 735), (M, o + 735)])
A("r2", "y", "b", "r", mode="vh")
A("y", "n", "l", "r", lab="no", lpos=0.5) if False else None
A("y", "w", "b", "t", lab="yes", lpos=0.45, loff=(18, 0))
A("w", "ok", "b", "t"); A("ok", "e")
d.arrow("y", "n", "l", "r", lab="no", lpos=0.5)
print(d.save("06_activity_cancel_reschedule", sys.argv[1]), d.w, d.h)
