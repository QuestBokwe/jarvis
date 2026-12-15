#!/usr/bin/env python3
"""Jarvis checks itself and speaks up only when something is wrong. Added 2026-12-14.

  python scripts/health.py

Old backups, a job scan that stopped running, broken or ruled-out packets, and logs growing too big.
The Telegram bridge sends this once a day after 08:15, and repeats an unchanged warning only on Mondays.
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
BACKUP_DAYS = 7
SCAN_HOURS = 50  # two missed mornings
LOG_MB = 10


def _last_ok(source):
    import runlog
    with runlog._conn() as c:
        r = c.execute("SELECT MAX(started) FROM runs WHERE source=? AND status='ok'", (source,)).fetchone()
    return datetime.fromisoformat(r[0]) if r and r[0] else None


def problems(now=None):
    """-> [(code, sentence)]. A check that itself breaks is reported, never hidden."""
    out = []

    def backups():
        import backup
        d = backup.age_days()
        if d is None or d > BACKUP_DAYS:
            out.append(("backup", "No backup yet." if d is None else f"Last backup is {d} days old."))

        st = backup.status()
        if st.get("problems"):
            out.append(("restore", f"The last backup did not pass the restore test: {'; '.join(st['problems'])[:200]}."))
        if st.get("copy_error"):
            out.append(("copy", f"The encrypted backup copy failed: {st['copy_error'][:150]}."))

    def sources():
        import source_health
        bad = [s for s in source_health.summary() if s["state"] == "broken"]
        if bad:
            names = ", ".join(f"{s['name']} ({s['error']}, {s['days']} days)" for s in bad[:5])
            out.append(("sources", f"{len(bad)} job source(s) stopped answering: {names}."))

    def scan():
        import runlog
        last = _last_ok("scheduled:scout")
        if last and (now or datetime.now(runlog.TZ)) - last > timedelta(hours=SCAN_HOURS):
            out.append(("scan", f"No good job scan since {last:%Y-%m-%d %H:%M}."))

    def packets():
        import packet_audit
        import tracker
        a = packet_audit.audit(tracker.load())
        if a["broken"]:
            out.append(("broken", f"Resume fails the fact check, fix before you submit: {', '.join(a['broken'])}."))
        if a["defense"]:
            out.append(("defense", f"Defense contractor still open: {', '.join(a['defense'])}."))

    def logs():
        for f in sorted((ROOT / "logs").glob("*")):
            if f.is_file() and f.stat().st_size > LOG_MB * 1_000_000:
                out.append(("log:" + f.name, f"logs/{f.name} is {f.stat().st_size // 1_000_000} MB."))

    for check in (backups, scan, sources, packets, logs):
        try:
            check()
        except Exception as e:
            out.append((check.__name__ + "-check", f"The {check.__name__} check broke: {type(e).__name__}."))
    return out


def alert(state, now=None):
    """Text to send, or ''. state: the dict daily.py keeps. The same warning repeats only on Mondays."""
    now = now or datetime.now()
    found = problems()
    codes = sorted(c for c, _ in found)
    fresh = codes != state.get("health_codes", [])
    state["health_codes"] = codes
    if not found or not (fresh or now.weekday() == 0):
        return ""
    return "Jarvis needs a look:\n" + "\n".join(f"- {t}" for _, t in found)


if __name__ == "__main__":
    print("\n".join(f"- {t}" for _, t in problems()) or "All good.")
