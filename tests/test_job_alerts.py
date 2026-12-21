"""Dealbreaker scan, reject list, watchlist filters, fresh alert, daily schedule, drill, funnel.
No network. Run: python -m pytest -q
"""
import contextlib
import io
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
        for t, why in [("A $200 training fee is required before you start", "asks for fees"),
                       ("5+ years of experience in IAM", "3+ years required"),
                       ("At least 3 years of experience working in Cloud Security", "3+ years required"),
                       ("Typically 3-6 years of IAM experience", "3+ years required"),
                       ("Minimum 7 years of relevant experience required.", "3+ years required")]:
            self.assertEqual(rejects.dealbreaker(t), why, t)

    def test_no_false_rejects(self):  # a reject is never shown again, so these must pass
        for t in ["Must be a U.S. citizen to apply", "Active Secret clearance", "Applicants must be a U.S. Person as defined by ITAR.",
                  "Commission-only pay", "No security clearance required", "Security Clearance Level: None required upon applying",
                  "1-5 years of experience", "0 to 5 years experience", "5+ years of experience preferred",
                  "US work authorization required", "2+ years of experience"]:
            self.assertEqual(rejects.dealbreaker(t), "", t)

    def test_reject_list_and_screen(self):
        rejects.FILE = self.dir / "rejects.json"
        a = {"company": "Acme", "role": "SOC Intern", "url": "https://jobs.lever.co/acme/1", "employer_url": "https://jobs.lever.co/acme/1"}
        b = {"company": "Beta", "role": "IAM Intern", "url": "https://jobs.lever.co/beta/2", "employer_url": "https://jobs.lever.co/beta/2",
             "_text": "A starter kit is required before your first shift."}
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
        self.assertTrue(ok("Dayton, OH"))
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
        self.saved_bank = (drill.DIR, drill.BANK)
        drill.STATE = self.dir / "state.json"

    def tearDown(self):
        drill.DIR, drill.BANK = self.saved_bank
        super().tearDown()

    def temp_bank(self, cards=None):
        """Point the drill at a temp folder. cards=None leaves the bank file missing."""
        drill.DIR = self.dir / "drill"
        drill.BANK = drill.DIR / "questions.json"
        if cards is not None:
            drill.DIR.mkdir()
            drill.BANK.write_text(json.dumps(cards), encoding="utf-8")

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = drill.main(list(argv))
        return code, out.getvalue()

    def test_add_gap_question_is_picked_first(self):
        old = {"id": "intro", "q": "Tell me about yourself.", "a": "Present, past, future.", "tags": ["intro"]}
        self.temp_bank([old])
        code, text = self.cli("add", "saml-flow", "How does SAML work?", "The IdP signs an assertion.", "mock-gap, iam,gap,iam")
        self.assertEqual(code, 0, text)
        self.assertIn("saml-flow", text)
        saved = json.loads(drill.BANK.read_text(encoding="utf-8"))
        self.assertEqual(saved, [old, {"id": "saml-flow", "tags": ["mock-gap", "iam", "gap"],
                                       "q": "How does SAML work?", "a": "The IdP signs an assertion."}])
        self.assertEqual(drill.pick(*drill.load()), "saml-flow")
        self.assertEqual([p.name for p in drill.DIR.iterdir()], ["questions.json"])  # no temp file left behind

    def test_add_without_a_bank_starts_one(self):
        self.temp_bank()
        self.assertEqual(self.cli("add", "first", "Q?", "A.")[0], 0)
        self.assertEqual(json.loads(drill.BANK.read_text(encoding="utf-8")), [{"id": "first", "tags": ["gap"], "q": "Q?", "a": "A."}])
        self.assertTrue(drill.next_question().startswith("Interview question:\nQ?"))  # only "gap": no empty brackets

    def test_add_duplicate_leaves_the_bank_alone(self):
        self.temp_bank([{"id": "intro", "q": "Old?", "a": "Old.", "tags": ["intro"]}])
        before = drill.BANK.read_bytes()
        code, text = self.cli("add", "intro", "New?", "New.")
        self.assertEqual((code, text.strip()), (1, "Already exists: intro"))
        self.assertEqual(drill.BANK.read_bytes(), before)

    def test_add_rejects_bad_input(self):
        self.temp_bank()
        for args in [("../bad", "Q?", "A."), ("has space", "Q?", "A."), ("Upper", "Q?", "A."), ("x", "Q?", "A."),
                     ("a" * 65, "Q?", "A."), ("ok-id\n", "Q?", "A."), ("", "Q?", "A."),
                     ("ok-id", "  ", "A."), ("ok-id", "Q?", ""), ("ok-id", "Q?")]:
            with self.subTest(args=args):
                self.assertEqual(self.cli("add", *args)[0], 1)
                self.assertFalse(drill.BANK.exists())

    def test_add_never_replaces_a_damaged_bank(self):
        self.temp_bank([])
        for damaged in ("[{broken", '{"id": "not-a-list"}'):
            with self.subTest(bank=damaged):
                drill.BANK.write_text(damaged, encoding="utf-8")
                self.assertEqual(self.cli("add", "ok-id", "Q?", "A.")[0], 1)
                self.assertEqual(drill.BANK.read_text(encoding="utf-8"), damaged)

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


def test_defense_employers_are_not_rejected():
    """Taken out 2026-12-17: the user decides about defense employers, not Jarvis."""
    import rejects, tracker
    assert not hasattr(rejects, "defense_employer")
    code, _ = tracker.gate([], {"company": "Lockheed Martin", "role": "AI Intern", "posted_date": "2026-12-09"})
    assert code != 5


def test_citizenship_clearance_and_us_person_are_kept():
    """Taken out 2026-12-17: whether these rule a job out depends on the person."""
    import rejects
    for t in ["Applicants must be a U.S. Person as defined by ITAR.", "Access to export-controlled information is required.",
              "This position requires U.S. citizenship.", "TS/SCI clearance required", "Commission-only"]:
        assert not rejects.dealbreaker(t), t
