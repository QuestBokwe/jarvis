"""tracker.py dupes --fuzzy, tracker.py search and `jarvis search`. Every database here is a temporary one."""
import json
import os
import sqlite3
import stat
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import jarvis_cli as cli  # noqa: E402
import tracker  # noqa: E402


def row(i, company, role, **more):
    return {c: "" for c in tracker.COLS} | {"id": i, "company": company, "role": role, "status": "found"} | more


ROWS = [row("acme-1", "Acme Robotics", "SOC Analyst", location="Austin, TX", notes='said "call back" at 100% pay'),
        row("beta-1", "Beta Bank", "Cybersecurity Intern", status="interview", notes="NOT a fit OR maybe; snake_case"),
        row("gamma-1", "Gamma", "Network Engineer (C++)", contact_name="Dana Example", notes="snakeXcase, 1000 staff")]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(tracker, "DATA", tmp_path)
    monkeypatch.setattr(tracker, "DB", tmp_path / "tracker.db")
    monkeypatch.setattr(tracker, "FILE", tmp_path / "tracker.csv")
    tracker.save(ROWS)
    return tmp_path / "tracker.db"


@pytest.fixture(params=["fts5", "like"])
def engine(request, monkeypatch):
    if request.param == "like":  # a SQLite build without FTS5 fails exactly like this
        monkeypatch.setattr(tracker, "FTS_TABLE", "CREATE VIRTUAL TABLE idx USING no_such_module(a)")
    return request.param


@pytest.fixture(autouse=True)
def no_rapidfuzz(monkeypatch):
    monkeypatch.setitem(sys.modules, "rapidfuzz", None)  # importing it raises ImportError


def ids(query, rows=ROWS):
    return [r["id"] for r in tracker.search(rows, query)]


# ---------- search ----------
@pytest.mark.parametrize("query, want", [
    ("acme", ["acme-1"]), ("ANALYST acme", ["acme-1"]), ("acme intern", []), ("cyber", ["beta-1"]),
    ("dana", ["gamma-1"]), ("interview", ["beta-1"]), ("austin", ["acme-1"]), ("gamma-1", ["gamma-1"]),
    ('"acme', ["acme-1"]), ('"call back"', ["acme-1"]), ("-acme", ["acme-1"]), ("acme*", ["acme-1"]),
    ("(acme)", ["acme-1"]), ("acme:", ["acme-1"]), ("acme - analyst", ["acme-1"]),
    ("acme OR beta", []), ("NOT fit", ["beta-1"]), ("company:acme", []),
    ("NEAR(acme analyst)", []), ("'; DROP TABLE jobs; --", []), ("x' OR '1'='1", []), ("acme\0analyst", ["acme-1"]),
    ("\ud800 acme", ["acme-1"]),
])
def test_search_treats_every_query_as_plain_words(engine, query, want):
    assert ids(query) == want


def test_like_escapes_wildcards(monkeypatch):
    monkeypatch.setattr(tracker, "FTS_TABLE", "CREATE VIRTUAL TABLE idx USING no_such_module(a)")
    assert ids("snake_case") == ["beta-1"]  # not snakeXcase
    assert ids("100%") == ["acme-1"]  # not 1000
    assert ids("a\\b") == []


def test_best_match_comes_first():
    rows = [row("a", "Other", "Clerk", notes="once worked with Acme on a long project"), row("b", "Acme", "Clerk")]
    assert ids("acme", rows) == ["b", "a"]


def test_search_command(db, capsys):
    before = db.read_bytes()
    assert tracker.main(["search", "acme", "analyst"]) == 0
    assert capsys.readouterr().out == "acme-1 found Acme Robotics | SOC Analyst\n"
    assert tracker.main(["search", "zebra"]) == 0 and "no jobs match: zebra" in capsys.readouterr().out
    for bad in ([], [""], ["  "], ['"" * - %']):
        assert tracker.main(["search", *bad]) == 2
        assert "at least one word" in capsys.readouterr().out
    assert db.read_bytes() == before


def test_search_is_never_out_of_date(db, capsys):
    tracker.main(["update", "acme-1", "notes=zebra"])
    tracker.main(["add", json.dumps({"id": "new-1", "company": "Delta", "role": "Zebra Keeper", "status": "found"})])
    c = sqlite3.connect(db)  # a change made without tracker.py
    c.execute("UPDATE jobs SET notes='zebra too' WHERE id='gamma-1'")
    c.commit()
    c.close()
    capsys.readouterr()
    tracker.main(["search", "zebra"])
    assert {ln.split()[0] for ln in capsys.readouterr().out.splitlines()} == {"acme-1", "new-1", "gamma-1"}
    tracker.main(["search", "call back"])
    assert "no jobs match" in capsys.readouterr().out  # the old note is gone


