#!/usr/bin/env python3
"""Bulk scoring of list leads (added 2026-12-08 for the 436-row GitHub backfill).

For each candidate: read the posting from the employer's own job board (ATS JSON feed or the page's
JobPosting JSON-LD), check dealbreakers on that text, copy the requirement lines AS WRITTEN into
required / preferred, and score with job_score.score(). Nothing is paraphrased: the facts are the
posting's own lines, so the score is the same every run. List and board copy is never used for facts.

  python scripts/posting_facts.py --text <url>      one posting as plain text, for reading
  python scripts/posting_facts.py <candidates.jsonl> [--out results.jsonl] [--cache pages.json]
"""
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import job_score  # noqa: E402
import jobspy_scout as js  # noqa: E402
import rejects  # noqa: E402
import watchlist as wl  # noqa: E402
import field  # noqa: E402

CLOSED = re.compile(r"no longer (accepting|available|open|active)|position has been filled|job (is )?not found|"
                    r"this job (has|is) (expired|closed)|posting has (closed|expired)", re.I)
PREF_H = re.compile(r"\b(preferred|nice[- ]to[- ]haves?|bonus|desired|pluses|a plus|additional qualifications|"
                    r"it would be great|stand out|even better|ideal candidate)\b", re.I)
REQ_H = re.compile(r"\b(required|requirements|minimum|basic qualifications|qualifications|what you(.?ll)? (need|bring)|"
                   r"who you are|you have|you bring|must[- ]haves?|skills|looking for|about you|eligibility|"
                   r"what we(.?re)? seeking|experience|toolkit|you(.?ll)? need|you should have|background|"
                   r"knowledge|who should apply|what it takes|minimum requirements)\b", re.I)
OTHER_H = re.compile(r"\b(responsibilit\w*|what you(.?ll)? (do|work on|learn|gain)|duties|about (us|the|our)|benefits|"
                     r"perks|compensation|pay|salary|who we are|overview|why (join|work)|equal (employment )?opportunity|"
                     r"eeo|schedule|the role|your role|day[- ]to[- ]day|job description|our team|program details|"
                     r"internship details|what we offer|location|accommodation|diversity)\b", re.I)
# Graduation window dealbreaker: The user graduates May 2028 (profile.json). A posting that wants a 2026 or
# 2027 graduate, with no 2028 in the same sentence, is a reject.
GRAD = re.compile(r"[^.\n]*\bgraduat\w*[^.\n]*", re.I)
GRAD_ONLY = re.compile(r"\b(master'?s|ms|m\.s\.|phd|ph\.d\.?|doctoral|mba)\b[^.\n]{0,40}\b(students?|candidates?|program)\b"
                       r"(?![^.\n]*\b(bachelor|undergrad|b\.s|bs)\b)", re.I)
# "Currently pursuing a graduate degree in Computer Science" (Robinhood, 2026-12-13, scored 90).
# "undergraduate or graduate degree" and "graduate or undergraduate" stay open to the user.
GRAD_DEGREE = re.compile(r"\b(pursuing|enrolled in|working toward|studying for)\s+(a|an|your)?\s*(graduate|master'?s|ph\.?d\.?|doctoral|mba)"
                         r"('?s)?\s+(degree|program|studies)\b", re.I)
STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
          "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
          "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
          "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
          "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
          "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
          "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
          "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
          "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WI": "Wisconsin", "WY": "Wyoming"}
# A sentence that ties the remote job to a place: "Remote within Wisconsin", "must reside in TX".
TIED = re.compile(r"(?i:\bremote\s+(?:(?:only|role|position)\s+)?(?:with)?in\b|\bremote\s*(?:\(|-\s)"
                  r"|\bmust\s+(?:currently\s+)?(?:reside|live|be\s+(?:located|based|a\s+resident))\b"
                  r"|\b(?:required|need)\s+to\s+(?:reside|live|be\s+(?:located|based))\b"
                  r"|\bonly\s+(?:open|available|hiring|considering)\b[^.]{0,40}\b(?:in|of|from)\b|\bresidents\s+of\b)")
