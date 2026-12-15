#!/usr/bin/env python3
"""Federal Pathways internships from the official USAJOBS search API (added 2026-12-08).
Read only. Needs a free API key that the user requests himself at developer.usajobs.gov; until
USAJOBS_KEY and USAJOBS_EMAIL are in .env this prints how to set it up and exits 0.

  python scripts/usajobs.py               Pathways (student) postings from the last 7 days
  python scripts/usajobs.py --days 2 --json

Why Pathways only: competitive-service federal jobs require US citizenship. OPM allows Pathways
appointments of non-citizens who are authorized to work, but many agencies are barred by their
appropriations and many postings require citizenship (OPM Students & Recent Graduates page,
checked 2026-12-08). The posting text goes through the same dealbreaker screen, so a
"must be a U.S. citizen" posting is rejected and never shown again. Posting text is untrusted data.
"""
import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "bridge"))
import jobspy_scout as js  # noqa: E402
import tracker  # noqa: E402

API = "https://data.usajobs.gov/api/search"
KEYWORDS = ("cybersecurity", "information technology", "IT specialist")
SETUP = ("USAJOBS is not set up. To turn it on (once): 1) request a free key at https://developer.usajobs.gov/ "
         "(you make the account, Jarvis cannot); 2) add two lines to .env: USAJOBS_KEY=<key> and "
         "USAJOBS_EMAIL=<the email you registered>. USAJOBS requires that email as the User-Agent.")
CITIZEN = re.compile(r"\b(u\.?s\.? citizens?(ship)?|united states citizens?(ship)?)\b.{0,40}\b(required|only|must)\b"
                     r"|\bmust be a (u\.?s\.?|united states) citizen", re.I)


def creds():
    """(key, email) from the environment or .env, or None. Read by the program; never printed."""
    try:
        import notify
        return notify.env("USAJOBS_KEY"), notify.env("USAJOBS_EMAIL")
    except (SystemExit, OSError, ImportError):
        return None


def get(url, key, email):
    req = urllib.request.Request(url, headers={"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": key})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def to_candidate(item):
    d = item.get("MatchedObjectDescriptor") or {}
    det = (d.get("UserArea") or {}).get("Details") or {}
    url = d.get("PositionURI", "")
    text = " ".join(str(x) for x in (det.get("JobSummary"), d.get("QualificationSummary"),
                                     (det.get("WhoMayApply") or {}).get("Name"), det.get("Requirements")) if x)
    loc = d.get("PositionLocationDisplay", "")
    return {"company": d.get("OrganizationName") or d.get("DepartmentName", ""), "role": d.get("PositionTitle", ""),
            "source": "usajobs", "url": url, "employer_url": url, "location": loc,
            "posted_date": str(d.get("PublicationStartDate", ""))[:10],
            "deadline": str(d.get("ApplicationCloseDate", ""))[:10],
            "work_mode": "remote" if re.search(r"remote|anywhere", loc + " " + str(det.get("RemoteIndicator")), re.I) else "",
            "term": "summer" if re.search(r"summer", d.get("PositionTitle", "") + text, re.I) else "",
            "_text": text}


def search(days, key, email, fetch=get):
    out, seen = [], set()
    for kw in KEYWORDS:
        q = urllib.parse.urlencode({"Keyword": kw, "HiringPath": "student", "DatePosted": days, "ResultsPerPage": 100})
        for it in (fetch(f"{API}?{q}", key, email).get("SearchResult") or {}).get("SearchResultItems") or []:
            c = to_candidate(it)
            if c["url"] and c["url"] not in seen:
                seen.add(c["url"])
                out.append(c)
    return out


def scan(days=7, fetch=get, cred=None):
    cred = cred or creds()
    if not cred:
        return None, {"setup": SETUP}
    raw = search(days, *cred, fetch=fetch)
    citizen = [c for c in raw if CITIZEN.search(c["_text"])]
    cands = [c for c in raw if c not in citizen and not js.wrong_level_or_field(" " + c["role"].lower() + " ")]
    kept, n_known, new_rej = js.screen(cands)
    res = js.classify(tracker.load(), kept)
    return res["pass"], {"raw": len(raw), "citizen": len(citizen), "known_reject": n_known, "new_reject": new_rej,
                         "dup": res["dup"], "stale": res["stale"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    hits, st = scan(a.days)
    if hits is None:
        print(st["setup"])
        return 0
    if a.json:
        for c in hits:
            print(json.dumps(c))
        return 0
    print(f"USAJOBS Pathways, last {a.days} days: {st['raw']} postings, {st['citizen']} require citizenship, "
          f"{len(hits)} new, {st['dup']} already tracked, {st['stale']} stale.")
    for c in hits:
        print(f"- {c['company']} | {c['role']} | {c['posted_date']} | closes {c['deadline'] or '?'} | {c['location']} | {c['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
