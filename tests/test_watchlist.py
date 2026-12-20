"""watchlist: Workday boards (health systems, added 2026-12-07). No network.
Run: python -m pytest -q
"""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import watchlist as wl  # noqa: E402

EMP = {"company": "Valley Health", "ats": "workday", "host": "valleyhealth.wd1.myworkdayjobs.com",
       "tenant": "valleyhealth", "site": "VH", "search": ["security", "help desk"]}
PAGE = {"total": 3, "jobPostings": [
    {"title": "Associate IT Support Tech", "externalPath": "/job/Dayton/Associate-IT-Support-Tech_JR1",
     "locationsText": "Dayton, OH", "postedOn": "Posted 2 Days Ago"},
    {"title": "Senior Security Engineer", "externalPath": "/job/x/Senior_JR2", "locationsText": "Remote",
     "postedOn": "Posted Today"},
    {"title": "IAM Analyst I", "externalPath": "/job/x/IAM_JR3", "locationsText": "12 Locations",
     "postedOn": "Posted 30+ Days Ago"}]}


class Workday(unittest.TestCase):
    def setUp(self):
        os.environ["JARVIS_TODAY"] = "2026-12-07"

    def tearDown(self):
        os.environ.pop("JARVIS_TODAY", None)

    def test_posted_text_to_date(self):
        t = date(2026, 12, 7)
        self.assertEqual(wl.wd_posted("Posted Today", t), "2026-12-07")
        self.assertEqual(wl.wd_posted("Posted Yesterday", t), "2026-12-06")
        self.assertEqual(wl.wd_posted("Posted 3 Days Ago", t), "2026-12-04")
        self.assertEqual(wl.wd_posted("Posted 30+ Days Ago", t), "")  # stale, never scored
        self.assertEqual(wl.wd_posted("", t), "")

    def test_fetch_maps_dedupes_and_drops_senior(self):
        with mock.patch.object(wl, "wd_call", return_value=PAGE) as call:
            out = wl.fetch(EMP, [])
        self.assertEqual(call.call_count, 2)  # one search per term
        self.assertEqual([c["role"] for c in out], ["Associate IT Support Tech", "IAM Analyst I"])  # deduped
        a = out[0]
        self.assertEqual(a["posted_date"], "2026-12-05")
        self.assertEqual(a["employer_url"], "https://valleyhealth.wd1.myworkdayjobs.com/VH/job/Dayton/Associate-IT-Support-Tech_JR1")
        self.assertTrue(wl.local_ok(a))
        self.assertTrue(out[1]["_multi"])  # "12 Locations": decided after the detail page
        self.assertTrue(wl.local_ok(out[1]))

    def test_detail_fills_date_text_location(self):
        c = {"location": "12 Locations", "work_mode": "", "_multi": True, "url": "u", "employer_url": "u"}
        wl.wd_detail(c, {"jobDescription": "<p>Entra ID &amp; RBAC</p>", "startDate": "2026-12-03",
                         "location": "Columbus, OH", "additionalLocations": ["Remote - OH"],
                         "remoteType": "Remote", "externalUrl": "https://x.myworkdayjobs.com/s/job/1"})
        self.assertIn("Entra ID & RBAC", c["_text"])
        self.assertEqual(c["posted_date"], "2026-12-03")
        self.assertEqual(c["work_mode"], "remote")
        self.assertEqual(c["employer_url"], "https://x.myworkdayjobs.com/s/job/1")
        self.assertFalse(c["_multi"])
        far = wl.wd_detail({"location": "", "work_mode": ""}, {"location": "Phoenix, AZ"})
        self.assertFalse(wl.local_ok(far))

    def test_title_guard_skips_clinical_and_guard_jobs(self):  # 2026-12-07: 47 min run, 99 of 151 calls got 429
        for t in ["IT Support Specialist", "Identity Access Analyst", "Epic Analyst", "Information Technology Intern",
                  "Cybersecurity Analyst I", "Help Desk Technician"]:
            self.assertTrue(wl.wd_title_ok(t), t)
        for t in ["Registered Nurse", "Pharmacy Technician", "Security Officer", "Claims Representative",
                  "Patient Access Representative", "Senior Security Engineer", "Lab Technician"]:
            self.assertFalse(wl.wd_title_ok(t), t)

    def test_detail_cap(self):
        page = {"jobPostings": [{"title": f"IT Analyst {i}", "externalPath": f"/job/x/{i}", "locationsText": "Remote",
                                 "postedOn": "Posted Today"} for i in range(wl.WD_DETAIL_MAX + 5)]}
        detail_calls = []

        def fake(url, body=None):
            if body is not None:
                return page
            detail_calls.append(url)
            return {"jobPostingInfo": {"jobDescription": "", "location": "Remote"}}

        emp = dict(EMP, search=["it"])
        with mock.patch.object(wl, "wd_call", fake), \
             mock.patch.object(wl, "FILE", mock.MagicMock(read_text=lambda **k: json.dumps({"employers": [emp]}))), \
             mock.patch.object(wl.js, "screen", lambda f: (f, 0, [])), \
             mock.patch.object(wl.js, "classify", lambda t, k: {"pass": k, "dup": 0, "stale": 0}), \
             tempfile.TemporaryDirectory() as d, mock.patch.object(wl, "CACHE", Path(d) / "wd.json"):
            hits, _ = wl.scan(days=7, words=[], workday=True)
            saved = json.loads((Path(d) / "wd.json").read_text(encoding="utf-8"))
        self.assertEqual(len(detail_calls), wl.WD_DETAIL_MAX)
        self.assertEqual(saved["date"], "2026-12-07")
        self.assertEqual(len(saved["hits"]), len(hits))

    def test_cut_off_workday_run_keeps_the_boards_it_read(self):  # 2026-12-19: 51 minutes lost
        emps = [dict(EMP, company=c, tenant=c, search=["it"]) for c in ("a", "b", "c")]
        job = {"company": "x", "role": "IT Analyst", "posted_date": "2026-12-07", "location": "Remote",
               "work_mode": "remote", "url": "u", "employer_url": "u", "_text": ""}
        asked = []

        def fetch(stop):
            def f(e, w):
                asked.append(e["company"])
                if e["company"] == stop:
                    raise KeyboardInterrupt  # the run is stopped here
                return [dict(job, company=e["company"])]
            return f

        with tempfile.TemporaryDirectory() as d, mock.patch.object(wl, "CACHE", Path(d) / "wd.json"), \
             mock.patch.object(wl, "FILE", mock.MagicMock(read_text=lambda **k: json.dumps({"employers": emps}))), \
             mock.patch.object(wl.js, "fit", lambda *a: True), \
             mock.patch.object(wl.js, "screen", lambda f: (f, 0, [])), \
             mock.patch.object(wl.js, "classify", lambda t, k: {"pass": k, "dup": 0, "stale": 0}):
            with mock.patch.object(wl, "fetch", fetch("c")), self.assertRaises(KeyboardInterrupt):
                wl.scan(words=[], workday=True)
            self.assertEqual(len(wl.load_partial(date(2026, 12, 7))), 2)
            self.assertEqual(wl.load_partial(date(2026, 12, 8)), {})  # yesterday's read is not reused
            asked.clear()
            with mock.patch.object(wl, "fetch", fetch(None)):
                hits, st = wl.scan(words=[], workday=True)
            self.assertEqual((asked, st["resumed"]), (["c"], 2))
            self.assertEqual(sorted(h["company"] for h in hits), ["a", "b", "c"])
            self.assertFalse(wl.partial_file().exists())  # a finished run leaves nothing behind

    def _normal_run(self, cache):
        """Default run (no Workday calls) with a given cache file content."""
        emps = {"employers": [EMP, {"company": "Okta", "ats": "greenhouse", "slug": "okta"}]}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "wd.json"
            if cache is not None:
                path.write_text(json.dumps(cache), encoding="utf-8")
            with mock.patch.object(wl, "fetch", side_effect=lambda e, w: self.assertNotEqual(e["ats"], "workday") or []), \
                 mock.patch.object(wl, "FILE", mock.MagicMock(read_text=lambda **k: json.dumps(emps))), \
                 mock.patch.object(wl.js, "screen", lambda f: (f, 0, [])), \
                 mock.patch.object(wl.js, "classify", lambda t, k: {"pass": k, "dup": 0, "stale": 0}), \
                 mock.patch.object(wl, "CACHE", path):
                return wl.scan(days=7, words=[])

    def test_normal_run_skips_workday_and_adds_fresh_cache(self):  # 2026-12-07: Workday took 32-47 min
        hit = {"company": "Valley Health", "role": "IT Analyst", "posted_date": "2026-12-06", "employer_url": "u"}
        hits, st = self._normal_run({"date": "2026-12-07", "hits": [hit]})
        self.assertEqual(hits, [hit])
        self.assertEqual((st["cached"], st["cache_date"]), (1, "2026-12-07"))
        self.assertEqual(self._normal_run({"date": "2026-12-03", "hits": [hit]})[0], [])  # cache too old
        self.assertEqual(self._normal_run(None)[1]["cache_date"], None)  # never run

    def test_429_is_retried_then_succeeds(self):
        answers = iter([(429, ""), (200, json.dumps({"ok": 1}))])
        waits = []
        self.assertEqual(wl.wd_call("https://x/jobs", {"a": 1}, sleep=waits.append,
                                    send=lambda u, b: next(answers)), {"ok": 1})
        self.assertIn(wl.WD_RETRY[0], waits)
        with self.assertRaises(RuntimeError):  # a 404 is not retried
            wl.wd_call("https://x/jobs", sleep=waits.append, send=lambda u, b: (404, ""))

    def test_smartrecruiters_and_workable_map_to_candidates(self):  # added 2026-12-08
        sr = {"totalFound": 2, "content": [
            {"id": "744", "name": "IT Support Analyst", "releasedDate": "2026-12-07T21:19:33.419Z",
             "location": {"fullLocation": "United States", "remote": True}},
            {"id": "745", "name": "Senior Security Engineer", "releasedDate": "2026-12-07T00:00:00Z", "location": {}}]}
        wk = {"jobs": [{"title": "Security Analyst", "url": "https://apply.workable.com/j/ABC", "published_on": "2026-12-06",
                        "telecommuting": True, "city": "", "state": "", "country": "United States",
                        "description": "<p>Use Splunk</p>"}]}
        with mock.patch.object(wl, "get", return_value=sr) as g:
            out = wl.fetch({"company": "Exp", "ats": "smartrecruiters", "slug": "Experian"}, set())
        self.assertIn("country=us", g.call_args[0][0])
        self.assertEqual([c["role"] for c in out], ["IT Support Analyst"])
        self.assertEqual((out[0]["posted_date"], out[0]["work_mode"], out[0]["employer_url"]),
                         ("2026-12-07", "remote", "https://jobs.smartrecruiters.com/Experian/744"))
        with mock.patch.object(wl, "get", return_value=wk):
            out = wl.fetch({"company": "W", "ats": "workable", "slug": "w"}, set())
        self.assertEqual((out[0]["posted_date"], out[0]["work_mode"], out[0]["_text"].strip()),
                         ("2026-12-06", "remote", "Use Splunk"))

    def test_icims_error_is_not_no_jobs(self):  # 2026-12-19: 39 boards answered 504 for 3 days and nothing said so
        emp = {"company": "I", "ats": "icims", "host": "h.icims.com"}
        with mock.patch.object(wl, "http", return_value=(504, "")), self.assertRaisesRegex(RuntimeError, "HTTP 504"):
            wl.fetch(emp, set())
        with mock.patch.object(wl, "http", return_value=(200, "no openings")):
            self.assertEqual(wl.fetch(emp, set()), [])

    def test_a_whole_system_down_is_named(self):
        import source_health as sh
        from datetime import datetime
        now = datetime.now()
        rows = [{"source": "board:icims", "name": f"i{n}", "count": 0, "error": "HTTP 504"} for n in range(6)]
        rows += [{"source": "board:lever", "name": f"l{n}", "count": 1, "error": ""} for n in range(60)]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sh, "RUNS", Path(d)):
            sh.record(rows, now)
            self.assertEqual(sh.outage(now), "")  # 6 of 66 is under its 1 in 5
            self.assertIn("icims (all 6 boards)", sh.systems_down(now))
            sh.record([{"source": "board:icims", "name": "i0", "count": 2, "error": ""}], now)
            self.assertEqual(sh.systems_down(now), "")

    def test_ukg_and_icims_map_to_candidates(self):  # added 2026-12-08
        ukg = {"opportunities": [{"Id": "ab", "Title": "Cybersecurity Intern", "PostedDate": "2026-12-07T19:08:43Z",
                                  "BriefDescription": "SOC work", "Locations": [
                                      {"Address": {"City": "Raleigh", "State": {"Code": "NC"}}}]}]}
        with mock.patch.object(wl, "http", return_value=(200, json.dumps(ukg))):
            out = wl.fetch({"company": "U", "ats": "ukg", "tenant": "T1", "board": "B1"}, set())
        self.assertEqual((out[0]["location"], out[0]["posted_date"]), ("Raleigh, NC", "2026-12-07"))
        self.assertTrue(out[0]["employer_url"].endswith("/T1/JobBoard/B1/OpportunityDetail?opportunityId=ab"))
        self.assertEqual(wl.ukg_detail('x({"Description":"\\u003cp\\u003eUse Splunk\\u003c/p\\u003e"})').strip(), "Use Splunk")
        search = 'a href="https://h.icims.com/jobs/101/x/job" b href="https://h.icims.com/jobs/205/y/job"'
        job = ('<script type="application/ld+json">{"@type":"JobPosting","title":"IT Intern","datePosted":"2026-12-03T05:00:00Z",'
               '"description":"<p>Help desk</p>","jobLocation":[{"address":{"addressLocality":"Milford","addressRegion":"MA"}}]}</script>')
        pages = {"https://h.icims.com/jobs/search?ss=1&in_iframe=1&pr=0": (200, search),
                 "https://h.icims.com/jobs/205/job?in_iframe=1": (200, job),
                 "https://h.icims.com/jobs/101/job?in_iframe=1": (200, "no data")}
        with mock.patch.object(wl, "http", side_effect=lambda u, b=None: pages.get(u, (200, ""))):
            out = wl.fetch({"company": "I", "ats": "icims", "host": "h.icims.com"}, set())
        self.assertEqual([(c["role"], c["posted_date"], c["location"]) for c in out], [("IT Intern", "2026-12-03", "Milford, MA")])

    def test_onsite_internships_pass_anywhere_in_us_other_jobs_do_not(self):  # summer rule, decision 2026-12-01
        c = lambda role, loc, mode="": {"role": role, "location": loc, "work_mode": mode}  # noqa: E731
        self.assertTrue(wl.local_ok(c("IT Intern", "Milford, MA")))
        self.assertTrue(wl.local_ok(c("Intern, IT Digital", "UNAVAILABLE, UNAVAILABLE")))
        self.assertFalse(wl.local_ok(c("Security Intern - Fall 2027", "Boston, MA")))
        self.assertFalse(wl.local_ok(c("IT Support Analyst", "Boston, MA")))
        self.assertFalse(wl.local_ok(c("Supply Chain Internship - Summer 2027", "El Segundo, CA")))
        self.assertFalse(wl.local_ok(c("Security Intern", "Toronto, Canada")))
        self.assertFalse(wl.local_ok(c("Security Software Applications Eng Graduate Intern", "PRC, Shanghai")))  # Intel, 2026-12-08
        self.assertTrue(wl.local_ok(c("IT Support Analyst", "Remote", "remote")))

    def test_watchlist_file_entries_are_complete(self):
        emps = json.loads((ROOT / "data" / "watchlist.json").read_text(encoding="utf-8"))["employers"]
        for e in emps:
            need = {"workday": ("host", "tenant", "site"), "ukg": ("tenant", "board"), "icims": ("host",), "oracle": ("host", "site")}.get(e["ats"], ("slug",))
            self.assertIn(e["ats"], ("greenhouse", "lever", "ashby", "workday", "smartrecruiters", "workable", "ukg", "icims", "oracle"),
                          e["company"])
            for k in need:
                self.assertTrue(e.get(k), f"{e['company']} missing {k}")


if __name__ == "__main__":
    unittest.main()
