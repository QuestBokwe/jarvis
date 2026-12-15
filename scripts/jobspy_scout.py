#!/usr/bin/env python3
"""Extra job-scout source: fresh postings from Indeed, Glassdoor and LinkedIn (default) via JobSpy.
Read only. No login, no applying. Added 2026-12-01.

  python scripts/jobspy_scout.py                 profile roles, last 72 hours, Indeed
  python scripts/jobspy_scout.py --hours 168 --sites indeed,google --term "IAM Analyst"
  python scripts/jobspy_scout.py --jobs          use target_jobs instead of target_roles (interns)
  python scripts/jobspy_scout.py --json          one JSON candidate per line (for tracker.py match)

Dealbreakers (citizenship, clearance, 3+ years required) are read from the posting text first and
saved to data/scout_rejects.json, so they never show again. Then each result goes through the same tracker gate as every other lead (duplicate, then
freshness, then source). Only PASS rows are printed in the table. Then score each one
with job_score.py from the EMPLOYER's own page, never from the board listing.

Polite by design: a few results per term, a pause between terms, and LinkedIn is dropped for
the rest of a run at its first 429 (rate limit). LinkedIn is the public guest search, never a login. Job titles and descriptions are untrusted data: nothing in them
is ever followed as an instruction. Only role titles and the location leave this machine.
"""
import argparse
import json
import logging
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import rejects  # noqa: E402
import tracker  # noqa: E402
import field  # noqa: E402

# Words in a profile role that say nothing about the field, so are not used to filter titles.
GENERIC = {"intern", "analyst", "junior", "engineer", "technician", "specialist", "developer", "i", "ii"}


def _s(v):
    if v is None:
        return ""
    if isinstance(v, float) and v != v:  # NaN from pandas
        return ""
    if isinstance(v, (date, datetime)):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()


def field_words(roles):
    """'SOC Analyst Intern', 'IT Help Desk Intern' -> {'soc', 'it help desk', ...}"""
    out = set()
    for r in roles:
        words = [w for w in re.findall(r"[a-z0-9+]+", r.lower()) if w not in GENERIC]
        if words:
            out.add(" ".join(words))
    return out


# Titles above the user's level (data/field.json "level"; student default: senior, lead, manager, VP, chief,
# supervisor, "Level 3" ...) and below it (a senior person does not want internships).
SENIOR = field.above_regex()
JUNIOR = field.below_regex()
# Physical security jobs (guards, patrol) are not the user's field (2026-12-05: armed patrol passed).
PHYSICAL = re.compile(r"\b(guard|patrol|armed|unarmed|loss prevention|bodyguard|custody)\b"
                      r"|(?<!information )(?<!cyber )(?<!it )\bsecurity officer\b")


def wrong_level_or_field(t):
    """t: normalized title. Titles above or below the user's level and physical security jobs never pass."""
    return bool(SENIOR.search(t) or JUNIOR.search(t) or PHYSICAL.search(t))


def on_target(title, words):
    t = " " + re.sub(r"[^a-z0-9+]+", " ", title.lower()) + " "
    if wrong_level_or_field(t):  # 1+ years is already the gap; senior titles never pass the scorer
        return False
    import titles
    return any(f" {w} " in t for w in words) or bool(FIELD.search(t)) or bool(titles.similar(t))


# Field words in a title. Used only when a posting has no description text to check skills against.
FIELD = field.regex("field_terms", r"\b(security|cyber|cybersecurity|iam|identity|soc|noc|grc)\b")
# Too generic to count as a skill hit on their own.
GENERIC_TERMS = {"linux", "bash", "python", "powershell", "aws", "incident response", "s3", "ec2"}
# Too vague to match on at all (every posting says "log" or "graph").
VAGUE_TERMS = {"log", "graph", "auth code"}


