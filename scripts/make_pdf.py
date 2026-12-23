#!/usr/bin/env python3
"""Markdown resume to PDF, DOCX, and TXT from one source. Needs: reportlab (DOCX uses stdlib).

  python scripts/make_pdf.py data/applications/<internships|jobs>/<folder>/resume.md
  python scripts/make_pdf.py <file.md> --pdf-only      (cover letters and other one-offs)

For resume.md the claim check (scripts/resume_check.py) runs FIRST. Any untraced claim
stops the build and nothing is written. After the build the PDF must be exactly one page,
or the command exits 1 and says so. Writes <name>.pdf, <name>.docx, <name>.txt next to the input.

Layout (The user's chosen style, 2026-12-01): serif font, name and contact centered, section
headers in caps over a rule, "### Role | Org | Dates" entry lines with the dates right-aligned,
skills as bold-label lines without bullets.
"""
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xesc

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
except ImportError:
    sys.exit("reportlab missing. Run: pip install reportlab")

MAX_PAGES = 1
MARGIN = 0.5 * inch
TEXT_WIDTH = letter[0] - 2 * MARGIN - 12  # reportlab pads its frame 6 points on each side; a table does not know that
FONT, BOLD = "Times-Roman", "Times-Bold"
S = {
    "name": ParagraphStyle("name", fontName=BOLD, fontSize=16, leading=19, alignment=TA_CENTER),
    "contact": ParagraphStyle("contact", fontName=FONT, fontSize=9.5, leading=11.5, alignment=TA_CENTER),
    "section": ParagraphStyle("section", fontName=BOLD, fontSize=11.5, leading=13, spaceBefore=6),
    "entry": ParagraphStyle("entry", fontName=BOLD, fontSize=10.5, leading=12.5),
    "date": ParagraphStyle("date", fontName=FONT, fontSize=10.5, leading=12.5, alignment=TA_RIGHT),
    "line": ParagraphStyle("line", fontName=FONT, fontSize=10.5, leading=12.5),
    "bullet": ParagraphStyle("bullet", fontName=FONT, fontSize=10.5, leading=12.5, leftIndent=16, bulletIndent=6),
}
DATE = re.compile(r"(?:19|20)\d\d|\bpresent\b|\bexpected\b", re.I)


def blocks(text):
    """-> list of (kind, text). kind: h1 h2 h3 li p blank."""
    out = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line:
            out.append(("blank", ""))
        elif line.startswith("### "):
            out.append(("h3", line[4:]))
        elif line.startswith("## "):
            out.append(("h2", line[3:]))
        elif line.startswith("# "):
            out.append(("h1", line[2:]))
        elif line.startswith(("- ", "* ")):
            out.append(("li", line[2:]))
        else:
            out.append(("p", line))
    return out


def split_date(t):
    """'Role | Org | May 2026 - Aug 2026' -> ('Role | Org', 'May 2026 - Aug 2026'). No date -> (t, '')."""
    parts = [p.strip() for p in t.split(" | ")]
    if len(parts) > 1 and len(parts[-1]) <= 32 and DATE.search(parts[-1]):
        return " | ".join(parts[:-1]), parts[-1]
    return t, ""


def bold_label(t):
    """'Cloud: AWS, Entra' -> '**Cloud:** AWS, Entra' (skills and education detail lines)."""
    if t.startswith("**"):
        return t
    m = re.match(r"([^:*]{1,40}):\s", t)
    return f"**{m.group(1)}:** {t[m.end():]}" if m else t


def layout(bl):
    """-> list of (kind, a, b). kinds: name, contact, section, entry(left, right), bullet, line."""
    out, section, seen_section = [], "", False
    for kind, t in bl:
        if kind == "blank":
            continue
        if kind == "h1":
            out.append(("name", t, ""))
        elif kind == "h2":
            section, seen_section = t.upper(), True
            out.append(("section", section, ""))
        elif not seen_section:
            out.append(("contact", t, ""))
        elif kind == "h3":
            left, right = split_date(t)
            out.append(("entry", left, right))
        elif "SKILL" in section:
            out.append(("line", bold_label(t), ""))  # skills: no bullets, bold category label
        elif kind == "li":
            out.append(("bullet", t, ""))
        else:
            out.append(("line", bold_label(t), ""))
    return out


# Clickable links (The user 2026-12-04): emails become mailto:, bare domains get https://. Drawn in blue.
LINK_COLOR = "0563C1"  # Word's standard hyperlink blue
LINK = re.compile(r"(?P<email>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"
                  r"|(?P<url>(?:https?://)?(?:www\.)?(?:[\w-]+\.)+(?:com|org|io|dev|edu|net|ai|app|me)\b"
                  r"(?:/[\w\-./#?=%~]*)?)")


def links(text):
    """-> [(start, end, visible_text, href)] for every email or web address in text."""
    out = []
    for m in LINK.finditer(text):
        s = m.group(0).rstrip(".,;:")
        if m.group("email"):
            href = "mailto:" + s
        else:
            href = s if s.startswith("http") else "https://" + s
        out.append((m.start(), m.start() + len(s), s, href))
    return out


def esc(t):
    parts, pos = [], 0
    for a, b, s, href in links(t):
        parts += [xesc(t[pos:a]), f'<a href="{xesc(href, {chr(34): "&quot;"})}" color="#{LINK_COLOR}">{xesc(s)}</a>']
        pos = b
    t = "".join(parts) + xesc(t[pos:])
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)


def plain(t):
    return t.replace("**", "")


