"""Priority 2 tests: canonical job identity, and the tracker gate (duplicate, stale, source).
Run: python -m pytest -q
"""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import jobkey  # noqa: E402
from test_scripts import Sandbox  # noqa: E402


class Key(unittest.TestCase):
    def test_company_suffixes_and_parentheticals(self):
        self.assertEqual(jobkey.norm_company("CACI International Inc."), "caci")
        self.assertEqual(jobkey.norm_company("Spectraforce (client unnamed)"), "spectraforce")
        self.assertEqual(jobkey.norm_company("Brain Co."), "brain")

    def test_title_ignores_order_season_year_and_spelling(self):
        a = jobkey.norm_title("2027 Summer Cyber Security Internship")
        self.assertEqual(a, jobkey.norm_title("Cybersecurity Intern - Summer 2027"))
        self.assertEqual(a, jobkey.norm_title("Cybersecurity Intern (Remote)"))
        self.assertNotEqual(a, jobkey.norm_title("Cybersecurity Analyst"))

    def test_source_kind(self):
        self.assertEqual(jobkey.source_kind("https://www.ziprecruiter.com/job-redirect?match_token=x"), "aggregator")
        self.assertEqual(jobkey.source_kind("https://to.indeed.com/aabq"), "aggregator")
        self.assertEqual(jobkey.source_kind("https://jobs.lever.co/filevine/47d66dab-ae72-4256-90d3-8d9e82904370"), "employer")
        self.assertEqual(jobkey.source_kind("https://careers.tql.com/x"), "employer")
        self.assertEqual(jobkey.source_kind(""), "none")

    def test_canon_url_strips_tracking_keeps_identity(self):
        self.assertEqual(jobkey.canon_url("https://Job-Boards.greenhouse.io/t/jobs/82/?utm_source=li#top"),
                         "https://job-boards.greenhouse.io/t/jobs/82")
        z = "https://www.ziprecruiter.com/job-redirect?match_token=AAA"
        self.assertNotEqual(jobkey.canon_url(z), jobkey.canon_url(z.replace("AAA", "BBB")))

    def test_req_id(self):
        self.assertEqual(jobkey.req_id("https://x.wd1.myworkdayjobs.com/en-US/S/job/City/IT-Intern_R12345"), "R12345")
        self.assertEqual(jobkey.req_id("https://careers.servicenow.com/jobs/744000161204235/assoc"), "744000161204235")
        self.assertEqual(jobkey.req_id("https://www.ziprecruiter.com/jobs/12345"), "")  # never from aggregators

    def test_same_job(self):
        a = {"company": "WoodmenLife", "role": "2027 Summer Cybersecurity Intern", "url": "https://to.indeed.com/a"}
        b = {"company": "WoodmenLife Inc", "role": "Cyber Security Intern, Summer 2027", "url": "https://dice.com/b"}
        self.assertTrue(jobkey.same_job(a, b))
        # same company, different req ids: two real jobs even with similar titles
        c = {"company": "ServiceNow", "role": "Security Intern", "url": "https://careers.servicenow.com/jobs/11111/x"}
        d = {"company": "ServiceNow", "role": "Security Intern", "url": "https://careers.servicenow.com/jobs/22222/y"}
        self.assertFalse(jobkey.same_job(c, d))
        self.assertFalse(jobkey.same_job({"company": "", "role": "x"}, {"company": "", "role": "x"}))


class Gate(Sandbox):
    def setUp(self):
        super().setUp()
        self._today = os.environ.get("JARVIS_TODAY")
        os.environ["JARVIS_TODAY"] = "2026-11-28"
        self.run_script("tracker.py", "add", json.dumps({
            "id": "wl-1", "company": "WoodmenLife", "role": "2027 Summer Cybersecurity Intern",
            "status": "prepared", "url": "https://jobs.dayforcehcm.com/en-US/woodmenlife/CANDIDATEPORTAL/jobs/2917"}))

    def tearDown(self):
        if self._today is None:
            os.environ.pop("JARVIS_TODAY", None)
        else:
            os.environ["JARVIS_TODAY"] = self._today
        super().tearDown()

    def match(self, **cand):
        return self.run_script("tracker.py", "match", json.dumps(cand))

    def test_add_fills_employer_url_and_req_id(self):
        rows = self.run_script("tracker.py", "list").stdout
        self.assertIn("wl-1", rows)
        csv = (self.root / "data" / "tracker.csv").read_text(encoding="utf-8")
        self.assertIn(",2917,", csv)

    def test_duplicate_from_other_board_is_caught_first(self):
        r = self.match(company="WoodmenLife Inc.", role="Cyber Security Internship (Summer 2027)",
                       url="https://www.ziprecruiter.com/job-redirect?match_token=Q", posted_date="2026-11-27")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("DUPLICATE of wl-1", r.stdout)
        self.assertIn("duplicate", self.run_script("tracker.py", "add", json.dumps(
            {"id": "wl-2", "company": "WoodmenLife", "role": "Cybersecurity Intern", "status": "found"})).stdout)

    def test_freshness(self):
        self.assertEqual(self.match(company="A", role="SOC Intern", posted_date="2026-09-01").returncode, 4)
        self.assertEqual(self.match(company="A", role="SOC Intern").returncode, 4)
        self.assertEqual(self.match(company="A", role="SOC Intern", posted_date="2026-11-20",
                                    deadline="2026-11-27").returncode, 4)

    def test_summer_gets_90_days(self):  # 2026-12-01: DICK'S summer intern (posted 2026-09-08) was dropped at 45
        self.assertEqual(self.match(company="A", role="Cyber Intern - Summer 2027", posted_date="2026-09-08").returncode, 0)
        self.assertEqual(self.match(company="A", role="Cyber Intern", term="summer", posted_date="2026-09-08").returncode, 0)
        self.assertEqual(self.match(company="A", role="Cyber Intern", posted_date="2026-09-08").returncode, 4)
        r = self.match(company="A", role="Summer 2027 Cyber Intern", posted_date="2026-08-29")  # 91 days
        self.assertEqual(r.returncode, 4)
        self.assertIn("limit 90", r.stdout)

    def test_pass_warns_on_aggregator_only(self):
        r = self.match(company="A", role="SOC Intern", posted_date="2026-11-20", url="https://to.indeed.com/x")
        self.assertEqual(r.returncode, 0)
        self.assertIn("WARN", r.stdout)
        r = self.match(company="A", role="SOC Intern", posted_date="2026-11-20",
                       url="https://job-boards.greenhouse.io/a/jobs/1234")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("WARN", r.stdout)

    def test_unknown_column_rejected(self):
        r = self.run_script("tracker.py", "add", json.dumps({"id": "x", "company": "B", "role": "r", "bogus": 1}))
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