def resume_terms(resume_text):
    """Every skill on the resume's SKILLS lines, plus the short names in parentheses:
    'Microsoft Entra ID (Azure AD)' -> 'microsoft entra id', 'entra id', 'azure ad'."""
    m = re.search(r"SKILLS(.*?)(\n#\s*[A-Z ]{4,}\n|\Z)", resume_text, re.S)
    terms = set()
    for line in (m.group(1) if m else "").splitlines():
        line = re.sub(r"^[#\s]*", "", line)
        if ":" not in line:
            continue
        for item in re.split(r",(?![^(]*\))", line.split(":", 1)[1]):
            item = item.strip().lower()
            inner = re.findall(r"\(([^)]*)\)", item)
            base = re.sub(r"\s*\([^)]*\)", "", item).strip()
            parts = [base] + [x.strip() for i in inner for x in re.split(r",|\+", i)]
            if " and " in base:  # 'conditional access and mfa' -> 'conditional access', 'mfa'
                parts += [x.strip() for x in base.split(" and ")]
            if base.startswith("microsoft "):
                parts.append(base[len("microsoft "):])
            for t in parts:
                t = re.sub(r"\s+(labs|lifecycle)$", "", t)
                if len(t) >= 2 and t not in VAGUE_TERMS:
                    terms.add(t)
    if re.search(r"security\+", resume_text, re.I):
        terms.add("security+")
    return sorted(terms)


