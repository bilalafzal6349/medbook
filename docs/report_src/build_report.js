// Builds docs/MedBook_Final_Report.docx.  Run from the repo root:  node docs/report_src/build_report.js
// Text lives in content.js; this file only turns it into Word formatting.
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, ImageRun, Table, TableRow,
  TableCell, WidthType, ShadingType, BorderStyle, PageBreak, TableOfContents, Footer, Header,
  PageNumber, LevelFormat, TabStopType, VerticalAlign, SectionType, NumberFormat,
} = require("docx");
const { imageSize } = (() => {
  // minimal PNG size reader
  return {
    imageSize: (buf) => ({ width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) }),
  };
})();

const ROOT = path.resolve(__dirname, "..", "..");
const C = require("./content.js");

// Layout follows the department's FYP report template: Times New Roman, black text, "Chapter N." headings,
// 1" margins with a binding gutter, "n of N" page numbers.
const FONT = "Times New Roman";
const INK = "000000", GREY = "000000", TEAL = "000000", TEAL2 = "000000";
const PAGE_W = 11906, PAGE_H = 16838;           // A4
const MARGIN_L = 1440, MARGIN_R = 1440, GUTTER = 288;   // template: 1" all round plus 0.2" gutter
const TEXT_W = PAGE_W - MARGIN_L - MARGIN_R - GUTTER;
const ACCENT = TEAL;

let figNo = { ch: 0, n: 0 }, tabNo = { ch: 0, n: 0 };
let chapter = 0;
const figList = [], tabList = [], tocBody = [];
const PAGES = fs.existsSync(path.join(__dirname, "pages.json")) ? JSON.parse(fs.readFileSync(path.join(__dirname, "pages.json"), "utf8")) : {};
const pg = (key) => PAGES[key] || "0";