# Case matters ("OR" is Oregon, "or" is not), and a two-letter code counts only in a list or after "in":
# "government ID and ID-enabled services" is not Idaho.
STATE_WORD = re.compile(rf"\b({'|'.join(STATES.values())})\b|(?:(?<=[,(/] )|(?<=[,(/])|(?<=- )|(?<=: )|(?<=in )|(?<=of )|(?<=or )|(?<=and ))"
                        rf"({'|'.join(STATES)})\b(?=\s*(?:[,;.)/]|$|or\b|and\b))")
WHOLE_US = re.compile(field.home_pattern() + r"|anywhere|nationwide|united states\b(?! of\b)|\bany (u\.?s\.? )?state|\bcontinental\b|"
                      r"\ball (50 )?states", re.I)
INTERN = re.compile(r"\b(intern(ship)?s?|co-?op|summer (associate|analyst|program))\b", re.I)
# Canadian places the shared ABROAD list misses (DotDash Meredith "Edmonton, AB", 2026-12-08).
CANADA = re.compile(r"\b(AB|BC|ON|QC|NS|MB|SK|Alberta|Ontario|British Columbia|Quebec|Edmonton|Calgary|Vancouver|"
                    r"Montreal|Ottawa|Winnipeg|Waterloo)\b")
# The posting text beats the ATS "remote" flag (AT&T said "onsite ... five days per week", 2026-12-10).
ONSITE = re.compile(r"\b(full[- ]time )?on[- ]?site (role|position|internship)\b|\b(five|5) days\s?(a|per|/)\s?week\b|"
                    r"\bnot (a )?remote\b|\bno remote\b|\bin[- ]office (role|position)\b", re.I)
PAY = re.compile(r"\$\s?\d{2,3}(?:[.,]\d+)?\s*(?:k\b|/\s*h(ou)?r|per hour|an hour|hourly|-|–|to)", re.I)


def lines(doc):
    """HTML or plain text -> list of clean lines, structure kept."""
    t = html.unescape(html.unescape(doc or ""))
    t = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div|/ul|/tr|li|p|h\d)\b[^>]*>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    out = []
    for ln in t.splitlines():
        ln = re.sub(r"\s+", " ", ln).strip(" \t•·▪◦●-*–—>#")  # "#": markdown headings (Lockheed, 2026-12-10)
        if ln:
            out.append(ln)
    return out


def _header(ln):
    if len(ln) > 70 or len(ln.split()) > 9:
        return None
    if not (ln.endswith(":") or ln[:1].isupper()) or (ln.endswith(".") and len(ln.split()) > 4):
        return None
    # Without a colon, "Experience with Python" or "Knowledge of networking" is a bullet, not a header.
    if ":" not in ln and (len(ln.split()) > 6 or re.search(r"\s(with|using|of|to|for|in|on|is|are)\s", ln)):
        return None
    for name, rx in (("pref", PREF_H), ("req", REQ_H), ("other", OTHER_H)):
        if rx.search(ln):
            return name
    return None


def extract(doc, cap=15):
    """-> (required, preferred): posting lines under requirement / preferred headers, as written."""
    req, pref, sec = [], [], None
    for ln in lines(doc):
        h = _header(ln)
        if h:
            sec = h
            rest = ln.split(":", 1)[1].strip() if ":" in ln else ""  # "Required: Python, SQL"
            if rest and h != "other" and len(rest.split()) >= 2:
                (req if h == "req" else pref).append(rest)
            continue
        # "Preferred qualifications: X" inside a required list is a preferred line (AT&T, 2026-12-10).
        m = re.match(r"(.{0,40}):\s*(.+)", ln)
        if sec == "req" and m and PREF_H.search(m.group(1)) and len(m.group(2).split()) >= 2:
            pref.append(m.group(2))
            continue
        # A sub-heading inside a section ("Core Competencies:") is not a skill.
        if sec in ("req", "pref") and 2 <= len(ln.split()) and len(ln) <= 260 and not ln.endswith(":"):
            if not job_score.is_attitude(ln):
                (req if sec == "req" else pref).append(ln)
    return req[:cap], pref[:cap]


