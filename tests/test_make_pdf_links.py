"""Clickable links in resume PDF and DOCX (The user 2026-12-04). Fake data only.
Run: python -m unittest tests.test_make_pdf_links -v
"""
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_pdf  # noqa: E402

CONTACT = "555-000-0000 | jane@example.com | Morgantown, WV | linkedin.com/in/jane-test | github.com/JaneTest"


class LinkTests(unittest.TestCase):
    def test_contact_links_found(self):
        hrefs = [h for *_, h in make_pdf.links(CONTACT)]
        self.assertEqual(hrefs, ["mailto:jane@example.com", "https://linkedin.com/in/jane-test",
                                 "https://github.com/JaneTest"])

    def test_no_false_links(self):
        for t in ["B.S. in Cybersecurity", "missing name.familyName", "AWS (EC2, S3)", "10 req/min",
                  "e.g. Node.js", "AADSTS50011 redirect"]:
            self.assertEqual(make_pdf.links(t), [], t)

    def test_trailing_period_not_in_link(self):
        (_, _, s, h), = make_pdf.links("See github.com/JaneTest/labs.")
        self.assertEqual((s, h), ("github.com/JaneTest/labs", "https://github.com/JaneTest/labs"))

    def test_pdf_markup(self):
        out = make_pdf.esc("**Lab:** see github.com/JaneTest & more")
        self.assertIn('<a href="https://github.com/JaneTest" color="#0563C1">github.com/JaneTest</a>', out)
        self.assertIn("<b>Lab:</b>", out)
        self.assertIn("&amp; more", out)

    def test_docx_hyperlinks(self):
        md = f"# JANE TEST\n{CONTACT}\n\n## PROJECTS\n### Labs | github.com/JaneTest/labs\n- Did a thing.\n"
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.docx"
            make_pdf.build_docx(make_pdf.blocks(md), out)
            with zipfile.ZipFile(out) as z:
                doc = z.read("word/document.xml").decode()
                rels = z.read("word/_rels/document.xml.rels").decode()
        self.assertEqual(len(re.findall(r"<w:hyperlink ", doc)), 4)
        self.assertEqual(doc.count('<w:color w:val="0563C1"/>'), 4)  # links blue, nothing else
        for h in ["mailto:jane@example.com", "https://linkedin.com/in/jane-test", "https://github.com/JaneTest",
                  "https://github.com/JaneTest/labs"]:
            self.assertIn(f'Target="{h}"', rels)
        self.assertIn('TargetMode="External"', rels)


if __name__ == "__main__":
    unittest.main()
