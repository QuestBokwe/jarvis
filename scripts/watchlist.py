#!/usr/bin/env python3
"""Daily check of target employers' own job boards (data/watchlist.json). Added 2026-12-01.
Uses the public Greenhouse, Lever and Ashby job-board APIs: read only, no login, no scraping.
Seven more systems (Workable, SmartRecruiters, BambooHR and others) are read by ats_adapters.py.

  python scripts/watchlist.py                 new on-target jobs posted in the last 7 days
  python scripts/watchlist.py --days 2 --json one JSON candidate per line

Same pipeline as jobspy_scout: field filter (no senior titles), location (remote or
the user's area), dealbreaker text scan (saved to scout_rejects.json), then the tracker gate.
Every hit is the employer's own page, so it is ready to score. Posting text is untrusted data.
"""
import argparse
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ats_adapters  # noqa: E402
import jobspy_scout as js  # noqa: E402
import tracker  # noqa: E402
import field  # noqa: E402

FILE = ROOT / "data" / "watchlist.json"
LOCAL = re.compile(r"\bremote\b|\banywhere\b|" + field.local_pattern(), re.I)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "jarvis-watchlist/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:  # fixed https addresses  # nosec B310
        return json.load(r)


# Workday career sites (added 2026-12-07 for health systems). Their public JSON feed is the one the
# careers page itself loads. It rate-limits hard (429), so Workday calls run one at a time with a gap.
# urllib: 1.5s gap gave 43 min of 429 backoff, so 10s (2026-12-07). Through curl, 12 searches at a
# 1.5s gap all returned 200 (2026-12-08), so 2s; the 429 retries stay as the safety net.
WD_GAP = 2.0
WD_RETRY = (15, 30, 60)
WD_SEARCH = tuple(field.get("board_searches", ("security", "IT support", "information technology intern")))  # Workday search is fuzzy: "security" covers cyber, infosec, IAM
_wd_lock = threading.Lock()
_wd_last = [0.0]
WD_STATS = {"calls": 0, "429": 0, "skipped_over_cap": 0}
# Cost guard, Workday only: health systems list thousands of clinical jobs, and every detail page
# costs a rate-limited request (second live run: 151 requests, 99 got 429, 47 min). Only tech-sounding
# titles get a detail fetch, and at most WD_DETAIL_MAX per run. Skills still decide fit after that.
WD_TECH = field.regex("field_terms", r"\b(security|cyber\w*|it|information|identity|access|iam|analyst|data|network\w*|systems?|"
                     r"support|help ?desk|service desk|technolog\w*|engineer\w*|intern\w*|cloud|software|"
                     r"technician|desktop|compliance|privacy|risk|infrastructure|devops|developer|"
                     r"applications?|informatics|epic)\b", extra=("related_terms",))
WD_CLINICAL = field.regex("wrong_terms", r"\b(pharmacy|pharmacist|nurs\w*|surgical|sterile|patient|phlebotom\w*|radiolog\w*|"
                         r"ultrasound|mri|laboratory|lab|dental|respiratory|pathology|cardiac|imaging)\b")
WD_DETAIL_MAX = 150  # raised from 40 when the watchlist grew to 132 Workday employers (2026-12-08)


def wd_title_ok(title):
    """Workday cost guard: a tech-sounding title that is not clinical, physical security or senior."""
    import titles
    return (bool(WD_TECH.search(title)) or bool(titles.similar(title))) and not WD_CLINICAL.search(title) \
        and not js.wrong_level_or_field(title.lower())


