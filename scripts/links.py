#!/usr/bin/env python3
"""Find the employer's own page for a job that only has a board link. Added 2026-12-14.

  python scripts/links.py               tracker rows with no employer page (shows matches, changes nothing)
  python scripts/links.py --mark        also save the matches in the tracker
  python scripts/links.py --jobspy      fill in the saved JobSpy results (data/jobspy_hits_*.json)

How: if the employer is on the watchlist, ask its own job system for a posting with the same title.
Reads public job feeds only and never opens the board link: boards block that. A match needs the
same company and the same normalized title, and exactly one posting may match. No guessing.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobkey  # noqa: E402

HITS = [ROOT / "data" / f"jobspy_hits_{k}.json" for k in ("interns", "jobs")]


def employers():
    import watchlist
    return {jobkey.norm_company(e["company"]): e
            for e in json.loads(watchlist.FILE.read_text(encoding="utf-8"))["employers"]}


def _year(title):
    return set(re.findall(r"\b20\d\d\b", title or ""))


def pick(job, postings):
    """The one posting that is this job, or None. Two different matches = None, never a guess."""
    want = jobkey.norm_title(job.get("role"))
    same = {p["employer_url"]: p for p in postings if want and p.get("employer_url")
            and jobkey.norm_title(p["role"]) == want
            and not (_year(p["role"]) and _year(job["role"]) and _year(p["role"]) != _year(job["role"]))}
    return next(iter(same.values())) if len(same) == 1 else None


def resolve(jobs, emps=None, fetch=None):
    """-> {index: posting} for the jobs whose employer page was found."""
    emps = employers() if emps is None else emps
    if fetch is None:
        import watchlist

        def fetch(e, title):  # a Workday board is searched for this title, the others list everything
            return watchlist.fetch(e | {"search": [title]} if e["ats"] == "workday" else e, None)
    out, cache = {}, {}
    for i, j in enumerate(jobs):
        e = emps.get(jobkey.norm_company(j.get("company")))
        if not e or j.get("employer_url"):
            continue
        key = (e["company"], j["role"] if e["ats"] == "workday" else "")
        if key not in cache:
            try:
                cache[key] = fetch(e, j["role"])
            except Exception as ex:  # one dead board must not stop the rest
                print(f"WARN: {e['company']}: {type(ex).__name__}", file=sys.stderr)
                cache[key] = []
        hit = pick(j, cache[key])
        if hit:
            out[i] = hit
    return out


def fill(cands, **kw):
    """Add employer_url (and the employer's posted date) to candidates in place. -> how many were found."""
    found = resolve(cands, **kw)
    for i, p in found.items():
        cands[i]["employer_url"] = p["employer_url"]
        cands[i]["posted_date"] = p.get("posted_date") or cands[i].get("posted_date", "")
    return len(found)


def main(argv):
    import tracker
    if "--jobspy" in argv:
        for f in HITS:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            bare = sum(1 for c in d["hits"] if not c.get("employer_url"))
            n = fill(d["hits"])
            f.write_text(json.dumps(d, indent=1), encoding="utf-8")
            print(f"{f.name}: {n} of {bare} employer pages found")
        return 0
    rows = [r for r in tracker.load() if r["status"] in tracker.ACTIVE and not tracker.enrich(dict(r))["employer_url"]
            and jobkey.source_kind(r["url"]) != "none"]
    found = resolve(rows)
    for i, r in enumerate(rows):
        p = found.get(i)
        print(f"{r['id']}: {p['employer_url'] if p else 'not found, look for it by hand'}")
        if p and "--mark" in argv:
            tracker.main(["update", r["id"], f"employer_url={p['employer_url']}"])
    print(f"{len(found)} of {len(rows)} found" + ("" if "--mark" in argv or not found else ". Add --mark to save them."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
