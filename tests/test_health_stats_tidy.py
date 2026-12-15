"""Self-checks, rule statistics and weekly cleanup (2026-12-14)."""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import backup  # noqa: E402
import health  # noqa: E402
import stats  # noqa: E402
import tidy  # noqa: E402


def test_backup_age_uses_the_newest_file(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "DEST", tmp_path)
    assert backup.age_days() is None
    for name, days in (("jarvis-2026-12-14.zip", 1), ("jarvis-zzz-old.zip", 31)):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (time.time() - days * 86400 - 60,) * 2)
    assert backup.age_days() == 1


def test_health_speaks_once_then_on_mondays(monkeypatch):
    found = [("backup", "Last backup is 9 days old.")]
    monkeypatch.setattr(health, "problems", lambda: found)
    state, mon, tue = {}, datetime(2026, 12, 14, 9), datetime(2026, 12, 15, 9)
    assert "9 days" in health.alert(state, tue) and health.alert(state, tue) == "" and health.alert(state, mon)
    found.append(("scan", "No good job scan."))
    assert "job scan" in health.alert(state, tue)
    found.clear()
    assert health.alert(state, mon) == ""


def test_broken_check_is_reported(monkeypatch):
    monkeypatch.setattr(backup, "age_days", lambda: 1 / 0)
    assert any(c == "backups-check" for c, _ in health.problems())


def test_rules_followed_against_broken():
    rows = [{"r_multiple": r, "rules_broken": b} for r, b in
            (("2", ""), ("-1", "none"), ("-1", "No stop; max trades"), ("-2", "no stop"), ("", "no stop"))]
    text = "\n".join(stats.rule_report(rows))
    assert "rules followed: 2 trades, win rate 50%, avg +0.50R  (too few" in text
    assert "rules broken: 2 trades, win rate 0%, avg -1.50R" in text
    assert "no stop: 3 times, -3.0R" in text and stats.rule_report([]) == []


def test_tidy_moves_data_and_deletes_only_snapshots(tmp_path):
    snaps, data = tmp_path / ".playwright-mcp", tmp_path / "data"
    (data / "scout_runs").mkdir(parents=True)
    snaps.mkdir()
    old = time.time() - 20 * 86400
    for i in range(15):
        for n in (f"page-{i}.yml", f"console-{i}.log"):
            (snaps / n).write_text("x")
            os.utime(snaps / n, (old + i, old + i))
    for n in ("scout_rows-2026-11-01.jsonl", "scout_runs/2026-11-01-web.jsonl", "master_resume.md", "tracker.db"):
        (data / n).write_text(n)
        os.utime(data / n, (old, old))
    (data / "scout_rows-2026-12-13.jsonl").write_text("new")
    tidy.tidy(tmp_path, dry=True)
    assert len(list(snaps.iterdir())) == 30 and not (data / "archive").exists()
    tidy.tidy(tmp_path)
    assert len(list(snaps.glob("page-*"))) == 10 and (snaps / "page-14.yml").exists()
    assert (data / "archive" / "scout_rows-2026-11-01.jsonl").read_text() == "scout_rows-2026-11-01.jsonl"
    assert (data / "archive" / "scout_runs" / "2026-11-01-web.jsonl").exists()
    assert all((data / n).exists() for n in ("master_resume.md", "tracker.db", "scout_rows-2026-12-13.jsonl"))
