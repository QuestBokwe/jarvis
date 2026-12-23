"""Employers onboarding found for the user (2026-12-22: 143 found, 44 tested. The Workday list ships with 219 of 220
places taken, so Huntington, Goodyear and others were "left for next time", and no later run ever read that list again)."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import discover as d  # noqa: E402
import run_task  # noqa: E402
import watchlist  # noqa: E402

DAY = date(2026, 12, 22)
JOB = [{"role": "IT Intern", "location": "Omaha, NE"}]


def wd(name):
    return f"https://{name}.wd1.myworkdayjobs.com/Careers"


@pytest.fixture(autouse=True)
def full_list(tmp_path, monkeypatch):
    monkeypatch.setattr(watchlist, "FILE", tmp_path / "w.json")
    monkeypatch.setattr(d, "STATE", tmp_path / "s.json")
    monkeypatch.setattr(d, "BY_HAND", tmp_path / "job-boards.md")
    monkeypatch.setattr(d, "MAX_WORKDAY", 2)
    monkeypatch.setattr(d, "MAX_WORKDAY_OWN", 4)
    watchlist.FILE.write_text(json.dumps({"employers": [
        {"company": f"Old {i}", "ats": "workday", "host": f"old{i}.wd1.myworkdayjobs.com", "tenant": f"old{i}", "site": "x"} for i in (1, 2)]}))


def go(links=(), **k):
    return d.run(list(links), "test", fetch=lambda e, _: JOB, today=DAY, **k)


def test_the_users_own_employers_get_extra_workday_places():
    out = go(own=[(n, wd(n.lower())) for n in ("Huntco", "Goodco", "Thirdco")])
    assert [a["company"] for a in out["added"]] == ["Huntco", "Goodco"]
    assert out["no room"] == ["Thirdco"] and out["waiting"] == 0


def test_boards_a_scan_came_across_keep_the_old_limit():
    out = go([("Stranger", wd("stranger"))])
    assert out["added"] == [] and out["no room"] == ["Stranger"]


def test_report_does_not_promise_a_next_time_that_never_comes():
    text = d.report(go([("Stranger", wd("stranger"))]))
    assert "next time" not in text and "Stranger" in text and "Workday" in text


def test_every_later_scan_reads_the_onboarding_list_again(tmp_path, monkeypatch):
    f = tmp_path / "employer-links.txt"
    monkeypatch.setattr(d, "ONBOARD_LINKS", f)
    assert list(d.onboard_links()) == []  # not onboarded yet
    f.write_text(f"Huntco | {wd('huntco')}\n", encoding="utf-8")
    assert list(d.onboard_links()) == [("Huntco", wd("huntco"))]
    seen = {}
    monkeypatch.setattr(d, "saved_links", lambda: [])
    monkeypatch.setattr(d, "list_links", lambda: [])
    monkeypatch.setattr(d, "run", lambda links, why, *a, own=(), **k: seen.update(own=list(own)) or
                        {"added": [], "seen": 0, "known": 0, "waiting": 0, "tested": 0, "left out": {}, "no room": []})
    run_task.new_employers()
    assert seen["own"] == [("Huntco", wd("huntco"))]
    seen.clear()
    assert d.main([]) == 0 and seen["own"]


LINKS = [("Huntco", wd("huntco")), ("Huntco, Inc.", "https://www.huntco.example/careers"), ("Steel Co", "https://steel.example/careers"),
         ("Steel Co", "https://steel.example/jobs"), ("Library | Main", "https://library.example/?p=2909"), ("Bad", "javascript:x")]


def test_careers_pages_it_cannot_read_are_saved_for_the_user():
    rows = d.by_hand(LINKS)
    assert rows == [("Steel Co", "https://steel.example/careers"), ("Library | Main", "https://library.example/?p=2909")]
    assert d.save_by_hand(rows, DAY) == 2 and d.save_by_hand(rows, DAY) == 0  # never twice
    lines = d.BY_HAND.read_text(encoding="utf-8").splitlines()
    assert "- 2026-12-22 | Steel Co | https://steel.example/careers | employer careers page | open it and search by hand" in lines
    assert "- 2026-12-22 | Library / Main | https://library.example/?p=2909 | employer careers page | open it and search by hand" in lines


def test_by_hand_option_tells_the_user(tmp_path, monkeypatch, capsys):
    f = tmp_path / "links.txt"
    f.write_text("".join(f"{c} | {u}\n" for c, u in LINKS), encoding="utf-8")
    monkeypatch.setattr(d, "test_board", lambda e, fetch=None: ("ok", 1, "IT Intern"))
    assert d.main(["--file", str(f), "--by-hand"]) == 0
    text = capsys.readouterr().out
    assert "+ Huntco" in text and "2 employers" in text and "data/job-boards.md" in text and "Steel Co" in text


def test_onboarding_uses_it():
    assert "--by-hand" in (ROOT / ".claude/skills/onboard/SKILL.md").read_text(encoding="utf-8")


def test_a_number_in_the_name_is_not_a_list_marker(tmp_path):
    f = tmp_path / "l.txt"
    f.write_text("1Password | https://x.example/a\n3M | https://x.example/b\n2. Acme | https://x.example/c\n- Beta | https://x.example/d\n"
                 "* 84 Lumber | https://x.example/e\n1) 7-Eleven | https://x.example/f\n", encoding="utf-8")
    assert [c for c, _ in d.file_links(f)] == ["1Password", "3M", "Acme", "Beta", "84 Lumber", "7-Eleven"]


def test_employers_already_scanned_are_not_homework():
    assert d.by_hand([("Old 1", "https://old1.example/careers"), ("Steel Co", "https://steel.example/careers")]) == [
        ("Steel Co", "https://steel.example/careers")]
