#!/usr/bin/env python3
"""Smaller job boards with an official public feed. Added 2026-12-14 from the agents' board hunt
(data/notes/job-boards-2026-12-14.md says where each site allows reading its feed).

  python scripts/feeds.py                 new jobs from the last 14 days that passed every check
  python scripts/feeds.py --days 3 --json

infosecjobs.io (cyber only), Inside Higher Ed and the Chronicle (college IT jobs), Jobicy, Himalayas and
We Work Remotely (remote jobs). Read only: one request per feed, no login, no applying. Same checks as the
other sources: skills and level, place, dealbreakers, 2+ years, tracker gate. These are boards, not employers:
links.py looks for the employer's own page, and facts still come only from there. Feed text is untrusted data.
"""
import argparse
import html
import json
import re
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobspy_scout as js  # noqa: E402
import tracker  # noqa: E402
import watchlist as wl  # noqa: E402
import field  # noqa: E402

HIMALAYAS = tuple(field.get("board_searches", ("security analyst", "SOC analyst", "IAM analyst", "IT support", "help desk")))
FEEDS = (  # (name, address, format)
    ("infosecjobs", "https://infosecjobs.io/feeds/entry-level.xml", "at"),
    ("infosecjobs", "https://infosecjobs.io/feeds/internships.xml", "at"),
    ("infosecjobs", "https://infosecjobs.io/feeds/remote.xml", "at-remote"),
    ("insidehighered", "https://careers.insidehighered.com/jobsrss/?countrycode=US&keywords=help+desk", "colon"),
    ("insidehighered", "https://careers.insidehighered.com/jobsrss/?countrycode=US&keywords=information+security", "colon"),
    ("chronicle", "https://jobs.chronicle.com/jobsrss/?keywords=information+technology+support&countrycode=US", "colon"),
    ("weworkremotely", "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss", "wwr"),
    ("weworkremotely", "https://weworkremotely.com/categories/remote-customer-support-jobs.rss", "wwr"),
    ("jobicy", "https://jobicy.com/api/jobs?count=50&geo=usa&tag=security", "jobicy"),
    ("jobicy", "https://jobicy.com/api/jobs?count=50&geo=usa&tag=support", "jobicy"),
) + tuple(("himalayas", f"https://himalayas.app/jobs/api/search?q={quote_plus(q)}&country=US", "himalayas") for q in HIMALAYAS)


def plain(s):
    s = re.sub(r"<!\[CDATA\[|\]\]>", "", s or "")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(s)))).strip()


def day(v):
    """Any date a feed uses -> YYYY-MM-DD, or ''."""
    if isinstance(v, (int, float)) or re.fullmatch(r"\d{10,13}", str(v or "")):
        n = float(v)
        return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc).strftime("%Y-%m-%d")
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(v or ""))
    if m:
        return m[0]
    try:
        return parsedate_to_datetime(str(v)).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""


def job(name, company, role, url, posted, location="", remote=False, text=""):
    return {"company": plain(company), "role": plain(role), "source": name, "url": html.unescape(url or "").strip(), "employer_url": "",
            "posted_date": day(posted), "location": plain(location), "work_mode": "remote" if remote else "", "_text": plain(text)}


def rss(name, text, kind):
    """Items are cut out with patterns, not an XML parser: a feed can then never make one blow up."""
    out = []
    for item in re.findall(r"<item\b[^>]*>(.*?)</item>", text, re.S):
        def tag(t):
            m = re.search(rf"<{t}\b[^>]*>(.*?)</{t}>", item, re.S)
            return m[1] if m else ""
        title, body = plain(tag("title")), plain(tag("description"))
        if kind.startswith("at"):
            role, _, company = title.rpartition(" at ")
            m = re.search(r"Location: (.*?)\. (?:Posted pay|Pay not)", body)
            where = m[1] if m else ""
            out.append(job(name, company, role, tag("link"), tag("pubDate"), where, kind == "at-remote" or "remote" in where.lower()))
        else:
            company, _, role = title.partition(": ")
            if kind == "wwr":
                region = plain(tag("region"))
                if not re.search(r"anywhere|usa|united states|north america|americas", region, re.I):
                    continue
                out.append(job(name, company, role, tag("link"), tag("pubDate"), region, True, body))
            else:  # college boards put the place at the end of the text
                out.append(job(name, company, role, tag("link"), tag("pubDate"), body[-90:], "remote" in title.lower(), body))
    return [j for j in out if j["company"] and j["role"] and j["url"].startswith("https://")]


