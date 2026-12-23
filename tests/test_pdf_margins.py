"""Job lines line up with the section headings and rules (2026-12-22: they stuck out 6 points on both sides)."""
import sys
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_pdf  # noqa: E402

RESUME = """# JANE TEST
555-000-0000 | jane@example.com

## EXPERIENCE
### Staff Accountant | Example Co | Jun 2022 - Present
- Reconciled accounts
### Volunteer Treasurer
- Kept the books

## SKILLS
- Tools: Excel
"""


def test_job_lines_start_at_the_heading_margin(tmp_path):
    out = tmp_path / "r.pdf"
    make_pdf.build_pdf(make_pdf.blocks(RESUME), out)
    left = {}

    def visit(text, cm, tm, font, size):
        if text.strip():
            left.setdefault(text.strip(), tm[4] * cm[0] + cm[4])
    PdfReader(out).pages[0].extract_text(visitor_text=visit)
    x = {k: v for k, v in left.items()}
    start = {name: next(v for k, v in x.items() if k.startswith(name)) for name in ("EXPERIENCE", "Staff Accountant", "Volunteer Treasurer", "Tools")}
    assert max(start.values()) - min(start.values()) < 0.5, start


def test_date_ends_at_the_right_margin():
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus.frames import Frame
    frame = Frame(make_pdf.MARGIN, make_pdf.MARGIN, letter[0] - 2 * make_pdf.MARGIN, 100)
    assert abs(make_pdf.TEXT_WIDTH - frame._aW) < 0.01  # what a heading's rule fills