def build_pdf(bl, out):
    doc = SimpleDocTemplate(str(out), pagesize=letter, topMargin=MARGIN, bottomMargin=MARGIN,
                            leftMargin=MARGIN, rightMargin=MARGIN)
    flow, items = [], layout(bl)
    if not any(k == "section" for k, _, _ in items):  # cover letters and notes: plain paragraphs
        for kind, t in bl:
            flow.append(Spacer(1, 6) if kind == "blank" else Paragraph(esc(t), S["line"]))
        doc.build(flow)
        return doc.page
    for kind, a, b in items:
        if kind == "section":
            flow += [Paragraph(esc(a), S["section"]),
                     HRFlowable(width="100%", thickness=0.7, color="black", spaceBefore=1, spaceAfter=2)]
        elif kind == "entry" and b:
            t = Table([[Paragraph(esc(a), S["entry"]), Paragraph(esc(b), S["date"])]],
                      colWidths=[TEXT_WIDTH * 0.75, TEXT_WIDTH * 0.25])
            t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow.append(t)
        elif kind == "bullet":
            flow.append(Paragraph(esc(a), S["bullet"], bulletText="•"))
        else:
            flow.append(Paragraph(esc(a), S["entry" if kind == "entry" else kind]))
    doc.build(flow)
    return doc.page  # pages actually used


def build_txt(bl, out):
    lines = []
    for kind, a, b in layout(bl):
        a = plain(a)
        if kind == "section":
            lines += ["", a]
        elif kind == "entry":
            lines.append(f"{a} | {b}" if b else a)
        elif kind == "bullet":
            lines.append(f"- {a}")
        else:
            lines.append(a)
    out.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def _run(text, bold=False, size=10.5, rels=None):
    """Word runs. Inline **bold** kept; links become w:hyperlink when a rels list is given."""
    out, pos = "", 0
    parts = []
    for m in re.finditer(r"\*\*(.+?)\*\*", text):  # keep inline **bold**
        parts += [(text[pos:m.start()], bold), (m.group(1), True)]
        pos = m.end()
    parts.append((text[pos:], bold))

    def run(seg, b, link=False):
        pr = (("<w:b/>" if b else "") + (f'<w:color w:val="{LINK_COLOR}"/>' if link else "")
              + f'<w:sz w:val="{int(size * 2)}"/>')
        return f'<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>{pr}</w:rPr>' \
               f'<w:t xml:space="preserve">{xesc(seg)}</w:t></w:r>'

    for seg, b in parts:
        p = 0
        for a, e, s, href in (links(seg) if rels is not None else []):
            if seg[p:a]:
                out += run(seg[p:a], b)
            rels.append(href)
            out += f'<w:hyperlink r:id="rIdL{len(rels)}" w:history="1">{run(s, b, True)}</w:hyperlink>'
            p = e
        if seg[p:]:
            out += run(seg[p:], b)
    return out or "<w:r><w:t></w:t></w:r>"


def build_docx(bl, out):
    text_w = 12240 - 2 * 720
    body, hrefs = [], []
    for kind, a, b in layout(bl):
        ppr, runs = '<w:spacing w:before="0" w:after="0"/>', ""
        if kind == "name":
            ppr += '<w:jc w:val="center"/>'
            runs = _run(a, True, 16)
        elif kind == "contact":
            ppr += '<w:jc w:val="center"/>'
            runs = _run(a, False, 9.5, hrefs)
        elif kind == "section":
            ppr = ('<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="000000"/></w:pBdr>'
                   '<w:spacing w:before="120" w:after="40"/>')
            runs = _run(a, True, 11.5)
        elif kind == "entry":
            ppr += f'<w:tabs><w:tab w:val="right" w:pos="{text_w}"/></w:tabs>'
            runs = _run(a, True, rels=hrefs) + ("<w:r><w:tab/></w:r>" + _run(b) if b else "")
        elif kind == "bullet":
            ppr += '<w:ind w:left="360" w:hanging="200"/>'
            runs = _run(f"• {a}", rels=hrefs)
        else:
            runs = _run(a, rels=hrefs)
        body.append(f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>'
           + "".join(body) +
           '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
           '<w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/></w:sectPr></w:body></w:document>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/'
          'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
        z.writestr("word/_rels/document.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rIdL{i}" Type="http://schemas.openxmlformats.org/'
                             f'officeDocument/2006/relationships/hyperlink" Target="{xesc(h, {chr(34): "&quot;"})}" '
                             'TargetMode="External"/>' for i, h in enumerate(hrefs, 1))
                   + '</Relationships>')


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    src = Path(argv[0])
    pdf_only = "--pdf-only" in argv
    if src.name == "resume.md":
        import resume_check
        rc = resume_check.run_one(src, resume_check.MASTER.read_text(encoding="utf-8"))
        if rc:
            print("Build stopped: fix or remove the untraced claims above, then rerun. Nothing written.")
            return 1
    bl = blocks(src.read_text(encoding="utf-8"))
    pages = build_pdf(bl, src.with_suffix(".pdf"))
    print(src.with_suffix(".pdf"))
    if not pdf_only:
        build_docx(bl, src.with_suffix(".docx"))
        build_txt(bl, src.with_suffix(".txt"))
        print(src.with_suffix(".docx"))
        print(src.with_suffix(".txt"))
    if pages > MAX_PAGES:
        print(f"FAIL: PDF is {pages} pages, limit {MAX_PAGES}. Cut or tighten bullets, then rerun.")
        return 1
    print(f"OK: {pages} page")
    if src.name == "resume.md":  # read it back the way an applicant tracking system does (2026-12-08)
        import pdf_text_check
        res, msg = pdf_text_check.check(src)
        print(msg)
        if res:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
