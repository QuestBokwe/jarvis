"""github_lists: community internship lists (added 2026-12-08). No network.
Run: python -m pytest -q
"""
import json
import os
import re
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import github_lists as gl  # noqa: E402

TODAY = date(2026, 12, 8)
TS = datetime(2026, 12, 6, tzinfo=timezone.utc).timestamp()


def row(**kw):
    base = {"active": True, "is_visible": True, "date_posted": TS, "company_name": "Acme", "title": "Cybersecurity Intern",
            "locations": ["Remote in USA"], "url": "https://job-boards.greenhouse.io/acme/jobs/1?utm_source=Simplify&ref=Simplify",
            "terms": ["Summer 2027"], "degrees": ["Bachelor's"], "sponsorship": "Other"}
    return base | kw


class Lists(unittest.TestCase):
    def test_keeps_fit_and_cleans_url(self):
        out, _ = gl.candidates([row()], 7, TODAY)
        self.assertEqual(len(out), 1)
        c = out[0]
        self.assertEqual(c["employer_url"], "https://job-boards.greenhouse.io/acme/jobs/1")
        self.assertEqual((c["posted_date"], c["work_mode"], c["term"]), ("2026-12-06", "remote", "summer"))

    def test_drops(self):
        cases = {"old": row(date_posted=TS - 30 * 86400), "inactive": row(active=False),
                 "finance risk": row(title="Enterprise Risk Management Intern"),
                 "senior": row(title="Senior Security Engineer"), "phd": row(degrees=["PhD"]),
                 "abroad": row(locations=["Edmonton, Canada"]),
                 "fall onsite": row(title="Security Intern - Fall 2027", terms=["Fall 2027"], locations=["Boston, MA"])}
        for why, r in cases.items():
            self.assertEqual(gl.candidates([r], 7, TODAY)[0], [], why)

    def test_citizenship_label_is_kept(self):  # 2026-12-17: the user judges it, not the list
        self.assertTrue(gl.candidates([row(sponsorship="U.S. Citizenship is Required")], 7, TODAY)[0])

    def test_summer_onsite_anywhere_in_us_but_other_terms_local_only(self):
        self.assertTrue(gl.candidates([row(locations=["Omaha, NE"], terms=[])], 7, TODAY)[0])  # no terms: summer list
        self.assertTrue(gl.candidates([row(title="IT Co-op", terms=[], locations=["Columbus, OH"])], 7, TODAY)[0])
        self.assertFalse(gl.candidates([row(title="IT Co-op", terms=[], locations=["Omaha, NE"])], 7, TODAY)[0])

    def test_other_list_formats_normalize(self):  # added 2026-12-08
        cyber = json.dumps([
            {"company": "A", "role": "SOC Intern", "location": "Remote (US)", "type": "intern", "clearance": False,
             "url": "https://a/1", "date_added": "2026-12-06"},
            {"company": "B", "role": "Cyber Analyst", "location": "Reston, VA", "type": "earlycareer", "clearance": True,
             "url": "https://b/1", "date_added": "2026-12-06"},
            {"company": "C", "role": "Detection Engineer", "location": "Austin, TX", "type": "newgrad", "clearance": False,
             "url": "https://c/1", "date_added": "2026-12-06", "closed": True}])
        rows = gl.normalize("cyber", cyber, TODAY)
        out, st = gl.candidates(rows, 7, TODAY, "cyber")
        self.assertEqual([c["company"] for c in out], ["A"])  # B is a job far from home, C is closed
        csv = "company,title,season,remote,location,posted_at,url\nD,IT Support Intern,Summer 2027,,\"Omaha, NE\",2026-12-07T00:00:00Z,https://d/1\n"
        out, _ = gl.candidates(gl.normalize("csv", csv, TODAY), 7, TODAY, "csv")
        self.assertEqual((out[0]["term"], out[0]["posted_date"]), ("summer", "2026-12-07"))
        md = ("| Company | Role | Location | Posted | Apply |\n|---|---|---|---|---|\n"
              "| **E** | Cybersecurity Intern | Beaverton, Oregon | 3d | [<img>](https://zapply.jobs/l/d/x) |\n"
              "| ↳ | IT Help Desk Intern | Remote | 1w | [<img>](https://e.com/job/2) |\n")
        out, _ = gl.candidates(gl.normalize("md", md, TODAY), 10, TODAY, "zapply")
        self.assertEqual([(c["company"], c["employer_url"]) for c in out],
                         [("E", ""), ("E", "https://e.com/job/2")])  # a zapply link is not the employer page
        self.assertEqual(out[0]["posted_date"], "2026-12-05")

    def test_short_link_resolves_or_blanks(self):
        with mock.patch.object(gl, "resolve", return_value="https://x.wd5.myworkdayjobs.com/job/1"), \
                mock.patch.object(gl, "LISTS", (("v", "u", "simplify"),)), mock.patch.object(gl.time, "sleep"), \
                mock.patch.object(gl.js, "screen", side_effect=lambda c: (c, 0, [])), \
                mock.patch.object(gl.tracker, "load", return_value=[]):
            os.environ["JARVIS_TODAY"] = TODAY.isoformat()
            try:
                hits, st = gl.scan(7, fetch=lambda u: json.dumps([row(url="https://go.vansh.nyc/1O4")]))
            finally:
                os.environ.pop("JARVIS_TODAY", None)
        self.assertEqual(hits[0]["employer_url"], "https://x.wd5.myworkdayjobs.com/job/1")


def test_indiana_is_not_india():
    """2026-12-13: "india" matched Indianapolis and hid Indiana jobs."""
    import github_lists
    assert not github_lists.ABROAD.search("Indianapolis, IN")
    assert github_lists.ABROAD.search("Bangalore, India")


if __name__ == "__main__":
    unittest.main()


def test_cyber_only_lists_keep_the_title_check_for_other_fields(monkeypatch):
    """2026-12-22: an accountant got SOC and PKI jobs, because these lists skipped the title check for everyone."""
    now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    rows = [{"active": True, "date_posted": now.timestamp(), "title": t, "company_name": "Acme", "url": f"https://x.example/{i}",
             "locations": ["Remote, US"]} for i, t in enumerate(["PKI Operations Engineer", "Accountant"])]

    def roles():
        return [c["role"] for c in gl.candidates(rows, 2, now.date(), "cyber")[0]]
    monkeypatch.setattr(gl, "_similar", lambda title: "")
    assert roles() == ["PKI Operations Engineer", "Accountant"]  # security user: the list is all theirs
    monkeypatch.setattr(gl, "TITLE", re.compile(r"\b(accountant|accounting)\b", re.I))
    assert roles() == ["Accountant"]