def dealbreak(text):
    """-> reason or ''. Profile dealbreakers on the employer's own text."""
    why = rejects.dealbreaker(text)
    if why:
        return why
    if js.over_level(text):
        return "2+ years experience required"
    for s in GRAD.findall(text):
        yrs = set(re.findall(r"\b20(2[6-9])\b", s))
        # "December 2027 or later" admits May 2028 (Navy Federal, 2026-12-08).
        if yrs and yrs <= {"26", "27"} and not re.search(r"or (later|after)|\bafter\b|\bbeyond\b|onward", s, re.I):
            return "graduation window 2026-2027 (The user: May 2028)"
    if GRAD_ONLY.search(text) and not re.search(r"\b(bachelor|undergrad\w*|b\.s\.?|bs)\b", text, re.I):
        return "graduate students only"
    m = re.search(r"\b(currently )?enrolled in an? (master'?s|ph\.?d\.?|doctoral|graduate)('?s)? (degree )?program", re.sub("\u2019", "'", text), re.I)
    if m and not re.search(r"\b(bachelor|undergrad\w*)\b", text[max(0, m.start() - 120):m.end() + 160], re.I):
        return "graduate students only"
    for m in GRAD_DEGREE.finditer(text):  # the same sentence may also welcome undergraduates
        near = text[max(0, m.start() - 120):m.end() + 120]
        if not re.search(r"\b(bachelor|undergrad\w*|b\.s\.?|bs|associate)\b", near, re.I):
            return "graduate students only"
    return ""


# ---------- employer page readers: (status, doc, info) ----------
def _json(url, body=None):
    code, text = wl.http(url, body)
    try:
        return code, json.loads(text) if code == 200 else {}
    except ValueError:
        return code, {}


