#!/usr/bin/env python3
"""Once-a-day pushes for the Telegram bridge, without Windows Task Scheduler. Added 2026-12-01.
A push is due when local time is past its hour and it has not run today, so a PC that was
off at 07:30 still gets the alert when it wakes. State: data/daily_state.json.

  python scripts/daily.py status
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


if __name__ == "__main__":
    st = _load()
    for k, t in SCHEDULE.items():
        print(f"{k}: daily after {t}, last ran {st.get(k, 'never')}")