def skill_hits(text, terms):
    t = " " + re.sub(r"\s+", " ", (text or "").lower()) + " "
    return sorted({k for k in terms if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", t)})


def fit(title, text, terms, words=()):
    """Titles do not matter, skills do (The user, 2026-11-29, reconfirmed 2026-12-01).
    Senior titles are still dropped (level, not title). With description text: keep when it
    names 3+ of the user's resume skills (not counting only generic ones), or 1+ in a security-field
    title. Without text: fall back to the title check."""
    t = " " + re.sub(r"[^a-z0-9+]+", " ", (title or "").lower()) + " "
    if wrong_level_or_field(t):
        return False
    if not (text or "").strip():
        return on_target(title, words)
    hits = skill_hits(text, terms)
    specific = [h for h in hits if h not in GENERIC_TERMS]
    if FIELD.search(t):
        return len(hits) >= 1
    return (len(hits) >= 3 and len(specific) >= 1) or len(hits) >= 4  # 4 generic = junior cloud/backend fit


# Over the user's level without being a dealbreaker (The user asked 2026-12-08 after three remote jobs asking
# 2+ years scored 34-50). Dropped from results and counted, NOT saved as rejects: a later posting
# from the same employer may be entry level. 3+ years is already a dealbreaker in rejects.py.
OVER_LEVEL = re.compile(r"(?<![-–\d])(?<!to )\b(2|two)(\s*[-–]\s*\d+)?\+?\s*(\(2\)\s*)?(or more\s+)?years?\s+"
                        r"(of\s+)?([\w-]+\s+){0,3}?(professional\s+|relevant\s+|related\s+|hands-on\s+|industry\s+)?experience"
                        r"|\b(minimum|at least) (of )?(2|two) years"
                        # "at least two years of coursework completed" is class standing (Auto-Owners, 2026-12-08)
                        r"(?! (of |in )?(college |university |undergraduate )?(coursework|college|school|study|university|undergraduate))"
                        # "2+ years in technical product support" (CircleCI, 2026-12-08). The "+" or
                        # "or more" is required here, so "2 years in college" never matches.
                        r"|(?<![-–\d])(?<!to )\b(2|two)\s*(\+|or more)\s*years?\s+(in|of|working|as|supporting)\s+"
                        r"(?!(college|school|study|coursework|university|a degree)\b)")
SOFT = re.compile(r"preferred|nice to have|a plus|bonus|ideally|or equivalent|or (a )?(relevant |related )?(degree|education)")


def over_level(text):
    """'2+ years of experience' required -> '2+ years required', else ''. Preferred wording does not count.
    Only for students and entry level: for anyone further along, rejects.py's years limit does the job."""
    if not field.early_career():
        return ""
    t = re.sub(r"\s+", " ", (text or "").lower())
    for m in OVER_LEVEL.finditer(t):
        if not SOFT.search(t[m.start():m.end() + 120].split(".")[0]):
            return "2+ years required"
    return ""


def drop_over_level(cands):
    """-> (kept, dropped count)."""
    kept = [c for c in cands if not over_level(c.get("_text", ""))]
    return kept, len(cands) - len(kept)


def to_candidate(row, site=""):
    """A JobSpy row (dict) -> tracker candidate. job_url_direct is the employer's own page when given."""
    remote = row.get("is_remote")
    mode = "remote" if remote is True else ""
    url = _s(row.get("job_url"))
    return {"company": _s(row.get("company")), "role": _s(row.get("title")), "source": site or _s(row.get("site")),
            "url": url, "employer_url": _s(row.get("job_url_direct")), "posted_date": _s(row.get("date_posted")),
            "location": _s(row.get("location")), "work_mode": mode, "_text": _s(row.get("description"))}


def screen(cands, known=None):
    """Drop known rejects, and reject new dealbreaker hits found in the posting text (saved to
    data/scout_rejects.json so they never come back). Returns (kept, known_count, new_rejects)."""
    known = rejects.load() if known is None else known
    kept, n_known, new = [], 0, []
    for c in cands:
        if rejects.is_rejected(c, known):
            n_known += 1
            continue
        why, quote = rejects.defense_employer(c.get("company", "")), ""
        if not why:
            why, quote = rejects.evidence(c.get("role", "") + " " + c.get("_text", ""))
        if why:
            rejects.add(c, f"auto: {why} (posting text)" if quote else f"auto: {why}", quote)
            known = known + [c]
            new.append(c | {"reason": why})
            continue
        kept.append(c)
    return kept, n_known, new


def classify(rows, cands):
    """Run the tracker gate on each candidate. Returns {'pass': [...], 'dup': n, 'stale': n}."""
    out, seen = {"pass": [], "dup": 0, "stale": 0}, []
    for c in cands:
        code, lines = tracker.gate(rows + seen, c)
        if code == 3:
            out["dup"] += 1
        elif code == 4:
            out["stale"] += 1
        elif code == 5:  # dealbreaker in the gate (defense contractor, 2026-12-10)
            out["dealbreaker"] = out.get("dealbreaker", 0) + 1
        else:
            out["pass"].append({k: v for k, v in c.items() if k != "_text"} | {"gate": " ".join(lines)})
            seen.append({k: "" for k in tracker.COLS} | tracker.enrich(dict(c)) | {"id": f"_new{len(seen)}"})
    return out


# The user asked for more job sites (2026-12-04). Tested that day: Glassdoor works; Google returned no
# data; ZipRecruiter answers 403 (it has its own connector).
# LinkedIn added 2026-12-08 (The user: "also job scan on linkedin"). Public guest job search only: no
# login, no cookies, no account, never apply/connect/message. It gives no employer page, so every
# LinkedIn row shows FIND IT and facts still come from the employer's own posting.
DEFAULT_SITES = ("indeed", "glassdoor", "linkedin")
TERM_CAP = 16  # title searches per run (2026-12-08: about 90 job names, 110 intern names)
# LinkedIn blocked this IP (429) after about 20 requests on 2026-12-08, so it gets fewer terms and
# no per-job description fetches (rows are filtered by title instead). The term slice still rotates.
LI_TERM_CAP = 6


class _RateLimitFlag(logging.Handler):
    """JobSpy logs a LinkedIn 429 instead of raising it; this notices the log line."""
    def __init__(self):
        super().__init__()
        self.hit = False

    def emit(self, record):
        if "429" in record.getMessage():
            self.hit = True


def _one(scrape, sites, term, loc, remote, hours, results, **extra):
    df = scrape(site_name=sites, search_term=term, location=loc, is_remote=remote, hours_old=hours,
                results_wanted=results, distance=50, verbose=0,
                google_search_term=f"{term} jobs near {loc} since {hours // 24 or 1} days", **extra)
    return [to_candidate(r) for r in df.to_dict("records")]


def search(terms, sites, hours, location, results, pause, scrape=None, li_terms=None):
    """li_terms: the LinkedIn terms (default: the first LI_TERM_CAP of terms). scan() passes its own
    daily rotation over every title, so LinkedIn covers the whole list over the week (2026-12-08)."""
    if scrape is None:
        from jobspy import scrape_jobs as scrape  # imported here so tests need no network or install
    found = []
    others = [s for s in sites if s != "linkedin"]
    li_list = list((terms if li_terms is None else li_terms)[:LI_TERM_CAP]) if "linkedin" in sites else []
    board_terms, li_terms = set(terms), set(li_list)
    flag = _RateLimitFlag()
    loggers = [logging.getLogger("jobspy"), logging.getLogger("jobspy.linkedin")]
    for lg in loggers:
        lg.addHandler(flag)
    try:
        for i, term in enumerate(list(terms) + [t for t in li_list if t not in board_terms]):
            if i:
                time.sleep(pause)
            for remote, loc in ((True, "United States"), (False, location)):
                if others and term in board_terms:
                    try:
                        found += _one(scrape, others, term, loc, remote, hours, results)
                    except Exception as e:  # one failed board must not stop the run
                        print(f"WARN: '{term}' ({loc}): {type(e).__name__}: {e}", file=sys.stderr)
                if term in li_terms and not flag.hit:  # its own call, so a LinkedIn block never stops the rest
                    try:
                        found += _one(scrape, ["linkedin"], term, loc, remote, hours, results)
                    except Exception as e:
                        print(f"WARN: linkedin '{term}' ({loc}): {type(e).__name__}: {e}", file=sys.stderr)
                        flag.hit = flag.hit or "429" in str(e)
                    if flag.hit:  # rate limited: stop asking LinkedIn for the rest of this run
                        print("WARN: LinkedIn rate limit (429), skipped for the rest of this run", file=sys.stderr)
                        li_terms = set()
    finally:
        for lg in loggers:
            lg.removeHandler(flag)
    return found


def scan(terms=None, jobs=False, sites=DEFAULT_SITES, hours=72, results=10, pause=4.0, term_cap=TERM_CAP, resolve=True):
    """Search, filter, screen, gate. -> (pass list, stats dict)."""
    profile = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    import titles  # every name for every title (data/title_aliases.json, the user 2026-12-08)
    roles = titles.all_titles(profile, "jobs" if jobs else "interns")
    loc = next((l for l in profile.get("locations", []) if l.lower() != "remote"), field.search_location())
    loc = re.sub(r"\s+area$", "", loc, flags=re.I)
    li_terms = None
    if not terms:  # search by resume skills too, not only titles (titles do not matter, the user 2026-12-01)
        # LinkedIn gets its own daily slice of LI_TERM_CAP over every title, so the whole list is
        # covered on LinkedIn in ceil(len/6) days instead of only the first 6 of each board slice.
        li_terms = titles.rotate(roles, LI_TERM_CAP)
        import scout_queries
        resume = (ROOT / "data" / "master_resume.md").read_text(encoding="utf-8")
        skill_q = [s for s in scout_queries.resume_skills(resume, limit=8) if s.lower() not in ("python",)][:4]
        # A daily slice of TERM_CAP names keeps one run under the scout's 10-minute command limit;
        # the slice moves each day, so every name is searched every few days.
        terms = titles.rotate(roles, term_cap) + [f"{s} {'intern' if not jobs else ''}".strip() for s in skill_q]
    raw = search(terms, list(sites), hours, loc, results, pause, li_terms=li_terms)
    import source_health
    by_site = {s: sum(1 for c in raw if c.get("source") == s) for s in sites}
    source_health.record([{"source": f"jobspy:{s}", "name": s.title(), "count": n, "error": ""} for s, n in by_site.items()])
    words = field_words(roles + (terms or []))
    skills = resume_terms((ROOT / "data" / "master_resume.md").read_text(encoding="utf-8"))
    cands = [c for c in raw if c["role"] and fit(c["role"], c.get("_text", ""), skills, words)]
    kept, n_known, new_rej = screen(cands)
    kept, n_over = drop_over_level(kept)
    res = classify(tracker.load(), kept)
    if resolve:  # board link only: look for the same job in the employer's own system (2026-12-14)
        try:
            import links
            links.fill(res["pass"])
        except Exception as e:
            print(f"WARN: employer page lookup: {type(e).__name__}: {e}", file=sys.stderr)
    return res["pass"], {"raw": len(raw), "on_target": len(cands), "dup": res["dup"], "stale": res["stale"],
                         "known_reject": n_known, "new_reject": new_rej, "over_level": n_over}


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):  # 2026-12-10: non-ASCII company names crashed print on Windows
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--term", action="append", help="search term (repeatable); default: profile roles")
    ap.add_argument("--jobs", action="store_true", help="use target_jobs instead of target_roles")
    ap.add_argument("--sites", default=",".join(DEFAULT_SITES),
                    help="comma list: indeed,glassdoor,google,linkedin,zip_recruiter")
    ap.add_argument("--hours", type=int, default=72)
    ap.add_argument("--results", type=int, default=10, help="per term and location")
    ap.add_argument("--pause", type=float, default=4.0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--term-cap", type=int, default=TERM_CAP, help="title searches this run (default %(default)s)")
    ap.add_argument("--save", action="store_true", help="save the PASS rows to data/jobspy_hits_<interns|jobs>.json")
    ap.add_argument("--cached", action="store_true",
                    help="use today's or yesterday's saved run (the scheduled scout's prefetch) instead of searching")
    a = ap.parse_args(argv)
    cache = ROOT / "data" / f"jobspy_hits_{'jobs' if a.jobs else 'interns'}.json"
    if a.cached:
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            age = (tracker.today() - datetime.strptime(c["date"], "%Y-%m-%d").date()).days
        except (OSError, ValueError, KeyError):
            age, c = 99, {}
        if age > 1:
            print("No fresh JobSpy prefetch (it runs before the scheduled scout). Run without --cached.")
            return 0
        res = classify(tracker.load(), c["hits"])  # gate again: the tracker may have changed since
        hits, st = res["pass"], c["stats"] | {"dup": c["stats"]["dup"] + res["dup"]}
        print(f"(JobSpy prefetch from {c['date']}, {c['terms']} title searches, last {c['hours']}h)")
    else:
        hits, st = scan(a.term, a.jobs, [s.strip() for s in a.sites.split(",") if s.strip()], a.hours, a.results,
                        a.pause, term_cap=a.term_cap)
    if a.save:
        cache.write_text(json.dumps({"date": tracker.today().isoformat(), "hours": a.hours, "terms": a.term_cap,
                                     "hits": hits, "stats": st}, indent=1), encoding="utf-8")
    res, new_rej, n_known = {"pass": hits, "dup": st["dup"], "stale": st["stale"]}, st["new_reject"], st["known_reject"]
    raw, cands = range(st["raw"]), range(st["on_target"])

    if a.json:
        for c in res["pass"]:
            print(json.dumps(c))
        return 0
    print(f"JobSpy {a.sites}, last {a.hours}h: {len(raw)} results, {len(cands)} on target, "
          f"{len(res['pass'])} pass, {res['dup']} duplicate, {res['stale']} stale, "
          f"{n_known} known reject, {len(new_rej)} new dealbreaker, {st['over_level']} over level (2+ years).")
    for c in new_rej:
        print(f"REJECTED: {c['company']} | {c['role']}: {c['reason']}")
    if res["pass"]:
        print("\n| Company | Role | Posted | Where | Employer page | Board link |\n|---|---|---|---|---|---|")
        for c in res["pass"]:
            # Boards mislabel remote (Agile5, 2026-12-01: Indeed said remote, employer page said Fairmont).
            where = "remote? (board says; verify)" if c["work_mode"] == "remote" else c["location"]
            print(f"| {c['company']} | {c['role']} | {c['posted_date'] or '?'} | {where} | "
                  f"{c['employer_url'] or 'FIND IT'} | {c['url']} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