def read(url):
    """-> dict(status=ok|closed|unread, doc, title, location, remote, posted)."""
    u = urlparse(url)
    host, path = (u.hostname or "").lower(), u.path
    try:
        if "myworkdayjobs.com" in host:
            parts = [p for p in path.split("/") if p]
            if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
                parts = parts[1:]
            site, rest = parts[0], "/" + "/".join(parts[1:])
            tenant = host.split(".")[0]
            try:
                d = wl.wd_call(f"https://{host}/wday/cxs/{tenant}/{site}{rest}")
            except RuntimeError as e:
                # 403 means Workday would not show it. Often the job is gone, but not always, so it is a read
                # failure, the same as liveness.py says (2026-12-14). Only 404 and 410 prove a closed job.
                return {"status": "closed" if re.search(r"HTTP (404|410)\b", str(e)) else "unread", "why": str(e)}
            i = d.get("jobPostingInfo") or {}
            if not i:
                return {"status": "closed"}
            locs = [i.get("location", "")] + list(i.get("additionalLocations") or [])
            return {"status": "ok" if i.get("canApply", True) else "closed", "doc": i.get("jobDescription", ""),
                    "title": i.get("title", ""), "location": "; ".join(x for x in locs if x),
                    "remote": bool(re.search("remote", (i.get("remoteType") or "") + " ".join(locs), re.I)),
                    "posted": str(i.get("startDate") or "")[:10]}
        if "greenhouse.io" in host:
            m = re.search(r"/([^/]+)/jobs/(\d+)", path)
            if m:
                code, d = _json(f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}")
                if code in (404, 410):
                    return {"status": "closed"}
                if d:
                    return {"status": "ok", "doc": d.get("content", ""), "title": d.get("title", ""),
                            "location": (d.get("location") or {}).get("name", ""), "posted": str(d.get("first_published") or "")[:10]}
        if "lever.co" in host:
            m = re.search(r"/([^/]+)/([0-9a-f-]{36})", path)
            if m:
                code, d = _json(f"https://api.lever.co/v0/postings/{m[1]}/{m[2]}")
                if code in (404, 410):
                    return {"status": "closed"}
                if d:
                    doc = d.get("description", "") + "".join(f"<h3>{x.get('text','')}</h3><ul>{x.get('content','')}</ul>"
                                                             for x in d.get("lists") or []) + d.get("additional", "")
                    cat = d.get("categories") or {}
                    return {"status": "ok", "doc": doc, "title": d.get("text", ""), "location": cat.get("location", ""),
                            "remote": d.get("workplaceType") == "remote",
                            "posted": time.strftime("%Y-%m-%d", time.gmtime((d.get("createdAt") or 0) / 1000))}
        if "ashbyhq.com" in host:
            m = re.search(r"/([^/]+)/([0-9a-f-]{36})", path)
            if m:
                code, d = _json(f"https://api.ashbyhq.com/posting-api/job-board/{m[1]}?includeCompensation=true")
                j = next((j for j in d.get("jobs") or [] if j.get("id") == m[2]), None)
                if d and not j:
                    return {"status": "closed"}
                if j:
                    return {"status": "ok", "doc": j.get("descriptionHtml", ""), "title": j.get("title", ""),
                            "location": j.get("location", ""), "remote": wl.ashby_remote(j),
                            "posted": str(j.get("publishedAt") or "")[:10]}
        if host == "apply.workable.com":
            m = re.search(r"^/([^/]+)/j/([0-9A-F]{8,12})", path)
            if m:
                code, d = _json(f"https://apply.workable.com/api/v1/widget/accounts/{m[1]}?details=true")
                j = next((j for j in d.get("jobs") or [] if j.get("shortcode") == m[2]), None)
                if d and not j:
                    return {"status": "closed"}
                if j:
                    return {"status": "ok", "doc": j.get("description", ""), "title": j.get("title", ""),
                            "location": ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x),
                            "remote": bool(j.get("telecommuting")), "posted": str(j.get("published_on") or "")[:10]}
        if "smartrecruiters.com" in host:
            m = re.search(r"/([^/]+)/(\d+)", path)
            if m:
                code, d = _json(f"https://api.smartrecruiters.com/v1/companies/{m[1]}/postings/{m[2]}")
                if code in (404, 410):
                    return {"status": "closed"}
                if d:
                    secs = (d.get("jobAd") or {}).get("sections") or {}
                    doc = "".join(f"<h3>{v.get('title','')}</h3>{v.get('text','')}" for v in secs.values() if isinstance(v, dict))
                    loc = d.get("location") or {}
                    return {"status": "ok" if d.get("active", True) else "closed", "doc": doc, "title": d.get("name", ""),
                            "location": ", ".join(x for x in (loc.get("city"), loc.get("region")) if x),
                            "remote": bool(loc.get("remote")), "posted": str(d.get("releasedDate") or "")[:10]}
        if "oraclecloud.com" in host:
            m = re.search(r"/sites/([^/]+)/job/(\d+)", path)
            if m:
                q = (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all"
                     f"&onlyData=true&finder=ById;Id=%22{m[2]}%22,siteNumber={m[1]}")
                code, d = _json(q)
                items = d.get("items") or []
                if code == 200 and not items:
                    return {"status": "closed"}
                if items:
                    j = items[0]
                    doc = "".join(j.get(k) or "" for k in ("ExternalDescriptionStr", "ExternalQualificationsStr",
                                                           "ExternalResponsibilitiesStr"))
                    return {"status": "ok", "doc": doc, "title": j.get("Title", ""),
                            "location": j.get("PrimaryLocation", ""), "remote": "remote" in (j.get("WorkplaceType") or "").lower(),
                            "posted": str(j.get("ExternalPostedStartDate") or "")[:10]}
        # Any other page: the JobPosting JSON-LD most career sites embed (iCIMS, UKG, custom sites).
        page_url = url
        if "icims.com" in host:
            m = re.search(r"/jobs/(\d+)", path)
            page_url = f"https://{host}/jobs/{m[1]}/job?in_iframe=1" if m else url
        code, page = wl.http(page_url)
        if code in (404, 410):
            return {"status": "closed"}
        if code != 200:
            return {"status": "unread", "why": f"http {code}"}
        p = wl.ld_posting(page)
        if p:
            locs = p.get("jobLocation") or []
            locs = locs if isinstance(locs, list) else [locs]
            addrs = []
            for l in locs:
                a = l.get("address") if isinstance(l, dict) else None
                a = a[0] if isinstance(a, list) and a else a
                if isinstance(a, dict):
                    addrs.append(", ".join(str(x) for x in (a.get("addressLocality"), a.get("addressRegion")) if x))
            where = "; ".join(addrs)
            doc = p.get("description", "")  # some sites (Meta) keep the lists in separate JSON-LD fields
            for k, h in (("qualifications", "Minimum Qualifications"), ("experienceRequirements", "Requirements"),
                         ("skills", "Skills"), ("educationRequirements", "Requirements")):
                v = p.get(k)
                v = v if isinstance(v, list) else [v] if v else []
                items = [x if isinstance(x, str) else (x.get("description") or "") for x in v]
                if any(items):
                    doc += f"<h3>{h}</h3>" + "".join(f"<li>{x}</li>" for x in items if x)
            return {"status": "ok", "doc": doc, "title": html.unescape(p.get("title", "")),
                    "location": where, "remote": p.get("jobLocationType") == "TELECOMMUTE",
                    "posted": str(p.get("datePosted") or "")[:10]}
        if "ultipro.com" in host or "ukg" in host:
            d = wl.ukg_detail(page)
            if d:
                return {"status": "ok", "doc": d}
        if CLOSED.search(page[:20000]):
            return {"status": "closed"}
        return {"status": "unread", "why": "no feed or JobPosting data (page built by script)"}
    except Exception as e:  # one bad page never stops the batch
        return {"status": "unread", "why": type(e).__name__}


