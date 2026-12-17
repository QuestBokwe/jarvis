"""Tracker and packet folders agree, closed packets are archived, employer links are found (2026-12-14)."""
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import applied  # noqa: E402
import links  # noqa: E402
import packet_audit  # noqa: E402
import resume_check  # noqa: E402
import tracker  # noqa: E402


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(applied, "APPS", tmp_path / "applications")
    monkeypatch.setattr(applied, "ROOT", tmp_path)
    monkeypatch.setattr(tracker, "DB", tmp_path / "tracker.db")
    monkeypatch.setattr(tracker, "FILE", tmp_path / "tracker.csv")
    monkeypatch.setattr(resume_check, "MASTER", tmp_path / "master.md")
    (tmp_path / "master.md").write_text("# Q\nPython\n", encoding="utf-8")

    def make(i, company, where="internships", status="prepared"):
        d = applied.APPS / where / f"{company} - IT Intern"
        d.mkdir(parents=True)
        (d / "job.md").write_text(f"# x\n\nTracker id: {i}\n", encoding="utf-8")
        return {"id": i, "company": company, "role": "IT Intern", "status": status}
    return make


def test_audit_sorts_prepared_rows(world):
    rows = [world("a-1", "Acme"), world("b-1", "Beta", "internships/applied"),
            {"id": "c-1", "company": "Core", "role": "IT Intern", "status": "prepared"},
            world("l-1", "Lockheed Martin", status="skipped")]
    a = packet_audit.audit(rows)
    assert (a["ready"], a["filed"], a["missing"]) == (["a-1"], ["b-1"], ["c-1"]) and "defense" not in a
    assert len(packet_audit.lines(a)) == 2


def test_failing_open_packet_is_flagged(world):
    row = world("a-1", "Acme")
    (applied.find("a-1") / "resume.md").write_text("# Q\n## EXPERIENCE\n- Ran 500 servers\n", encoding="utf-8")
    assert packet_audit.audit([row])["broken"] == ["a-1"]


def test_status_moves_the_packet_and_undo_brings_it_back(world, capsys):
    world("a-1", "Acme")
    tracker._write_db([{"id": "a-1", "company": "Acme", "role": "IT Intern", "status": "prepared"}])
    tracker.export()
    for status, where in (("skipped", "archived"), ("applied", "applied"), ("rejected", "archived")):
        assert tracker.main(["update", "a-1", f"status={status}"]) == 0
        assert applied.find("a-1").parent.name == where
    assert tracker.main(["update", "a-1", "status=prepared"]) == 0
    assert applied.find("a-1").parent.name == "archived"  # a plain status change never reopens a packet
    applied.place("a-1", "prepared", reopen=True)
    assert applied.find("a-1").parent.name == "internships"


def test_two_writers_at_once_lose_nothing(world):
    tracker._write_db([{"id": f"r-{i}", "company": f"C{i}", "role": "IT Intern", "status": "found"} for i in range(8)])
    tracker.export()
    ts = [threading.Thread(target=tracker.main, args=(["update", f"r-{i}", f"notes=n{i}"],)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert [r["notes"] for r in tracker.load()] == [f"n{i}" for i in range(8)]


def test_link_needs_one_exact_title_match():
    emps = {"acme": {"company": "Acme", "ats": "greenhouse"}}
    post = lambda role, n: {"role": role, "employer_url": f"https://x/{n}", "posted_date": "2026-12-01"}  # noqa: E731
    board = [post("IT Intern (Summer 2027)", 1), post("IT Intern 2026", 2), post("SOC Intern", 3), post("SOC Intern", 4)]
    jobs = [{"company": "Acme, Inc.", "role": "2027 IT Internship"}, {"company": "Acme", "role": "SOC Intern"},
            {"company": "Acme", "role": "IAM Intern"}, {"company": "Other", "role": "IT Intern"}]
    assert links.fill(jobs, emps=emps, fetch=lambda e, t: board) == 1
    assert jobs[0]["employer_url"] == "https://x/1" and "employer_url" not in jobs[1]

    def dead(e, t):
        raise OSError("down")
    assert links.resolve([{"company": "Acme", "role": "IT Intern"}], emps=emps, fetch=dead) == {}