def test_search_while_the_database_is_being_written(db, capsys):
    writer = sqlite3.connect(db)
    writer.execute("BEGIN IMMEDIATE")
    try:
        assert tracker.main(["search", "acme"]) == 0
    finally:
        writer.close()
    assert "acme-1" in capsys.readouterr().out


def test_search_read_only_database(db, capsys):
    os.chmod(db, stat.S_IREAD)
    try:
        assert tracker.main(["search", "acme"]) == 0
    finally:
        os.chmod(db, stat.S_IREAD | stat.S_IWRITE)
    assert "acme-1" in capsys.readouterr().out


# ---------- jarvis search ----------
def test_cli_search_joins_words_and_needs_data(monkeypatch, tmp_path, capsys):
    calls = []
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "script", lambda name, *a: calls.append((name, a)) or 0)
    assert cli.main(["search", "acme"]) == 1 and "jarvis setup" in capsys.readouterr().out
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_text("{}", encoding="utf-8")
    assert cli.main(["search", "-remote", "soc", "analyst"]) == 0
    assert cli.main(["search", "--help"]) == 0
    assert calls == [("tracker", ("search", "-remote soc analyst")), ("tracker", ("search", "--help"))]
    for bad in ([], [""], ["--", '"']):
        assert cli.main(["search", *bad]) == 2 and "Usage: jarvis search" in capsys.readouterr().out
    assert len(calls) == 2


def test_cli_search_help(capsys):
    assert any(sig.startswith("search ") for title, rows in cli.GROUPS if title == "Your jobs" for sig, _, _ in rows)
    assert cli.main(["help", "search"]) == 0 and "every word" in capsys.readouterr().out


def test_script_prints_characters_the_console_lacks(tmp_path):
    import shutil
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "data").mkdir()
    env = os.environ | {"PYTHONIOENCODING": "cp1252"}

    def t(*a):
        return subprocess.run([sys.executable, str(tmp_path / "scripts" / "tracker.py"), *a], capture_output=True,
                              text=True, encoding="cp1252", env=env)
    t("add", json.dumps({"id": "u-1", "company": "Acme \u2192 Labs", "role": "Clerk", "status": "found"}))
    r = t("search", "-acme")
    assert r.returncode == 0 and r.stdout == "u-1 found Acme ? Labs | Clerk\n", r.stderr


# ---------- dupes --fuzzy ----------
def pairs(*jobs, low=88):
    rows = [row(f"r{i}", c, r) for i, (c, r) in enumerate(jobs)]
    return [(a["id"], b["id"]) for _, a, b in tracker.fuzzy_dupes(rows, low)]


@pytest.mark.parametrize("a, b", [
    (("Acme", "Cybersecurity Analyst"), ("Acme Inc", "Cybersecurty Analyst")),
    (("Acme", "Information Security Analysts"), ("Acme", "Analyst, Information Security")),
    (("Acme Robotics", "SOC Analyst"), ("AcmeRobotics", "SOC Analyst")),
    (("Acme Robotics", "Software Engineer II"), ("Acme Robotic", "Software Engineer 2")),
    (("Acme", "Data Engineering Intern Summer 2027"), ("Acme", "Data Engineer Intern")),
])
def test_fuzzy_finds_look_alikes(a, b):
    assert pairs(a, b) == [("r0", "r1")]


@pytest.mark.parametrize("a, b", [
    (("Acme", "Software Engineer I"), ("Acme", "Software Engineer II")),
    (("Acme", "Software Engineering and Platform Specialist"), ("Acme", "Software Engineering and Platform Specialist II")),
    (("Acme Robotics", "Security Intern Summer 2026"), ("Acme Robotic", "Security Intern Summer 2027")),
    (("Acme Robotics", "Security Intern (Summer 2026)"), ("Acme Robotic", "Security Intern (Fall 2026)")),
    (("Acme", "SOC Analyst"), ("Zenith", "SOC Analyst")),
    (("North Carolina State University", "SOC Analyst"), ("South Carolina State University", "SOC Analyst")),
    (("Acme", "Cloud Infrastructure Security Analyst"), ("Acme", "Senior Cloud Infrastructure Security Analyst")),
    (("Acme", "Information Systems Internal Audit Specialist"), ("Acme", "Information Systems External Audit Specialist")),
    (("Acme", "Network Engineer"), ("Acme", "Software Engineer")),
    (("", "SOC Analyst"), ("", "SOC Analysts")), (("Acme", ""), ("Acme", "")),
])
def test_fuzzy_near_misses(a, b):
    assert pairs(a, b) == []


