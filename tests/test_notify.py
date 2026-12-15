"""Telegram was removed: alerts, reminders and task results go to data/notifications.md."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import daily  # noqa: E402
import notify  # noqa: E402


def test_newest_first_and_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "OUTBOX", tmp_path / "n.md")
    monkeypatch.setattr(notify, "MAX_CHARS", 300)
    notify.send("first", datetime(2026, 12, 14, 8, 0))
    notify.send("second", datetime(2026, 12, 14, 9, 0))
    notify.send("   ")  # empty: nothing written
    got = notify.latest()
    assert [t for _, t in got] == ["second", "first"] and got[0][0] == "2026-12-14 09:00"
    for i in range(30):
        notify.send(f"entry {i} " + "x" * 40)
    assert len((tmp_path / "n.md").read_text(encoding="utf-8")) <= 300
    assert notify.latest(1)[0][1].startswith("entry 29")


def test_daily_run_delivers_reminders_and_marks_pushes(tmp_path, monkeypatch):
    import drill
    import fresh_alert
    import health
    import quick
    import remind
    monkeypatch.setattr(notify, "OUTBOX", tmp_path / "n.md")
    monkeypatch.setattr(daily, "STATE", tmp_path / "state.json")
    done = []
    monkeypatch.setattr(remind, "due", lambda now=None: [{"id": "r1", "text": "call the bank"}])
    monkeypatch.setattr(remind, "delivered", lambda rid, now=None: done.append(rid))
    monkeypatch.setattr(fresh_alert, "build_limited", lambda: "")
    monkeypatch.setattr(drill, "next_question", lambda: "Q: what is a SIEM?")
    monkeypatch.setattr(quick, "deadline_alert", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(health, "alert", lambda state: "")
    now = datetime(2026, 12, 14, 18, 0)
    daily.run(now)
    texts = [t for _, t in notify.latest(10)]
    assert done == ["r1"] and "Reminder: call the bank" in texts and "Q: what is a SIEM?" in texts
    assert any("failed: RuntimeError" in t for t in texts)  # one broken push does not stop the rest
    assert not any(daily.due(k, now) for k in daily.SCHEDULE)
    n = len(notify.latest(10))
    monkeypatch.setattr(remind, "due", lambda now=None: [])
    daily.run(now)
    assert len(notify.latest(10)) == n  # nothing repeats the same day
