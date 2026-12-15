"""Priority 3 tests: claim check, required sections, page limit, PDF/DOCX/TXT outputs.
Uses a fake master resume in a temp copy of the project, never real data.
Run: python -m pytest -q
"""
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_scripts import Sandbox  # noqa: E402

MASTER = """# JANE TEST
# 555-000-0000 | jane@example.com | Morgantown, WV
# SUMMARY
# Cybersecurity student with CompTIA Security+ and lab work in identity.
# EXPERIENCE
# Acme Corp | Security Intern	Jan 2026 - Apr 2026
# • Reduced API attack surface with rate limits (10 req/min) on an AWS EC2 host.
# • Built an 11-test pytest regression suite across 3 merged PRs.
# EDUCATION
# West Virginia University | B.S., Cybersecurity	expected May 2028
# SKILLS
# Tools: Wireshark, Nessus, Linux
"""

GOOD = """# JANE TEST
555-000-0000 | jane@example.com | Morgantown, WV

## SUMMARY
Cybersecurity student (WVU, May 2028) with CompTIA Security+, applying to Globex.

## EXPERIENCE
### Acme Corp | Security Intern | Jan 2026 - Apr 2026
- Built an 11-test pytest regression suite across 3 merged PRs.
- Reduced API attack surface with rate limits (10 req/min) on an AWS EC2 host.

## EDUCATION
### West Virginia University | B.S., Cybersecurity | expected May 2028

## SKILLS
- **Tools:** Wireshark, Nessus, Linux
"""


class Resume(Sandbox):
    def setUp(self):
        super().setUp()
        (self.root / "data" / "master_resume.md").write_text(MASTER, encoding="utf-8")
        self.app = self.root / "data" / "applications" / "Globex - SOC Intern"
        self.app.mkdir(parents=True)
        (self.app / "job.md").write_text("# Globex: SOC Intern\nLink: https://x\n", encoding="utf-8")

    def write(self, text):
        (self.app / "resume.md").write_text(text, encoding="utf-8")

    def check(self):
        return self.run_script("resume_check.py", str(self.app))

    def test_traced_resume_passes_and_writes_changes(self):
        self.write(GOOD)
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("Order changes: 1", (self.app / "changes.md").read_text(encoding="utf-8"))

    def test_invented_number_fails(self):
        self.write(GOOD.replace("11-test", "40-test"))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("40", r.stdout)

    def test_invented_tool_fails(self):
        self.write(GOOD.replace("Wireshark, Nessus", "Wireshark, Splunk, Nessus"))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Splunk", r.stdout)

    def test_invented_line_like_ncl_fails(self):
        self.write(GOOD.replace("## SKILLS", "- National Cyber League (2024): 20+ NetLab+ labs.\n\n## SKILLS"))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("NetLab", r.stdout)

    def test_new_contact_detail_fails(self):
        self.write(GOOD.replace("Morgantown, WV", "Morgantown, WV | 304-111-2222"))
        self.assertEqual(self.check().returncode, 1)

    def test_missing_section_fails(self):
        self.write(GOOD.split("## SKILLS")[0])
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing section SKILLS", r.stdout)

    def test_undrawable_character_fails(self):
        self.write(GOOD.replace("Linux", "Linux ✓"))
        self.assertEqual(self.check().returncode, 1)

    def test_build_stops_on_bad_claim(self):
        self.write(GOOD.replace("11-test", "40-test"))
        r = self.run_script("make_pdf.py", str(self.app / "resume.md"))
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.app / "resume.pdf").exists())

    def test_build_writes_three_formats_one_page(self):
        self.write(GOOD)
        r = self.run_script("make_pdf.py", str(self.app / "resume.md"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK: 1 page", r.stdout)
        self.assertTrue((self.app / "resume.pdf").read_bytes().startswith(b"%PDF"))
        with zipfile.ZipFile(self.app / "resume.docx") as z:
            self.assertIn(b"Wireshark", z.read("word/document.xml"))
        self.assertIn("SKILLS", (self.app / "resume.txt").read_text(encoding="utf-8"))

    def test_new_layout_without_summary_builds(self):  # 2026-12-01: The user's chosen layout has no summary
        self.write(GOOD.split("## SUMMARY")[0] + "## EDUCATION" + GOOD.split("## EDUCATION")[1].split("## SKILLS")[0]
                   + "**Certifications:** CompTIA Security+\n\n## TECHNICAL SKILLS\n- Tools: Wireshark, Nessus, Linux\n\n"
                   + "## EXPERIENCE\n### Security Intern | Acme Corp | Jan 2026 - Apr 2026\n"
                   + "- Built an 11-test pytest regression suite across 3 merged PRs.\n")
        r = self.run_script("make_pdf.py", str(self.app / "resume.md"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with zipfile.ZipFile(self.app / "resume.docx") as z:
            xml = z.read("word/document.xml").decode()
        self.assertIn('<w:jc w:val="center"/>', xml)  # name and contact centered
        self.assertIn("<w:tab/>", xml)  # dates right-aligned on a tab stop
        self.assertIn("<w:b/>", xml.split("Tools:")[0][-200:])  # skills label bold
        self.assertIn("Security Intern | Acme Corp | Jan 2026 - Apr 2026",
                      (self.app / "resume.txt").read_text(encoding="utf-8"))

    def test_layout_helpers(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import make_pdf
        self.assertEqual(make_pdf.split_date("Data Science Intern | Example Corp | Feb 2026 - Apr 2026"),
                         ("Data Science Intern | Example Corp", "Feb 2026 - Apr 2026"))
        self.assertEqual(make_pdf.split_date("Portfolio | github.com/x/y"), ("Portfolio | github.com/x/y", ""))
        self.assertEqual(make_pdf.split_date("WVU | B.S. in Cybersecurity | expected May 2028")[1], "expected May 2028")
        self.assertEqual(make_pdf.bold_label("Tools: Python, Bash"), "**Tools:** Python, Bash")
        kinds = [k for k, _, _ in make_pdf.layout(make_pdf.blocks("# N\nc | d\n\n## SKILLS\n- A: b\n## EXPERIENCE\n- x"))]
        self.assertEqual(kinds, ["name", "contact", "section", "line", "section", "bullet"])

    def test_overflow_fails(self):
        filler = "\n".join("- Built an 11-test pytest regression suite across 3 merged PRs." for _ in range(80))
        self.write(GOOD.replace("## EDUCATION", filler + "\n\n## EDUCATION"))
        r = self.run_script("make_pdf.py", str(self.app / "resume.md"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL: PDF is", r.stdout)


if __name__ == "__main__":
    unittest.main()
