"""Reject quotes, answer bank, source health, restore test, encrypted copy, run stage (2026-12-14)."""
import json
import sqlite3
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import answers  # noqa: E402
import applied  # noqa: E402
import backup  # noqa: E402
import jobspy_scout  # noqa: E402
import rejects  # noqa: E402
import run_task  # noqa: E402
import source_health as sh  # noqa: E402


# ---------- reject quotes ----------
def test_quote_shows_the_words_that_matched():
    text = "Great team. " * 30 + "A $300 equipment fee is required before your first day. " + "Free lunch. " * 30
    why, quote = rejects.evidence(text)
    assert why == "asks for fees" and "equipment fee is required" in quote and len(quote) <= 206
    assert rejects.evidence("5+ years of experience in IAM")[1] == "5+ years of experience in iam"
    assert rejects.evidence("2+ years of experience") == ("", "")


def test_screen_saves_the_quote_and_restore_undoes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(rejects, "FILE", tmp_path / "r.json")
    job = {"company": "Acme", "role": "IAM Analyst", "url": "https://x/1", "_text": "A training fee is required to join"}
    kept, _, new = jobspy_scout.screen([job, {"company": "Lockheed Martin", "role": "IT Intern", "url": "https://x/2", "_text": "hi"}], known=[])
    rows = rejects.load()
    assert [k["company"] for k in kept] == ["Lockheed Martin"] and len(new) == 1 and "training fee" in rows[0]["quote"]
    assert rejects.restore("https://nope") is None and rejects.restore("https://x/1")["company"] == "Acme"
    assert not rejects.is_rejected(job)


# ---------- answer bank ----------
def test_answer_is_found_by_topic_and_goes_old():
    answers.add("sql", "Yes, in my database class", today=date(2026, 12, 14))
    for q in ("Are you proficient in SQL?", "Familiarity with SQL databases"):
        assert answers.find(q)[0][1]["answer"] == "Yes, in my database class"
    assert answers.find("Do you know NoSQL-free Kubernetes?") == [] and answers.find("Why do you want to work here?") == []
    it = answers.load()["sql"]
    assert not answers.is_old(it, date(2027, 5, 1)) and answers.is_old(it, date(2027, 7, 1))


def test_answer_bank_refuses_guesswork_and_private_details():
    for key, text in (("nope", "x"), ("sql", " "), ("Bad Key", "x"), ("adult", "my ssn is 123-45-6789"),
                      ("housing", "depends on my visa"), ("sql", "password: hunter2")):
        with pytest.raises(ValueError):
            answers.add(key, text)
    assert answers.load() == {}
    answers.add("shift", "Yes", question="Can you work the night shift?")
    assert answers.find("Can you work a night shift?") and not answers.find("Can you lift 50 pounds?")


def test_open_questions_drop_out_once_answered(tmp_path, monkeypatch):
    monkeypatch.setattr(applied, "APPS", tmp_path)
    rows = []
    for i in ("a-1", "b-1"):
        d = tmp_path / "internships" / i
        d.mkdir(parents=True)
        (d / "job.md").write_text(f"# x\n\nTracker id: {i}\n", encoding="utf-8")
        (d / "answers.md").write_text("- SQL: OWNER TO ANSWER\n- Why Acme: OWNER TO ANSWER\n- GPA: 3.0\n", encoding="utf-8")
        rows.append({"id": i, "company": "Acme", "role": "IT Intern", "status": "prepared"})
    topics, single = answers.open_questions(rows)
    assert topics == {"sql": ["a-1", "b-1"]} and len(single) == 2
    answers.add("sql", "Yes")
    assert answers.open_questions(rows)[0] == {}


# ---------- source health ----------
def _log(day, **k):
    sh.record([{"source": "board:lever", "name": "Acme", "count": 0, "error": ""} | k], now=datetime(2026, 12, day, 7))


def _state():
    return next(s for s in sh.summary() if s["name"] == "Acme")


def test_broken_needs_two_bad_days_and_one_good_try_clears_it():
    assert sh.summary() == []
    _log(10, count=4)
    _log(11, error="HTTP 404")
    assert _state()["state"] == "error"
    _log(12, error="HTTP 404")
    s = _state()
    assert (s["state"], s["days"], s["last_ok"]) == ("broken", 2, "2026-12-10") and "HTTP 404" in sh.line(s)
    _log(12, count=3)
    assert _state()["state"] == "ok"


def test_silent_after_five_empty_days():
    for d in range(5, 9):
        _log(d)
    assert _state()["state"] == "ok"
    _log(9)
    assert _state()["state"] == "silent" and _state()["days"] == 5


def test_error_text_never_holds_the_address():
    assert sh.why(RuntimeError("Workday HTTP 403")) == "HTTP 403"
    assert sh.why(RuntimeError("Workday 429 after retries")) == "HTTP 429"
    assert sh.why(TimeoutError("https://secret.example")) == "timeout" and sh.why(KeyError("x")) == "KeyError"


# ---------- backups ----------
@pytest.fixture
def small(tmp_path, monkeypatch):
    """A tiny project that can really be backed up and restored."""
    root = tmp_path / "jarvis"
    (root / "data" / "memory").mkdir(parents=True)
    (root / "scripts").mkdir()
    for rel in backup.DBS:
        c = sqlite3.connect(root / rel)
        c.execute("CREATE TABLE jobs (id TEXT)")
        c.execute("INSERT INTO jobs VALUES ('a')")
        c.commit()
        c.close()
    for rel in ("data/master_resume.md", "data/profile.json", "CLAUDE.md", "scripts/tracker.py"):
        (root / rel).write_text("x = 1")
    (root / "scripts" / "packet_audit.py").write_text("print('3 packets ready to submit: a')")
    (root / "scripts" / "memory.py").write_text("print('ok')")
    for name in (".env", ".env.local", ".env.example"):
        (root / name).write_text("TOKEN=secret")
    monkeypatch.setattr(backup, "ROOT", root)
    monkeypatch.setattr(backup, "DEST", root / "backups")
    monkeypatch.setattr(backup, "ENV", root / ".env")
    return root


