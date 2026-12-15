#!/usr/bin/env python3
"""Reminder store for Jarvis. Claude adds reminders, daily.py run writes them to data/notifications.md.

CLI (what Claude runs):
  python scripts/remind.py add 2026-11-12T15:00 "call WVU enrollment"
  python scripts/remind.py add 2026-11-12T09:00 "check WVU email" --repeat weekdays     (daily, weekdays, weekly)
  python scripts/remind.py list
  python scripts/remind.py cancel <id>
Times without an offset are in the time zone from data/profile.json ("timezone").
"""
import json
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = Path(__file__).resolve().parent.parent / "data" / "reminders.json"

def _tz():
    """The user's time zone from data/profile.json ("timezone"), else America/New_York."""
    try:
        import json
        name = json.loads((Path(__file__).resolve().parent.parent / "data" / "profile.json").read_text(encoding="utf-8")).get("timezone")
        return ZoneInfo(name or "America/New_York")
    except Exception:  # no profile yet, or an unknown zone name
        return ZoneInfo("America/New_York")


TZ = _tz()


def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    tmp.replace(FILE)


def parse(when: str) -> datetime:
    dt = datetime.fromisoformat(when)
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


REPEATS = ("daily", "weekdays", "weekly")


def add(when: str, text: str, repeat: str = "") -> dict:
    if repeat and repeat not in REPEATS:
        raise ValueError(f"repeat must be one of: {', '.join(REPEATS)}")
    item = {"id": uuid.uuid4().hex[:6], "when": parse(when).isoformat(), "text": text, "sent": False}
    if repeat:
        item["repeat"] = repeat
    items = _load()
    items.append(item)
    _save(items)
    return item


def due(now=None) -> list:
    """Reminders whose time has come. Nothing is marked: call delivered(id) once the message is really
    out, so a lost connection never loses a reminder (2026-12-14)."""
    now = now or datetime.now(TZ)
    return [it for it in _load() if not it["sent"] and parse(it["when"]) <= now]


def _next(when, repeat, now):
    """Next time a repeating reminder rings: same clock time, first slot after now."""
    d = parse(when).astimezone(TZ)
    while True:
        d += timedelta(days=7 if repeat == "weekly" else 1)
        if d > now and not (repeat == "weekdays" and d.weekday() >= 5):
            return d


def delivered(rid, now=None):
    """The message went out. One-time reminders are closed, repeating ones move to their next time."""
    now, items = now or datetime.now(TZ), _load()
    for it in items:
        if it["id"] == rid:
            if it.get("repeat"):
                it["when"] = _next(it["when"], it["repeat"], now).isoformat()
            else:
                it["sent"] = True
            _save(items)
            return it
    return None


def snooze(rid, delta, now=None):
    """Ring again after delta. A repeating reminder keeps its schedule and gets a one-time copy."""
    when = ((now or datetime.now(TZ)) + delta).isoformat()
    items = _load()
    for it in items:
        if it["id"] == rid:
            if it.get("repeat"):
                return add(when, it["text"])
            it.update(when=when, sent=False)
            _save(items)
            return it
    return None


def cancel(rid):
    """Stop a reminder for good, repeating ones included."""
    items = _load()
    for it in items:
        if it["id"] == rid and not it["sent"]:
            it["sent"] = True
            it.pop("repeat", None)
            _save(items)
            return it
    return None


def upcoming():
    return sorted((it for it in _load() if not it["sent"]), key=lambda it: parse(it["when"]))


def line(it):
    rep = f" ({it['repeat']})" if it.get("repeat") else ""
    return f"{it['id']}  {it['when'][:16].replace('T', ' ')}  {it['text']}{rep}"


if __name__ == "__main__":
    a = sys.argv[1:]
    rep = ""
    if "--repeat" in a:
        i = a.index("--repeat")
        rep = a[i + 1] if i + 1 < len(a) else "?"
        del a[i:i + 2]
    try:
        if len(a) >= 3 and a[0] == "add":
            print(json.dumps(add(a[1], " ".join(a[2:]), rep)))
        elif a[:1] == ["list"]:
            print("\n".join(line(it) for it in upcoming()) or "No reminders.")
        elif len(a) == 2 and a[0] == "cancel":
            print("cancelled" if cancel(a[1]) else "no open reminder with that id")
        else:
            print(__doc__)
            sys.exit(1)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(2)