def remote_states(loc, text=""):
    """States a remote job is limited to, when the home state (data/field.json) is not one of them. [] = no limit found.
    SailPoint said "Remote (Texas, USA)" and Ease-style posts say "Remote within Wisconsin" (2026-12-13)."""
    for sent in [p for p in re.split(r";", loc or "")] + re.split(r"(?<=[a-z)])[.;]\s|\n", text or ""):
        m = TIED.search(sent)
        if not m:
            continue
        short = m.group(0).rstrip().endswith(("(", "-"))  # "Remote (Texas, USA)": only what is in the label
        tail = sent[m.start():m.start() + (40 if short else 220)]
        if short:
            tail = tail.split(")")[0]
        if WHOLE_US.search(tail):
            continue
        names = list(dict.fromkeys(a or STATES[b] for a, b in STATE_WORD.findall(tail)))
        if names and not re.search(r"preferred|preference|ideally|nice to have|a plus", tail, re.I):
            return names
    return []


def off_the_list(url, role):
    """A Workday page answered 403. True when the employer's own job list works and no longer has that title.
    2026-12-14: 24 of 24 such pages were jobs already taken down, so it is worth one search to know."""
    import discover
    import jobkey
    e = discover.parse(url) or {}
    if e.get("ats") != "workday" or not role:
        return False
    try:
        page = wl.wd_call(f"https://{e['host']}/wday/cxs/{e['tenant']}/{e['site']}/jobs",
                          {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": role[:80]})
    except Exception:
        return False
    want = jobkey.norm_title(role)
    return "jobPostings" in page and not any(jobkey.norm_title(j.get("title")) == want for j in page["jobPostings"] or [])


def place_problem(f, text=""):
    """Summer internships may be on site anywhere in the US (decision 2026-12-01). Fall, spring, winter,
    co-op and year-round roles must be remote or in the Morgantown area. Abroad never works."""
    loc = f.get("location", "")
    if (wl.ABROAD.search(loc) or CANADA.search(loc)) and not re.search(r"united states|\bus\b|\busa\b|americas|north america", loc, re.I):
        return f"location abroad ({loc})"
    if f.get("work_mode") == "remote":
        tied = remote_states(loc, text)
        if not tied or re.search(field.local_pattern() + "|" + field.home_pattern(), loc, re.I):
            return ""
        summer = INTERN.search(f.get("title", "")) and not re.search(r"\b(fall|spring|winter|co-?op|year[- ]round)\b",
                                                                     f.get("title", ""), re.I)
        return "" if summer else f"remote only for people in {', '.join(tied[:4])}{' and others' if len(tied) > 4 else ''}"
    if wl.LOCAL.search(loc):
        return ""
    if re.search(r"\b(fall|spring|winter|co-?op|year[- ]round)\b", f.get("title", ""), re.I):
        return field.school_note()
    return ""


def facts_for(row, page):
    req, pref = extract(page.get("doc", ""))
    text = " ".join(lines(page.get("doc", "")))
    title = page.get("title") or row["role"]
    f = {"title": title, "required": req, "preferred": pref,
         "location": page.get("location") or row.get("location", ""), "direct_employer": True}
    # Intern level only when the employer's title says so: lists also carry roles like
    # "Software Engineer II" (Affirm, 2026-12-08). Otherwise the scorer reads the level from the title.
    if INTERN.search(title):
        f.update(level="intern", employment_type="internship")
    if (page.get("remote") or row.get("work_mode") == "remote") and not ONSITE.search(text):
        f["work_mode"] = "remote"
    if PAY.search(text):
        f["pay_listed"] = True
    return f, text


def run(rows, cache):
    def one(r):
        key = r["employer_url"]
        if key not in cache:
            page = read(key) if key else {"status": "unread", "why": "no employer page"}
            if page["status"] == "unread" and "HTTP 403" in page.get("why", "") and off_the_list(key, r.get("role", "")):
                page = {"status": "closed", "why": "gone from the employer's own job list"}
            cache[key] = page
        return r, cache[key]
    # Workday calls serialize themselves inside wd_call; the rest run side by side.
    with ThreadPoolExecutor(6) as ex:
        pairs = list(ex.map(one, rows))
    out = []
    for r, page in pairs:
        res = dict(r)
        res["page_status"] = page["status"]
        if page["status"] != "ok" or not page.get("doc"):
            res["result"] = page["status"] if page["status"] != "ok" else "unread"
            res["why"] = page.get("why", "")
            out.append(res)
            continue
        f, text = facts_for(r, page)
        res["posted_page"] = page.get("posted", "")
        why = rejects.defense_employer(r.get("company", "")) or dealbreak(text)
        why = why or place_problem(f, text)
        if why:
            res["result"], res["why"] = "dealbreaker", why
            res["quote"] = rejects.evidence(text)[1]
            out.append(res)
            continue
        s = job_score.score(f)
        # No requirement section found: the score has a guessed half-credit skills part, so a person reads it.
        res.update(result="scored" if f["required"] or f["preferred"] else "scored_no_sections", score=s["score"], band=s["band"], facts=f,
                   parts=[[k, p, w] for k, p, w in s["parts"]], missing_required=s["missing_required"])
        out.append(res)
    return out


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["--text"] and len(argv) == 2:
        p = read(argv[1])
        print(f"status: {p['status']} {p.get('why', '')}\ntitle: {p.get('title', '')}\nlocation: {p.get('location', '')}\nposted: {p.get('posted', '')}\n")
        print("\n".join(lines(p.get("doc", ""))))
        return 0
    src = Path(argv[0])
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else src.with_suffix(".scored.jsonl")
    cpath = Path(argv[argv.index("--cache") + 1]) if "--cache" in argv else src.with_suffix(".pages.json")
    rows = [json.loads(l) for l in src.read_text(encoding="utf-8").splitlines() if l.strip()]
    cache = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else {}
    try:
        res = run(rows, cache)
    finally:
        cpath.write_text(json.dumps(cache), encoding="utf-8")
    out.write_text("".join(json.dumps(r) + "\n" for r in res), encoding="utf-8")
    from collections import Counter
    print(dict(Counter(r["result"] for r in res)), "->", out)
    print(dict(Counter(r.get("band") for r in res if r.get("band"))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
