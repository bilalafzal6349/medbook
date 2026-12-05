import os
"""Tiny SVG diagram kit for MedBook figures: boxes, diamonds, ovals, orthogonal arrows, rendered to PNG with Playwright."""
import html, os, subprocess, json

FONT = "Liberation Sans, DejaVu Sans, Arial, sans-serif"
STYLE = {   # fill, stroke, text
    "patient": ("#E3F0FF", "#2B6CB0", "#14365D"),
    "bot":     ("#E1F5EE", "#2C7A64", "#123F33"),
    "llm":     ("#EDE7FB", "#6B46C1", "#322161"),
    "guard":   ("#FFF4DD", "#B7791F", "#5A3B0A"),
    "db":      ("#FFF4DD", "#B7791F", "#5A3B0A"),
    "ext":     ("#F1F1F1", "#6B6B6B", "#2D2D2D"),
    "alert":   ("#FDE4E4", "#C53030", "#6B1111"),
    "admin":   ("#F3E8DA", "#8C5A2B", "#45290F"),
    "dec":     ("#FFFFFF", "#3A3A3A", "#1F1F1F"),
    "proposed":("#FFFFFF", "#8A8A8A", "#5A5A5A"),
}

class D:
    def __init__(s, w, h, title=None, subtitle=None):
        s.w, s.h, s.el, s.nodes = w, h, [], {}
        s.defs = ['<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker>',
                  '<marker id="aho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10" fill="none" stroke="#333" stroke-width="1.4"/></marker>']
        s.top = 0
        if title:
            s.text(24, 38, title, 24, "bold", anchor="start")
            s.top = 50
            if subtitle:
                s.text(24, 64, subtitle, 14, color="#555", anchor="start"); s.top = 76

    def add(s, x): s.el.append(x)

    def text(s, x, y, t, size=14, weight="normal", color="#1F1F1F", anchor="middle", italic=False, lh=None):
        lines = t.split("\n"); lh = lh or size * 1.22
        y0 = y - (len(lines) - 1) * lh / 2
        st = ' font-style="italic"' if italic else ""
        for i, ln in enumerate(lines):
            s.add(f'<text x="{x}" y="{y0 + i*lh + size*0.36:.1f}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}"{st}>{html.escape(ln)}</text>')

    def rect(s, x, y, w, h, fill="none", stroke="#333", sw=1.5, rx=0, dash=None, op=1):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d} opacity="{op}"/>')

    # ---- nodes: id -> (cx, cy, w, h, kind)
    def box(s, id, cx, cy, t, kind="bot", w=176, h=66, size=13, dash=None, bold_first=False):
        f, st, tc = STYLE[kind]
        s.rect(cx - w/2, cy - h/2, w, h, f, st, 1.6, 10, dash or ("6 4" if kind == "proposed" else None))
        s.text(cx, cy, t, size, color=tc)
        s.nodes[id] = (cx, cy, w, h, "box")

    def dec(s, id, cx, cy, t, w=150, h=84, size=12.5):
        f, st, tc = STYLE["dec"]
        s.add(f'<polygon points="{cx},{cy-h/2} {cx+w/2},{cy} {cx},{cy+h/2} {cx-w/2},{cy}" fill="#FFFBEA" stroke="{st}" stroke-width="1.6"/>')
        s.text(cx, cy, t, size, color=tc)
        s.nodes[id] = (cx, cy, w, h, "dec")

    def start(s, id, cx, cy, r=13):
        s.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#222"/>'); s.nodes[id] = (cx, cy, 2*r, 2*r, "c")

    def end(s, id, cx, cy, r=14):
        s.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#fff" stroke="#222" stroke-width="2"/><circle cx="{cx}" cy="{cy}" r="{r-5}" fill="#222"/>')
        s.nodes[id] = (cx, cy, 2*r, 2*r, "c")

    def oval(s, id, cx, cy, t, w=200, h=58, kind="usecase", size=13):
        dash = ' stroke-dasharray="6 4"' if kind == "proposed" else ""
        fill = "#FFFFFF" if kind == "proposed" else ("#FFF4DD" if kind == "inc" else "#EAF3FF")
        s.add(f'<ellipse cx="{cx}" cy="{cy}" rx="{w/2}" ry="{h/2}" fill="{fill}" stroke="#2E4A6B" stroke-width="1.5"{dash}/>')
        s.text(cx, cy, t, size, color="#1A2B40" if kind != "proposed" else "#555")
        s.nodes[id] = (cx, cy, w, h, "oval")

    def actor(s, id, cx, cy, name, size=14, sub=None):
        g = f'<g stroke="#222" stroke-width="2" fill="none"><circle cx="{cx}" cy="{cy-30}" r="11" fill="#fff"/><line x1="{cx}" y1="{cy-19}" x2="{cx}" y2="{cy+10}"/><line x1="{cx-17}" y1="{cy-8}" x2="{cx+17}" y2="{cy-8}"/><line x1="{cx}" y1="{cy+10}" x2="{cx-13}" y2="{cy+32}"/><line x1="{cx}" y1="{cy+10}" x2="{cx+13}" y2="{cy+32}"/></g>'
        s.add(g); s.text(cx, cy + 50, name, size, "bold")
        if sub: s.text(cx, cy + 50 + size*1.25 + (sub.count("\n"))*6, sub, 11.5, color="#555")
        s.nodes[id] = (cx, cy, 40, 90, "actor")

    def sysbox(s, id, cx, cy, name, sub=None, w=120, h=64):   # «system» actor box
        s.rect(cx-w/2, cy-h/2, w, h, "#F7F7F7", "#444", 1.5, 4)
        s.text(cx, cy - (8 if sub else 0) - 6, "«system»", 10.5, color="#666", italic=True)
        s.text(cx, cy + (2 if sub else 6) , name, 13, "bold")
        if sub: s.text(cx, cy + 20, sub, 10.5, color="#555")
        s.nodes[id] = (cx, cy, w, h, "box")

    def anchor(s, id, side, off=0):
        cx, cy, w, h, k = s.nodes[id]
        if k == "actor": w, h = 60, 100
        return {"r": (cx + w/2, cy + off), "l": (cx - w/2, cy + off), "t": (cx + off, cy - h/2), "b": (cx + off, cy + h/2), "c": (cx, cy)}[side]

    def path(s, pts, dash=None, color="#333", sw=1.6, head="ah", tail=False):
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        da = f' stroke-dasharray="{dash}"' if dash else ""
        mk = f' marker-end="url(#{head})"' if head else ""
        if tail: mk += f' marker-start="url(#{head})"'
        s.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round"{da}{mk}/>')

    def label(s, x, y, t, size=12, color="#222", bg=True, weight="bold"):
        if bg:
            lines = t.split("\n"); w = max(len(l) for l in lines) * size * 0.56 + 10; h = len(lines) * size * 1.22 + 6
            s.rect(x - w/2, y - h/2, w, h, "#FFFFFF", "none", 0, 3, op=0.92)
        s.text(x, y, t, size, weight, color)

    def arrow(s, a, b, fs="r", ts="l", via=None, lab=None, lpos=0.5, loff=(0, 0), dash=None, mode=None, head="ah", color="#333", lsize=12, foff=0, toff=0):
        p0, p1 = s.anchor(a, fs, foff), s.anchor(b, ts, toff)
        pts = [p0]
        if via:
            pts += via
        elif mode == "s":
            pass
        elif p0[0] != p1[0] and p0[1] != p1[1]:
            m = mode or ("hvh" if fs in "lr" and ts in "lr" else "vhv" if fs in "tb" and ts in "tb" else "hv" if fs in "lr" else "vh")
            if m == "hvh": xm = (p0[0] + p1[0]) / 2; pts += [(xm, p0[1]), (xm, p1[1])]
            elif m == "vhv": ym = (p0[1] + p1[1]) / 2; pts += [(p0[0], ym), (p1[0], ym)]
            elif m == "hv": pts += [(p1[0], p0[1])]
            elif m == "vh": pts += [(p0[0], p1[1])]
        pts.append(p1)
        s.path(pts, dash, color, head=head)
        if lab:
            # place on the longest segment at lpos
            segs = list(zip(pts, pts[1:])); L = [abs(q[0]-p[0]) + abs(q[1]-p[1]) for p, q in segs]
            i = L.index(max(L)) if isinstance(lpos, float) else lpos[0]
            f = lpos if isinstance(lpos, float) else lpos[1]
            p, q = segs[i]
            s.label(p[0] + (q[0]-p[0])*f + loff[0], p[1] + (q[1]-p[1])*f + loff[1], lab, lsize)

    def line(s, a, b, fs="c", ts="c", dash=None, lab=None):
        p0, p1 = s.anchor(a, fs), s.anchor(b, ts)
        s.path([p0, p1], dash, "#444", 1.4, head=None)

    def svg(s):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{s.w}" height="{s.h}" viewBox="0 0 {s.w} {s.h}">'
                f'<defs>{"".join(s.defs)}</defs><rect width="100%" height="100%" fill="#fff"/>' + "".join(s.el) + "</svg>")

    def save(s, name, outdir):
        os.makedirs(outdir, exist_ok=True)
        svgp = os.path.join(outdir, name + ".svg")
        open(svgp, "w").write(s.svg())
        return svgp

RENDER_JS = r"""
const { chromium } = require('playwright');
(async () => {
  const jobs = JSON.parse(process.argv[2]);
  const b = await chromium.launch();
  for (const [svg, png, w, h] of jobs) {
    const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 2 });
    await p.goto('file://' + svg);
    await p.screenshot({ path: png, clip: { x: 0, y: 0, width: w, height: h } });
    await p.close();
  }
  await b.close();
})();
"""

def render(jobs):
    js = os.path.join(os.path.dirname(os.path.abspath(__file__)), "render.js"); open(js, "w").write(RENDER_JS)
    subprocess.run(["node", js, json.dumps(jobs)], check=True, cwd=os.path.dirname(os.path.abspath(__file__)))