def http(url, body=None):
    """-> (status, text). curl first: Workday answers 429 to Python's urllib but 200 to curl with the
    same headers (tested 2026-12-08, see liveness.py). urllib is the fallback when curl is missing.
    The body is our own JSON, sent on stdin."""
    import shutil
    import subprocess
    headers = {"User-Agent": "jarvis-watchlist/1.0", "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    data = json.dumps(body).encode() if body is not None else None
    if shutil.which("curl"):
        cmd = ["curl", "-s", "-L", "--max-time", "20", "-w", "\n%{http_code}"]
        for k, v in headers.items():
            cmd += ["-H", f"{k}: {v}"]
        if data is not None:
            cmd += ["--data-binary", "@-"]
        p = subprocess.run(cmd + [url], input=data, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text, _, code = p.stdout.decode("utf-8", "replace").rpartition("\n")
        return (int(code) if code.strip().isdigit() else 0), text
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=20) as r:  # fixed https addresses  # nosec B310
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def wd_call(url, body=None, sleep=time.sleep, send=None):
    """One Workday request: serialized, spaced WD_GAP apart, retried on 429."""
    send = send or http
    for wait in (0,) + WD_RETRY:
        with _wd_lock:
            if wait:
                sleep(wait)
            gap = WD_GAP - (time.time() - _wd_last[0])
            if gap > 0:
                sleep(gap)
            try:
                WD_STATS["calls"] += 1
                code, text = send(url, body)
            finally:
                _wd_last[0] = time.time()
        if code == 200:
            return json.loads(text)
        if code != 429:
            raise RuntimeError(f"Workday HTTP {code}")
        WD_STATS["429"] += 1
    raise RuntimeError("Workday 429 after retries")


def wd_posted(text, today):
    """'Posted Today' / 'Posted Yesterday' / 'Posted 3 Days Ago' -> YYYY-MM-DD. '30+ Days' -> '' (stale)."""
    t = (text or "").lower()
    if "30+" in t:
        return ""
    if "today" in t:
        n = 0
    elif "yesterday" in t:
        n = 1
    else:
        m = re.search(r"(\d+)\s+days?", t)
        if not m:
            return ""
        n = int(m.group(1))
    return (today - timedelta(days=n)).isoformat()


def _date(v):
    """ISO string or epoch ms -> YYYY-MM-DD."""
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, timezone.utc).strftime("%Y-%m-%d")
    return str(v)[:10]


def _plain(h):
    return re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(h or "")))


def ashby_remote(j):
    """Ashby marks some office jobs isRemote (Semgrep: "San Francisco office 5 days/week", 2026-12-14).
    Its workplaceType is the better word when it is given."""
    return j["workplaceType"] == "Remote" if j.get("workplaceType") else bool(j.get("isRemote"))


