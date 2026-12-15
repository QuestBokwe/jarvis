"""liveness: is the posting still open on the employer's own site. No network.
Run: python -m pytest -q
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import liveness as lv  # noqa: E402
import tracker  # noqa: E402


class Plan(unittest.TestCase):
    def test_sites(self):
        self.assertEqual(lv.plan("https://job-boards.greenhouse.io/heartflowinc/jobs/6279609004"),
                         ("greenhouse", "https://boards-api.greenhouse.io/v1/boards/heartflowinc/jobs/6279609004"))
        self.assertEqual(lv.plan("https://jobs.lever.co/acme/0a1b2c3d-0000-4000-8000-123456789abc")[0], "lever")
        self.assertEqual(lv.plan("https://jobs.ashbyhq.com/ibotta/0a1b2c3d-0000-4000-8000-123456789abc"),
                         ("ashby:0a1b2c3d-0000-4000-8000-123456789abc", "https://api.ashbyhq.com/posting-api/job-board/ibotta"))
        wd = "https://adient.wd3.myworkdayjobs.com/wday/cxs/adient/external/job/IT-Intern_R-29354"
        for u in ("https://adient.wd3.myworkdayjobs.com/external/job/IT-Intern_R-29354",
                  "https://adient.wd3.myworkdayjobs.com/en-US/external/job/IT-Intern_R-29354",
                  "https://adient.wd3.myworkdayjobs.com/en-US/external/job/IT-Intern_R-29354/apply/autofillWithResume"):
            self.assertEqual(lv.plan(u), ("workday", wd), u)
        kind, api = lv.plan("https://ebfr.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/jobs/job/11594")
        self.assertEqual(kind, "oracle")
        self.assertIn("siteNumber=CX,Id=%2211594%22", api)

    def test_boards_and_unknown_sites_have_no_check(self):
        for u in ("https://www.linkedin.com/jobs/view/4497218998", "https://www.indeed.com/viewjob?jk=abc",
                  "https://careers.garmin.com/jobs/20420", "", None):
            self.assertIsNone(lv.plan(u), u)


class Classify(unittest.TestCase):
    def test_open_and_closed(self):
        self.assertEqual(lv.classify("greenhouse", 200, json.dumps({"id": 1, "title": "x"})), "open")
        self.assertEqual(lv.classify("greenhouse", 404, ""), "closed")
        self.assertEqual(lv.classify("workday", 404, ""), "closed")
        self.assertEqual(lv.classify("workday", 200, json.dumps({"jobPostingInfo": {"title": "x", "canApply": True}})), "open")
        self.assertEqual(lv.classify("workday", 200, json.dumps({"jobPostingInfo": {"canApply": False}})), "closed")
        self.assertEqual(lv.classify("workday", 200, json.dumps({"errorCode": "HTTP_404"})), "closed")
        self.assertEqual(lv.classify("ashby:abc", 200, json.dumps({"jobs": [{"id": "abc"}]})), "open")
        self.assertEqual(lv.classify("ashby:zzz", 200, json.dumps({"jobs": [{"id": "abc"}]})), "closed")
        self.assertEqual(lv.classify("oracle", 200, json.dumps({"items": [{"Title": "x"}]})), "open")

    def test_never_closed_without_a_clear_sign(self):  # a block or error must never skip a job
        for kind, status, body in (("workday", 429, ""), ("greenhouse", 0, ""), ("greenhouse", 500, ""),
                                   ("greenhouse", 200, "<html>wall</html>"), ("oracle", 200, json.dumps({"items": []})),
                                   ("oracle", 404, ""), ("ashby:abc", 200, json.dumps({"jobs": []})), ("ashby:abc", 404, "")):
            self.assertNotEqual(lv.classify(kind, status, body), "closed", (kind, status))


class Run(unittest.TestCase):
    ROWS = [{"id": "a", "company": "A", "role": "r", "status": "prepared", "notes": "old note", "url": "",
             "employer_url": "https://job-boards.greenhouse.io/a/jobs/1"},
            {"id": "b", "company": "B", "role": "r", "status": "found", "notes": "", "url": "",
             "employer_url": "https://job-boards.greenhouse.io/b/jobs/2"},
            {"id": "c", "company": "C", "role": "r", "status": "applied", "notes": "", "url": "",
             "employer_url": "https://job-boards.greenhouse.io/c/jobs/3"}]

    def test_mark_skips_closed_and_verifies_open_only_in_pipeline(self):
        def get(api):
            return (404, "") if "/a/" in api else (200, json.dumps({"id": 2}))
        calls = []
        with mock.patch.object(tracker, "load", lambda: [dict(r) for r in self.ROWS]), \
             mock.patch.object(tracker, "main", lambda argv: calls.append(argv) or 0):
            out = lv.run(mark=True, get=get, pause=0)
        self.assertEqual([(r["id"], v) for r, v, _ in out], [("a", "closed"), ("b", "open")])  # applied row not checked
        self.assertEqual(calls[0][:3], ["update", "a", "status=skipped"])
        self.assertIn("old note", calls[0][3])
        self.assertTrue(calls[1][2].startswith("verified_date="))

    def test_dry_run_changes_nothing(self):
        calls = []
        with mock.patch.object(tracker, "load", lambda: [dict(r) for r in self.ROWS]), \
             mock.patch.object(tracker, "main", lambda argv: calls.append(argv) or 0):
            lv.run(mark=False, get=lambda api: (404, ""), pause=0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
