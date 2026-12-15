#!/usr/bin/env python3
"""Canonical job identity for dedupe (roadmap Priority 2).

Two listings are the same job when the normalized company matches AND either the
requisition id matches or the normalized title matches. Aggregator links (ZipRecruiter
redirect tokens, Indeed short links, WayUp, Dice copies) are never trusted as identity
and never count as a live source.

  python scripts/jobkey.py key "<company>" "<title>" [url]
  python scripts/jobkey.py url <url>          canonical form, source kind, req id
"""
import re
import sys
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

COMPANY_DROP = {"inc", "incorporated", "llc", "llp", "ltd", "limited", "corp", "corporation",
                "co", "company", "plc", "group", "international", "holdings", "the"}
TITLE_DROP = {"summer", "fall", "spring", "winter", "remote", "hybrid", "onsite", "on", "site",
              "the", "a", "an", "of", "and", "program", "pathway", "position", "role", "opening"}
TITLE_SWAP = [(r"\bcyber\s+security\b", "cybersecurity"), (r"\binformation\s+technology\b", "it"),
              (r"\binternship\b", "intern"), (r"\bsr\b", "senior"), (r"\bjr\b", "junior"),
              (r"\bassoc\b", "associate"), (r"\beng\b", "engineer"), (r"\bmgr\b", "manager"),
              (r"\binfo\s*sec\b", "information security"), (r"&", " and ")]

AGGREGATORS = ("ziprecruiter.com", "indeed.com", "wayup.com", "dice.com", "monster.com",
               "linkedin.com", "glassdoor.com", "simplyhired.com", "extern.com", "vaia.com",
               "joinhandshake.com", "talents.vaia.com", "builtin.com", "lensa.com", "jooble.org",
               "infosecjobs.io", "jobicy.com", "himalayas.app", "weworkremotely.com", "insidehighered.com", "chronicle.com")
EMPLOYER_ATS = ("myworkdayjobs.com", "greenhouse.io", "lever.co", "ashbyhq.com", "icims.com",
                "smartrecruiters.com", "dayforcehcm.com", "taleo.net", "successfactors.com",
                "jobvite.com", "bamboohr.com", "workable.com", "oraclecloud.com", "usajobs.gov")
KEEP_PARAMS = {"gh_jid", "jobid", "job_id", "id", "jk", "reqid", "req", "requisitionid"}

REQ_PATTERNS = [
    r"[_/-](R-?\d{4,})\b", r"[_/-](JR-?\d{4,})\b", r"[_/-](REQ-?\d{4,})\b",   # Workday style
    r"/jobs?/(\d{4,})", r"/JobDetail/[^/]+/(\d{3,})", r"gh_jid=(\d+)",        # Greenhouse, SN, TQL
    r"lever\.co/[^/]+/([0-9a-f-]{36})", r"ashbyhq\.com/[^/]+/([0-9a-f-]{36})",
]


def _words(s):
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split()


def norm_company(name):
    name = re.sub(r"\(.*?\)", " ", name or "")
    return " ".join(w for w in _words(name) if w not in COMPANY_DROP)


def norm_title(title):
    t = re.sub(r"\(.*?\)", " ", (title or "").lower())
    for pat, rep in TITLE_SWAP:
        t = re.sub(pat, rep, t)
    words = [w for w in _words(t) if w not in TITLE_DROP and not re.fullmatch(r"(19|20)\d\d", w)]
    return " ".join(sorted(set(words)))  # order-free: "2027 Summer Cyber Intern" == "Cyber Intern - Summer 2027"


def source_kind(url):
    host = urlparse(url or "").netloc.lower()
    if not host:
        return "none"
    if any(host == d or host.endswith("." + d) for d in AGGREGATORS):
        return "aggregator"
    if any(host == d or host.endswith("." + d) for d in EMPLOYER_ATS) or \
       host.startswith(("careers.", "jobs.", "careers-")):
        return "employer"
    return "unknown"


def canon_url(url):
    if not url:
        return ""
    p = urlparse(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if k.lower() in KEEP_PARAMS]
    if source_kind(url) == "aggregator":
        q = parse_qsl(p.query)  # tokens ARE the identity of an aggregator link, keep them
    path = p.path.rstrip("/") or "/"
    return urlunparse((p.scheme.lower() or "https", p.netloc.lower(), path, "", urlencode(q), ""))


def req_id(url):
    if not url or source_kind(url) == "aggregator":
        return ""
    for pat in REQ_PATTERNS:
        m = re.search(pat, url, re.I)
        if m:
            return m.group(1).upper()
    return ""


def same_job(a, b):
    """a, b: dicts with company, role, and optionally url, employer_url, req_id."""
    ua = canon_url(a.get("employer_url") or a.get("url"))
    ub = canon_url(b.get("employer_url") or b.get("url"))
    if ua and ua == ub:
        return True
    if canon_url(a.get("url")) and canon_url(a.get("url")) == canon_url(b.get("url")):
        return True
    ca, cb = norm_company(a.get("company")), norm_company(b.get("company"))
    if not ca or ca != cb:
        return False
    ra = a.get("req_id") or req_id(a.get("employer_url") or a.get("url"))
    rb = b.get("req_id") or req_id(b.get("employer_url") or b.get("url"))
    if ra and rb:
        return ra.upper() == rb.upper()
    ta, tb = norm_title(a.get("role")), norm_title(b.get("role"))
    return bool(ta) and ta == tb


def main(argv):
    if len(argv) >= 3 and argv[0] == "key":
        url = argv[3] if len(argv) > 3 else ""
        print(f"{norm_company(argv[1])} | {norm_title(argv[2])} | req={req_id(url) or '-'}")
    elif len(argv) == 2 and argv[0] == "url":
        print(canon_url(argv[1]), source_kind(argv[1]), f"req={req_id(argv[1]) or '-'}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