def test_fuzzy_leaves_out_exact_pairs_and_different_requisitions():
    assert pairs(("Acme", "SOC Analyst"), ("Acme Inc", "Analyst, SOC")) == []  # plain dupes has it
    a, b = row("a", "Acme", "Cybersecurity Analyst", req_id="R1"), row("b", "Acme", "Cybersecurty Analyst", req_id="R2")
    assert tracker.fuzzy_dupes([a, b]) == []
    assert len(tracker.fuzzy_dupes([a, b | {"req_id": ""}])) == 1


def test_fallback_ignores_word_order():
    score = tracker._scorer()
    assert score("soc analyst night", "night analyst soc") == 100
    assert score("abc", "xyz") == 0


def test_uses_rapidfuzz_when_installed(monkeypatch):
    calls = []
    fuzz = types.SimpleNamespace(token_sort_ratio=lambda a, b, **k: calls.append((a, b)) or 91.0)
    monkeypatch.setitem(sys.modules, "rapidfuzz", types.SimpleNamespace(fuzz=fuzz))
    rows = [row("a", "Acme", "Cybersecurity Analyst"), row("b", "Acme", "Cybersecurty Analyst")]
    assert [h[0] for h in tracker.fuzzy_dupes(rows)] == [91.0] and calls
    assert tracker.fuzzy_dupes(rows, 92) == []


def test_fuzzy_command_changes_nothing(db, capsys):
    tracker.save(ROWS + [row("acme-2", "Acme Robotic", "SOC Analyst"), row("acme-3", "Acme Robotics", "Analyst SOC")])
    before = db.read_bytes(), tracker.FILE.read_bytes()
    assert tracker.main(["dupes"]) == 0
    assert capsys.readouterr().out == "acme-1 == acme-3\n1 duplicate pairs\n"
    assert tracker.main(["dupes", "--fuzzy"]) == 0
    text = capsys.readouterr().out
    assert "96  acme-1 ~ acme-2" in text and "acme-1 ~ acme-3" not in text
    assert "2 possible duplicate pairs" in text and "nothing was changed" in text
    assert tracker.main(["dupes", "--threshold=99", "--fuzzy"]) == 0
    assert "0 possible duplicate pairs" in capsys.readouterr().out
    assert (db.read_bytes(), tracker.FILE.read_bytes()) == before


@pytest.mark.parametrize("args", [["--threshold"], ["--threshold", "-1"], ["--threshold", "101"], ["--threshold", "nan"],
                                  ["--threshold", "high"], ["--threshold="], ["--bogus"]])
def test_fuzzy_bad_options(db, capsys, args):
    assert tracker.main(["dupes", "--fuzzy", *args]) == 2
    assert "--threshold" in capsys.readouterr().out


def test_threshold_needs_fuzzy(db, capsys):
    assert tracker.main(["dupes", "--threshold", "90"]) == 2 and "--fuzzy" in capsys.readouterr().out


def test_fuzzy_output_is_capped(db, capsys, monkeypatch):
    monkeypatch.setattr(tracker, "FUZZY_SHOWN", 1)
    tracker.save([row("a", "Acme Robotics", "SOC Analyst"), row("b", "Acme Robotic", "SOC Analyst"),
                  row("c", "Acme Robotics Co", "SOC Analysts")])
    tracker.main(["dupes", "--fuzzy"])
    text = capsys.readouterr().out
    assert text.count(" ~ ") == 2 and "showing the best 1" in text  # one pair: ids, then names


def test_a_few_thousand_rows_stay_usable():
    import random
    rnd = random.Random(1)
    names = ["".join(rnd.choices("abcdefghijklmnoprstuvw", k=rnd.randint(4, 14))) for _ in range(1500)]
    rows = [row(f"r{i}", names[i % 1500], f"{rnd.choice(['SOC', 'Cloud', 'Data'])} Analyst") for i in range(3000)]
    t0 = time.time()
    tracker.fuzzy_dupes(rows)
    took = time.time() - t0
    assert took < 60, took
    t0 = time.time()
    tracker.search(rows, "cloud")
    assert time.time() - t0 < 10
