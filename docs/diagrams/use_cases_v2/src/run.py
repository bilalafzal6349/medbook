import os
import sys, subprocess, re, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from lib import render
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.dirname(HERE)
jobs = []
for script in sys.argv[1:]:
    out = subprocess.run(["python3", os.path.join(HERE, script), OUT], capture_output=True, text=True, check=True).stdout.split()
    svg, w, h = out[0], int(float(out[1])), int(float(out[2]))
    jobs.append([svg, svg[:-4] + ".png", w, h])
render(jobs); print("rendered", [j[1] for j in jobs])
