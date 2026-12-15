#!/usr/bin/env python3
"""Application packet folders, split by kind:

  data/applications/internships/<Company - Title>/    internships and co-ops
  data/applications/internships/applied/<...>/        ones the user has applied to
  data/applications/jobs/<Company - Title>/           every other role (entry-level, part-time, full-time)
  data/applications/jobs/applied/<...>/

  data/applications/<kind>/archived/<...>/            skipped, rejected, ghosted or withdrawn (2026-12-14)

  python scripts/applied.py <id>             move one packet into its applied/ folder
  python scripts/applied.py --sync           move every packet to the folder its tracker status belongs in
  python scripts/applied.py --where "<title>" print the folder a new packet for that title belongs in
  python scripts/applied.py --find <id>      print the existing packet folder for a tracker id
  python scripts/applied.py --migrate        move packets from the old flat layout into the kind folders
  python scripts/applied.py --folder <id>    print the full folder for a new packet, level prefix included
  python scripts/applied.py --relevel        rename open packets to their current freshness level

Freshness level (The user 2026-12-04): open packet folders start with "Lvl N - ", from the
employer's posted_date. Newer listings get more interviews, so apply to Lvl 1 first.
  Lvl 1: posted 0 to 3 days ago   Lvl 2: 4 to 14 days   Lvl 3: 15+ days or no date

tracker.py calls place() itself when a status changes.
"""
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = ROOT / "data" / "applications"
KINDS = ("internships", "jobs")
APPLIED = {"applied", "confirmed", "assessment", "interview", "offer",
           "rejected", "ghosted", "withdrawn"}
CLOSED = {"skipped", "rejected", "ghosted", "withdrawn"}  # these go to archived/
SUBS = ("applied", "archived")
INTERN_RE = re.compile(r"\b(intern|interns|internship|internships|co-?op|apprentice(ship)?)\b", re.I)


LEVEL_RE = re.compile(r"^Lvl [1-3] - ")
BAD_CHARS = re.compile(r'[<>:"/\\|?*]')


def level(posted, today=None):
    """1 = newest. posted is an ISO date string from the employer page; missing or bad -> 3."""
    try:
        days = ((today or date.today()) - date.fromisoformat(str(posted)[:10])).days
    except ValueError:
        return 3
    return 1 if days <= 3 else 2 if days <= 14 else 3


def leveled(name, lvl):
    return f"Lvl {lvl} - {LEVEL_RE.sub('', name)}"


def folder_for(row, today=None):
    name = BAD_CHARS.sub(" -", f"{row['company']} - {row['role']}")
    return APPS / kind_of(row["role"]) / leveled(name, level(row.get("posted_date"), today))


def relevel(rows, today=None):
    """Rename open (not applied) packets to their current level. -> [(old, new)]."""
    posted = {r["id"]: r.get("posted_date") for r in rows}
    out = []
    for k in KINDS:
        base = APPS / k
        for d in sorted(x for x in base.iterdir() if _is_packet(x)) if base.is_dir() else []:
            j = d / "job.md"
            m = re.search(r"^Tracker id: (\S+)", j.read_text(encoding="utf-8"), re.M) if j.is_file() else None
            if not m:
                continue
            new = d.with_name(leveled(d.name, level(posted.get(m.group(1)), today)))
            if new != d:
                if new.exists():
                    raise SystemExit(f"{new} already exists, not renaming")
                d.rename(new)
                out.append((d, new))
    return out


def kind_of(title):
    return "internships" if INTERN_RE.search(title or "") else "jobs"


def _is_packet(d):
    return d.is_dir() and d.name not in KINDS and d.name not in SUBS


def packet_dirs():
    """Every packet folder: open ones, then applied ones, per kind (plus any left in the old flat layout)."""
    out = []
    for base in [APPS / k for k in KINDS] + [APPS / k / s for s in SUBS for k in KINDS] + [APPS, APPS / "applied"]:
        if base.is_dir():
            out += sorted(d for d in base.iterdir() if _is_packet(d))
    return out