// ---------- inline markup: **bold**, *italic*, [[placeholder]], `code` ----------
function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\[\[[^\]]+\]\]|`[^`]+`|\*[^*]+\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    else if (t.startsWith("[[")) out.push(new TextRun({ text: "[" + t.slice(2, -2) + "]", bold: true, highlight: "yellow", ...base }));
    else if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), font: "Consolas", size: (base.size || 22) - 2, ...base, font: "Consolas" }));
    else out.push(new TextRun({ text: t.slice(1, -1), italics: true, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}

const P = (text, opts = {}) => new Paragraph({
  children: runs(text, opts.run || {}),
  alignment: opts.align || AlignmentType.JUSTIFIED,
  spacing: { after: opts.after ?? 160, before: opts.before ?? 60, line: opts.line ?? 264 },
  indent: opts.indent,
  keepNext: opts.keepNext,
  style: opts.style,
});

const border = { style: BorderStyle.SINGLE, size: 4, color: "000000" };
const borders = { top: border, bottom: border, left: border, right: border };

function caption(kind, text) {
  let label;
  if (kind === "Figure") { figNo.n++; label = `Figure ${chapter}.${figNo.n}`; figList.push(`${label}. ${text}`); }
  else { tabNo.n++; label = `Table ${chapter}.${tabNo.n}`; tabList.push(`${label}. ${text}`); }
  return new Paragraph({
    children: [new TextRun({ text: label + ". ", bold: true, size: 20 }), ...runs(text, { size: 20 })],
    alignment: AlignmentType.CENTER,
    spacing: { before: kind === "Figure" ? 60 : 200, after: kind === "Figure" ? 240 : 80 },
    keepNext: kind === "Table",
  });
}

function table(t) {
  const n = t.header.length;
  const widths = t.widths
    ? t.widths.map((w) => Math.round((w / t.widths.reduce((a, b) => a + b, 0)) * TEXT_W))
    : Array(n).fill(Math.floor(TEXT_W / n));
  const fix = TEXT_W - widths.reduce((a, b) => a + b, 0); widths[widths.length - 1] += fix;
  const fs = t.size || 19;
  const cell = (txt, i, head, shade, zebra) => new TableCell({
    borders, width: { size: widths[i], type: WidthType.DXA },
    shading: head ? { fill: "D9D9D9", type: ShadingType.CLEAR, color: "auto" } : shade ? { fill: "F2F2F2", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    verticalAlign: VerticalAlign.CENTER,
    children: String(txt).split("\n").map((line) => new Paragraph({
      children: runs(line, head ? { size: fs, bold: true } : { size: fs }),
      alignment: i === 0 || t.left ? AlignmentType.LEFT : AlignmentType.CENTER,
      spacing: { after: 0, line: 252 },
    })),
  });
  const rows = [new TableRow({ tableHeader: true, children: t.header.map((h, i) => cell(h, i, true)) })];
  t.rows.forEach((r, ri) => rows.push(new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, i, false, t.highlightRows && t.highlightRows.includes(ri), ri % 2 === 0)) })));
  return [...(t.noCaption ? [] : [caption("Table", t.caption)]), new Table({ width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: widths, rows }),
    ...(t.note ? [P(t.note, { run: { size: 18, italics: true }, after: 200, before: 60, align: AlignmentType.LEFT })] : [new Paragraph({ spacing: { after: 160 }, children: [] })])];
}

function figure(f) {
  const file = path.join(ROOT, f.file);
  const buf = fs.readFileSync(file);
  const { width, height } = imageSize(buf);
  const wIn = f.width || 6.0;
  const wPx = wIn * 96, hPx = (height / width) * wPx;
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 0 },
      children: [new ImageRun({ type: "png", data: buf, transformation: { width: Math.round(wPx), height: Math.round(hPx) },
        altText: { title: f.caption, description: f.caption, name: path.basename(file) } })] }),
    caption("Figure", f.caption),
  ];
}

function bullets(items, ref = "bullets") {
  return items.map((it) => new Paragraph({ numbering: { reference: ref, level: 0 }, children: runs(it),
    spacing: { after: 60, line: 312 }, alignment: AlignmentType.LEFT }));
}

function placeholder(text) {
  return [new Table({
    width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: [TEXT_W],
    rows: [new TableRow({ children: [new TableCell({
      width: { size: TEXT_W, type: WidthType.DXA },
      borders: { top: { style: BorderStyle.NONE, size: 0, color: "FFFFFF" }, bottom: { style: BorderStyle.NONE, size: 0, color: "FFFFFF" },
        left: { style: BorderStyle.SINGLE, size: 18, color: "7F7F7F" }, right: { style: BorderStyle.NONE, size: 0, color: "FFFFFF" } },
      shading: { fill: "F2F2F2", type: ShadingType.CLEAR, color: "auto" },
      margins: { top: 100, bottom: 100, left: 160, right: 160 },
      children: [new Paragraph({ children: [new TextRun({ text: "To complete before submission", bold: true, size: 19, color: TEAL })], spacing: { after: 60 } }),
        ...text.map((t) => new Paragraph({ children: runs(t, { size: 19 }), spacing: { after: 60, line: 288 } }))],
    })] })],
  }), new Paragraph({ spacing: { after: 160 }, children: [] })];
}

function render(blocks) {
  const out = [];
  for (const b of blocks) {
    const [kind, a] = b;
    if (kind === "h1") {
      chapter++; figNo = { n: 0 }; tabNo = { n: 0 };
      out.push(new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true,
        children: [new TextRun(`Chapter ${chapter}. ${a}`)] }));
      tocBody.push([1, `Chapter ${chapter}. ${a}`]);
    } else if (kind === "h1u") {   // unnumbered chapter-level heading (references, appendices)
      out.push(new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun(a)] }));
      tocBody.push([1, a]);
    } else if (kind === "h2") { out.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(a)] })); tocBody.push([2, a]); }
    else if (kind === "h3") { out.push(new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(a)] })); if (/^\d+\.\d+\.\d+ /.test(a)) tocBody.push([3, a]); }
    else if (kind === "h4") out.push(new Paragraph({ keepNext: true, spacing: { before: 160, after: 60 }, children: [new TextRun({ text: a, bold: true })] }));
    else if (kind === "p") out.push(P(a));
    else if (kind === "ul") out.push(...bullets(a));
    else if (kind === "ol") { C._olCount = (C._olCount || 0) + 1; out.push(...bullets(a, "num" + C._olCount)); }
    else if (kind === "table") out.push(...table(a));
    else if (kind === "fig") out.push(...figure(a));
    else if (kind === "todo") out.push(...placeholder(a));
    else if (kind === "quote") out.push(P(a, { indent: { left: 567, right: 567 }, run: { size: 21, italics: true }, align: AlignmentType.LEFT }));
    else if (kind === "code") out.push(...a.split("\n").map((l, i, arr) => new Paragraph({ children: [new TextRun({ text: l || " ", font: "Consolas", size: 17 })],
      spacing: { after: i === arr.length - 1 ? 160 : 0, line: 240 }, indent: { left: 360 }, shading: { fill: "F6F9FA", type: ShadingType.CLEAR, color: "auto" } })));
    else if (kind === "ref") out.push(...a.map((r, i) => new Paragraph({ children: [new TextRun({ text: `[${i + 1}]\t` }), ...runs(r)],
      tabStops: [{ type: TabStopType.LEFT, position: 600 }], indent: { left: 600, hanging: 600 }, spacing: { after: 100, line: 288 }, alignment: AlignmentType.LEFT })));
    else throw new Error("unknown block " + kind);
  }
  return out;
}

// ---------- front matter ----------
function titlePage() {
  // Cover as in the department template: title, report type, session, degree statement, GCU logo, department, university.
  const c = (t, size, o = {}) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: o.before ?? 0, after: o.after ?? 120 },
    children: runs(t, { size, bold: o.bold, font: o.font }) });
  const logo = fs.readFileSync(path.join(__dirname, "gcu_logo.png"));
  const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
  const team = new Table({ width: { size: 6200, type: WidthType.DXA }, columnWidths: [3800, 2400], alignment: AlignmentType.CENTER,
    rows: C.meta.students.map(([n, r]) => new TableRow({ children: [n, r].map((t, i) => new TableCell({
      width: { size: [3800, 2400][i], type: WidthType.DXA }, borders: { top: none, bottom: none, left: none, right: none },
      children: [new Paragraph({ alignment: i ? AlignmentType.RIGHT : AlignmentType.LEFT, spacing: { after: 40 }, children: [new TextRun({ text: t, size: 24 })] })] })) })) });
  return [
    c("MedBook: A Code-Switched Conversational Agent for Clinic Appointment Scheduling and Department Routing", 36, { bold: true, before: 600, after: 480 }),
    c("Final Year Project – Mid Report", 26, { bold: true, after: 160 }),
    c("Session 2023-2027", 26, { bold: true, after: 400 }),
    c("Submitted by", 24, { after: 100 }),
    team,
    c("Supervised by: Muhammad Hafeez (Lecturer)", 24, { before: 200, after: 400 }),
    c("A project submitted in partial fulfillment of the", 26, { after: 0 }),
    c("requirements for the Degree", 26, { after: 120 }),
    c("of", 26, { after: 120 }),
    c("BS in Artificial Intelligence", 26, { after: 300 }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 360 }, children: [new ImageRun({ type: "png", data: logo,
      transformation: { width: 227, height: Math.round(227 * imageSize(logo).height / imageSize(logo).width) },   // 170.6 pt wide, as in the template; colour crest from the department cover
      altText: { title: "GCU Lahore logo", description: "Government College University Lahore logo", name: "gcu_logo.png" } })] }),
    c("Department of Artificial Intelligence", 28, { after: 160 }),
    c("GC University, Lahore", 28),
  ];
}

function frontSection(title, blocks) {
  return [new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun(title)] }), ...render(blocks)];
}

function signLines(names) {
  return names.map((n) => new Paragraph({ spacing: { before: 360, after: 0 }, tabStops: [{ type: TabStopType.LEFT, position: 4800 }],
    children: [new TextRun({ text: n }), new TextRun({ text: "\t____________________________" })] }));
}

// ---------- static table of contents (page numbers measured from a rendered PDF, see measure_pages.py) ----------
const FRONT_TOC = ["Declaration", "Certificate of Approval", "Acknowledgements", "Abstract", "List of Figures", "List of Tables", "List of Abbreviations"];
function tocLine(level, text, page, front = false, list = false) {
  return new Paragraph({
    tabStops: [{ type: TabStopType.RIGHT, position: TEXT_W, leader: "dot" }],
    indent: { left: list ? 0 : level === 1 ? 0 : level === 2 ? 440 : 880, hanging: 0 },
    spacing: { before: level === 1 && !list ? 100 : 0, after: 30, line: 264 },
    children: [new TextRun({ text, bold: level === 1 && !front && !list, size: list ? 20 : 22 }), new TextRun({ text: "\t" + page, size: list ? 20 : 22 })],
  });
}

// ---------- build ----------
const body = render(C.body);   // render first so the figure/table lists are known
const preface = [
  ...frontSection("Declaration", C.declaration), ...signLines(C.meta.students.map((s) => s[0])),
  ...frontSection("Certificate of Approval", C.certificate),
  ...signLines(["Supervisor: Muhammad Hafeez (Lecturer)", "Internal examiner", "External examiner", "Chairperson, Department of AI"]),
  ...frontSection("Abstract", C.abstract),
  ...frontSection("Acknowledgement", C.acknowledgements),
  new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("Table of Contents")] }),
  ...tocBody.map(([lvl, t]) => tocLine(lvl, t, pg("h:" + t))),
  new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("List of Tables")] }),
  ...tabList.map((f) => tocLine(2, f, pg("c:" + f.split(". ")[0]), false, true)),
  new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("List of Figures")] }),
  ...figList.map((f) => tocLine(2, f, pg("c:" + f.split(". ")[0]), false, true)),
  ...frontSection("List of Abbreviations", [["table", C.abbreviations]]),
];

const numbering = { config: [
  { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 540, hanging: 300 } } } }] },
  ...Array.from({ length: 30 }, (_, i) => ({ reference: "num" + (i + 1), levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.",
    alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } }] })),
] };

const footer = () => new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
  children: [new TextRun({ children: [PageNumber.CURRENT, " of ", PageNumber.TOTAL_PAGES], size: 20 })] })] });

const page = { size: { width: PAGE_W, height: PAGE_H }, margin: { top: 1440, bottom: 1440, left: MARGIN_L, right: MARGIN_R, header: 720, footer: 720, gutter: GUTTER } };

const doc = new Document({
  creator: "MedBook FYP team", title: "MedBook: Final Year Project Report",
  description: "Final report for the MedBook FYP", features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: 22, color: INK } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 32, bold: true }, paragraph: { spacing: { before: 0, after: 240 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 28, bold: true }, paragraph: { spacing: { before: 360, after: 120 }, keepNext: true, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 24, italics: true }, paragraph: { spacing: { before: 240, after: 80 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering,
  sections: [
    { properties: { page }, children: titlePage() },
    { properties: { type: SectionType.NEXT_PAGE, page }, footers: { default: footer() }, children: [...preface, ...body] },
  ],
});

const out = path.join(ROOT, "docs", "MedBook_Final_Report.docx");
if (process.env.CAPTIONS_OUT) fs.writeFileSync(process.env.CAPTIONS_OUT, JSON.stringify({ figs: figList, tabs: tabList }, null, 1));
Packer.toBuffer(doc).then((b) => { fs.writeFileSync(out, b); console.log("wrote", out, figList.length, "figures", tabList.length, "tables"); });
