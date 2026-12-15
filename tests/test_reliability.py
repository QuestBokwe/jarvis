"""Reminders, retry and log rotation (2026-12-14)."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import logrotate  # noqa: E402
import remind  # noqa: E402
import run_task  # noqa: E402

MON = datetime(2026, 12, 14, 9, 0, tzinfo=remind.TZ)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(remind, "FILE", tmp_path / "reminders.json")


def test_reminder_survives_a_failed_send():
    it = remind.add("2026-12-14T08:00", "call the registrar")
    assert [x["id"] for x in remind.due(MON)] == [it["id"]]
    assert remind.due(MON)  # never delivered, so it is still due
    remind.delivered(it["id"], MON)
    assert remind.due(MON) == []


def test_repeating_reminders_move_on():
    for rep, want in (("daily", "2026-12-15T08:00"), ("weekly", "2026-12-21T08:00"), ("weekdays", "2026-12-15T08:00")):
        it = remind.add("2026-12-14T08:00", rep, rep)
        assert remind.delivered(it["id"], MON)["when"].startswith(want)
    fri = remind.add("2026-12-18T08:00", "x", "weekdays")
    assert remind.delivered(fri["id"], datetime(2026, 12, 18, 9, tzinfo=remind.TZ))["when"].startswith("2026-12-21T08:00")
    with pytest.raises(ValueError):
        remind.add("2026-12-14T08:00", "x", "hourly")


def test_pc_off_for_a_week_rings_once():
    it = remind.add("2026-12-01T08:00", "x", "daily")
    assert len(remind.due(MON)) == 1
    remind.delivered(it["id"], MON)
    assert remind.due(MON) == []


def test_daily_keeps_its_clock_time_over_daylight_saving():
    it = remind.add("2027-03-13T08:00", "x", "daily")  # clocks change 2027-03-14
    now = datetime(2027, 3, 13, 9, tzinfo=remind.TZ)
    assert remind.parse(remind.delivered(it["id"], now)["when"]).astimezone(remind.TZ).hour == 8


def test_snooze_and_cancel():
    it = remind.add("2026-12-14T08:00", "x")
    remind.delivered(it["id"], MON)
    remind.snooze(it["id"], timedelta(days=1), MON)
    assert remind.due(MON) == [] and len(remind.due(MON + timedelta(days=1, minutes=1))) == 1
    assert remind.cancel(it["id"]) and remind.upcoming() == [] and remind.cancel("nope") is None


def _runs(monkeypatch, *results):
    calls, it = [], iter(results)
    monkeypatch.setattr(run_task.jarvis_run, "run", lambda p, **k: calls.append(k) or next(it))
    return calls


def test_network_error_gets_one_retry(monkeypatch):
    bad = {"status": "error", "text": "API Error: Can't reach the API server (ENOTFOUND)"}
    calls, waits = _runs(monkeypatch, bad, {"status": "ok", "text": "done"}), []
    assert run_task.run_with_retry("x", 60, sleep=waits.append)["status"] == "ok"
    assert len(calls) == 2 and waits == [run_task.RETRY_WAIT]
    calls = _runs(monkeypatch, bad, bad)
    assert run_task.run_with_retry("x", 60, sleep=waits.append)["status"] == "error" and len(calls) == 2


def test_other_failures_are_not_retried(monkeypatch):
    for res in ({"status": "timeout", "text": "Timed out"}, {"status": "error", "text": "usage limit reached"},
                {"status": "ok", "text": "503 jobs"}):
        calls = _runs(monkeypatch, res)
        run_task.run_with_retry("x", 60, sleep=lambda s: pytest.fail("slept"))
        assert len(calls) == 1


def test_log_rotation(tmp_path):
    f = tmp_path / "a.log"
    for word in ("one", "two", "three"):
        f.write_text(word * 10)
        assert logrotate.rotate(f, max_bytes=5)
    assert not f.exists() and (tmp_path / "a.log.1").read_text().startswith("three")
    assert (tmp_path / "a.log.2").read_text().startswith("two") and not (tmp_path / "a.log.3").exists()
    assert not logrotate.rotate(f)
