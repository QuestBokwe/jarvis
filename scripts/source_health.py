#!/usr/bin/env python3
"""Which job sources went quiet? Added 2026-12-14. A board that breaks returns nothing, and nothing looks
just like "no new jobs", so every scan now writes down how each source answered.

  python scripts/source_health.py          sources that need a look
  python scripts/source_health.py --all    every source, last answer

Log: data/scout_runs/<date>-sources.jsonl, one line per source per scan: time, source, name, count, error.
"broken" = errors on 2 days in a row. "silent" = no jobs at all on 5 days in a row (may be normal).
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "data" / "scout_runs"
BROKEN_DAYS = 2
SILENT_DAYS = 5


def why(ex):
    """Short error text: 'HTTP 403', 'timeout', or the error type. Never a whole address or page."""
    m = re.search(r"\bHTTP(?: Error)? (\d{3})\b", str(ex))
    code = getattr(ex, "code", None) or (m and m[1])
    if code:
        return f"HTTP {code}"
    if "429" in str(ex):
        return "HTTP 429"
    return "timeout" if "timed out" in str(ex).lower() or "Timeout" in type(ex).__name__ else type(ex).__name__


def record(entries, now=None):
    """Append one line per source. Never raises: a log problem must not stop a scan."""
    now = now or datetime.now()
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        with (RUNS / f"{now:%Y-%m-%d}-sources.jsonl").open("a", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps({"time": now.isoformat(timespec="seconds")} | e) + "\n")
    except OSError as ex:
        print(f"WARN: source log: {type(ex).__name__}", file=sys.stderr)


def summary():
    """-> [{source, name, state, days, count, error, last_ok, checked}], worst first.
    A day is judged by its best answer, so one bad try does not count against a board."""
    days = {}
    for f in sorted(RUNS.glob("*-sources.jsonl")):
        day = f.name[:10]
        for ln in f.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(ln)
                key = (e["source"], e["name"])
            except (ValueError, KeyError):
                continue
            days.setdefault(key, {}).setdefault(day, []).append(e)
    out = []
    for (source, name), by in days.items():
        order = sorted(by, reverse=True)

        def streak(test):
            n = 0
            for d in order:
                if not all(test(e) for e in by[d]):
                    break
                n += 1
            return n
        bad, empty = streak(lambda e: e["error"]), streak(lambda e: not e["count"])
        last = by[order[0]][-1]
        state = ("broken" if bad >= BROKEN_DAYS else "error" if last["error"] else
                 "silent" if empty >= SILENT_DAYS else "ok")
        ok = next((d for d in order if any(not e["error"] for e in by[d])), "")
        out.append({"source": source, "name": name, "state": state, "days": bad if last["error"] else empty,
                    "count": last["count"], "error": last["error"], "last_ok": ok, "checked": last["time"]})
    rank = {"broken": 0, "error": 1, "silent": 2, "ok": 3}
    return sorted(out, key=lambda s: (rank[s["state"]], -s["days"], s["name"].lower()))


def answered(since):
    """{(source, name): did it answer at least once since this time}"""
    ok = {}
    for day in sorted({f"{since:%Y-%m-%d}", f"{datetime.now():%Y-%m-%d}"}):
        try:
            lines = (RUNS / f"{day}-sources.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for ln in lines:
            try:
                e = json.loads(ln)
                if e["time"] >= since.isoformat(timespec="seconds"):
                    key = (e["source"], e["name"])
                    ok[key] = ok.get(key, False) or not e["error"]
            except (ValueError, KeyError):
                continue
    return ok


SYSTEM_MIN = 5  # fewer boards than this all failing can be chance


def systems_down(since):
    """One line naming each job system where every board failed, else ''. One system is too small a share for outage():
    iCIMS was 39 of 740 boards."""
    by = {}
    for (source, _), good in answered(since).items():
        by.setdefault(source, []).append(good)
    down = [f"{s.removeprefix('board:')} (all {len(v)} boards)" for s, v in sorted(by.items())
            if len(v) >= SYSTEM_MIN and not any(v)]
    return f"NOT ANSWERING: {', '.join(down)}. Their jobs are missing from this scan." if down else ""


def outage(since, share=0.2):
    """One line when many job boards did not answer since this time, else ''. A few are always down, so it speaks
    up from 1 in 5. A board that answered once counts as fine."""
    ok = answered(since)
    down = sum(not v for v in ok.values())
    if not down or down < share * len(ok):
        return ""
    return (f"JOB BOARDS DOWN: {down} of {len(ok)} did not answer, so this scan missed jobs. "
            + ("Check your internet connection, then run it again." if down == len(ok) else "See: python scripts/source_health.py"))


def said(s):
    return {"broken": f"failing {s['days']} days ({s['error']}), last worked {s['last_ok'] or 'never since logging began'}",
            "error": f"failed last time ({s['error']})", "silent": f"no jobs for {s['days']} days",
            "ok": f"{s['count']} jobs"}[s["state"]]


def line(s):
    return f"{s['name']} [{s['source']}]: {said(s)}"


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = summary()
    show = rows if "--all" in sys.argv else [s for s in rows if s["state"] != "ok"]
    print("\n".join(line(s) for s in show) or ("No scan logged yet." if not rows else "Every source answered."))
    print(f"{sum(s['state'] == 'ok' for s in rows)} of {len(rows)} sources fine.")
