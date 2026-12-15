"""Web-search query builder for job-scout. Fake profile and resume, never real data.
Run: python -m pytest -q
"""
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobkey  # noqa: E402
import scout_queries as sq  # noqa: E402

PROFILE = {"target_roles": ["SOC Analyst Intern", "IAM Intern", "NOC Intern"]}
RESUME = """# SKILLS
# Identity and Access: Microsoft Entra ID (Azure AD), AWS IAM
# Tools and Cloud: Nessus, Wireshark
# Certifications: CompTIA Security+
"""


class Queries(unittest.TestCase):
    def test_season_year_rolls_in_august(self):
        self.assertEqual(sq.season_year(date(2026, 7, 31)), 2026)
        self.assertEqual(sq.season_year(date(2026, 11, 28)), 2027)

    def test_queries_mix_roles_and_resume_skills(self):
        q = sq.build(PROFILE, RESUME, 4, date(2026, 11, 28))
        self.assertEqual(len(q), 4)
        self.assertEqual(q[0], '"IAM intern" summer 2027')  # 2026-11-28 rotates the list by 1
        self.assertFalse(any("summer" in x for x in q[1:]))
        self.assertIn("Security+", q[1])
        self.assertTrue(any("Microsoft Entra ID" in x for x in q))
        self.assertFalse(any("(Azure AD)" in x for x in q))

    def test_no_duplicates_and_cap(self):
        q = sq.build(PROFILE, RESUME, 50, date(2026, 11, 28))
        self.assertEqual(len(q), len(set(q)))
        # 3 rotated role queries, 5 more for the first role's other terms, 4 skills
        self.assertEqual(len(q), 3 + 5 + 4)

    def test_not_only_summer(self):
        t = sq.terms(date(2026, 11, 28))
        self.assertEqual(t, ["summer 2027", "", "spring 2027", "fall 2027", "co-op", "part-time"])
        q = " | ".join(sq.build(PROFILE, RESUME, 50, date(2026, 11, 28)))
        for word in ("spring 2027", "fall 2027", "co-op", "part-time"):
            self.assertIn(word, q)
        self.assertIn('"IAM intern" |', q + " |")  # a no-term query exists

    def test_roles_rotate_daily(self):
        firsts = {sq.build(PROFILE, RESUME, 4, date(2026, 11, d))[0].split('"')[1] for d in (28, 29, 30)}
        self.assertEqual(firsts, {"SOC Analyst intern", "IAM intern", "NOC intern"})

    def test_batches_cover_every_title_six_at_a_time(self):
        prof = {"target_roles": [f"Role{i} Intern" for i in range(22)]}
        b = sq.batches(prof, RESUME, 6, date(2026, 12, 4))
        role_batches = [x for x in b if x[0].startswith('"')]
        self.assertEqual([len(x) for x in role_batches], [6, 6, 6, 4])
        titles = {q.split('"')[1] for x in role_batches for q in x}
        self.assertEqual(titles, {f"Role{i} intern" for i in range(22)})
        self.assertTrue(any("Security+" in q for q in b[-1]))  # resume-skill batch comes last

    def test_job_queries_use_resume_skills_not_titles(self):
        q = sq.build_jobs({"target_jobs": ["SOC Analyst"]}, RESUME, 10)
        self.assertEqual(q[0], '"Security+" security entry level')
        self.assertTrue(any("Microsoft Entra ID" in x for x in q))
        self.assertFalse(any("SOC Analyst" in x or "intern" in x.lower() for x in q))
        self.assertEqual(len(q), len(set(q)))

    def test_every_domain_counts_as_employer_for_the_gate(self):
        for d in sq.ATS_SITES:
            self.assertEqual(jobkey.source_kind(f"https://x.{d}/jobs/123"), "employer", d)


if __name__ == "__main__":
    unittest.main()
