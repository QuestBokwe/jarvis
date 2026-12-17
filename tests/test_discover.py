"""New employers join the watchlist only from a readable board with a fitting US job (2026-12-14)."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import discover as d  # noqa: E402
import watchlist  # noqa: E402

DAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(watchlist, "FILE", tmp_path / "w.json")
    monkeypatch.setattr(d, "STATE", tmp_path / "s.json")
    watchlist.FILE.write_text(json.dumps({"employers": [{"company": "Okta", "ats": "greenhouse", "slug": "okta"}]}))


def test_links_become_boards_and_nothing_else_does():
    assert d.parse("https://job-boards.greenhouse.io/acme/jobs/123") == {"ats": "greenhouse", "slug": "acme"}
    assert d.parse("https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/x_R1")["site"] == "Careers"
    assert d.parse("https://a.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/5")["site"] == "CX_1"
    for bad in ("https://evil.example/boards.greenhouse.io/acme", "https://boards.greenhouse.io.evil.example/a", "javascript:x",
                "https://www.linkedin.com/jobs/1", "https://boards.greenhouse.io/embed/job_app", "http://169.254.169.254/x", ""):
        assert d.parse(bad) is None, bad


def go(links, jobs, **k):
    def fetch(e, _):
        assert e["company"]
        if isinstance(jobs, Exception):
            raise jobs
        return jobs
    return d.run(links, "test", fetch=fetch, today=DAY, **k)


def names():
    return [e["company"] for e in json.loads(watchlist.FILE.read_text())["employers"]]


def test_only_a_fitting_us_job_gets_an_employer_added():
    good = [{"role": "IT Intern", "location": "Omaha, NE"}]
    link = [("Acme", "https://jobs.lever.co/acme/1")]
    assert go(link, good, dry=True)["added"] and names() == ["Okta"]
    assert go(link, good)["added"][0]["company"] == "Acme" and names() == ["Okta", "Acme"]
    assert go(link, good)["known"] == 1 and len(d.added(7, DAY)) == 1
    for co, jobs in (("Nurse Co", [{"role": "Nurse", "location": "Omaha, NE"}]), ("India Co", [{"role": "IT Intern", "location": "Pune, India"}]),
                     ("Boss Co", [{"role": "Senior Security Engineer", "location": "Remote"}]), ("Dead Co", OSError()),
                     ("Lockheed Martin", good), ("Best Staffing", good), ("Okta, Inc.", good)):
        host = "boards.greenhouse.io" if co.startswith("Okta") else "jobs.lever.co"
        go([(co, f"https://{host}/{co.split()[0].lower()}x/1")], jobs)
    assert names() == ["Okta", "Acme", "Lockheed Martin"]  # defense employers are the user's call (2026-12-17)


def test_failed_board_is_not_retried_every_day():
    link = [("Dead", "https://jobs.lever.co/dead/1")]
    assert go(link, OSError())["tested"] == 1 and go(link, OSError())["tested"] == 0
