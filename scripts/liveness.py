#!/usr/bin/env python3
"""Is the posting still open? Asks the employer's own job system, never a board. Added 2026-12-08
(idea from AIHawk's liveness.py and ai-job-search's /rank; written fresh for Jarvis).

  python scripts/liveness.py                 check open-pipeline rows (found, shortlisted, prepared)
  python scripts/liveness.py --mark          also update the tracker: closed -> skipped, open -> verified_date
  python scripts/liveness.py --url <url>     check one posting
  add --ghost to any of these                also show ghost-job and repost warning signs (advice only:
                                             it never changes the open/closed answer or the tracker)

Read only on the employer side: one public GET per posting (Greenhouse, Lever, Ashby, Workday,
Oracle Cloud). "closed" only on a clear sign (404/410, Workday error or canApply false, missing
from an Ashby board). Any error, timeout, block or other site is "unknown", never "closed".
Response bodies are untrusted data: only status codes and a few JSON keys are read. With --ghost the
posting text is also searched for fixed phrases, and only the matched words are printed.
"""
import html
import json
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

UA = "jarvis-watchlist/1.0"
TIMEOUT = 15
GAP = 2.0  # seconds between requests (Workday rate-limits with 429)
PIPELINE = {"found", "shortlisted", "prepared", "awaiting_approval"}


def plan(url):
    """-> (kind, api_url) or None when the site has no sure public sign."""
    u = urllib.parse.urlparse(url or "")
    host, path = u.netloc.lower(), u.path
    m = re.match(r"/([^/]+)/jobs/(\d+)", path)
    if host in ("job-boards.greenhouse.io", "boards.greenhouse.io") and m:
        return "greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}"
    m = re.match(r"/([^/]+)/([0-9a-f-]{36})", path)
    if host == "jobs.lever.co" and m:
        return "lever", f"https://api.lever.co/v0/postings/{m[1]}/{m[2]}"
    if host == "jobs.ashbyhq.com" and m:
        return "ashby:" + m[2], f"https://api.ashbyhq.com/posting-api/job-board/{m[1]}"
    m = re.match(r"^([^.]+)\.wd\d+\.myworkdayjobs\.com$", host)
    p = re.match(r"(?:/[a-z]{2}-[A-Z]{2})?/([^/]+)/(job/.+?)(?:/apply.*)?/?$", path)
    if m and p:
        return "workday", f"https://{host}/wday/cxs/{m[1]}/{p[1]}/{p[2]}"
    p = re.search(r"/hcmUI/CandidateExperience/[^/]+/sites/([^/]+)/(?:jobs/preview|job|requisitions/preview)/(\d+)", path)
    if host.endswith(".oraclecloud.com") and p:
        site = p[1] if re.match(r"CX(_\d+)?$", p[1]) else "CX"
        q = f'finder=ById;siteNumber={site},Id="{p[2]}"'
        return "oracle", (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
                          f"?onlyData=true&{urllib.parse.quote(q, safe='=;,')}")
    return None


def classify(kind, status, body):
    """One answer -> 'open', 'closed' or 'unknown'."""
    if status in (404, 410):
        return "closed" if kind in ("greenhouse", "lever", "workday") else "unknown"
    if status != 200:
        return "unknown"
    try:
        data = json.loads(body or "")
    except ValueError:
        return "unknown"
    if kind.startswith("ashby:"):
        ids = {j.get("id") for j in data.get("jobs", []) if isinstance(j, dict)}
        return "open" if kind.split(":", 1)[1] in ids else ("closed" if ids else "unknown")
    if kind == "workday":
        if data.get("errorCode"):
            return "closed"
        info = data.get("jobPostingInfo") or {}
        if info.get("canApply") is False:
            return "closed"
        return "open" if info else "unknown"
    if kind == "oracle":
        return "open" if data.get("items") else "unknown"  # an empty list may be a wrong site id
    if kind in ("greenhouse", "lever"):
        return "open" if data.get("id") or data.get("title") or data.get("text") else "unknown"
    return "unknown"


