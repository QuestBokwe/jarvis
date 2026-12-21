"""jobspy_scout: row mapping, title filter, tracker gate. No network, no JobSpy install needed.
Run: python -m pytest -q
"""
import contextlib
import logging
import os
import sys
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobspy_scout as js  # noqa: E402
import tracker  # noqa: E402

ROW = {"site": "indeed", "title": "Cybersecurity Intern", "company": "Acme", "job_url": "https://www.indeed.com/viewjob?jk=abc",
       "job_url_direct": "https://boards.greenhouse.io/acme/jobs/123", "date_posted": date(2026, 11, 30),
       "location": "Remote, US", "is_remote": True}


class JobSpyScout(unittest.TestCase):
    def setUp(self):
        os.environ["JARVIS_TODAY"] = "2026-12-01"

    def tearDown(self):
        os.environ.pop("JARVIS_TODAY", None)

    def test_row_maps_to_candidate(self):
        c = js.to_candidate(ROW)
        self.assertEqual(c["posted_date"], "2026-11-30")
        self.assertEqual(c["employer_url"], ROW["job_url_direct"])
        self.assertEqual(c["work_mode"], "remote")
        self.assertEqual(js.to_candidate(ROW | {"date_posted": float("nan"), "is_remote": None})["posted_date"], "")

    def test_title_filter(self):
        w = js.field_words(["SOC Analyst Intern", "IT Help Desk Intern", "IAM Analyst"])
        self.assertIn("it help desk", w)
        self.assertTrue(js.on_target("SOC Analyst I", w))
        self.assertTrue(js.on_target("Identity Access Analyst", w))
        self.assertTrue(js.on_target("IT Help Desk Technician", w))
        self.assertFalse(js.on_target("Marketing Intern", w))
        self.assertFalse(js.on_target("Senior SOC Analyst", w))
        self.assertFalse(js.on_target("Lead, Security Operations Engineer", w))

    def test_resume_terms(self):
        text = ("# SKILLS\n\n# Identity and Access: Microsoft Entra ID (Azure AD), Conditional Access and MFA, RBAC\n"
                "# Tools and Cloud: Wireshark, Microsoft Graph, AWS (EC2, S3)\n\n# EDUCATION\n# Security+ holder")
        t = js.resume_terms(text)
        for k in ("microsoft entra id", "entra id", "azure ad", "conditional access", "mfa", "rbac", "wireshark",
                  "ec2", "aws", "security+"):
            self.assertIn(k, t)
        self.assertNotIn("graph", t)  # too vague alone

    def test_fit_is_skills_not_title(self):  # the user: titles do not matter (2026-11-29, 2026-12-01)
        t = ["entra id", "conditional access", "rbac", "mfa", "wireshark", "python", "linux", "aws", "bash"]
        self.assertTrue(js.fit("Systems Analyst", "Own Entra ID, Conditional Access and RBAC.", t))
        self.assertTrue(js.fit("SOC Analyst I", "Use Wireshark daily.", t))
        self.assertTrue(js.fit("Cloud Support Associate", "Python, Linux, Bash and AWS.", t))  # 4 generic
        self.assertFalse(js.fit("Data Engineer", "Python and Linux.", t))
        self.assertFalse(js.fit("Registered Nurse", "Patient care.", t))
        self.assertFalse(js.fit("Senior Systems Analyst", "Entra ID, RBAC, MFA", t))  # level still counts
        self.assertTrue(js.fit("SOC Analyst I", "", t, js.field_words(["SOC Analyst"])))  # no text: title fallback

    def test_gate_pass_dup_stale(self):
        old = js.to_candidate(ROW | {"date_posted": date(2026, 9, 1), "job_url": "https://www.indeed.com/viewjob?jk=old",
                                     "job_url_direct": "https://jobs.lever.co/acme/old", "title": "SOC Analyst Intern"})
        nodate = js.to_candidate(ROW | {"date_posted": None, "job_url": "https://www.indeed.com/viewjob?jk=nd", "job_url_direct": "https://jobs.lever.co/acme/x", "title": "NOC Intern"})
        new = js.to_candidate(ROW)
        res = js.classify([], [new, dict(new), old, nodate])
        self.assertEqual(len(res["pass"]), 1)  # second copy of the same job is a duplicate within the run
        self.assertEqual(res["dup"], 1)
        self.assertEqual(res["stale"], 2)  # too old, and no posted date
        existing = {k: "" for k in tracker.COLS} | {"id": "a-1", "company": "Acme", "role": "Cybersecurity Intern",
                                                   "url": ROW["job_url_direct"], "employer_url": ROW["job_url_direct"]}
        self.assertEqual(js.classify([existing], [new])["dup"], 1)



class WrongLevelOrField(unittest.TestCase):
    """2026-12-05: armed patrol guards and an AVP passed the jobs scan."""
    TERMS = ["python", "security+", "entra id", "nist csf"]
    TEXT = "Python, Security+, Entra ID and NIST CSF a plus."

    def test_physical_security_dropped(self):
        for title in ["Security Guard Armed - Patrol", "Unarmed Security Officer", "Security Officer Armed Weekends",
                      "Loss Prevention Associate"]:
            self.assertFalse(js.fit(title, self.TEXT, self.TERMS), title)

    def test_vp_and_chief_dropped(self):
        for title in ["Associate Vice President, Cyber Security (Remote)", "VP Information Security", "CISO",
                      "Supervisor, Service Desk (myColorado) - OIT Internal Recruitment (Remote)"]:
            self.assertFalse(js.fit(title, self.TEXT, self.TERMS), title)

    def test_cyber_titles_still_pass(self):
        for title in ["Information Security Officer", "IT Security Analyst", "Help Desk Agent I", "SOC Analyst"]:
            self.assertTrue(js.fit(title, self.TEXT, self.TERMS), title)

    def test_information_system_security_officer_passes(self):
        """2026-12-20: ISSO titles were dropped as guard jobs."""
        for title in ["Information System Security Officer", "Junior Information Systems Security Officer (ISSO)",
                      "Cybersecurity Officer"]:
            self.assertFalse(js.wrong_level_or_field(" " + title.lower() + " "), title)
        for title in ["Security Officer", "Hospital System Security Officer"]:
            self.assertTrue(js.wrong_level_or_field(" " + title.lower() + " "), title)


