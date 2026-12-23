#!/usr/bin/env python3
"""The wide net: read every employer board and score every job that could fit. Added 2026-12-14, when the daily
filter kept 50 of 26,007 jobs and quietly dropped on-site software and data internships that are on the user's list.

  python scripts/deep_scan.py                 every board except Workday (about 5 minutes), then score
  python scripts/deep_scan.py --workday       the Workday boards (slow, about 1 hour)
  python scripts/deep_scan.py --rescore       score the saved list again without reading the boards

The daily scan guesses from the title and text whether a job fits. This one only drops what can never work (senior,
abroad, wrong place, too old) and lets posting_facts.py decide from the employer's page:
  internships  in a target field, up to 90 days old, anywhere in the US (fall, spring and co-op: remote or local only)
  other jobs   in a target field, up to 45 days old, remote or near home (data/field.json)
Output: data/scout_runs/<date>-deep[-workday].jsonl and .scored.jsonl. No Claude, no applying.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobspy_scout as js  # noqa: E402
import posting_facts as pf  # noqa: E402
import rejects  # noqa: E402
import tracker  # noqa: E402
import watchlist as wl  # noqa: E402
import field  # noqa: E402

INTERN = re.compile(r"\b(intern|interns|internship|co-?op|summer (analyst|associate)|apprentice)\b", re.I)
OTHER_TERM = re.compile(r"\b(fall|spring|winter|co-?op|year[- ]round|part[- ]time)\b", re.I)
# Fields on the user's target list (profile.json), wider than discover.WANTED for internships.
FIELD = field.regex("field_terms", r"\b(security|cyber\w*|soc|iam|identity|access management|grc|information technology|it|help ?desk|service desk|"
                    r"desktop|technical support|network\w*|systems? (admin\w*|analyst|engineer)|cloud|devops|site reliability|"
                    r"infrastructure|noc|data (analyst|science)|software engineer\w*|backend)\b" + r"|\b(software|developer|programmer|data (analy\w+|engineer\w*|scien\w+)|analytics|automation|"
                   r"ai|machine learning|technology|tech|digital|computer|technical|systems?|risk|compliance|audit|privacy|fraud|trust (and|&) safety)\b", extra=("related_terms",))
JOB_FIELD = field.regex("field_terms", r"\b(security|cyber\w*|soc|iam|identity|access (management|analyst|administrator)|grc|noc|help ?desk|service desk|desktop support|"
                       r"it (support|technician|specialist|analyst|administrator|operations)|information technology|technical support|support (specialist|engineer|technician|analyst)|"
                       r"network (technician|administrator|analyst|engineer)|systems? administrator|cloud (support|engineer|analyst|administrator)|"
                       r"data center technician|trust (and|&) safety|fraud analyst)\b")
WRONG = field.regex("wrong_terms", r"\b(mechanical|electrical|civil|chemical|manufacturing|process|industrial|structural|hardware|rf|asic|fpga|silicon|optical|"
                   r"marketing|sales|account (executive|manager)|finance|accounting|legal|counsel|nurs\w+|clinical|pharma\w*|supply chain|"
                   r"human resources|recruit\w*|design(er)?|product manag\w+|phd|ph\.d|mba|master'?s)\b")


def why_not(c, today_age=None):
    """'' when the job deserves a read, else the step that drops it."""
    role, loc = c.get("role", ""), c.get("location", "")
    intern = bool(INTERN.search(role))
    if js.wrong_level_or_field(" " + role.lower() + " "):
        return "senior"
    import titles  # same kind of role as a target title under another name ("Operations Specialist")
    if (not (FIELD if intern else JOB_FIELD).search(role) and not titles.similar(role)) or WRONG.search(role):
        return "field"
    age = tracker._age(c.get("posted_date"))
    if age is None or age > (90 if intern and not OTHER_TERM.search(role) else 45):
        return "old"
    if re.search(r"\b20(1\d|2[0-6])\b", role) and not re.search(r"\b202[7-9]\b", role):
        return "old"
    if wl.abroad(loc) or pf.CANADA.search(loc):
        return "abroad"
    if c.get("work_mode") == "remote" or wl.LOCAL.search(loc) or c.get("_multi"):
        return ""
    return "" if intern and not OTHER_TERM.search(role) else "place"


def collect(workday=False):
    """-> (jobs worth reading, {step: dropped})"""
    emps = [e for e in json.loads(wl.FILE.read_text(encoding="utf-8"))["employers"] if (e["ats"] == "workday") == workday]
    counts, keep, health = {"boards": len(emps), "jobs": 0}, [], []
    import source_health

    def one(e):
        log = {"source": f"board:{e['ats']}", "name": e["company"], "count": 0, "error": ""}
        health.append(log)
        try:
            got = wl.fetch(e | {"search": ["security intern 2027", "information technology intern", "security analyst"]} if workday else e, None)
            log["count"] = len(got)
            return got
        except Exception as ex:
            log["error"] = source_health.why(ex)
            counts["boards down"] = counts.get("boards down", 0) + 1
            return []
    with ThreadPoolExecutor(1 if workday else 10) as ex:
        for jobs in ex.map(one, emps):
            for c in jobs:
                counts["jobs"] += 1
                w = why_not(c)
                counts[w or "kept"] = counts.get(w or "kept", 0) + 1
                if not w:
                    keep.append({k: v for k, v in c.items() if not k.startswith("_")})
    source_health.record(health)
    rows, known = tracker.load(), rejects.load()
    out, seen = [], set()
    for c in keep:
        if c["employer_url"] in seen:
            continue
        seen.add(c["employer_url"])
        if rejects.is_rejected(c, known):
            counts["rejected before"] = counts.get("rejected before", 0) + 1
        elif tracker.find_dup(rows, c):
            counts["already tracked"] = counts.get("already tracked", 0) + 1
        else:
            out.append(c)
    counts["to read"] = len(out)
    return out, counts


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    workday = "--workday" in argv
    base = ROOT / "data" / "scout_runs" / f"{tracker.today().isoformat()}-deep{'-workday' if workday else ''}.jsonl"
    base.parent.mkdir(parents=True, exist_ok=True)
    if "--rescore" not in argv:
        jobs, counts = collect(workday)
        base.write_text("".join(json.dumps(j) + "\n" for j in jobs), encoding="utf-8")
        print(", ".join(f"{k}: {v}" for k, v in counts.items()), flush=True)
    pf.main([str(base)])
    res = [json.loads(ln) for ln in base.with_suffix(".scored.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in sorted((r for r in res if (r.get("score") or 0) >= 60), key=lambda r: -r["score"]):
        result = {"scored_no_sections": "scored (no sections)"}.get(r["result"], r["result"])
        print(f"{r['score']} {result} | {r['company']} | {r['role']} | {(r.get('facts') or {}).get('location', '')[:40]} | {r.get('posted_date')} | {r['employer_url']}")
    print("Next: jarvis find (full search and packets) or jarvis onboard (tune titles and area first).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
