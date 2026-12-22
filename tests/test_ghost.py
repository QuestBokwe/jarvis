"""Ghost-job and repost signs: liveness.ghost_signals, liveness --ghost, and the job_score advisory. No network."""
import contextlib
import io
import json
import sqlite3
import sys
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_score  # noqa: E402
import liveness as lv  # noqa: E402
import skill_gaps  # noqa: E402
import tracker  # noqa: E402
from test_job_score import BASE, PROFILE, RESUME  # noqa: E402
from test_scripts import Sandbox  # noqa: E402

NOW = date(2026, 12, 22)
KEYS = {"ghost_score", "band", "flags", "age_days", "repost_count"}
GH = "https://job-boards.greenhouse.io/acme/jobs/1234"


def ago(n):
    return (NOW - timedelta(days=n)).isoformat()


def row(days=5, **over):
    return {"id": "a", "company": "Acme Inc", "role": "SOC Analyst", "posted_date": ago(days)} | over


def sig(r=None, text="", history=None):
    return lv.ghost_signals(row() if r is None else r, text, history, today=NOW)


def quotes(text, role="SOC Analyst"):
    return [f["quote"] for f in sig(row(role=role), text)["flags"] if f["rule"] == "evergreen"]


class Age(unittest.TestCase):
    def test_fresh_is_clean(self):
        self.assertEqual(sig(), {"ghost_score": 0, "band": "low", "flags": [], "age_days": 5, "repost_count": 0})

    def test_stale_limits(self):
        self.assertEqual(sig(row(45))["flags"], [])
        g = sig(row(46))
        self.assertEqual((g["flags"][0]["rule"], g["band"], g["age_days"]), ("stale", "medium", 46))
        summer = "Cyber Intern, Summer 2027"
        self.assertEqual(sig(row(60, role=summer))["ghost_score"], 0)
        self.assertEqual(sig(row(90, role=summer))["ghost_score"], 0)
        self.assertGreater(sig(row(91, role=summer))["ghost_score"], 0)
        self.assertEqual(sig(row(60, term="summer"))["ghost_score"], 0)
        self.assertGreater(sig(row(200))["ghost_score"], g["ghost_score"])

    def test_missing_junk_and_future_dates(self):
        for d in ("", None, "soon", "2026-13-45", "2027-01-05", 7, [], "9" * 500):
            g = sig(row(posted_date=d))
            self.assertIsNone(g["age_days"], d)
            self.assertEqual(g["ghost_score"], 0, d)
        self.assertEqual(sig(row(posted_date=ago(3) + "T09:00:00Z"))["age_days"], 3)

    def test_found_date_stands_in_for_posted(self):
        g = sig(row(posted_date="", date_found=ago(70)))
        self.assertEqual(g["age_days"], 70)
        self.assertIn("first seen", g["flags"][0]["why"])

    def test_bad_input_never_crashes(self):
        for r in ({}, None, {"role": 5, "company": ["x"]}):
            g = lv.ghost_signals(r, None, [None, "x", {}, {"company": 3}], today=NOW)
            self.assertEqual(set(g), KEYS)
            self.assertEqual(g["ghost_score"], 0)


class Wording(unittest.TestCase):
    def test_exact_words_are_quoted(self):
        for text, want in (("We are Building a Talent Pool for 2027.", "Building a Talent Pool"),
                           ("This is a pipeline requisition.", "pipeline requisition"),
                           ("to join our talent pipeline today", "talent pipeline"),
                           ("a pipeline for future roles", "pipeline for future roles"),
                           ("Continuous recruitment applies", "Continuous recruitment"),
                           ("We are always accepting applications!", "always accepting applications"),
                           ("This posting is for future openings.", "posting is for future openings"),
                           ("Collecting resumes for future openings", "Collecting resumes for future openings"),
                           ("Note: evergreen requisition", "evergreen requisition"),
                           ("building a\r\n  talent\u200b pool", "building a talent pool")):
            self.assertEqual(quotes(text), [want], text)

    def test_ordinary_words_are_not_flagged(self):
        for text in ("Maintain the CI/CD pipeline and data pipelines", "Grow the sales pipeline",
                     "pipeline for future opportunities in sales", "Evergreen Health is hiring in Evergreen, CO",
                     "Write evergreen content", "We will keep your resume on file for future openings",
                     "Not selected? We keep your application for future openings.",
                     "Continuous integration and continuous improvement", "This is not a pipeline requisition.",
                     "This isn't an evergreen posting", "Join our talent community"):
            self.assertEqual(quotes(text), [], text)

    def test_title(self):
        self.assertEqual(quotes("", "SOC Analyst (Pipeline)"), ["Pipeline"])
        self.assertEqual(quotes("", "Evergreen - SOC Analyst"), ["Evergreen"])
        self.assertEqual(quotes("", "SOC Analyst - Talent Pool"), ["Talent Pool"])
        for t in ("Data Pipeline Engineer", "Pipeline Engineer", "Security Guard - Evergreen"):
            self.assertEqual(quotes("", t), [], t)

    def test_recruiter_job_duties_do_not_count(self):
        self.assertEqual(quotes("You will build a talent pipeline", "Technical Recruiter"), [])
        self.assertEqual(quotes("This is an evergreen posting", "Technical Recruiter"), ["evergreen posting"])

    def test_repeats_count_once_and_score_is_capped(self):
        self.assertEqual(quotes("talent pipeline. Talent Pipeline."), ["talent pipeline"])
        text = ("building a talent pool, talent pipeline, pipeline requisition, evergreen posting, "
                "continuous hiring, always accepting applications")
        hist = [row(d, id=str(d)) for d in (150, 200, 250, 300)]
        g = sig(row(100), text, hist)
        self.assertEqual((g["ghost_score"], g["band"]), (100, "high"))

    def test_hostile_text_is_fast_and_clean(self):
        self.assertNotRegex("".join(quotes("building a\x1b\x07 talent\x00 pool")), r"[\x00-\x1f]")
        t0 = time.time()
        for bad in ("collecting " + "a " * 200_000, "building a " * 50_000, "x" * 500_000, "pipeline of " * 50_000):
            self.assertEqual(quotes(bad), [])
        lv.posting_text("greenhouse", json.dumps({"content": "<" * 200_000}))
        self.assertLess(time.time() - t0, 20)