def folder_ids():
    """{tracker id: packet folder} for every packet on disk."""
    out = {}
    for d in packet_dirs():
        j = d / "job.md"
        m = re.search(r"^Tracker id: (\S+)", j.read_text(encoding="utf-8"), re.M) if j.is_file() else None
        out.setdefault(m.group(1) if m else d.name, d)
    return out


def find(app_id):
    for d in packet_dirs():
        j = d / "job.md"
        if d.name == app_id or (j.is_file() and re.search(
                rf"^Tracker id: {re.escape(app_id)}\s*$", j.read_text(encoding="utf-8"), re.M)):
            return d
    return None


def _kind_for(d):
    for p in (d.parent, d.parent.parent):
        if p.name in KINDS:
            return p.name
    return kind_of(d.name)


def _move(d, dest_dir):
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / d.name
    if dest.exists():
        raise SystemExit(f"{dest} already exists, not moving")
    shutil.move(str(d), str(dest))
    return dest


def file_packet(app_id):
    """Returns the new path, or None if there is no packet or it is already filed."""
    d = find(app_id)
    if d is None or d.parent.name == "applied" and d.parent.parent.name in KINDS:
        return None
    return _move(d, APPS / _kind_for(d) / "applied")


def place(app_id, status, reopen=False):
    """Move a packet to the folder for this status: applied/, archived/, or back to the open list
    (reopen=True, used by the dashboard undo button). -> the new path, or None when nothing moved."""
    sub = "archived" if status in CLOSED else "applied" if status in APPLIED else ""
    d = find(app_id)
    if d is None or (not sub and not reopen):
        return None
    dest = APPS / _kind_for(d) / sub if sub else APPS / _kind_for(d)
    return None if d.parent == dest else _move(d, dest)


def migrate():
    moved = []
    for base, sub in ((APPS, ""), (APPS / "applied", "applied")):
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if _is_packet(p)):
            target = APPS / kind_of(d.name) / sub if sub else APPS / kind_of(d.name)
            moved.append(_move(d, target))
    old = APPS / "applied"
    if old.is_dir() and not any(old.iterdir()):
        old.rmdir()  # empty folder left by the old layout
    for k in KINDS:
        (APPS / k / "applied").mkdir(parents=True, exist_ok=True)
    return moved


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    rel = lambda p: p.relative_to(ROOT).as_posix()  # noqa: E731
    if argv[0] == "--where" and len(argv) > 1:
        print(rel(APPS / kind_of(" ".join(argv[1:]))))
        return 0
    if argv[0] == "--find" and len(argv) > 1:  # the existing packet folder for a tracker id
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", argv[1]):
            print("bad tracker id")
            return 2
        d = find(argv[1])
        print(rel(d) if d else f"no packet folder for {argv[1]}")
        return 0 if d else 1
    if argv[0] == "--migrate":
        for p in migrate():
            print(f"moved -> {rel(p)}")
        return 0
    if argv[0] in ("--folder", "--relevel"):
        sys.path.insert(0, str(Path(__file__).parent))
        import tracker
        rows = tracker.load()
        if argv[0] == "--relevel":
            for old, new in relevel(rows):
                print(f"{old.name} -> {new.name}")
            return 0
        row = next((r for r in rows if len(argv) > 1 and r["id"] == argv[1]), None)
        if row is None:
            print("no tracker row with that id")
            return 1
        print(rel(folder_for(row)))
        return 0
    if argv[0] == "--sync":
        sys.path.insert(0, str(Path(__file__).parent))
        import tracker
        for r in tracker.load():
            if p := place(r["id"], r["status"]):
                print(f"moved {r['id']} -> {rel(p)}")
        return 0
    p = file_packet(argv[0])
    print(f"moved -> {rel(p)}" if p else "nothing to move")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
