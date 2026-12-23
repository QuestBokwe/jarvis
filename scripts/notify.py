#!/usr/bin/env python3
"""Jarvis's outbox: alerts, reports and reminders land in data/notifications.md, newest first.
Read it with --show, or ask Claude (Remote Control or the terminal) "what's new?". Stdlib only.

  python scripts/notify.py data/digest.md
  python scripts/notify.py --text "Backup finished"
  python scripts/notify.py --show          # print the newest entries
"""
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTBOX = ROOT / "data" / "notifications.md"
MAX_CHARS = 200_000  # older entries fall off the bottom
HEADER = "# Jarvis notifications (newest first)\n\n"
ENTRY = re.compile(r"\n## (?=\d{4}-\d\d-\d\d \d\d:\d\d\n)")  # only a time stamp starts an entry: reports have headings of their own


def env(key):
    """A value from the environment or .env. Raises SystemExit when it is missing."""
    if key in os.environ:
        return os.environ[key]
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    raise SystemExit(f"{key} missing from .env")


def send(text: str, now=None):
    """Add one entry to the top of the outbox."""
    text = (text or "").strip()
    if not text:
        return
    stamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
    try:
        old = OUTBOX.read_text(encoding="utf-8").removeprefix(HEADER)
    except OSError:
        old = ""
    OUTBOX.parent.mkdir(parents=True, exist_ok=True)
    OUTBOX.write_text((HEADER + f"## {stamp}\n\n{text}\n\n" + old)[:MAX_CHARS], encoding="utf-8")


def latest(n=5):
    """-> the newest n entries as (stamp, text)."""
    try:
        body = OUTBOX.read_text(encoding="utf-8").removeprefix(HEADER)
    except OSError:
        return []
    out = []
    for chunk in ENTRY.split(body)[:n]:
        stamp, _, text = chunk.removeprefix("## ").partition("\n")
        out.append((stamp.strip(), text.strip()))
    return [o for o in out if o[0]]


def interactive():
    """Is someone at the keyboard? Scheduled runs on Windows have no input at all (sys.stdin is None)."""
    return bool(sys.stdin and sys.stdin.isatty())


def tell(text):
    """Say why something did not run. A scheduled run has no window, so it also goes to `jarvis news`."""
    print(text, flush=True)
    if not interactive():
        send(text)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--text":
        send(" ".join(sys.argv[2:]))
    elif len(sys.argv) == 2 and sys.argv[1] == "--show":
        for stamp, text in latest():
            print(f"[{stamp}]\n{text}\n")
        if not latest(1):
            print("Nothing new yet. Alerts, reminders and scan reports show up here.")
    elif len(sys.argv) == 2:
        p = Path(sys.argv[1])
        if not p.exists():
            raise SystemExit(f"{p} not found")
        send(p.read_text(encoding="utf-8"))
    else:
        print(__doc__)
        sys.exit(1)
