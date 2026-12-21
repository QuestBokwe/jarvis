#!/usr/bin/env python3
"""Run log for every headless Claude run (tasks and scheduled). SQLite, local only.

Every run gets a row BEFORE it starts (status 'running') and a final status after,
so a crash or power cut can never make a run vanish: on startup, stale 'running'
rows are marked 'interrupted'.

  python scripts/runlog.py recent [n]
  python scripts/runlog.py usage [days]

Note: prompts and results are stored here. The file is gitignored, keep it that way.
"""
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "runs.db"

def _tz():
    """The user's time zone from data/profile.json ("timezone"), else America/New_York."""
    try:
        import json
        name = json.loads((Path(__file__).resolve().parent.parent / "data" / "profile.json").read_text(encoding="utf-8")).get("timezone")
        return ZoneInfo(name or "America/New_York")
    except Exception:  # no profile yet, or an unknown zone name
        return ZoneInfo("America/New_York")


TZ = _tz()
FINAL = ("ok", "error", "timeout", "no_output", "refused", "interrupted")

SCHEMA = """CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, source TEXT, prompt TEXT,
  status TEXT, duration_s REAL, turns INTEGER, cost_usd REAL,
  in_tokens INTEGER, out_tokens INTEGER, session_id TEXT, result TEXT, error TEXT)"""


class _Closing(sqlite3.Connection):
    """Connection that also CLOSES on leaving a with-block (plain sqlite3 only commits)."""
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def _conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10, factory=_Closing)
    c.execute(SCHEMA)
    return c


def _now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def start(source: str, prompt: str) -> int:
    with _conn() as c:
        return c.execute("INSERT INTO runs (started, source, prompt, status) VALUES (?,?,?,'running')",
                         (_now(), source, (prompt or "")[:2000])).lastrowid


def finish(rid: int, status: str, duration_s=None, turns=None, cost_usd=None,
           in_tokens=None, out_tokens=None, session_id=None, result=None, error=None):
    with _conn() as c:
        c.execute("""UPDATE runs SET status=?, duration_s=?, turns=?, cost_usd=?, in_tokens=?,
                     out_tokens=?, session_id=?, result=?, error=? WHERE id=?""",
                  (status, duration_s, turns, cost_usd, in_tokens, out_tokens, session_id,
                   (result or "")[:4000], (error or "")[:500], rid))


def mark_stale(source="") -> int:
    """Close runs a crash left open. The bridge passes nothing and closes its own (chat, tasks); a scheduled
    task passes its name and closes only that task's. Until 2026-12-14 a bridge restart marked a live scan
    as interrupted."""
    own = "source LIKE ?" if source else "source NOT LIKE ?"
    with _conn() as c:
        return c.execute("UPDATE runs SET status='interrupted', error='process ended before run finished' "  # fixed column names, values are bound  # nosec B608
                         f"WHERE status='running' AND {own}", (f"{source or 'scheduled:'}%",)).rowcount


def recent(n: int = 5) -> str:
    with _conn() as c:
        rows = c.execute("SELECT id, started, source, status, duration_s, prompt FROM runs "
                         "ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    if not rows:
        return "No runs logged yet."
    return "\n".join(f"#{i} {s[5:16]} {src} {st} {('%.0fs' % d) if d else '-'} | {(p or '')[:50]!r}"
                     for i, s, src, st, d, p in rows)


def _agg(rows):
    ok = sum(r[0] == "ok" for r in rows)
    turns = sum(r[1] or 0 for r in rows)
    cost = sum(r[2] or 0 for r in rows)
    tin = sum(r[3] or 0 for r in rows)
    tout = sum(r[4] or 0 for r in rows)
    return (f"{len(rows)} runs (ok {ok}, not ok {len(rows) - ok}) | {turns} turns | "
            f"in {tin / 1000:.0f}k / out {tout / 1000:.0f}k tokens | ~${cost:.2f} API-equivalent")


def usage(days: int = 7) -> str:
    today = datetime.now(TZ).date()
    cutoff = (today - timedelta(days=days - 1)).isoformat()
    q = "SELECT status, turns, cost_usd, in_tokens, out_tokens, source, duration_s, started FROM runs WHERE started >= ?"
    with _conn() as c:
        rows = c.execute(q, (cutoff,)).fetchall()
    if not rows:
        return "No runs logged in that window."
    t = [r for r in rows if r[7].startswith(today.isoformat())]
    lines = []
    if t:
        by = {}
        for r in t:
            by[r[5]] = by.get(r[5], 0) + 1
        slow = max(t, key=lambda r: r[6] or 0)
        lines += [f"Today {today}: " + _agg([r[:5] for r in t]),
                  "  " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())),
                  f"  slowest {slow[6] or 0:.0f}s ({slow[5]})"]
    else:
        lines.append(f"Today {today}: no runs yet")
    lines.append(f"Last {days} days: " + _agg([r[:5] for r in rows]))
    lines.append("Cost is API-equivalent, a relative gauge, not what Pro bills. "
                 "Plan limit remaining is not available to scripts: run /usage inside Claude Code.")
    return "\n".join(lines)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["recent"]:
        print(recent(int(a[1]) if len(a) > 1 else 5))
    elif a[:1] == ["usage"]:
        print(usage(int(a[1]) if len(a) > 1 else 7))
    else:
        print(__doc__)
        sys.exit(1)


def _win_exe(pid):
    """Program path of a live Windows process in lower case, or ''. Asks Windows directly: the old
    `tasklist` call timed out now and then, and a live bridge looked dead (2026-12-14)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                            ctypes.POINTER(wintypes.DWORD))
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k.OpenProcess(0x1000 | 0x00100000, False, pid)  # limited query + synchronize
    if not h:
        return ""
    try:
        if k.WaitForSingleObject(h, 0) == 0:  # it has already exited
            return ""
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return buf.value.lower() if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(h)


def alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        return "python" in _win_exe(pid)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