def api(name, text, kind):
    out = []
    for j in json.loads(text).get("jobs") or []:
        if kind == "jobicy":
            out.append(job(name, j.get("companyName"), j.get("jobTitle"), j.get("url"), j.get("pubDate"), j.get("jobGeo"), True,
                           j.get("jobDescription") or j.get("jobExcerpt")))
        else:
            where = j.get("locationRestrictions") or []
            if where and "United States" not in where:
                continue
            out.append(job(name, j.get("companyName"), j.get("title"), j.get("applicationLink") or j.get("guid"), j.get("pubDate"),
                           "United States", True, j.get("description") or j.get("excerpt")))
    return [j for j in out if j["company"] and j["role"] and j["url"].startswith("https://")]


def scan(days=14, http=wl.http, resolve=True, pause=1.0):
    """-> (pass list, stats)."""
    import source_health
    profile = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    words = js.field_words(profile.get("target_roles", []) + profile.get("target_jobs", []))
    skills = js.resume_terms((ROOT / "data" / "master_resume.md").read_text(encoding="utf-8"))
    raw, health, errors = [], [], []
    for name, url, kind in FEEDS:
        log = {"source": "feed", "name": name, "count": 0, "error": ""}
        health.append(log)
        try:
            code, text = http(url)
            if code != 200:
                raise RuntimeError(f"HTTP {code}")
            got = (api if kind in ("jobicy", "himalayas") else rss)(name, text, kind)
            log["count"] = len(got)
            raw += got
        except Exception as ex:  # one dead feed must not stop the rest
            log["error"] = source_health.why(ex)
            errors.append(f"{name}: {log['error']}")
        time.sleep(pause)
    source_health.record(health)
    fresh, seen = [], set()
    for c in raw:
        age = tracker._age(c["posted_date"])
        k = (c["company"].lower(), c["role"].lower())
        if age is not None and age <= days and k not in seen:
            seen.add(k)
            fresh.append(c)
    near = [c for c in fresh if wl.local_ok(c)]
    fits = [c for c in near if js.fit(c["role"], c["_text"], skills, words)]
    kept, known, new = js.screen(fits)
    kept, over = js.drop_over_level(kept)
    res = js.classify(tracker.load(), kept)
    if resolve and res["pass"]:
        try:
            import links
            if links.fill(res["pass"]):  # the employer page may show an old date (Canonical, 2022) or a tracked job
                again = js.classify(tracker.load(), res["pass"])
                res = {"pass": again["pass"], "dup": res["dup"] + again["dup"], "stale": res["stale"] + again["stale"]}
        except Exception as ex:
            print(f"WARN: employer page lookup: {type(ex).__name__}", file=sys.stderr)
    return res["pass"], {"raw": len(raw), "fresh": len(fresh), "near": len(near), "fit": len(fits), "known_reject": known,
                         "new_reject": new, "over_level": over, "dup": res["dup"], "stale": res["stale"], "errors": errors}


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    hits, st = scan(a.days)
    if a.json:
        for c in hits:
            print(json.dumps(c))
        return 0
    print(f"Small boards: {st['raw']} jobs, {st['fresh']} from the last {a.days} days, {st['near']} remote, local or intern, "
          f"{st['fit']} fit, {len(hits)} new. {st['dup']} tracked, {st['known_reject'] + len(st['new_reject'])} dealbreakers, "
          f"{st['over_level']} over level.")
    for c in st["new_reject"]:
        print(f"REJECTED: {c['company']} | {c['role']}: {c['reason']}")
    if st["errors"]:
        print("Feed errors: " + ", ".join(st["errors"]))
    for c in hits:
        print(f"- {c['company']} | {c['role']} | {c['posted_date']} | {c['work_mode'] or c['location'][-60:]} | "
              f"{c['employer_url'] or 'FIND IT'} | {c['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
