#!/usr/bin/env python3
"""Do the tracker and the packet folders agree? Added 2026-12-14, when 29 rows said "prepared" but only
10 had a packet waiting. Reads only, changes nothing.

  python scripts/packet_audit.py

ready    prepared, packet folder is open: review and submit
filed    prepared, but the folder already sits in applied/ (The user probably sent it)
missing  prepared, but there is no packet folder
defense  an open row or open folder for a defense contractor (The user ruled them out 2026-12-10)
broken   an open packet whose resume fails resume_check.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import applied  # noqa: E402
import rejects  # noqa: E402

OPEN = {"found", "shortlisted", "prepared", "awaiting_approval"}


def is_open(folder):
    return folder.parent.name not in ("applied", "archived")


def audit(rows, check_resumes=True):
    out = {"ready": [], "filed": [], "missing": [], "defense": [], "broken": []}
    ids = applied.folder_ids()
    for r in rows:
        d = ids.get(r["id"])
        if r["status"] in OPEN and rejects.defense_employer(r["company"]):
            out["defense"].append(r["id"])
        if r["status"] != "prepared":
            continue
        out["missing" if d is None else "ready" if is_open(d) else "filed"].append(r["id"])
    known = {r["id"] for r in rows}
    for i, d in ids.items():
        if is_open(d) and rejects.defense_employer(d.name) and i not in out["defense"]:
            out["defense"].append(i if i in known else d.name)
    if check_resumes:
        import resume_check
        if resume_check.MASTER.exists():
            master = resume_check.MASTER.read_text(encoding="utf-8")
            for i, d in ids.items():
                if is_open(d) and (d / "resume.md").exists() and resume_check.check(d / "resume.md", master)[0]:
                    out["broken"].append(i)
    return out


def lines(a):
    """Problems only, one line each. The missing and filed rows need the user's answer, not a rebuild."""
    text = {"filed": "say prepared but the folder is in applied/. Ask the user if he sent them",
            "missing": "say prepared but have no packet folder. Ask the user: sent or skipped? Do not rebuild them",
            "defense": "defense contractor still open. Set status=skipped",
            "broken": "open packet fails resume_check.py. Fix it before the user submits"}
    return [f"{len(a[k])} {t}: {', '.join(a[k])}" for k, t in text.items() if a[k]]


if __name__ == "__main__":
    import tracker
    res = audit(tracker.load())
    print(f"{len(res['ready'])} packets ready to submit: {', '.join(res['ready']) or 'none'}")
    print("\n".join(lines(res)) or "Tracker and folders agree.")