class FakeDF:
    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, _):
        return self.rows


class DefaultSites(unittest.TestCase):
    def test_linkedin_on(self):  # the user 2026-12-08: "also job scan on linkedin" (guest search, no login)
        self.assertEqual(js.DEFAULT_SITES, ("indeed", "glassdoor", "linkedin"))

    def test_linkedin_gets_its_own_capped_call_without_description_fetches(self):
        calls = []

        def fake(**kw):
            calls.append(kw)
            return FakeDF([ROW | {"site": kw["site_name"][0]}])
        terms = [f"t{i}" for i in range(js.LI_TERM_CAP + 3)]
        out = js.search(terms, list(js.DEFAULT_SITES), 168, "Dayton, OH", 5, 0, scrape=fake)
        li = [c for c in calls if c["site_name"] == ["linkedin"]]
        self.assertEqual({c["search_term"] for c in li}, set(terms[:js.LI_TERM_CAP]))  # 2 calls each (remote, local)
        self.assertEqual(len(li), 2 * js.LI_TERM_CAP)
        self.assertFalse(any(c.get("fetch_description") for c in calls))  # 2026-12-08: fetches got the IP blocked
        self.assertEqual(sum(c["site_name"] == ["indeed", "glassdoor"] for c in calls), 2 * len(terms))
        self.assertEqual({c["source"] for c in out}, {"indeed", "linkedin"})

    def test_linkedin_uses_its_own_rotation(self):  # 2026-12-08: only the first 6 of each board slice reached LinkedIn
        calls = []

        def fake(**kw):
            calls.append((tuple(kw["site_name"]), kw["search_term"]))
            return FakeDF([])
        js.search(["a", "b"], list(js.DEFAULT_SITES), 168, "Dayton, OH", 5, 0, scrape=fake, li_terms=["b", "z"])
        self.assertEqual({t for s, t in calls if s == ("linkedin",)}, {"b", "z"})
        self.assertEqual({t for s, t in calls if s == ("indeed", "glassdoor")}, {"a", "b"})  # "z" is LinkedIn only
        import titles
        names = [f"n{i}" for i in range(30)]
        week = set()
        for d in range(5):
            week |= set(titles.rotate(names, js.LI_TERM_CAP, date(2026, 12, 8 + d)))
        self.assertEqual(week, set(names))  # every name reaches LinkedIn within ceil(30/6) days

    def test_linkedin_429_stops_linkedin_not_the_run(self):
        for how in ("raise", "log"):  # JobSpy logs a 429 instead of raising it (live run 2026-12-08)
            calls = []

            def fake(**kw):
                calls.append(kw["site_name"])
                if kw["site_name"] == ["linkedin"]:
                    if how == "raise":
                        raise RuntimeError("bad response status code: 429")
                    logging.getLogger("jobspy.linkedin").error("response status code 429 (blocked: use a proxy)")
                    return FakeDF([])
                return FakeDF([ROW])
            with mock.patch("sys.stderr"), self.assertLogs("jobspy.linkedin", "ERROR") if how == "log" else contextlib.nullcontext():
                js.search(["a", "b"], list(js.DEFAULT_SITES), 168, "Dayton, OH", 5, 0, scrape=fake)
            self.assertEqual(calls.count(["linkedin"]), 1, how)
            self.assertEqual(calls.count(["indeed", "glassdoor"]), 4, how)


class OverLevel(unittest.TestCase):  # the user 2026-12-08: 2+ year jobs scored 34-50, drop them before scoring
    def test_required_two_years_is_dropped(self):
        for t in ("Requirements: 2+ years of experience in security operations.",
                  "Two or more years of relevant experience required.",
                  "A minimum of 2 years in technical support.",
                  "2-4 years of hands-on IT experience",
                  "2+ years in technical product support or software engineering"):
            self.assertEqual(js.over_level(t), "2+ years required", t)

    def test_entry_wording_and_preferred_years_are_kept(self):
        for t in ("0-2 years of experience", "1-2 years of experience", "1+ year of IT experience",
                  "2+ years of experience preferred", "2 years of experience is a plus",
                  "Graduating in 2 years", "12 years of experience",
                  "2+ years of college coursework", "with at least two years of coursework completed", ""):
            self.assertEqual(js.over_level(t), "", t)

    def test_drop_counts(self):
        kept, n = js.drop_over_level([{"_text": "2+ years of experience"}, {"_text": "entry level"}])
        self.assertEqual((len(kept), n), (1, 1))


if __name__ == "__main__":
    unittest.main()


def test_main_forces_utf8_stdout():
    """2026-12-10: a non-ASCII company name crashed the scout's print on Windows."""
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "scripts" / "jobspy_scout.py").read_text(encoding="utf-8")
    body = src[src.index("def main("):]
    assert 'reconfigure(encoding="utf-8"' in body[:400]
