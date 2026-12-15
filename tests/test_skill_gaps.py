"""skill_gaps: rank missing skills across saved scores. No network.
Run: python -m pytest -q
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import skill_gaps as sg  # noqa: E402

PROFILE = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
RESUME = "python linux nessus wireshark security+ microsoft entra id"


def score_file(d, name, required, preferred=()):
    facts = {"title": "SOC Analyst Intern", "level": "intern", "required": list(required), "preferred": list(preferred)}
    p = Path(d) / f"{name}.md"
    p.write_text(f"# Score\n\n```\nx\n```\n\nFacts used (extracted from the posting):\n```\n{json.dumps(facts, indent=1)}\n```\n",
                 encoding="utf-8")
    return p


class SkillGaps(unittest.TestCase):
    def test_themes_group_tool_names(self):
        for item in ("Splunk", "SIEM platforms", "Microsoft Sentinel", "Google Chronicle"):
            self.assertEqual(sg.theme(item), sg.THEMES[0][0], item)
        self.assertEqual(sg.theme("CrowdStrike Falcon"), "EDR / endpoint security")
        self.assertIsNone(sg.theme("master data"))

    def test_rescored_against_current_resume_and_ranked_by_required(self):
        with tempfile.TemporaryDirectory() as d:
            files = [score_file(d, "a", ["Splunk", "Python"]), score_file(d, "b", ["SIEM platforms", "Git"]),
                     score_file(d, "c", ["Nessus"], ["QRadar", "Git"]), score_file(d, "d", ["Git"])]
            n, gaps = sg.rollup(files, PROFILE, RESUME)
            self.assertEqual(n, 4)
            top = sg.ranked(gaps)
            self.assertEqual(top[0][0], "Git / version control")  # required in b, d; asked in c too
            self.assertEqual(len(top[0][1]["req"] | top[0][1]["pref"]), 3)
            siem = gaps[sg.THEMES[0][0]]
            self.assertEqual((len(siem["req"]), len(siem["pref"])), (2, 1))
            self.assertNotIn("python", gaps)  # on the resume: not a gap
            self.assertNotIn("nessus", gaps)
            # A gap closed on the resume drops out on the next run.
            n, gaps = sg.rollup(files, PROFILE, RESUME + " git")
            self.assertNotIn("Git / version control", gaps)

    def test_file_without_facts_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.md"
            p.write_text("# Score\nno facts here\n", encoding="utf-8")
            self.assertEqual(sg.rollup([p], PROFILE, RESUME)[0], 0)

    def test_report_is_one_short_page(self):
        with tempfile.TemporaryDirectory() as d:
            n, gaps = sg.rollup([score_file(d, "a", ["Splunk", "x" * 120])], PROFILE, RESUME)
            out = sg.report(n, gaps)
            self.assertIn("1 of 1", out)
            self.assertLess(max(len(l) for l in out.splitlines()), 260)


if __name__ == "__main__":
    unittest.main()


def test_degree_major_and_attitude_lines_are_not_gaps():
    for s in ("college diploma or university degree in Cybersecurity or other", "Computer Science", "Business Analytics",
              "A strong self-starter attitude and drive to succeed.", "A customer-centric mindset, with a focus on value"):
        assert not sg.is_skill(s), s
    for s in ("Git", "phishing investigation", "data analytics with Tableau", "Excel and Word", "network engineering basics"):
        assert sg.is_skill(s), s
