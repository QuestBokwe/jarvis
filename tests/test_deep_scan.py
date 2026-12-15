"""The wide net keeps every target-field job and drops only what can never work (2026-12-14)."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import deep_scan as d  # noqa: E402
import posting_facts as pf  # noqa: E402
import tracker  # noqa: E402
import watchlist as wl  # noqa: E402


@pytest.mark.parametrize("role,loc,mode,posted,want", [
    ("IT and Security Intern - Summer 2027", "Boston, MA", "", "2026-11-11", ""),       # Lightmatter, missed by the daily filter
    ("Software Engineer Intern", "San Francisco", "", "2026-10-08", ""),
    ("Data Analytics Intern", "Minneapolis, MN", "", "2026-12-04", ""),
    ("IT Support Specialist", "Remote", "remote", "2026-12-01", ""),
    ("Help Desk Technician", "Morgantown, WV", "", "2026-12-01", ""),
    ("IT Support Specialist", "Boston, MA", "", "2026-12-01", "place"),
    ("IT Support Specialist", "Remote", "remote", "2026-10-01", "old"),
    ("IT Intern - Fall 2027", "Boston, MA", "", "2026-12-01", "place"),
    ("IT Intern (Summer 2026)", "Boston, MA", "", "2026-12-01", "old"),
    ("IT Intern", "Boston, MA", "", "2026-08-26", "old"),
    ("IT Intern", "Boston, MA", "", "", "old"),
    ("Security Intern", "Warsaw, Poland", "", "2026-12-01", "abroad"),
    ("Mechanical Engineering Intern", "Boston, MA", "", "2026-12-01", "field"),
    ("PhD Machine Learning Intern", "Boston, MA", "", "2026-12-01", "field"),
    ("Senior Security Analyst", "Remote", "remote", "2026-12-01", "senior"),
])
def test_why_not(monkeypatch, role, loc, mode, posted, want):
    monkeypatch.setattr(tracker, "today", lambda: date(2026, 12, 14))
    assert d.why_not({"company": "Acme", "role": role, "location": loc, "work_mode": mode, "posted_date": posted}) == want
    assert d.why_not({"company": "Skydio", "role": "IT Intern", "location": "", "posted_date": "2026-12-01"}) == "defense"


def test_office_job_is_not_remote():
    assert not wl.ashby_remote({"isRemote": True, "workplaceType": "OnSite"}) and wl.ashby_remote({"isRemote": True})
    page = {"doc": "Are able to work in our San Francisco office 5 days/week.", "remote": True, "title": "Software Engineer Intern"}
    assert "work_mode" not in pf.facts_for({"role": "x"}, page)[0]
