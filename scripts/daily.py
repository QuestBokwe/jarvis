#!/usr/bin/env python3
"""Daily pushes and reminders, written to data/notifications.md (see notify.py).
A push is due when local time is past its hour and it has not run today, so a PC that was
off at 07:30 still gets the alert when it wakes. State: data/daily_state.json.

  python scripts/daily.py status
  python scripts/daily.py run      # do whatever is due now; schedule it every 10 to 15 minutes
"""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "daily_state.json"
SCHEDULE = {"fresh_jobs": "07:30", "fresh_jobs_pm": "17:00", "drill": "08:00",
            "alerts": "08:15"}  # deadlines, interviews and self-checks, 2026-12-14.  # pm alert added 2026-12-08


def _load():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def update(fn):
    """Let fn change the saved state in place. -> what fn returned."""
    st = _load()
    res = fn(st)
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    return res


def due(name, now=None):
    now = now or datetime.now()
    return now.strftime("%H:%M") >= SCHEDULE[name] and _load().get(name) != now.date().isoformat()


def mark(name, now=None):
    st = _load()
    st[name] = (now or datetime.now()).date().isoformat()
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")


def run(now=None):
    """Deliver due reminders and any daily push that is due. -> number of entries written.
    Each push is marked before it runs, so a crash never repeats it."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import notify
    import remind
    n = 0
    for it in remind.due():
        notify.send(f"Reminder: {it['text']}", now)
        remind.delivered(it["id"])
        n += 1
    jobs = []
    for name in ("fresh_jobs", "fresh_jobs_pm"):
        if due(name, now):
            import fresh_alert
            jobs.append((name, fresh_alert.build_limited))
    if due("drill", now):
        import drill
        jobs.append(("drill", drill.next_question))
    if due("alerts", now):
        import health
        import quick
        jobs += [("alerts", quick.deadline_alert), ("alerts", lambda: update(health.alert))]
    for name, make in jobs:
        mark(name, now)
        try:
            text = make()
        except Exception as e:  # one broken push must not stop the others
            text = f"{name} failed: {type(e).__name__}"
        if text:
            notify.send(text, now)
            n += 1
    return n


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        print(f"{run()} new notifications")
        sys.exit(0)
    st = _load()
    for k, t in SCHEDULE.items():
        print(f"{k}: daily after {t}, last ran {st.get(k, 'never')}")