def fetch(emp, words):
    """-> list of candidates for one employer. No title filter here (titles do not matter);
    only senior titles are skipped. Skills are checked in scan() once the text is in hand."""
    co, slug, ats = emp["company"], emp.get("slug", ""), emp["ats"]
    out = []
    if ats == "workday":
        host, tenant, site = emp["host"], emp["tenant"], emp["site"]
        base = f"https://{host}/wday/cxs/{tenant}/{site}"
        today, seen = tracker.today(), set()
        for term in emp.get("search") or WD_SEARCH:
            page = wd_call(f"{base}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": term})
            for j in page.get("jobPostings") or []:
                path, title = j.get("externalPath", ""), j.get("title", "")
                if not path or path in seen or not wd_title_ok(title):
                    continue
                seen.add(path)
                loc = j.get("locationsText", "")
                out.append({"company": co, "role": title, "source": "watchlist",
                            "url": f"https://{host}/{site}{path}", "employer_url": f"https://{host}/{site}{path}",
                            "location": loc, "posted_date": wd_posted(j.get("postedOn"), today),
                            "work_mode": "remote" if re.search(r"remote", loc, re.I) else "",
                            "_multi": bool(re.match(r"^\d+ locations$", loc.strip(), re.I)),
                            "_wd_detail": f"{base}{path}"})
    elif ats == "greenhouse":
        for j in get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs").get("jobs", []):
            if js.SENIOR.search(" " + j.get("title", "").lower() + " "):
                continue
            loc = (j.get("location") or {}).get("name", "")
            out.append({"company": co, "role": j["title"], "source": "watchlist", "url": j["absolute_url"],
                        "employer_url": j["absolute_url"], "location": loc,
                        "posted_date": _date(j.get("first_published") or j.get("updated_at")),
                        "work_mode": "remote" if re.search(r"remote", loc, re.I) else "",
                        "_detail": f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{j['id']}"})
    elif ats == "lever":
        for j in get(f"https://api.lever.co/v0/postings/{slug}?mode=json"):
            if js.SENIOR.search(" " + j.get("text", "").lower() + " "):
                continue
            cat = j.get("categories") or {}
            loc = cat.get("location", "") or ", ".join(cat.get("allLocations") or [])
            text = j.get("descriptionPlain", "") + " " + " ".join(
                " ".join(x.get("text", "") + " " + _plain(x.get("content", "")) for x in j.get("lists") or []).split())
            out.append({"company": co, "role": j["text"], "source": "watchlist", "url": j["hostedUrl"],
                        "employer_url": j["hostedUrl"], "location": loc, "posted_date": _date(j.get("createdAt")),
                        "work_mode": "remote" if j.get("workplaceType") == "remote" else "", "_text": text})
    elif ats == "ashby":
        for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").get("jobs", []):
            if js.SENIOR.search(" " + j.get("title", "").lower() + " ") or j.get("isListed") is False:
                continue
            out.append({"company": co, "role": j["title"], "source": "watchlist", "url": j["jobUrl"],
                        "employer_url": j["jobUrl"], "location": j.get("location", ""),
                        "posted_date": _date(j.get("publishedAt")),
                        "work_mode": "remote" if ashby_remote(j) else "", "_text": j.get("descriptionPlain", "")})
    elif ats in ats_adapters.ADAPTERS:  # Workable, SmartRecruiters, BambooHR, Recruitee, Rippling, Pinpoint, Breezy
        out = ats_adapters.fetch(emp, get, page_date=page_date, likely=wd_title_ok,
                                 skip=lambda title: bool(js.SENIOR.search(" " + title.lower() + " ")))
    elif ats == "ukg":  # UKG / UltiPro (added 2026-12-08): the JSON search the job board page itself calls
        host, base = emp.get("host", "recruiting.ultipro.com"), f"{emp['tenant']}/JobBoard/{emp['board']}"
        body = {"opportunitySearch": {"Top": 100, "Skip": 0, "QueryString": "", "Filters": [],
                                      "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}]},
                "matchCriteria": {"PreferredJobs": [], "Educations": [], "LicenseAndCertifications": [], "Skills": [],
                                  "hasNoLicenses": False, "SkippedSkills": []}}
        code, text = http(f"https://{host}/{base}/JobBoardView/LoadSearchResults", body)
        if code != 200:
            raise RuntimeError(f"UKG HTTP {code}")
        for j in json.loads(text).get("opportunities") or []:
            if js.SENIOR.search(" " + j.get("Title", "").lower() + " "):
                continue
            locs = j.get("Locations") or []
            where = "; ".join(", ".join(x for x in ((l.get("Address") or {}).get("City"),
                                                    ((l.get("Address") or {}).get("State") or {}).get("Code")) if x)
                              or (l.get("LocalizedDescription") or "") for l in locs)
            url = f"https://{host}/{base}/OpportunityDetail?opportunityId={j['Id']}"
            out.append({"company": co, "role": j.get("Title", ""), "source": "watchlist", "url": url, "employer_url": url,
                        "location": where, "posted_date": _date(j.get("PostedDate")),
                        "work_mode": "remote" if re.search(r"remote", json.dumps(locs), re.I) else "",
                        "_text": j.get("BriefDescription", ""), "_ukg_detail": url})
    elif ats == "oracle":  # Oracle Cloud (added 2026-12-14): the public list the careers page itself loads
        host, site, seen = emp["host"], emp["site"], set()
        for term in emp.get("search") or ORACLE_SEARCH:
            q = urllib.parse.quote(f"findReqs;siteNumber={site},keyword={term},limit=25,sortBy=POSTING_DATES_DESC", safe="=;,")
            code, text = http(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
                              f"?onlyData=true&expand=requisitionList&finder={q}")
            if code != 200:
                raise RuntimeError(f"Oracle HTTP {code}")
            for it in json.loads(text).get("items") or []:
                for j in it.get("requisitionList") or []:
                    i, title = str(j.get("Id") or ""), j.get("Title") or ""
                    if not i or i in seen or js.SENIOR.search(" " + title.lower() + " "):
                        continue
                    seen.add(i)
                    url = f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{i}"
                    loc = j.get("PrimaryLocation") or ""
                    out.append({"company": co, "role": title, "source": "watchlist", "url": url, "employer_url": url,
                                "location": loc, "posted_date": _date(j.get("PostedDate")),
                                "work_mode": "remote" if re.search(r"remote", f"{j.get('WorkplaceType')} {loc}", re.I) else "",
                                "_text": _plain(j.get("ShortDescriptionStr") or ""), "_oracle_detail": (host, site, i)})
    elif ats == "icims":  # iCIMS (added 2026-12-08): search pages list job ids, each job page has JobPosting data
        host, ids = emp["host"], []
        for pr in range(ICIMS_PAGES):
            code, text = http(f"https://{host}/jobs/search?ss=1&in_iframe=1&pr={pr}")
            if code != 200 and not pr:  # an error is not "no jobs": 39 boards failed for 3 days unnoticed (2026-12-19)
                raise RuntimeError(f"iCIMS HTTP {code}")
            new = [int(i) for i in re.findall(r"icims\.com/jobs/(\d+)/", text) if int(i) not in ids]
            if code != 200 or not new:
                break
            ids += list(dict.fromkeys(new))
        for i in sorted(set(ids), reverse=True)[:ICIMS_MAX]:  # higher id = newer posting
            c = icims_job(co, host, i)
            if c and not js.SENIOR.search(" " + c["role"].lower() + " "):
                out.append(c)
    return out


ORACLE_SEARCH = tuple(field.get("board_searches", ("security", "information technology intern", "IT support")))


def oracle_detail(host, site, job_id):
    """The full text of one Oracle posting, or ''."""
    code, text = http(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
                      f"&finder=ById;Id=%22{job_id}%22,siteNumber={site}")
    items = (json.loads(text).get("items") or []) if code == 200 else []
    return _plain(" ".join(items[0].get(k) or "" for k in ("ExternalDescriptionStr", "ExternalQualificationsStr",
                                                           "ExternalResponsibilitiesStr"))) if items else ""


ICIMS_PAGES, ICIMS_MAX = 10, 30  # search pages read, newest job pages opened per employer per run


def ld_posting(page):
    """The schema.org JobPosting JSON-LD block of a job page, or {}."""
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            d = json.loads(m.group(1).strip())
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                return x
    return {}


def page_date(url):
    """The posting date in a job page's JobPosting data, or '' when it has none. Used for feeds that list no dates."""
    code, page = http(url)
    if code != 200:
        raise RuntimeError(f"job page HTTP {code}")
    return ld_posting(page).get("datePosted") or ""


def icims_job(co, host, job_id):
    url = f"https://{host}/jobs/{job_id}/job"
    code, page = http(url + "?in_iframe=1")
    p = ld_posting(page) if code == 200 else {}
    if not p:
        return None
    locs = p.get("jobLocation") or []
    locs = locs if isinstance(locs, list) else [locs]
    where = "; ".join(", ".join(x for x in ((l.get("address") or {}).get("addressLocality"),
                                            (l.get("address") or {}).get("addressRegion")) if x) for l in locs)
    return {"company": co, "role": html.unescape(p.get("title", "")), "source": "watchlist", "url": url,
            "employer_url": url, "location": where, "posted_date": _date(p.get("datePosted")),
            "work_mode": "remote" if p.get("jobLocationType") == "TELECOMMUTE" else "",
            "_text": _plain(p.get("description", ""))}


def ukg_detail(page):
    """Full description from a UKG OpportunityDetail page ('' when it cannot be found)."""
    m = re.search(r'"Description":"((?:[^"\\]|\\.)*)"', page)
    try:
        return _plain(json.loads('"' + m.group(1) + '"')) if m else ""
    except ValueError:
        return ""


def wd_detail(c, info):
    """Fill a Workday candidate from its jobPostingInfo: exact posted date, full text, every location."""
    c["_text"] = _plain(info.get("jobDescription", ""))
    if info.get("startDate"):
        c["posted_date"] = str(info["startDate"])[:10]
    locs = [info.get("location", "")] + list(info.get("additionalLocations") or [])
    c["location"] = "; ".join(x for x in locs if x) or c.get("location", "")
    if re.search(r"remote", (info.get("remoteType") or "") + " " + c["location"], re.I):
        c["work_mode"] = "remote"
    if info.get("externalUrl"):
        c["url"] = c["employer_url"] = info["externalUrl"]
    c["_multi"] = False
    return c


US = re.compile(r"united states|\bus\b|\busa\b|\bu\.s\.|americas|north america|anywhere|" + field.local_pattern() + r"|\b[A-Z]{2}\b", re.I)
ABROAD = re.compile(r"buenos aires|eindhoven|amsterdam|canada|united kingdom|\buk\b|ireland|israel|poland|singapore|\bindia\b|germany|netherlands|"
                    r"australia|japan|brazil|mexico|france|spain|portugal|emea|apac|london|toronto|dublin|berlin"
                    r"|china|\bprc\b|shanghai|beijing|shenzhen|taiwan|taipei|korea|seoul|hong kong|vietnam|philippines|"
                    r"malaysia|costa rica|argentina|colombia|chile|romania|czech|hungary|italy|sweden|switzerland|belgium|"
                    r"denmark|norway|finland|austria|egypt|south africa|uae|dubai|saudi|turkey|new zealand|"  # China etc. added 2026-12-08
                    r"\b(pakistan|karachi|lahore|islamabad|peru|lima|nigeria|lagos|kenya|nairobi|ghana|ethiopia|uganda|rwanda|tanzania|"
                    r"morocco|tunisia|bangladesh|dhaka|sri lanka|nepal|indonesia|jakarta|thailand|bangkok|cambodia|manila|"
                    r"bangalore|bengaluru|hyderabad|mumbai|new delhi|chennai|pune|ukraine|kyiv|greece|serbia|bulgaria|croatia|lithuania|latvia|"
                    r"estonia|slovakia|slovenia|iceland|luxembourg|malta|cyprus|armenia|kazakhstan|qatar|kuwait|bahrain|oman|iraq|"
                    r"united arab emirates|ecuador|uruguay|venezuela|bolivia|paraguay|guatemala|honduras|el salvador|nicaragua|"
                    r"dominican republic|jamaica|latam)\b", re.I)  # 2026-12-22: remote jobs in Pakistan passed
US_WORD = re.compile(r"united states|\bus\b|\busa\b|americas|north america", re.I)
_CODES = set(field.STATE_ABBR.values())
US_NAME = re.compile(r"\b(" + "|".join(field.STATE_ABBR) + r")\b", re.I)
# A country code that is also a state code proves nothing next to its own country: "Berlin, DE", "Bangalore, IN".
OWN_CODE = {"DE": r"germany|berlin", "IN": r"\bindia\b|bangalore|bengaluru|hyderabad|mumbai|delhi|chennai|pune", "CA": r"canada|toronto",
            "IL": r"israel", "CO": r"colombia", "AR": r"argentina|buenos aires", "ID": r"indonesia|jakarta", "MA": r"morocco",
            "TN": r"tunisia", "MT": r"malta"}


def abroad(loc):
    """Outside the US. A foreign-sounding town with its state is in the US: Dublin, OH and Albuquerque, New Mexico."""
    loc = loc or ""
    if not ABROAD.search(loc) or US_WORD.search(loc) or US_NAME.search(loc):
        return False
    return not any(c in _CODES and not re.search(OWN_CODE.get(c, r"(?!x)x"), loc, re.I)
                   for c in re.findall(r",\s*([A-Z]{2})\b", loc))


def local_ok(c):
    """Remote in the US, or in the user's area. Remote abroad is not workable. An internship that is not
    fall, spring or co-op may be on site anywhere in the US (summer rule, decision 2026-12-01); the scout
    checks the term on the employer page and rejects fall/spring on-site roles in step 3."""
    if c.get("_multi"):  # Workday "12 Locations": unknown until the detail page is read
        return True
    loc = re.sub(r"\bUNAVAILABLE\b,?\s*", "", c.get("location", "")).strip(" ,;")  # iCIMS placeholder
    c["location"] = loc
    if abroad(loc):
        return False
    if c["work_mode"] == "remote" or LOCAL.search(loc):
        return True
    role = c.get("role", "").lower()
    # On-site only for security/IT internship titles: supply-chain and test interns passed on skills alone (2026-12-08).
    return (bool(re.search(r"\bintern(ship)?\b|\bsummer\b", role)) and bool(ONSITE_FIELD.search(role))
            and not re.search(r"\b(fall|spring|winter|co-?op)\b", role))


ONSITE_FIELD = field.regex("field_terms", r"\b(security|cyber\w*|soc|iam|identity|grc|it|information technology|help ?desk|service desk|"
                          r"desktop|technical support|network\w*|systems? admin\w*|infrastructure|cloud)\b")


CACHE = ROOT / "data" / "workday_hits.json"


def load_cache(today, days):
    """Workday hits saved by the separate --workday run, if it ran today or yesterday."""
    try:
        c = json.loads(CACHE.read_text(encoding="utf-8"))
        age = (today - datetime.strptime(c["date"], "%Y-%m-%d").date()).days
    except Exception:
        return None, []
    if age > 1:
        return c["date"], []
    hits = [h for h in c.get("hits", []) if h.get("posted_date")
            and (today - datetime.strptime(h["posted_date"], "%Y-%m-%d").date()).days <= days]
    return c["date"], hits


def partial_file():
    """Workday boards read so far today. The read takes an hour with 200+ boards, and one cut off after 51 minutes
    lost everything (2026-12-19), so each board is saved as it finishes. Deleted when the run completes."""
    return CACHE.with_name("workday_partial.json")


def board_key(e):
    return "|".join([e["host"], e["tenant"], e["site"], *(e.get("search") or WD_SEARCH)])


def load_partial(today):
    """Boards a cut-off run finished today -> {board key: candidates}."""
    try:
        p = json.loads(partial_file().read_text(encoding="utf-8"))
        return dict(p["boards"]) if p["date"] == today.isoformat() else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def save_partial(today, boards):
    try:
        f = partial_file()
        tmp = f.with_suffix(".tmp")  # written whole, then swapped in: being stopped midway can't damage the file
        tmp.write_text(json.dumps({"date": today.isoformat(), "boards": boards}), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:  # worst case these boards are read again
        pass


def scan(days=7, words=None, workday=False):
    """Watchlist employers -> (pass list, stats dict). Workday boards are slow (Workday rate-limits this
    connection: one request at a time, about an hour for 220 boards), so they run only with workday=True and save their hits
    to CACHE; the normal run checks the other boards and adds the cached Workday hits."""
    profile = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    words = words or js.field_words(profile.get("target_roles", []) + profile.get("target_jobs", []))
    emps = [e for e in json.loads(FILE.read_text(encoding="utf-8"))["employers"] if (e["ats"] == "workday") == workday]
    cands, errors, health = [], [], []
    import source_health
    today = tracker.today()
    done, save_lock = load_partial(today) if workday else {}, threading.Lock()
    resumed = sum(board_key(e) in done for e in emps) if workday else 0

    def one(e):
        if workday and board_key(e) in done:
            return done[board_key(e)]
        log = {"source": f"board:{e['ats']}", "name": e["company"], "count": 0, "error": ""}
        health.append(log)
        try:
            got = fetch(e, words)
            log["count"] = len(got)
            if workday:
                with save_lock:
                    done[board_key(e)] = got
                    save_partial(today, done)
            return got
        except Exception as ex:  # one dead board must not stop the run
            log["error"] = source_health.why(ex)
            errors.append(f"{e['company']}: {log['error']}")
            return []

    with ThreadPoolExecutor(8) as ex:
        for got in ex.map(one, emps):
            cands += got
    source_health.record(health)
    fresh = [c for c in cands if c["posted_date"] and (today - datetime.strptime(c["posted_date"], "%Y-%m-%d").date()).days <= days]
    near = [c for c in fresh if local_ok(c)]
    def detail(c):  # Greenhouse and Workday text only for fresh, workable-location jobs
        if c.get("_detail"):
            try:
                c["_text"] = _plain(get(c["_detail"]).get("content", ""))
            except Exception:
                c["_text"] = ""
        if c.get("_ukg_detail"):
            code, page = http(c.pop("_ukg_detail"))
            c["_text"] = (ukg_detail(page) if code == 200 else "") or c.get("_text", "")
        if c.get("_oracle_detail"):
            try:
                c["_text"] = oracle_detail(*c.pop("_oracle_detail")) or c.get("_text", "")
            except Exception:
                c["_text"] = c.get("_text", "")
        if c.get("_sr_detail"):
            try:
                secs = (get(c.pop("_sr_detail")).get("jobAd") or {}).get("sections") or {}
                c["_text"] = " ".join(_plain((v or {}).get("text", "")) for v in secs.values())
            except Exception:
                c["_text"] = ""
        if c.get("_wd_detail"):
            try:
                wd_detail(c, wd_call(c["_wd_detail"]).get("jobPostingInfo") or {})
            except Exception:
                c["_text"] = c.get("_text", "")
        c.pop("_detail", None)
        c.pop("_wd_detail", None)

    wd = [c for c in near if c.get("_wd_detail")]
    for c in wd[WD_DETAIL_MAX:]:  # over the cap: no text, so dropped below unless its location is known
        c.pop("_wd_detail")
        WD_STATS["skipped_over_cap"] += 1
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(detail, near))
    near = [c for c in near if not c.pop("_multi", False) and local_ok(c)]  # Workday locations now known
    skills = js.resume_terms((ROOT / "data" / "master_resume.md").read_text(encoding="utf-8"))
    fits = [c for c in near if js.fit(c["role"], c.get("_text", ""), skills, words)]
    kept, n_known, new_rej = js.screen(fits)
    kept, n_over = js.drop_over_level(kept)
    cache_date, cached = (None, []) if workday else load_cache(today, days)
    res = js.classify(tracker.load(), kept + cached)
    if workday:
        CACHE.write_text(json.dumps({"date": today.isoformat(), "days": days, "hits": res["pass"]}, indent=1),
                         encoding="utf-8")
        partial_file().unlink(missing_ok=True)
    stats = {"employers": len(emps), "all": len(cands), "fresh": len(fresh), "near": len(near), "fit": len(fits),
             "known_reject": n_known, "new_reject": new_rej, "over_level": n_over, "dup": res["dup"], "stale": res["stale"], "errors": errors,
             "workday": dict(WD_STATS), "resumed": resumed, "cache_date": cache_date, "cached": len(cached)}
    return res["pass"], stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--workday", action="store_true", help="only the Workday boards (slow); saves data/workday_hits.json")
    a = ap.parse_args(argv)
    hits, st = scan(a.days, workday=a.workday)
    if a.json:
        for c in hits:
            print(json.dumps(c))
        return 0
    print(f"Watchlist: {st['employers']} employers, {st['all']} non-senior jobs, {st['fresh']} posted in "
          f"{a.days} days, {st['near']} remote US or nearby, {st['fit']} fit your skills, {len(hits)} new. "
          f"{st['dup']} already tracked, {st['known_reject'] + len(st['new_reject'])} dealbreakers, "
          f"{st['over_level']} over level (2+ years).")
    if st["resumed"]:
        print(f"{st['resumed']} of {st['employers']} boards were already read today by a scan that was cut off.")
    for c in st["new_reject"]:
        print(f"REJECTED: {c['company']} | {c['role']}: {c['reason']}")
    if st["workday"]["calls"]:
        print(f"Workday: {st['workday']['calls']} requests, {st['workday']['429']} rate-limited, "
              f"{st['workday']['skipped_over_cap']} detail pages skipped over the cap of {WD_DETAIL_MAX}.")
    if not a.workday:
        print(f"Workday boards: {st['cached']} hits from the {st['cache_date']} run." if st["cache_date"] else
              "Workday boards: not run yet (python scripts/watchlist.py --workday, up to an hour or more).")
    if st["errors"]:
        print("Board errors: " + ", ".join(st["errors"]))
    for c in hits:
        print(f"- {c['company']} | {c['role']} | {c['posted_date']} | {c['location'] or c['work_mode']} | {c['employer_url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
