"""The shared board for search agents (2026-12-14)."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import team  # noqa: E402


@pytest.fixture(autouse=True)
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(team, "RUNS", tmp_path)


def put(agent, text):
    return team.post(agent, text, tracked=[{"id": "t", "company": "Tracked Co", "role": "IT Intern", "status": "applied"}],
                     known=[{"company": "Reject Co", "role": "IAM Analyst"}])


def test_claims_stop_repeat_searches():
    assert team.claim("a1", "SOC analyst intern 2027 greenhouse") == "go"
    assert team.claim("a2", "greenhouse 2027 intern SOC analyst jobs").startswith("taken by a1")
    assert team.claim("a1", "SOC analyst intern 2027 greenhouse") == "go"  # its own search again is fine
    assert team.claim("a2", "IAM analyst remote lever") == "go"


def test_post_says_why_a_job_is_not_new():
    assert put("a1", "Acme | SOC Intern | https://jobs.lever.co/acme/1").startswith("NEW")
    assert "a1 found it" in put("a2", "Acme Inc | SOC Intern | https://jobs.lever.co/acme/1")
    assert "already tracked" in put("a2", "Tracked Co | IT Intern | https://x.example/1")
    assert "rejected before" in put("a2", "Reject Co | IAM Analyst | https://x.example/2")
    assert put("a2", "Lockheed Martin | IT Intern | https://x.example/3").startswith("NEW")  # defense is the user's call
    for bad in ("Acme https://x", "Acme | IT Intern | javascript:alert(1)", "", "Acme | IT Intern | https://"):
        assert "Not saved" in put("a2", bad), bad


def test_twenty_agents_at_once_lose_nothing(tmp_path):
    ts = [threading.Thread(target=put, args=(f"a{i}", f"Co{i} | IT Intern | https://jobs.lever.co/co{i}/1")) for i in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert "20 new jobs" in team.show()
    team.export(tmp_path / "o.jsonl")
    assert len([json.loads(x) for x in (tmp_path / "o.jsonl").read_text().splitlines()]) == 20


def test_board_links_are_not_employer_links_and_new_starts_clean(tmp_path):
    put("a1", "Acme | SOC Intern | https://www.linkedin.com/jobs/view/1")
    assert team.read()[0]["job"]["employer_url"] == ""
    team.tip("a1", "lever\nworks <b>best</b>")
    assert "lever works b best" in team.show()
    team.board_file(new=True)
    assert "0 new jobs" in team.show()


def test_closed_job_is_refused(monkeypatch):
    import posting_facts as pf
    link = "Acme | IT Intern | https://acme.wd1.myworkdayjobs.com/C/job/X/IT_R1"
    for page, listed, want in (({"status": "closed"}, False, "Closed"), ({"status": "unread", "why": "Workday HTTP 403"}, True, "Closed"),
                               ({"status": "unread", "why": "Workday HTTP 403"}, False, "NEW")):
        monkeypatch.setattr(pf, "read", lambda u, page=page: page)
        monkeypatch.setattr(pf, "off_the_list", lambda u, r, listed=listed: listed)
        assert team.post("a1", link, tracked=[], known=[], closed=team.is_closed).startswith(want)
