import os
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import D, STYLE

def sequence(name, title, subtitle, parts, steps, out, colw=230, rowh=40):
    """parts: [(id, label, kind)]; steps: ("m", a, b, text, dashed) | ("self", a, text) | ("div", text) | ("note", a, b, text, kind)
       | ("alt", text, [rows...]) handled as ("alt_start", text) / ("else", text) / ("alt_end",)"""
    n = len(parts); W = 80 + n * colw
    # height
    hh = 0
    for s in steps:
        hh += {"m": rowh, "self": rowh + 16, "div": 46, "note": 0, "alt_start": 34, "else": 30, "alt_end": 16}[s[0]]
        if s[0] == "note": hh += 22 + 18 * s[3].count("\n") + 18
    d = D(W, 0, title, subtitle)
    T = d.top + 20
    d.h = T + 70 + hh + 40
    X = {p[0]: 40 + colw / 2 + i * colw for i, p in enumerate(parts)}
    for id, lab, k in parts:
        f, st, tc = STYLE[k]
        d.rect(X[id] - colw / 2 + 14, T, colw - 28, 56, f, st, 1.6, 8)
        d.text(X[id], T + 28, lab, 13.5, "bold", tc)
        d.path([(X[id], T + 56), (X[id], d.h - 30)], "5 5", "#999", 1.2, head=None)
    y = T + 56 + 30
    alt_y = []
    n_ = 0
    for s in steps:
        k = s[0]
        if k == "m":
            _, a, b, t, dash = s
            n_ += 1
            d.path([(X[a], y), (X[b] + (-4 if X[b] > X[a] else 4), y)], "6 4" if dash else None, "#333", 1.5, head="aho" if dash else "ah")
            mid = (X[a] + X[b]) / 2
            d.label(mid, y - 12, t, 12, weight="normal")
            y += rowh
        elif k == "self":
            _, a, t = s
            d.path([(X[a], y - 8), (X[a] + 40, y - 8), (X[a] + 40, y + 14), (X[a] + 4, y + 14)], None, "#333", 1.5)
            d.text(X[a] + 48, y + 3, t, 12, anchor="start", color="#5A3B0A")
            y += rowh + 16
        elif k == "div":
            d.rect(20, y - 6, W - 40, 30, "#EEF2F7", "#B8C2CC", 1, 4)
            d.text(32, y + 9, s[1], 13, "bold", "#2E4A6B", anchor="start")
            y += 46
        elif k == "note":
            _, a, b, t, kind = s
            f, st, tc = STYLE[kind]
            x0, x1 = min(X[a], X[b]) - 90, max(X[a], X[b]) + 90
            h = 22 + 18 * t.count("\n")
            d.rect(x0, y - 14, x1 - x0, h, f, st, 1.3, 4)
            d.text((x0 + x1) / 2, y - 14 + h / 2, t, 12, color=tc, lh=18)
            y += h + 18
        elif k == "alt_start":
            alt_y.append(y); d.text(0, 0, "", 1)
            d._alt = (y, s[1]); y += 34
        elif k == "else":
            d._else = getattr(d, "_else", []) + [(y, s[1])]; y += 30
        elif k == "alt_end":
            y0, t = d._alt
            d.rect(28, y0 - 6, W - 56, y - y0 + 2, "none", "#555", 1.4, 4)
            d.rect(28, y0 - 6, 54, 22, "#555", "#555", 1, 0); d.text(55, y0 + 5, "alt", 12, "bold", "#fff")
            d.text(92, y0 + 5, t, 12.5, "bold", "#333", anchor="start")
            for ye, te in getattr(d, "_else", []):
                d.path([(28, ye - 4), (W - 28, ye - 4)], "6 4", "#555", 1.2, head=None)
                d.text(40, ye + 9, te, 12.5, "bold", "#333", anchor="start")
            d._else = []
            y += 16
    print(d.save(name, out), d.w, d.h)
