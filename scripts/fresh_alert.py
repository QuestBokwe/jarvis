#!/usr/bin/env python3
"""Morning fresh-job alert for Telegram. Added 2026-12-01.
Watchlist employers (last 2 days) + GitHub internship lists + JobSpy Indeed (last 48 hours), every check applied
(field, no senior, location, dealbreaker text, reject list, tracker duplicate and freshness).
Each job is alerted once (data/alerts_seen.json). Pure scripts: no Claude run, no cost.

  python scripts/fresh_alert.py            print today's alert (marks jobs as seen)
  python scripts/fresh_alert.py --dry      print without marking

The Telegram bridge sends it once a day after 07:30 (see daily.py). Empty days send nothing.
"""
import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobkey  # noqa: E402
import jobspy_scout  # noqa: E402
import github_lists  # noqa: E402
import tracker  # noqa: E402
import usajobs  # noqa: E402
import watchlist  # noqa: E402

# Indeed only: Glassdoor answers 403 and LinkedIn 429 here, which made one alert run longer than 10
# minutes (2026-12-14). The 6:30 scan still asks all three.
SITES = ("indeed",)
LIMIT = 1200  # seconds
SEEN = ROOT / "data" / "alerts_seen.json"


def _load_seen():
    try:
        return json.loads(SEEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _key(c):
    return jobkey.canon_url(c.get("employer_url") or c.get("url")) or f"{c['company']}|{c['role']}".lower()


def unseen(hits, seen):
    out, keys = [], set()
    for c in hits:
        k = _key(c)
        if k in seen or k in keys:
            continue
        keys.add(k)
        out.append(c)
    return out


def format_alert(hits, rejected=0):
    if not hits:
        return ""
    lines = [f"Fresh jobs: {len(hits)} new, all checks passed" + (f" ({rejected} dealbreakers hidden)" if rejected else "") + "."]
    for i, c in enumerate(hits[:10], 1):
        where = c.get("location") or c.get("work_mode") or "?"
        if c.get("source") != "watchlist" and c.get("work_mode") == "remote":
            where = "remote? (board says)"
        lines.append(f"{i}. {c['company']}: {c['role']}\n   {where}, posted {c.get('posted_date') or '?'}\n   "
                     f"{c.get('employer_url') or c.get('url')}")
    if len(hits) > 10:
        lines.append(f"+{len(hits) - 10} more in data/fresh-alert.md")
    lines.append('Reply "score 1" (or any number) and I will score it from the employer page.')
    return "\n".join(lines)


def build_limited(limit=LIMIT):
    """build() in its own process, stopped after the limit, so a slow job site can never jam the bridge."""
    import subprocess
    p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--push"], capture_output=True, timeout=limit, cwd=ROOT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0:
        last = p.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
        raise RuntimeError(f"fresh_alert exit {p.returncode}: {' '.join(last)[:200]}")
    return p.stdout.decode("utf-8", "replace").strip()


def build(mark=True, use_jobspy=True):
    hits, st = watchlist.scan(days=2)
    rejected = len(st["new_reject"])
    try:  # community internship lists on GitHub (added 2026-12-08)
        h, s2 = github_lists.scan(days=2)
        hits += h
        rejected += len(s2["new_reject"])
    except Exception as e:
        print(f"WARN: github lists: {type(e).__name__}: {e}", file=sys.stderr)
    try:  # federal Pathways internships; returns None until the user adds a USAJOBS key
        h, s2 = usajobs.scan(days=2)
        if h is not None:
            hits += h
            rejected += len(s2["new_reject"])
    except Exception as e:
        print(f"WARN: usajobs: {type(e).__name__}: {e}", file=sys.stderr)
    if use_jobspy:
        for jobs in (False, True):
            try:
                h, s2 = jobspy_scout.scan(jobs=jobs, hours=48, results=8, pause=3, sites=SITES)
                hits += h
                rejected += len(s2["new_reject"])
            except Exception as e:  # JobSpy missing or blocked: watchlist still goes out
                print(f"WARN: jobspy: {type(e).__name__}: {e}", file=sys.stderr)
    seen = _load_seen()
    hits = unseen(hits, seen)
    text = format_alert(hits, rejected)
    if mark:
        import quick
        quick.save_fresh(hits)  # what the Score and Skip buttons point at
    (ROOT / "data" / "fresh-alert.md").write_text(
        "\n".join(f"{i}. {c['company']} | {c['role']} | {c.get('posted_date')} | {c.get('location')} | "
                  f"{c.get('employer_url') or c.get('url')}" for i, c in enumerate(hits, 1)) or "No new jobs.", encoding="utf-8")
    if mark:
        today = tracker.today()
        cutoff = (today - timedelta(days=60)).isoformat()
        seen = {k: d for k, d in seen.items() if d >= cutoff} | {_key(c): today.isoformat() for c in hits}
        SEEN.write_text(json.dumps(seen, indent=0), encoding="utf-8")
    return text


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    text = build(mark="--dry" not in sys.argv)
    if "--push" in sys.argv:  # the bridge reads this: the alert, or nothing at all
        print(text)
    else:
        print(text or "No new jobs today.")
