"""Which places are abroad, and which are local (2026-12-22: an accountant in Columbus, Ohio lost jobs in Dublin, OH,
was offered remote jobs in Pakistan, and Wilmington, Delaware counted as her Delaware County)."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import deep_scan  # noqa: E402
import field  # noqa: E402
import posting_facts  # noqa: E402
import watchlist as wl  # noqa: E402


@pytest.mark.parametrize("loc", ["Dublin, OH", "Dublin, Ohio", "London, KY", "Berlin, CT", "Peru, IN", "Poland, OH", "Albuquerque, New Mexico",
                                 "Santa Fe, NM", "Lima, OH", "Dublin, Ohio, United States", "Indianapolis, IN", "Rome, GA", "Remote", ""])
def test_us_towns_with_foreign_names_are_not_abroad(loc):
    assert not wl.abroad(loc)


@pytest.mark.parametrize("loc", ["Dublin", "Dublin, Ireland", "Pakistan", "Lahore, Pakistan", "Peru", "Lima, Peru", "Nigeria", "Nairobi, Kenya",
                                 "Dhaka, Bangladesh", "Jakarta, Indonesia", "Mexico", "London, UK",
                                 # country codes that look like US states
                                 "Berlin, DE", "Bangalore, IN", "Toronto, CA", "Tel Aviv, Israel, IL", "Bogota, Colombia, CO"])
def test_other_countries_are_abroad(loc):
    assert wl.abroad(loc)


def test_every_scan_uses_the_same_rule():
    job = {"role": "SOC Analyst", "posted_date": "2026-12-20", "work_mode": "remote", "company": "X"}
    assert not wl.local_ok(job | {"location": "Pakistan"}) and wl.local_ok(job | {"location": "Dublin, OH"})
    assert "abroad" in posting_facts.place_problem({"location": "Pakistan", "work_mode": "remote"})
    assert "abroad" not in posting_facts.place_problem({"location": "Dublin, OH", "work_mode": "onsite"})


def test_the_wide_scan_too(monkeypatch):
    monkeypatch.setattr(deep_scan.tracker, "_age", lambda day: 1)
    job = {"role": "SOC Analyst", "posted_date": "2026-12-20", "work_mode": "remote", "company": "X"}
    assert deep_scan.why_not(job | {"location": "Pakistan"}) == "abroad"
    assert deep_scan.why_not(job | {"location": "Dublin, OH"}) == ""


OHIO = {"home_state": "Ohio", "local_terms": ["columbus", "dublin", "delaware"]}


@pytest.mark.parametrize("loc,near", [("Delaware, OH", True), ("Delaware County, Ohio", True), ("Columbus, OH", True),
                                      ("Wilmington, Delaware", False), ("Wilmington, Delaware, United States", False),
                                      ("Delaware, United States", False), ("Newark, DE", False)])
def test_a_town_named_like_another_state_is_not_that_state(loc, near):
    assert bool(re.search(field.local_pattern(OHIO), loc, re.I)) is near
    assert bool(re.search(field.place_pattern(["columbus", "delaware"]), loc.lower())) is near


def test_big_cities_that_share_the_state_name_still_count():
    jersey = {"home_state": "New Jersey", "local_terms": ["new york"]}
    for loc in ("New York, NY", "Brooklyn, New York, United States", "New York, United States"):
        assert re.search(field.local_pattern(jersey), loc, re.I), loc
    dc = {"home_state": "Virginia", "local_terms": ["washington"]}
    assert re.search(field.local_pattern(dc), "Washington, DC", re.I)
    assert not re.search(field.local_pattern(dc), "Seattle, Washington", re.I)