class Repost(unittest.TestCase):
    def n(self, r, *hist):
        return sig(r, history=list(hist))["repost_count"]

    def test_thirty_day_cycle_with_new_req_ids(self):
        g = sig(row(2, req_id="R-3003"), history=[row(32, id="b", company="ACME", req_id="R-2002"),
                                                  row(62, id="c", req_id="R-1001")])
        self.assertEqual((g["repost_count"], g["flags"][0]["rule"], g["band"]), (2, "repost", "medium"))

    def test_the_row_itself_and_close_dates_do_not_count(self):
        self.assertEqual(self.n(row(2), row(2)), 0)
        self.assertEqual(self.n(row(2), row(40)), 0)  # same id
        no_id = row(2, url=GH)
        no_id.pop("id")
        self.assertEqual(self.n(no_id, row(40, url=GH + "?utm=x")), 0)  # same link
        no_id["url"] = "http://[broken"
        self.assertEqual(self.n(no_id, row(40, id="b", url="http://[broken")), 1)  # a bad link never crashes
        self.assertEqual(self.n(row(2), row(15, id="b")), 0)  # 13 days
        self.assertEqual(self.n(row(2), row(16, id="b")), 1)  # 14 days
        self.assertEqual(self.n(row(2), row(32, id="b"), row(32, id="c")), 1)  # one date, two boards

    def test_other_jobs_and_yearly_programs_do_not_count(self):
        self.assertEqual(self.n(row(2), row(40, id="b", role="Data Analyst"), row(40, id="c", company="Other")), 0)
        self.assertEqual(self.n(row(2, role="Cyber Intern Summer 2027"), row(367, id="b", role="Cyber Intern Summer 2026")), 0)
        self.assertEqual(self.n(row(2, company="", role=""), row(40, id="b", company="", role="")), 0)

    def test_a_late_find_is_not_a_repost(self):
        old = row(40, id="b", date_found=ago(8))
        self.assertEqual(self.n(row(posted_date="", date_found=ago(5)), old), 0)
        self.assertEqual(self.n(row(posted_date="", date_found=ago(5)), row(posted_date="", id="b", date_found=ago(30))), 1)
        self.assertEqual(self.n(row(2), row(id="b", posted_date="junk"), row(id="c", posted_date="2027-06-01")), 0)

    def test_same_input_same_answer(self):
        h = [row(32, id="b"), row(62, id="c"), row(posted_date="", date_found=ago(90), id="d")]
        self.assertEqual(sig(history=h), sig(history=h[::-1]))


