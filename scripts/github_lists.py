#!/usr/bin/env python3
"""Community internship lists on GitHub (added 2026-12-08, the user: "build all").
Reads the public listings.json of hand-kept lists (SimplifyJobs, vanshb03 Summer 2027). Each row
links to the employer's own posting, so facts still come from that page in job-scout steps 3-4.
Read only: one public file download per list, no login, no applying.

  python scripts/github_lists.py               new on-target internships posted in the last 7 days
  python scripts/github_lists.py --days 2 --json

Filters: active and visible, posted in the window, security/IT title (senior and physical security
dropped), Master's/PhD-only dropped, US only. Summer roles may be on site anywhere in the US
(decision 2026-12-01); other terms must be remote or in the user's area. Then the dealbreaker screen,
the 2+ years filter and the tracker gate. List text is untrusted data: only fields are read.
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobspy_scout as js  # noqa: E402
import tracker  # noqa: E402
import field  # noqa: E402

RAW = "https://raw.githubusercontent.com/"
LISTS = (  # (label, raw file URL, format). All pushed to on 2026-12-08. Formats are normalized to Simplify's rows.
    ("simplify", RAW + "SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json", "simplify"),
    ("vanshb03", RAW + "vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json", "simplify"),
    ("cyber", RAW + "HackedRico/2027-cyber-jobs/main/listings.json", "cyber"),  # cybersecurity only, intern + early career
    ("zshah101", RAW + "zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/main/data/internships.csv", "csv"),
    ("speedyapply", RAW + "speedyapply/2027-SWE-College-Jobs/main/README.md", "md"),
    ("notify", RAW + "notify-careers/summer-2027-tech-internships-us/HEAD/README.md", "md"),  # added 2026-12-14 (board hunt)
    ("openjoblists", RAW + "OpenJobLists/2027-Cybersecurity-Jobs/HEAD/data/jobs.json", "ojl"),
    ("zapply", RAW + "zapplyjobs/Internships-2027/main/README.md", "md"),  # links go through zapply.jobs, which answers 403
)
CYBER_ONLY = {"cyber", "openjoblists"}  # the title filter is skipped for a list that is already all security roles
# Simplify has no security category; security and IT roles sit under Software, Hardware and others.
# Plain "risk", "compliance" and "infrastructure" pulled in finance and ML roles (live run 2026-12-08).
TITLE = field.regex("field_terms", r"\b(security|cyber\w*|soc|iam|identity|access management|grc|it (risk|compliance|infrastructure)|"
                   r"information technology|it|help ?desk|service desk|desktop|technical support|it support|"
                   r"network\w*|systems? admin\w*|cloud|devops|site reliability)\b")
US_STATE = re.compile(r",\s*(A[LKZR]|C[AOT]|D[EC]|FL|GA|HI|I[DLNA]|K[SY]|LA|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|"
                      r"S[CD]|T[NX]|UT|V[TA]|W[AVIY])\b")
ABROAD = re.compile(r"canada|\buk\b|united kingdom|germany|france|\bindia\b|netherlands|ireland|israel|singapore|"
                    r"china|japan|poland|mexico|brazil|australia|spain|austria|switzerland|\bqc\b|\bon\b,", re.I)
LOCAL = re.compile(field.local_pattern(), re.I)


def _similar(title):
    import titles
    return titles.similar(title)


STATES = re.compile(r"\b(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|"
                    r"hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|"
                    r"michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|"
                    r"new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|"
                    r"south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|wisconsin|wyoming)\b", re.I)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "jarvis-watchlist/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def _epoch(day):
    try:
        return datetime.strptime(str(day)[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0


def _age_epoch(v, today):
    """"5d", "2mo", or a plain day like "Dec 7" (notify-careers, 2026-12-14)."""
    m = re.fullmatch(r"([A-Z][a-z]{2})[a-z]* (\d{1,2})", (v or "").strip())
    if m:
        for year in (today.year, today.year - 1):  # "Dec 30" read in January was last year
            try:
                d = datetime.strptime(f"{m[1]} {m[2]} {year}", "%b %d %Y").replace(tzinfo=timezone.utc)
            except ValueError:
                return 0
            if d.date() <= today:
                return d.timestamp()
    return _age_only(v, today)


def _age_only(age, today):
    """README 'Age' or 'Posted' cell ('5h', '3d', '1w', '2mo') -> epoch of the day it was posted."""
    m = re.match(r"\s*(\d+)\s*(h|d|w|mo)\b", age or "", re.I)
    if not m:
        return 0
    n, u = int(m.group(1)), m.group(2).lower()
    days = {"h": 0, "d": n, "w": 7 * n, "mo": 30 * n}[u]
    return datetime.combine(today, datetime.min.time(), timezone.utc).timestamp() - days * 86400


def _cell(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\*\*", " ", html.unescape(s or ""))).strip()


def normalize(kind, text, today):
    """Any list format -> Simplify-shaped rows (company_name, title, locations, url, date_posted, active, terms, ...)."""
    if kind == "simplify":
        return json.loads(text)
    if kind == "cyber":
        return [{"company_name": r.get("company", ""), "title": r.get("role", ""), "url": r.get("url", ""),
                 "locations": re.split(r";\s*", r.get("location", "")), "active": not r.get("closed"),
                 "date_posted": _epoch(r.get("date_added")), "terms": [] if r.get("type") == "intern" else ["job"],
                 "sponsorship": "U.S. Citizenship is Required" if r.get("clearance") else "Other",
                 "degrees": ["PhD"] if r.get("type") == "newgrad" else []}  # new grad needs a finished degree
                for r in json.loads(text)]
    if kind == "ojl":
        return [{"company_name": r.get("company", ""), "title": r.get("title", ""), "url": r.get("apply_url", ""),
                 "locations": [r.get("location") or ""] + (["Remote, USA"] if r.get("remote") else []),
                 "active": r.get("status") == "active" and r.get("country") == "US" and r.get("experience_level") not in ("mid", "senior", "staff", "lead"),
                 "date_posted": _epoch(r.get("posted_at") or r.get("first_seen")),
                 "terms": [] if "intern" in str(r.get("employment_type")) else ["job"], "sponsorship": "Other", "degrees": []}
                for r in json.loads(text).get("jobs") or []]
    if kind == "csv":
        import csv
        import io
        return [{"company_name": r.get("company", ""), "title": r.get("title", ""), "url": r.get("url", ""),
                 "locations": [r.get("location", "")] + (["Remote, USA"] if r.get("remote") == "yes" else []),
                 "active": True, "date_posted": _epoch(r.get("posted_at")),
                 "terms": [r["season"]] if r.get("season") not in (None, "", "Not stated") else [],
                 "sponsorship": "Other", "degrees": []} for r in csv.DictReader(io.StringIO(text))]
    rows, cols = [], None  # md: a README table
    for line in text.splitlines():
        if not line.startswith("|"):
            cols = None if not line.strip() else cols
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cols is None:
            cols = [_cell(c).lower() for c in cells]
            continue
        if set(line) <= set("|-: "):
            continue
        get_c = lambda *names: next((cells[i] for i, c in enumerate(cols) if c in names and i < len(cells)), "")  # noqa: E731
        links = re.findall(r'href="([^"]+)"|\]\((https?://[^)\s]+)\)', get_c("posting", "apply", "**apply**", "link"))
        url = next((a or b for a, b in links), "")
        co = _cell(get_c("company"))
        co = rows[-1]["company_name"] if co in ("↳", "") and rows else co  # "↳" repeats the company above
        rows.append({"company_name": co, "title": _cell(get_c("position", "role")),
                     "locations": re.split(r";\s*|</br>|<br>", _cell(get_c("location"))), "url": url,
                     "active": True, "date_posted": _age_epoch(_cell(get_c("age", "posted", "date posted")), today), "terms": [],
                     "sponsorship": "Other", "degrees": []})
    return rows


def clean_url(u):
    """Drop the list's tracking parameters and Ashby's '/application?embed=true' so the URL is the posting."""
    u = re.sub(r"[?&](utm_[a-z]+|ref)=[^&#]*", "", u or "")
    u = re.sub(r"/application(\?embed=true)?$", "", u)
    return u.replace("&", "?", 1) if "?" not in u and "&" in u else u


SHORT = re.compile(r"^https?://go\.vansh\.nyc/", re.I)
NO_EMPLOYER = re.compile(r"^https?://(zapply\.jobs|simplify\.jobs)/|^$", re.I)


def resolve(url):
    """A list short link -> the employer URL it redirects to (one request, the redirect is not followed).
    '' when it cannot be read, so the scout finds the employer page itself."""
    import shutil
    import subprocess
    if not SHORT.match(url or "") or not shutil.which("curl"):
        return url if not SHORT.match(url or "") else ""
    try:
        p = subprocess.run(["curl", "-s", "-o", "/dev/null", "--max-time", "15", "-A", "jarvis-watchlist/1.0",
                            "-w", "%{redirect_url}", url], capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = p.stdout.decode("utf-8", "replace").strip()
        return clean_url(out) if out.startswith("http") and not SHORT.match(out) else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def is_summer(row):
    """The lists are Summer 2027 lists. A row's own terms decide when it has them; without terms
    (vanshb03 has none, Simplify says "N/A") it is summer unless the title names another term."""
    terms = [str(t).lower() for t in row.get("terms") or [] if str(t).upper() != "N/A"]
    title = row.get("title", "").lower()
    if "summer" in title or any("summer" in t for t in terms):
        return True
    if terms or re.search(r"\b(fall|spring|winter|co-?op|year[- ]round|part[- ]time)\b", title):
        return False
    return True


def place(locs, summer):
    """-> (ok, location text, work_mode)."""
    locs = [str(x) for x in locs or []]
    us = [x for x in locs if not ABROAD.search(x) and (US_STATE.search(x) or STATES.search(x) or re.search(r"\b(usa|united states|us|remote)\b", x, re.I))]
    remote = [x for x in us if re.search(r"remote", x, re.I)]
    if remote:
        return True, "; ".join(us), "remote"
    near = [x for x in us if LOCAL.search(x)]
    if near:
        return True, "; ".join(near), ""
    if summer and us:  # on-site summer anywhere in the US counts (decision 2026-12-01)
        return True, "; ".join(us[:4]), ""
    return False, "; ".join(locs[:3]), ""


def candidates(rows, days, today, label="list"):
    out, stats = [], {"rows": len(rows), "fresh": 0, "title": 0, "place": 0, "degree": 0, "citizen": 0}
    cut = datetime.combine(today, datetime.min.time(), timezone.utc).timestamp() - days * 86400
    for r in rows:
        if not r.get("active") or r.get("is_visible") is False or (r.get("date_posted") or 0) < cut:
            continue
        stats["fresh"] += 1
        title = r.get("title", "")
        t = " " + re.sub(r"[^a-z0-9+]+", " ", title.lower()) + " "
        if (label not in CYBER_ONLY and not TITLE.search(title) and not _similar(title)) or js.wrong_level_or_field(t):
            continue
        stats["title"] += 1
        degs = {str(d).lower() for d in r.get("degrees") or []}
        if degs and not degs & {"bachelor's", "associate's", "high school"}:
            stats["degree"] += 1
            continue
        if "citizenship" in str(r.get("sponsorship", "")).lower():  # list label; dropped, not saved as a reject
            stats["citizen"] += 1
            continue
        ok, loc, mode = place(r.get("locations"), is_summer(r))
        if not ok:
            continue
        stats["place"] += 1
        url = clean_url(r.get("url"))
        emp = "" if NO_EMPLOYER.match(url) else url  # a tracker link is not the employer's page
        out.append({"company": r.get("company_name", ""), "role": title, "source": f"github:{label}", "url": url,
                    "employer_url": emp, "location": loc, "work_mode": mode,
                    "posted_date": datetime.fromtimestamp(r["date_posted"], timezone.utc).strftime("%Y-%m-%d"),
                    "term": "summer" if is_summer(r) else "", "_text": ""})
    return out, stats


def scan(days=7, fetch=get):
    today, cands, stats, errors = tracker.today(), [], {}, []
    for label, url, kind in LISTS:
        try:
            rows = normalize(kind, fetch(url), today)
        except Exception as e:  # one list down must not stop the run
            errors.append(f"{label}: {type(e).__name__}")
            continue
        got, st = candidates(rows, days, today, label)
        cands += got
        stats[label] = st
        time.sleep(0.5)
    seen, uniq = set(), []
    for c in cands:  # both lists carry many of the same postings
        k = (c["employer_url"] or c["company"] + "|" + c["role"]).lower()
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    for c in uniq:  # only the few that passed every filter cost a request
        if SHORT.match(c["employer_url"]):
            c["employer_url"] = resolve(c["employer_url"])
            c["url"] = c["employer_url"] or c["url"]
    kept, n_known, new_rej = js.screen(uniq)
    res = js.classify(tracker.load(), kept)
    return res["pass"], {"lists": stats, "unique": len(uniq), "known_reject": n_known, "new_reject": new_rej,
                         "dup": res["dup"], "stale": res["stale"], "errors": errors}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    hits, st = scan(a.days)
    if a.json:
        for c in hits:
            print(json.dumps(c))
        return 0
    for label, s in st["lists"].items():
        print(f"{label}: {s['rows']} rows, {s['fresh']} posted in {a.days} days, {s['title']} security/IT titles, "
              f"{s['place']} workable location, {s['degree']} grad-degree only, {s['citizen']} citizenship.")
    print(f"{st['unique']} unique, {len(hits)} new, {st['dup']} already tracked, {st['stale']} stale, "
          f"{st['known_reject'] + len(st['new_reject'])} dealbreakers.")
    if st["errors"]:
        print("List errors: " + ", ".join(st["errors"]))
    for c in hits:
        print(f"- {c['company']} | {c['role']} | {c['posted_date']} | {c['location'] or c['work_mode']} | {c['employer_url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