def test_backup_of_an_open_database_restores(small):
    writer = sqlite3.connect(small / "data" / "tracker.db")  # a scan is in the middle of a change
    writer.execute("INSERT INTO jobs VALUES ('half done')")
    out, _ = backup.make()
    writer.close()
    bad, said = backup.verify(out)
    assert bad == [] and "1 jobs" in said and "3 packets" in said and backup.status()["problems"] == []
    names = zipfile.ZipFile(out).namelist()
    assert ".env" not in names and ".env.local" not in names and ".env.example" in names


def test_backup_leaves_out_every_env_file_but_the_example(small):
    for name in (".env.local", ".ENV.PROD", "data/.env.local", ".env.example"):
        (small / name).write_text("TOKEN=secret")
    names = zipfile.ZipFile(backup.make()[0]).namelist()
    assert [n for n in names if ".env" in n.lower()] == [".env.example"]


def test_backup_leaves_out_virtualenvs_and_build_output(small):
    before = set(zipfile.ZipFile(backup.make("before")[0]).namelist())
    for name in (".venv/Lib/site.py", "venv/bin/python", "build/lib/x.py", "dist/x.whl"):
        (small / name).parent.mkdir(parents=True)
        (small / name).write_text("x")
    assert set(zipfile.ZipFile(backup.make("after")[0]).namelist()) == before


def test_restore_test_catches_a_bad_backup(small):
    (small / "data" / "memory" / "memory.db").write_bytes(b"not a database at all" * 99)
    (small / "scripts" / "packet_audit.py").write_text("raise SystemExit('boom')")
    (small / "CLAUDE.md").unlink()
    bad, _ = backup.verify(backup.make()[0])
    text = "; ".join(bad)
    assert "memory.db" in text and "packet_audit.py does not run" in text and "CLAUDE.md is missing" in text
    assert backup.status()["problems"] == bad


def test_encrypted_copy_round_trip(small, tmp_path):
    try:
        backup._gpg()
    except RuntimeError:
        pytest.skip("GnuPG is not installed")
    assert backup.offsite() == (None, "")
    cloud = tmp_path / "cloud"
    (small / ".env").write_text(f"BACKUP_COPY_DIR={cloud}\nBACKUP_PASSPHRASE=correct horse = battery\n")
    folder, phrase = backup.offsite()
    assert folder == cloud and phrase == "correct horse = battery"
    out, _ = backup.make()
    locked = backup.copy_off(out, folder, phrase)
    assert out.read_bytes()[:2] == b"PK" and b"PK\x03\x04" not in locked.read_bytes()[:64]
    assert [f.name for f in cloud.iterdir()] == [locked.name]  # no unlocked leftovers
    with pytest.raises(RuntimeError):
        backup.decrypt(locked, tmp_path / "no.zip", "wrong")
    backup.decrypt(locked, tmp_path / "yes.zip", phrase)
    assert (tmp_path / "yes.zip").read_bytes() == out.read_bytes()


def test_passphrase_is_never_on_the_command_line(small, monkeypatch, tmp_path):
    seen = []

    class P:
        returncode, stderr = 0, b""
    monkeypatch.setattr(backup, "_gpg", lambda: str(tmp_path / "gpg.exe"))
    def run(cmd, **k):
        seen.append((cmd, k.get("input")))
        if "--output" in cmd:  # gpg runs in its work folder and writes "out" there
            (Path(k["cwd"]) / "out").write_bytes(b"x")
        return P
    monkeypatch.setattr(backup.subprocess, "run", run)
    (tmp_path / "a").write_bytes(b"zip")
    backup.encrypt(tmp_path / "a", tmp_path / "b", "top secret phrase")
    assert all("top secret" not in " ".join(map(str, cmd)) for cmd, _ in seen) and seen[0][1] == b"top secret phrase\n"


# ---------- what a scheduled run is doing ----------
def test_stage_is_shown_while_alive_and_cleared_after(monkeypatch):
    assert run_task.running_stage() is None
    run_task.stage("scout", "Searching")
    assert run_task.running_stage()["stage"] == "Searching"
    s = json.loads(run_task.STAGE.read_text())
    run_task.STAGE.write_text(json.dumps(s | {"pid": 999999999}))  # that run died
    assert run_task.running_stage() is None
    run_task.stage("scout", "")
    assert run_task.STAGE.exists()  # never clears another run's note
    run_task.stage("scout", "x")
    run_task.stage("scout", "")
    assert not run_task.STAGE.exists()


def test_bridge_restart_leaves_a_live_scan_alone(tmp_path, monkeypatch):
    import runlog
    monkeypatch.setattr(runlog, "DB", tmp_path / "runs.db")
    for src in ("scheduled:scout", "scheduled:brief", "telegram", "task:3"):
        runlog.start(src, "x")

    def live():
        with runlog._conn() as c:
            return {r[0] for r in c.execute("SELECT source FROM runs WHERE status='running'")}
    assert runlog.mark_stale() == 2 and live() == {"scheduled:scout", "scheduled:brief"}
    assert runlog.mark_stale("scheduled:scout") == 1 and live() == {"scheduled:brief"}
