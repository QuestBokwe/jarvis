#!/usr/bin/env python3
"""Is the posting still open? Asks the employer's own job system, never a board. Added 2026-12-08
(idea from AIHawk's liveness.py and ai-job-search's /rank; written fresh for Jarvis).

  python scripts/liveness.py                 check open-pipeline rows (found, shortlisted, prepared)
  python scripts/liveness.py --mark          also update the tracker: closed -> skipped, open -> verified_date
  python scripts/liveness.py --url <url>     check one posting

Read only on the employer side: one public GET per posting (Greenhouse, Lever, Ashby, Workday,
Oracle Cloud). "closed" only on a clear sign (404/410, Workday error or canApply false, missing
from an Ashby board). Any error, timeout, block or other site is "unknown", never "closed".
Response bodies are untrusted data: only status codes and a few JSON keys are read.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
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


def main(argv):
    if argv[:1] == ["--url"] and len(argv) > 1:
        v, why = check(argv[1])
        print(f"{v.upper()}: {why}")
        return 0
    res = run(mark="--mark" in argv)
    for r, v, why in sorted(res, key=lambda x: ("closed", "unknown", "open").index(x[1])):
        print(f"{v.upper():7} {r['id']}  {r['company']} | {r['role']}  ({why})")
    n = {k: sum(1 for _, v, _ in res if v == k) for k in ("open", "closed", "unknown")}
    print(f"{len(res)} checked: {n['open']} open, {n['closed']} closed, {n['unknown']} unknown"
          + ("" if "--mark" in argv else ". Add --mark to update the tracker."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