class Cli(unittest.TestCase):
    ROWS = [{"id": "a", "company": "Acme", "role": "SOC Analyst", "status": "found", "url": "", "employer_url": GH,
             "posted_date": "2020-01-01", "notes": ""}]

    def go(self, *argv, status=200, body=None):
        body = json.dumps({"id": 1, "content": "&lt;p&gt;This is an evergreen&amp;nbsp;posting&lt;/p&gt;"}) if body is None else body
        out = io.StringIO()
        with mock.patch.object(lv, "fetch", lambda api: (status, body)), \
             mock.patch.object(lv, "read_history", lambda: self.ROWS), \
             mock.patch.object(tracker, "load", lambda: [dict(r) for r in self.ROWS]), \
             contextlib.redirect_stdout(out):
            code = lv.main(list(argv))
        return code, out.getvalue()

    def test_without_the_flag_nothing_changes(self):
        self.assertEqual(self.go("--url", GH), (0, "OPEN: greenhouse HTTP 200\n"))
        self.assertEqual(self.go(), (0, "OPEN    a  Acme | SOC Analyst  (greenhouse HTTP 200)\n"
                                        "1 checked: 1 open, 0 closed, 0 unknown. Add --mark to update the tracker.\n"))

    def test_ghost_adds_lines_and_keeps_the_verdict(self):
        for argv in (("--ghost",), ("--url", GH, "--ghost"), ("--ghost", "--url", GH)):
            code, out = self.go(*argv)
            self.assertEqual(code, 0)
            self.assertTrue(out.startswith("OPEN"), out)
            self.assertIn('"evergreen posting"', out)
            self.assertIn("stale: posted", out)
        code, out = self.go("--url", GH, "--ghost", status=404, body="")
        self.assertEqual((code, out.splitlines()[0]), (0, "CLOSED: greenhouse HTTP 404"))
        self.assertIn("not in the tracker", self.go("--url", GH + "5", "--ghost")[1])

    def test_posting_text_per_site(self):
        for kind, data in (("lever", {"descriptionPlain": "hi"}), ("workday", {"jobPostingInfo": {"jobDescription": "<b>hi</b>"}}),
                           ("ashby:x", {"jobs": [{"id": "y"}, {"id": "x", "descriptionPlain": "hi"}]}),
                           ("oracle", {"items": [{"ExternalDescriptionStr": "hi"}]})):
            self.assertEqual(lv.posting_text(kind, json.dumps(data)).strip(), "hi", kind)
        for kind in ("lever", "workday", "ashby:x", "oracle"):
            for bad in ("", "<html>", "[]", "{}", '{"jobs": 1, "items": [], "jobPostingInfo": "x"}', '{"items": ["x"]}'):
                self.assertEqual(lv.posting_text(kind, bad).strip(), "", (kind, bad))


class ScoreAdvisory(Sandbox):
    def setUp(self):
        super().setUp()
        self.data = self.root / "data"
        (self.data / "profile.json").write_text(json.dumps(PROFILE), encoding="utf-8")
        (self.data / "master_resume.md").write_text(RESUME, encoding="utf-8")

    def score(self, *args, **facts):
        r = self.run_script("job_score.py", json.dumps(BASE | facts), *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_plain_facts_give_the_old_output_and_no_database(self):
        out = self.score()
        self.assertEqual(out.strip(), job_score.render(BASE, job_score.score(BASE, PROFILE, RESUME)).strip())
        self.assertFalse((self.data / "tracker.db").exists())

    def test_advisory_never_changes_the_score(self):
        plain = self.score()
        out = self.score(posted_date="2020-01-01", company="Acme", posting_text="This is an evergreen posting")
        self.assertTrue(out.startswith(plain.rstrip()), out)
        self.assertIn("Ghost/repost advisory: 85/100 HIGH", out)
        self.assertFalse((self.data / "tracker.db").exists())
        self.assertIn("no warning signs", self.score(posted_date=date.today().isoformat()))

    def test_save_uses_tracker_history_and_skill_gaps_still_reads_the_file(self):
        t = date.today()
        for i, d in (("a-1", 2), ("a-0", 40)):
            r = self.run_script("tracker.py", "add", json.dumps(
                {"id": i, "company": "Acme", "role": "Cybersecurity Intern", "status": "found", "req_id": "R-" + i,
                 "posted_date": (t - timedelta(days=d)).isoformat()}))
            self.assertIn("added", r.stdout)
        out = self.score("--save", "a-1", posting_text="evergreen posting } ``` x")
        self.assertIn("repost: same company and role came back 1 time,", out)
        self.assertIn("saved: tracker a-1", out)
        md = (self.data / "scores" / "a-1.md").read_text(encoding="utf-8")
        self.assertIn("Ghost/repost advisory", md)
        m = skill_gaps.re.search(r"Facts used.*?```\s*(\{.*?\})\s*```", md, skill_gaps.re.S)
        self.assertEqual(json.loads(m[1]), BASE)

    def test_history_is_read_only_and_survives_a_bad_file(self):
        db = self.data / "x y#1.db"
        with mock.patch.object(tracker, "DB", db):
            self.assertEqual(lv.read_history(), [])
            self.assertFalse(db.exists())
            db.write_bytes(b"not a database at all, just text" * 40)
            self.assertEqual(lv.read_history(), [])
            db.unlink()
            with contextlib.closing(sqlite3.connect(db)) as c:
                c.execute("CREATE TABLE jobs (seq INTEGER, id TEXT, company TEXT)")
                c.execute("INSERT INTO jobs VALUES (1, 'a', 'Acme')")
                c.commit()
            before = db.read_bytes()
            self.assertEqual(lv.read_history()[0]["company"], "Acme")
            self.assertEqual(db.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
