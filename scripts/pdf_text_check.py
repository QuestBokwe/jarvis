#!/usr/bin/env python3
"""Read the resume PDF the way an applicant tracking system does: pull its text layer back out
and check it. Added 2026-12-08 (idea from ai-job-search's verify_pdf.py; written fresh).

  python scripts/pdf_text_check.py <resume.md>     checks resume.pdf next to it

Checks: name, email, phone and profile links come out as literal text; every section header
is there, in order; every date in the markdown is there; no year next to a long dash (their
notes: a Workday import dropped dates written with one); no broken glyphs.
Uses pdftotext (ships with Git for Windows), then pypdf if it is installed. No extractor, or one
that will not start = one WARN, never a block (2026-12-14: Windows refused to load pdftotext, WinError 623).
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

CANDIDATES = ["pdftotext", r"C:\Program Files\Git\mingw64\bin\pdftotext.exe"]
DASH_DATE = re.compile(r"\d{4}\s*[\u2013\u2014]|[\u2013\u2014]\s*(?:[A-Z][a-z]{2}\s+)?\d{4}")
DATE = re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}\b|\b(?:19|20)\d{2}\b")


def extractors():
    found = (shutil.which(c) or (c if Path(c).exists() else None) for c in CANDIDATES)
    return list(dict.fromkeys(p for p in found if p))


def extractor():
    return next(iter(extractors()), None)


def _pypdf_text(pdf):
    try:
        from pypdf import PdfReader  # optional, not required
        return "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf)).pages) or None
    except Exception:  # not installed, or it cannot read this file
        return None


def pdf_text(pdf, tool=None):
    """Text of the PDF, or None when nothing on this PC can read it. Never raises."""
    for t in [tool] if tool else extractors():
        try:
            p = subprocess.run([t, "-enc", "UTF-8", str(pdf), "-"], capture_output=True, timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):  # will not start, or hangs: try the next one
            continue
        if p.returncode == 0:
            return p.stdout.decode("utf-8", "replace")
    return _pypdf_text(pdf)


def _flat(s):
    return re.sub(r"\s+", " ", s).strip()


def problems(md, text):
    """md: resume markdown. text: the PDF's text layer. -> list of problem strings (empty = pass)."""
    out, flat = [], _flat(text)
    if "\ufffd" in text or "(cid:" in text:
        out.append("broken glyphs in the text layer (replacement characters)")
    lines = md.splitlines()
    name = next((l[2:].strip() for l in lines if l.startswith("# ")), "")
    if name and name.lower() not in flat.lower():
        out.append(f"name not found as text: {name}")
    contact = next((l for l in lines if l.count("|") >= 2 and not l.startswith("#")), "")
    for part in (p.strip() for p in contact.split("|")):
        if re.search(r"@|\d{3}-\d{3}-\d{4}|linkedin|github", part) and part not in flat:
            out.append(f"contact detail not found as text: {part}")
    pos = []
    for h in (l[3:].strip() for l in lines if l.startswith("## ")):  # the resume's own section order
        m = re.search(r"^\s*" + re.escape(h) + r"(?![A-Za-z])", text, re.M)  # a header starts a line (old layouts run text after it)
        if not m:
            out.append(f"section header missing: {h}")
        pos.append(m.start() if m else -1)
    found = [p for p in pos if p >= 0]
    if found != sorted(found):
        out.append("section headers come out of order (reading order is broken)")
    for d in sorted(set(DATE.findall(md))):
        if _flat(d) not in flat:
            out.append(f"date missing from text layer: {d}")
    for m in DASH_DATE.findall(text):
        out.append(f"date written with a long dash (use a plain hyphen): {m.strip()}")
    return out


def check(md_path):
    """-> (problems or None when no extractor, message)."""
    md_path = Path(md_path)
    text = pdf_text(md_path.with_suffix(".pdf"))
    if text is None:
        return None, "WARN: no working PDF text extractor (pdftotext or pypdf); text-layer check skipped"
    p = problems(md_path.read_text(encoding="utf-8"), text)
    return p, ("OK: text layer reads cleanly (contact, headers, dates)" if not p else
               "FAIL: text layer problems:\n" + "\n".join(f"  - {x}" for x in p))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    res, msg = check(sys.argv[1])
    print(msg)
    sys.exit(1 if res else 0)