def fetch(url):
    """curl first: Workday answers 429 to Python's urllib on every first request but 200 to curl
    with the same headers (tested 2026-12-08). urllib is the fallback when curl is missing."""
    import shutil
    import subprocess
    if shutil.which("curl"):
        try:
            p = subprocess.run(["curl", "-s", "-L", "--max-time", str(TIMEOUT), "-A", UA, "-H", "Accept: application/json",
                                "-w", "\n%{http_code}", url], capture_output=True, timeout=TIMEOUT + 5,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            body, _, code = p.stdout.decode("utf-8", "replace").rpartition("\n")
            return (int(code) if code.strip().isdigit() else 0), body
        except (OSError, subprocess.SubprocessError):
            return 0, ""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # fixed https addresses  # nosec B310
            return r.status, r.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:  # timeout, DNS, TLS: not an answer
        return 0, ""


def check(url, get=fetch):
    p = plan(url)
    if not p:
        return "unknown", "no public check for this site"
    kind, api = p
    status, body = get(api)
    return classify(kind, status, body), f"{kind.split(':')[0]} HTTP {status or 'error'}"


def run(mark=False, get=fetch, pause=GAP):
    import tracker
    rows = [r for r in tracker.load() if r["status"] in PIPELINE]
    out, today = [], date.today().isoformat()
    for i, r in enumerate(rows):
        url = r.get("employer_url") or r.get("url")
        if i and plan(url):
            time.sleep(pause)
        verdict, why = check(url, get)
        out.append((r, verdict, why))
        if not mark:
            continue
        if verdict == "closed":
            note = f"posting closed on employer site ({today}). " + (r.get("notes") or "")
            tracker.main(["update", r["id"], "status=skipped", f"notes={note.strip()}",
                          "next_action=", "next_action_date="])
        elif verdict == "open":
            tracker.main(["update", r["id"], f"verified_date={today}"])
    return out


# Ghost jobs and reposts: advice for the user, never a verdict (2026-12-22).
REPOST_GAP = 14          # days between two dates before it counts as posted again
TEXT_CAP = 200_000       # characters of a posting that are searched
GHOST_BANDS = ((60, "high"), (30, "medium"), (0, "low"))  # one sign is medium, two are high
_FUTURE = r"(?:(?:potential|possible|anticipated|upcoming) )?future (?:job )?(?:openings|roles|positions|vacancies)"
# "pipeline", "evergreen" and "future openings" are ordinary words (CI/CD pipeline, a company called
# Evergreen, "we keep your resume for future openings"), so they count only in hiring phrasing.
POOL = [re.compile(p, re.I) for p in (
    r"\b(?:build|building|grow|growing|expand|expanding|create|creating) (?:a|an|our|the) (?:[\w-]{1,30} ){0,2}(?:talent|candidate) pool\b",
    r"\badded to (?:a|our|the) (?:talent|candidate) pool\b",
    r"\b(?:talent|candidate|applicant) pipeline\b")]
EVERGREEN = [re.compile(p, re.I) for p in (
    r"\bpipeline (?:requisition|req|posting)\b",
    r"\bpipeline (?:of (?:[\w-]{1,30} ){1,2})?for " + _FUTURE + r"\b",
    r"\bpipeline of future (?:candidates|hires|employees)\b",
    r"\bcontinuous(?:ly)? (?:recruitment|recruiting|hiring)\b",
    r"\balways (?:accepting|taking) (?:new )?(?:applications|resumes)\b",
    r"\b(?:posting|position|requisition|req|role|job|listing) (?:is )?(?:for|in anticipation of) " + _FUTURE + r"\b",
    r"\b(?:accepting|collecting|gathering|seeking|considering) (?:[\w-]{1,30} ){1,4}for " + _FUTURE + r"\b",
    r"\bevergreen (?:requisition|req|posting|position|role|job|opening|listing|recruitment|recruiting|hiring)\b",
    r"\b(?:posting|position|requisition|req|role|job|listing|opening) is (?:an )?evergreen\b(?! content)")]
IN_TITLE = [re.compile(p, re.I) for p in (
    r"(?:^|\() ?(?:pipeline|evergreen) ?(?=[-:|)])", r"\btalent (?:pool|pipeline|community)\b", r"\b" + _FUTURE + r"\b")]
# In a recruiter's own job, "build a talent pipeline" is the work, not a warning.
HR_TITLE = re.compile(r"\brecruit|\bsourcer\b|\btalent (?:acquisition|manage|partner|special|coordinat|sourc)|"
                      r"\bhuman resources\b|\bhr\b|\bpeople (?:operations|partner)", re.I)
NEGATED = re.compile(r"(?:\bnot|\bnever|n't|\bno)(?: an?| the| part of an?)? ?$", re.I)


def _clean(v):
    """One line of plain text: control characters become spaces, invisible ones are dropped."""
    t = "".join("" if unicodedata.category(c) == "Cf" else " " if unicodedata.category(c)[0] in "CZ" else c
                for c in str(v or "")[:TEXT_CAP])
    return " ".join(t.split())


def _day(v, now):
    """A real date up to today, else None. Junk and future dates say nothing about age."""
    try:
        d = date.fromisoformat(str(v or "").strip()[:10])
    except ValueError:
        return None
    return d if d <= now else None


def _phrases(role, text):
    """The posting's own words that say it is not one open seat, each once."""
    hr = HR_TITLE.search(role)
    found = []
    for src, pats in ((role, [] if hr else IN_TITLE), (text, EVERGREEN if hr else POOL + EVERGREEN)):
        for pat in pats:
            m = next((m for m in pat.finditer(src) if not NEGATED.search(src[max(0, m.start() - 20):m.start()])), None)
            q = m[0].strip(" (") if m else ""
            if q and q.lower() not in (f.lower() for f in found):
                found.append(q)
    return found


def _link(url):
    """The canonical link, or "" for none or a broken one."""
    import jobkey
    try:
        return jobkey.canon_url(str(url or ""))
    except ValueError:
        return ""


def _other_cohort(a, b):
    """Intern Summer 2026 and Intern Summer 2027 are two yearly programs, not a repost."""
    for pat in (r"\b20\d\d\b", r"\b(?:spring|summer|fall|autumn|winter)\b"):
        x, y = set(re.findall(pat, a.lower())), set(re.findall(pat, b.lower()))
        if x and y and not x & y:
            return True
    return False


def _reposts(row, history, now):
    """How many times this company + role came back 14 or more days later. The req id is left out on
    purpose: a repost usually gets a new one."""
    import jobkey

    def link(r):
        return _link(r.get("employer_url") or r.get("url"))

    def key(r):
        return jobkey.norm_company(_clean(r.get("company"))), jobkey.norm_title(_clean(r.get("role")))

    def is_self(r):
        if row.get("id") and r.get("id"):
            return row["id"] == r["id"]
        return bool(link(row)) and link(row) == link(r)

    def gap(a, b):  # posted with posted, found with found: a late find is not a repost
        for x, y in zip(a, b):
            if x and y:
                return abs((y - x).days)
        return abs(((b[0] or b[1]) - (a[0] or a[1])).days)

    mine = key(row)
    if not all(mine):
        return 0
    same = [r for r in history or [] if isinstance(r, dict) and key(r) == mine and not is_self(r)
            and not _other_cohort(_clean(row.get("role")), _clean(r.get("role")))]
    seen = {(_day(r.get("posted_date"), now), _day(r.get("date_found"), now)) for r in [row, *same]}
    seen = sorted((d for d in seen if any(d)), key=lambda d: (d[0] or d[1], d[1] or d[0]))
    count, last = 0, seen[0] if seen else None
    for d in seen[1:]:
        if gap(last, d) >= REPOST_GAP:
            count, last = count + 1, d
    return count


def ghost_signals(row, text="", history=None, today=None):
    """Signs that a posting is not a real open seat: old, evergreen wording, or posted again and again.
    row and history use tracker columns. Same input, same answer. Advice only."""
    import tracker
    now, row = today or tracker.today(), row if isinstance(row, dict) else {}
    role, flags = _clean(row.get("role")), []

    posted = _day(row.get("posted_date"), now)
    start = posted or _day(row.get("date_found"), now)  # found that day: at least this old
    age = (now - start).days if start else None
    limit = tracker.max_age({"role": role, "term": _clean(row.get("term"))})
    if age is not None and age > limit:
        flags.append({"rule": "stale", "points": 50 if age > 2 * limit else 35, "quote": "",
                      "why": f"{'posted' if posted else 'first seen'} {age} days ago (limit {limit})"})
    for i, q in enumerate(_phrases(role, _clean(text))):
        flags.append({"rule": "evergreen", "points": 35 if i == 0 else 10 if i == 1 else 0, "quote": q,
                      "why": "wording for a standing list of candidates, not one open seat"})
    n = _reposts(row, history, now)
    if n:
        flags.append({"rule": "repost", "points": (35, 50, 60)[min(n, 3) - 1], "quote": "",
                      "why": f"same company and role came back {n} time{'s' if n > 1 else ''}, {REPOST_GAP}+ days apart "
                             "(could also be a second opening)"})
    total = min(100, sum(f["points"] for f in flags))
    return {"ghost_score": total, "band": next(b for cut, b in GHOST_BANDS if total >= cut), "flags": flags,
            "age_days": age, "repost_count": n}


def ghost_lines(g):
    """The advisory as plain lines, shared with job_score.py."""
    age = "age unknown" if g["age_days"] is None else f"{g['age_days']} days old"
    lines = [f"Ghost/repost advisory: {g['ghost_score']}/100 {g['band'].upper()}, {age} (advice only)"]
    lines += [f"  {f['rule']}: " + (f'"{f["quote"]}": ' if f["quote"] else "") + f["why"] for f in g["flags"]]
    return lines if g["flags"] else lines + ["  no warning signs found"]


def read_history():
    """Tracker rows, strictly read-only: never creates or migrates the database. None yet -> []."""
    import tracker
    if not tracker.DB.is_file():
        return []
    try:
        with closing(sqlite3.connect(tracker.DB.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as c:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY seq")]
    except sqlite3.Error:
        return []


def posting_text(kind, body):
    """The description inside one answer from fetch(), without HTML. "" when there is none."""
    try:
        data = json.loads(body or "")
    except ValueError:
        return ""
    data = data if isinstance(data, dict) else {}
    if kind.startswith("ashby:"):
        jobs = data.get("jobs") if isinstance(data.get("jobs"), list) else []
        data = next((j for j in jobs if isinstance(j, dict) and j.get("id") == kind.split(":", 1)[1]), {})
    elif kind == "workday":
        data = data.get("jobPostingInfo")
    elif kind == "oracle":
        data = (data["items"] or [{}])[0] if isinstance(data.get("items"), list) else {}
    keys = ("content", "descriptionPlain", "additionalPlain", "jobDescription", "ExternalDescriptionStr")
    raw = " ".join(str(data.get(k) or "")[:TEXT_CAP] for k in keys) if isinstance(data, dict) else ""
    return html.unescape(re.sub(r"<[^<>]*>", " ", html.unescape(raw)))


def _ghost_for(url, row, bodies, history):
    p = plan(url)
    return ghost_signals(row, posting_text(p[0], bodies.get(p[1])) if p else "", history)


def main(argv):
    ghost, argv = "--ghost" in argv, [a for a in argv if a != "--ghost"]
    bodies = {}

    def keep(api):  # the same single GET, with the answer kept for the wording check
        status, bodies[api] = fetch(api)
        return status, bodies[api]

    get = keep if ghost else fetch
    if argv[:1] == ["--url"] and len(argv) > 1:
        v, why = check(argv[1], get)
        print(f"{v.upper()}: {why}")
        if ghost:
            history, want = read_history(), _link(argv[1])
            row = next((r for r in history if want and want in (_link(r.get("employer_url")), _link(r.get("url")))), {})
            print("\n".join(ghost_lines(_ghost_for(argv[1], row, bodies, history))))
            if not row:
                print("  not in the tracker, so only the wording was checked")
        return 0
    res = run(mark="--mark" in argv, get=get)
    history = read_history() if ghost else []
    for r, v, why in sorted(res, key=lambda x: ("closed", "unknown", "open").index(x[1])):
        print(f"{v.upper():7} {r['id']}  {r['company']} | {r['role']}  ({why})")
        if ghost:
            g = _ghost_for(r.get("employer_url") or r.get("url"), r, bodies, history)
            if g["flags"]:
                print("\n".join("        " + ln for ln in ghost_lines(g)))
    n = {k: sum(1 for _, v, _ in res if v == k) for k in ("open", "closed", "unknown")}
    print(f"{len(res)} checked: {n['open']} open, {n['closed']} closed, {n['unknown']} unknown"
          + ("" if "--mark" in argv else ". Add --mark to update the tracker."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
