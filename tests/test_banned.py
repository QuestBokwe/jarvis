"""Sites the user banned never come through a scan, the tracker, the watchlist or onboarding."""
import json

import pytest

import discover
import jobspy_scout
import onboard_merge
import rejects
import team
import tracker
import watchlist

BAD = {"company": "Acme", "role": "Security Intern", "url": "https://www.badsite.io/jobs/1", "employer_url": ""}
GOOD = {"company": "Acme", "role": "Security Intern", "url": "https://jobs.lever.co/acme/1", "employer_url": ""}


@pytest.fixture(autouse=True)
def _ban(tmp_path, monkeypatch):
    monkeypatch.setattr(rejects, "BANNED", tmp_path / "banned_sites.json")
    rejects.BANNED.write_text('["badsite.io"]', encoding="utf-8")


@pytest.mark.parametrize("company,link", [
    ("Acme", "https://badsite.io/x"), ("Acme", "http://jobs.BadSite.io"), ("Bad Site", ""), ("badsite.io", ""),
    ("Acme", "https://t.example.com/r?to=https%3A%2F%2Fbadsite.io%2Fjobs")])
def test_hits(company, link):
    assert rejects.banned(company, link) == "badsite.io"


@pytest.mark.parametrize("company,link", [
    ("Acme", "https://notbadsite.io/x"), ("Acme", "https://badsite.io.example.com/x"), ("Badsite Security", ""), ("", "")])
def test_lookalikes_pass(company, link):
    assert rejects.banned(company, link) == ""


def test_no_file_bans_nothing_and_a_broken_one_is_loud():
    rejects.BANNED.write_text("{oops", encoding="utf-8")
    with pytest.raises(ValueError):
        rejects.banned("Acme", "https://badsite.io")
    rejects.BANNED.unlink()
    assert rejects.banned("Acme", "https://badsite.io") == ""


def test_scans_team_and_tracker_drop_it():
    kept, n, new = jobspy_scout.screen([BAD, GOOD], known=[])
    assert kept == [GOOD] and n == 1 and not new
    assert rejects.is_rejected(BAD, []) and not rejects.is_rejected(GOOD, [])
    assert team.post("a", "Acme | Security Intern | https://badsite.io/1", tracked=[], known=[]).startswith("Known")
    code, lines = tracker.gate([], BAD)
    assert code == 4 and "BANNED" in lines[0]


def test_tracker_add_refuses(monkeypatch, capsys):
    monkeypatch.setattr(tracker, "load", lambda: [])
    monkeypatch.setattr(tracker, "save", lambda rows: pytest.fail("saved a banned job"))
    assert tracker._main(["add", json.dumps(BAD | {"id": "x", "status": "found"})]) == 1
    assert "banned" in capsys.readouterr().out


def test_employers_and_boards(tmp_path, monkeypatch):
    p = onboard_merge.merge([("x", {
        "employers": [{"company": "Bad Site", "url": "https://jobs.lever.co/badsite"}, {"company": "Acme", "url": GOOD["url"]}],
        "boards": [{"name": "Board", "url": "https://badsite.io"}]})])
    assert [e["company"] for e in p["employers"]] == ["Acme"] and p["boards"] == []
    monkeypatch.setattr(watchlist, "FILE", tmp_path / "w.json")
    monkeypatch.setattr(discover, "STATE", tmp_path / "s.json")
    watchlist.FILE.write_text('{"employers": []}', encoding="utf-8")
    assert discover.run([("", "https://jobs.lever.co/badsite")], "t", dry=True, fetch=lambda *a: [])["seen"] == 0
