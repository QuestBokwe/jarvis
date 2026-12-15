"""Dealbreaker scan, reject list, watchlist filters, fresh alert, daily schedule, drill, funnel.
No network. Run: python -m pytest -q
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import daily  # noqa: E402
import drill  # noqa: E402
import fresh_alert  # noqa: E402
import funnel  # noqa: E402
import jobspy_scout  # noqa: E402
import rejects  # noqa: E402
import tracker  # noqa: E402
import watchlist  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        os.environ["JARVIS_TODAY"] = "2026-12-01"
        self.saved = (rejects.FILE, drill.STATE, daily.STATE)  # tests point these at temp files

    def tearDown(self):
        rejects.FILE, drill.STATE, daily.STATE = self.saved
        os.environ.pop("JARVIS_TODAY", None)
        self.tmp.cleanup()


class Dealbreakers(Temp):
    def test_hits(self):
        for t, why in [("Citizenship Requirement: U.S. citizens only", "US citizenship required"),
                       ("Must be a U.S. citizen to apply", "US citizenship required"),
                       ("the successful candidate must qualify as a U.S. Citizen under applicable U.S. export control laws",
                        "US citizenship required"),  # Standard Aero 2026-12-08
                       ("Required: CJIS. United States citizenship and the ability to pass a background check.", "US citizenship required"),
                       ("Remote. This position requires U.S. citizenship.", "US citizenship required"),
                       ("Basic Qualifications · U.S. Citizenship (no dual or Green Card).", "US citizenship required"),
                       ("Active Secret clearance", "security clearance"),
                       ("ability to obtain a security clearance", "security clearance"),
                       ("5+ years of experience in IAM", "3+ years required"),
                       ("At least 3 years of experience working in Cloud Security", "3+ years required"),
                       ("Typically 3-6 years of IAM experience", "3+ years required"),
                       ("Minimum 7 years of relevant experience required.", "3+ years required")]:
            self.assertEqual(rejects.dealbreaker(t), why, t)

    def test_no_false_rejects(self):  # a reject is never shown again, so these must pass
        for t in ["No security clearance required", "Security Clearance Level: None required upon applying",
                  "1-5 years of experience", "0 to 5 years experience", "5+ years of experience preferred",
                  "US work authorization required", "2+ years of experience"]:
            self.assertEqual(rejects.dealbreaker(t), "", t)

    def test_reject_list_and_screen(self):
        rejects.FILE = self.dir / "rejects.json"
        a = {"company": "Acme", "role": "SOC Intern", "url": "https://jobs.lever.co/acme/1", "employer_url": "https://jobs.lever.co/acme/1"}
        b = {"company": "Beta", "role": "IAM Intern", "url": "https://jobs.lever.co/beta/2", "employer_url": "https://jobs.lever.co/beta/2",
             "_text": "Must be a U.S. citizen."}
        c = {"company": "Gamma", "role": "NOC Intern", "url": "https://jobs.lever.co/g/3", "employer_url": "https://jobs.lever.co/g/3", "_text": "Fun team."}
        self.assertTrue(rejects.add(a, "test"))
        self.assertFalse(rejects.add(dict(a), "again"))
        kept, known, new = jobspy_scout.screen([a, b, c])
        self.assertEqual([x["company"] for x in kept], ["Gamma"])
        self.assertEqual((known, len(new)), (1, 1))
        self.assertTrue(rejects.is_rejected(b))  # saved, so it never comes back


class Watchlist(Temp):
    def test_location_rules(self):
        ok = lambda loc, mode="": watchlist.local_ok({"location": loc, "work_mode": mode})  # noqa: E731
        self.assertTrue(ok("Remote (United States | Canada)", "remote"))
        self.assertTrue(ok("Remote - US", "remote"))
        self.assertTrue(ok("Morgantown, WV"))
        self.assertFalse(ok("Remote - Singapore", "remote"))
        self.assertFalse(ok("Remote, Canada", "remote"))
        self.assertFalse(ok("Austin, TX"))

    def test_dates(self):
        self.assertEqual(watchlist._date("2026-11-30T12:00:00-05:00"), "2026-11-30")
        self.assertEqual(watchlist._date(1764460800000), "2025-11-30")
        self.assertEqual(watchlist._date(None), "")

    def test_bank_has_live_ats_only(self):
        emps = json.loads(watchlist.FILE.read_text(encoding="utf-8"))["employers"]
        self.assertGreaterEqual(len(emps), 20)
        self.assertTrue(all(e["ats"] in ("greenhouse", "lever", "ashby", "smartrecruiters", "workable") and e["slug"]
                            for e in emps if e["ats"] not in ("workday", "ukg", "icims", "oracle")))
        self.assertTrue(all(e["host"] and e["tenant"] and e["site"] for e in emps if e["ats"] == "workday"))  # 2026-12-07


class Fresh(Temp):
    def test_unseen_and_format(self):
        h = [{"company": "A", "role": "SOC Intern", "employer_url": "https://jobs.lever.co/a/1", "source": "jobspy", "work_mode": "remote"},
             {"company": "A", "role": "SOC Intern", "employer_url": "https://jobs.lever.co/a/1", "source": "watchlist"},
             {"company": "B", "role": "IAM Intern", "employer_url": "https://jobs.lever.co/b/2", "source": "watchlist", "location": "Remote - US"}]
        seen = {fresh_alert._key(h[2]): "2026-11-30"}
        new = fresh_alert.unseen(h, seen)
        self.assertEqual(len(new), 1)
        text = fresh_alert.format_alert(new, rejected=2)
        self.assertIn("remote? (board says)", text)
        self.assertIn("2 dealbreakers hidden", text)
        self.assertEqual(fresh_alert.format_alert([]), "")


class Daily(Temp):
    def test_due_once_per_day_after_time(self):
        daily.STATE = self.dir / "daily.json"
        self.assertFalse(daily.due("fresh_jobs", datetime(2026, 12, 1, 7, 0)))
        self.assertTrue(daily.due("fresh_jobs", datetime(2026, 12, 1, 9, 0)))
        daily.mark("fresh_jobs", datetime(2026, 12, 1, 9, 0))
        self.assertFalse(daily.due("fresh_jobs", datetime(2026, 12, 1, 23, 0)))
        self.assertTrue(daily.due("fresh_jobs", datetime(2026, 12, 2, 7, 31)))


class Drill(Temp):
    def setUp(self):
        super().setUp()
        drill.STATE = self.dir / "state.json"

    def test_bank_is_valid(self):
        bank = json.loads(drill.BANK.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(bank), 20)
        self.assertEqual(len({q["id"] for q in bank}), len(bank))
        self.assertTrue(all(q["q"] and q["a"] and q["tags"] for q in bank))

    def test_gap_first_then_spacing(self):
        bank, st = drill.load()
        first = drill.pick(bank, st)
        self.assertIn("gap", bank[first]["tags"])
        drill.next_question()
        self.assertIn("practice got", drill.answer())
        self.assertIn("Box 1", drill.grade("ok", date(2026, 12, 1)))  # new card: box 0 -> 1
        _, st = drill.load()
        self.assertEqual(st["cards"][first]["due"], "2026-12-02")
        st["current"] = first
        drill.save(st)
        self.assertIn("Box 1", drill.grade("miss", date(2026, 12, 2)))
        _, st = drill.load()
        self.assertEqual(st["cards"][first]["missed"], 1)
        self.assertEqual(drill.grade("ok"), "No question open. Run: jarvis practice")


class Funnel(Temp):
    def row(self, **kw):
        return {k: "" for k in tracker.COLS} | kw

    def test_rates_and_small_sample_warning(self):
        rows = [self.row(status="interview", source="web", date_applied="2026-11-20", role="SOC Intern", fit_score="82"),
                self.row(status="rejected", source="web", date_applied="2026-11-20", role="IAM Analyst"),
                self.row(status="applied", source="indeed", date_applied="2026-11-21", role="NOC Intern"),
                self.row(status="prepared", source="web"),
                self.row(status="rejected", source="email")]  # never applied (The user declined it)
        out = funnel.report(rows)
        self.assertIn("3 sent, 1 packets prepared", out)
        self.assertIn("web: 2 applied, 2 replied (100%), 1 positive (50%)  too few", out)
        self.assertIn("treat every rate as a hint", out)
        self.assertIn("No applications marked sent", funnel.report([self.row(status="prepared")]))


if __name__ == "__main__":
    unittest.main()


def test_defense_contractors_rejected():
    """The user 2026-12-10: no defense contractors (U.S. Person export control; not one yet)."""
    import rejects, tracker
    for co in ["Lockheed Martin", "RTX", "Raytheon Technologies", "Northrop Grumman", "L3Harris Technologies",
               "BAE Systems, Inc.", "General Dynamics Information Technology", "Booz Allen Hamilton"]:
        assert rejects.defense_employer(co), co
    for co in ["Allstate", "Tenable", "Hewlett Packard Enterprise", "Highmark Health", "Mitretek Labs"]:
        assert not rejects.defense_employer(co), co
    code, _ = tracker.gate([], {"company": "Lockheed Martin", "role": "AI Intern", "posted_date": "2026-12-09"})
    assert code == 5


def test_us_person_text_rejected():
    import rejects
    assert rejects.dealbreaker("Applicants must be a U.S. Person as defined by ITAR.")
    assert rejects.dealbreaker("Access to export-controlled information is required.")
    assert not rejects.dealbreaker("We sell to U.S. customers and partners.")
