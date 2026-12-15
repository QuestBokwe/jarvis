#!/usr/bin/env python3
"""Saved progress for one application, so a closed browser resumes instead of restarting.
Stores labels and sources only, never the values typed (those stay in profile.json).

  python scripts/apply_state.py <id> dir     (prints the application folder path)
  python scripts/apply_state.py <id> show
  python scripts/apply_state.py <id> start <ats> <url>
  python scripts/apply_state.py <id> page <number> <title...>
  python scripts/apply_state.py <id> filled <source> <field label...>
  python scripts/apply_state.py <id> halt <field label> :: <reason>
  python scripts/apply_state.py <id> status <in_progress|blocked|ready_for_review|submitted_by_user>
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUSES = {"in_progress", "blocked", "ready_for_review", "submitted_by_user"}
SOURCES = {"profile", "answers", "resume", "drafted", "parsed"}


def folder(app_id):
    """Folders are named '<Company> - <Job Title>'; job.md holds 'Tracker id: <id>'."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", app_id):
        raise SystemExit("bad application id")
    sys.path.insert(0, str(Path(__file__).parent))
    from applied import find
    d = find(app_id)
    if d:
        return d
    raise SystemExit(f"no application folder for {app_id}")


def path(app_id):
    return folder(app_id) / "apply-state.json"


def load(app_id):
    p = path(app_id)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"id": app_id, "status": "in_progress", "ats": "", "url": "", "page": 0,
            "page_title": "", "filled": [], "halts": [], "updated": ""}


def save(app_id, s):
    s["updated"] = datetime.now().isoformat(timespec="seconds")
    path(app_id).write_text(json.dumps(s, indent=2), encoding="utf-8")


def main(a):
    if len(a) < 2:
        print(__doc__)
        return 1
    app_id, cmd, rest = a[0], a[1], a[2:]
    if cmd == "dir":
        print(folder(app_id).relative_to(ROOT).as_posix())
        return 0
    s = load(app_id)
    if cmd == "show":
        print(json.dumps(s, indent=2))
        return 0
    if cmd == "start" and len(rest) >= 2:
        s["ats"], s["url"] = rest[0], rest[1]
    elif cmd == "page" and len(rest) >= 1 and rest[0].isdigit():
        s["page"], s["page_title"] = int(rest[0]), " ".join(rest[1:])
    elif cmd == "filled" and len(rest) >= 2 and rest[0] in SOURCES:
        entry = {"page": s["page"], "field": " ".join(rest[1:]), "source": rest[0]}
        if entry not in s["filled"]:
            s["filled"].append(entry)
    elif cmd == "halt" and "::" in " ".join(rest):
        field, reason = (x.strip() for x in " ".join(rest).split("::", 1))
        s["halts"] = [h for h in s["halts"] if h["field"] != field] + [
            {"page": s["page"], "field": field, "reason": reason}]
        s["status"] = "blocked"
    elif cmd == "status" and rest and rest[0] in STATUSES:
        s["status"] = rest[0]
    else:
        print(__doc__)
        return 1
    save(app_id, s)
    print(f"{app_id}: page {s['page']} {s['status']}, {len(s['filled'])} filled, {len(s['halts'])} halts")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
