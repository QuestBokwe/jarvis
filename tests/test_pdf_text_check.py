"""pdf_text_check: the resume as an applicant tracking system reads it. No network.
Run: python -m pytest -q
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import pdf_text_check as pc  # noqa: E402

MD = """# JANE TEST
555-000-0000 | jane@example.com | Morgantown, WV | linkedin.com/in/jane-test | github.com/JaneTest

## EDUCATION
### State University | B.S. in Cybersecurity | expected May 2028

## EXPERIENCE
### Intern | Acme | Feb 2026 - Apr 2026
- Did a thing.
"""
GOOD = """JANE TEST
555-000-0000 | jane@example.com | Morgantown, WV | linkedin.com/in/jane-test | github.com/JaneTest
EDUCATION
State University | B.S. in Cybersecurity
expected May 2028
EXPERIENCE
Intern | Acme
Feb 2026 - Apr 2026
"""


class TextLayer(unittest.TestCase):
    def test_clean_layer_passes(self):
        self.assertEqual(pc.problems(MD, GOOD), [])

    def test_old_layout_header_followed_by_text_passes(self):
        old = GOOD.replace("EDUCATION\nState", "EDUCATION State").replace("EXPERIENCE\nIntern", "EXPERIENCE Intern")
        self.assertEqual(pc.problems(MD, old), [])

    def test_contact_lost_as_icons_fails(self):  # their verify_pdf case: icon glyphs where the email was
        bad = GOOD.replace("jane@example.com", "�")
        p = pc.problems(MD, bad)
        self.assertTrue(any("jane@example.com" in x for x in p), p)
        self.assertTrue(any("broken glyphs" in x for x in p), p)

    def test_long_dash_date_fails(self):  # a Workday import dropped dates with a long dash
        p = pc.problems(MD, GOOD.replace("Feb 2026 - Apr 2026", "Feb 2026 – Apr 2026"))
        self.assertTrue(any("long dash" in x for x in p), p)

    def test_missing_date_and_out_of_order_headers_fail(self):
        swapped = GOOD.replace("EDUCATION\n", "TMP\n").replace("EXPERIENCE\n", "EDUCATION\n").replace("TMP\n", "EXPERIENCE\n")
        self.assertIn("section headers come out of order (reading order is broken)", pc.problems(MD, swapped))
        p = pc.problems(MD, GOOD.replace("expected May 2028", "expected"))
        self.assertTrue(any("May 2028" in x for x in p), p)

    def test_header_word_inside_a_sentence_is_not_a_header(self):
        p = pc.problems(MD, GOOD.replace("EXPERIENCE\n", "Relevant experience\n"))
        self.assertIn("section header missing: EXPERIENCE", p)

    def test_broken_extractor_warns_and_never_raises(self):  # WinError 623, 2026-12-14
        import subprocess
        from unittest import mock
        for err in (OSError(623, "DLL relocation"), subprocess.TimeoutExpired("pdftotext", 60)):
            with mock.patch.object(pc, "extractors", lambda: ["a", "b"]), \
                    mock.patch.object(pc, "_pypdf_text", lambda p: None), \
                    mock.patch.object(pc.subprocess, "run", side_effect=err):
                res, msg = pc.check(Path("resume.md"))
            self.assertIsNone(res)
            self.assertTrue(msg.startswith("WARN"), msg)

    def test_falls_back_to_the_python_reader(self):
        from unittest import mock
        with mock.patch.object(pc, "extractors", lambda: ["a"]), \
                mock.patch.object(pc, "_pypdf_text", lambda p: "text"), \
                mock.patch.object(pc.subprocess, "run", side_effect=OSError()):
            self.assertEqual(pc.pdf_text("x.pdf"), "text")

    @unittest.skipUnless(pc.extractor(), "pdftotext not installed")
    def test_real_build_reads_back_cleanly(self):
        import tempfile
        import make_pdf
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "cover.md"  # not resume.md, so the claim check does not run
            src.write_text(MD, encoding="utf-8")
            make_pdf.build_pdf(make_pdf.blocks(MD), src.with_suffix(".pdf"))
            res, msg = pc.check(src)
            if res is None:
                self.skipTest("the PDF reader on this PC will not start")
            self.assertEqual(res, [], msg)


if __name__ == "__main__":
    unittest.main()
