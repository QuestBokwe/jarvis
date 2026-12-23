#!/usr/bin/env python3
"""Explainable job score (roadmap Priority 5). The model extracts FACTS from a posting;
this script does all the arithmetic, so the same facts always give the same score.

  python scripts/job_score.py '<facts json>'                print the breakdown
  python scripts/job_score.py '<facts json>' --save <id>    also set fit_score and score_band
                                                            in the tracker, write data/scores/<id>.md

Facts JSON (copy wording from the posting; leave a field out when the posting does not say):
  {"title": "...", "required": ["..."], "preferred": ["..."], "years_required": 0,
   "level": "intern|entry|junior|mid|senior", "employment_type": "internship|full-time|contract|part-time",
   "location": "City, ST", "work_mode": "remote|hybrid|onsite",
   "pay_listed": true, "direct_employer": true, "named_contact": false, "staffing_agency": false}
  Optional, for the ghost/repost advisory only (they never change the score):
  {"company": "...", "posted_date": "YYYY-MM-DD", "posting_text": "..."}

Weights come from profile.json "scoring". Bands: strong 80+, potential 70-79 (tracker minimum),
stretch 55-69 (report only), poor under 55. Skills: required items carry 80% of the skills
weight, preferred 20%. A missing preferred item can cost at most that 20% and never rejects.
Dealbreakers are NOT decided here; job-scout checks them before scoring.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import jobkey  # noqa: E402
import titles  # noqa: E402
import field  # noqa: E402

PROFILE = ROOT / "data" / "profile.json"
MASTER = ROOT / "data" / "master_resume.md"
SCORES = ROOT / "data" / "scores"
BANDS = ((80, "strong"), (70, "potential"), (55, "stretch"), (0, "poor"))

TRACK_WORDS = field.words("track_words", {"security", "cybersecurity", "cyber", "soc", "iam", "identity", "access", "noc",
               "infosec", "grc", "cloud", "backend", "devsecops", "appsec", "vulnerability", "threat"})
ADJACENT_WORDS = field.words("related_terms", {"it", "technology", "help", "desk", "support", "network", "systems", "infrastructure",
                  "data", "center", "technician", "software", "developer", "engineering", "automation"})
FILLER = {"experience", "knowledge", "of", "with", "in", "and", "or", "the", "a", "an", "familiarity",
          "understanding", "strong", "skills", "skill", "basic", "working", "ability", "to", "using",
          "tools", "tool", "concepts", "fundamentals", "exposure", "proficiency", "proficient", "plus",
          "hands", "on", "solid", "good", "excellent", "related", "field", "e", "g", "such", "as", "etc",
          "pursuing", "currently", "enrolled", "degree", "program", "major", "years", "year"}
# Soft skills cannot be traced to a resume line, so they are listed but never scored either way.
SOFT = ("communicat", "teamwork", "team player", "collaborat", "problem solving", "problem-solving",
        "troubleshoot", "detail", "self-motivated", "self motivated", "independen", "organiz",
        "time management", "interpersonal", "curious", "curiosity", "eager", "willing", "passion",
        "written", "verbal", "work ethic", "adaptab", "critical thinking", "learn", "explain",
        # Eligibility lines are checked as dealbreakers, never scored as skills (2026-12-01).
        "authorization to work", "authorized to work", "work authorization",
        # Other wordings of the same eligibility line (2026-12-06: Home Depot scored it missing).
        "permitted to work", "eligible to work", "right to work",
        # Availability is a schedule question, not a skill (2026-12-01).
        "flexible schedule", "evenings", "weekends",
        # Enrollment, GPA, class year and "interest in" lines are eligibility or attitude, not skills.
        # Degree-in-progress and GPA are checked as dealbreakers (2026-12-01, CME scored 0/1 on its degree line).
        "currently pursuing", "currently enrolled", "enrolled in", "enrolled student", "gpa",
        "class year", "rising junior", "rising senior", "interest in",
        # Hours, class standing, office location and creativity lines are not skills
        # (2026-12-01: Adient, TD SYNNEX, Ibotta scored them as missing).
        "available to work", "hours per week", "junior standing", "senior standing", "standing or above",
        "able to work from", "days per week in office", "creativ",
        # Class year, graduation window, sponsorship, business hours and aptitude lines are eligibility
        # or attitude, not skills (2026-12-05: Thrivent scored 0/6 on them).
        "current junior", "current senior", "current sophomore", "graduation date", "sponsorship",
        "business hours", "aptitude", "analytical skills", "problem identification", "teammate",
        # Diploma lines and team or pressure attitude lines (2026-12-05: CSAA help desk).
        "high school diploma", "ged ", "team environment", "pressure environment", "high pressure", "attendance",
        # Class-year and degree-in-progress wordings (2026-12-08: Nissan "entering their Junior or Senior year",
        # Meta "in the process of obtaining a BS or MS" scored as missing skills).
        "entering junior", "entering their junior", "junior or senior year", "in the process of obtaining",
        # Office days, pay, age, relocation and slogan lines (2026-12-13: The Clearing House, T-Mobile).
        "report to the office", "onsite work requirements", "wage rate", "hourly wage", "wages range",
        "salary announcement", "relocation assistance", "years of age", "ineligible for", "growth mindset",
        "never stop growing",
        # Enrollment, attitude, pay and company boilerplate (2026-12-13: RaceTrac, iCapital, Elkay, Zoox, Watts).
        # Narrow phrases on purpose: "zero trust" and "data integrity" are real skills.
        "enrollment in a college", "pursuing a degree", "current student", "undergraduate or graduate student",
        "academic standing", "expected to graduate", "able to commit", "ability to relocate", "fast-paced",
        "competing priorities", "meet deadlines", "customer focus", "builds trust", "instills trust", "trustworthy",
        "integrity and respect", "sense of accountability", "action oriented", "drives results", "has courage",
        "decision quality", "self-development", "optimizes work processes", "pay rate", "expected monthly salary",
        "applicable salary", "salary paid", "equal opportunity", "qual opportunity employer", "privacy notice",
        "recruitment agencies", "consecutive years", "time winner", "for additional information",
        "employment eligibility", "proprietary information", "days a week in the", "great opportunity to join", "interface with all levels", "results-driven",
        "capabilities and success factors",
        "no professional experience required", "exhaustive list", "holistic thinking")
# "0-5 years of experience": no minimum, so not a requirement to score (2026-12-01).
ZERO_YEARS = re.compile(r"^\W*0\s*(-|–|to)\s*\d+\+?\s*years?\b", re.I)
# Honest equivalences only: same thing under another name. Never map a skill to a weaker one.
ALIASES = {"azure ad": "entra", "azure active directory": "entra", "bachelor": "b.s", "bachelors": "b.s",
           "comptia security+": "security+", "sec+": "security+", "oauth": "oauth 2.0",
           "amazon web services": "aws", "ec2": "ec2", "python scripting": "python",
           "packet analysis": "network traffic analysis", "multi factor authentication": "mfa",
           "multifactor authentication": "mfa", "role based access control": "rbac",
           "openid connect": "oidc", "least privilege": "least privilege", "nist": "nist csf",
           "owasp": "owasp top 10", "shell scripting": "bash", "unit testing": "pytest",
           "command line": "bash", "ctf": "national cyber league", "capture the flag": "national cyber league",
           "compliance frameworks": "nist csf", "security frameworks": "nist csf",
           "auditing code": "code review", "code audit": "code review", "documentation": "documented",
           "cloud provider": "aws", "scanning tools": "nessus", "vulnerability scanner": "nessus",
           "data sets": "datasets", "data set": "datasets", "baccalaureate": "b.s",
           "information security principles": "security+", "security principles": "security+",
           "security vulnerabilities": "owasp top 10", "network protocols": "network traffic analysis",
           "artificial intelligence": "llm", "associate degree": "a.a.s", "associates degree": "a.a.s",
           "associate's degree": "a.a.s",
           "vulnerability scanning": "nessus",  # Nessus is a vulnerability scanner (2026-12-01)
           # 2026-12-08 (Meta, Oceaneering): Python is a general purpose language; Linux is an operating
           # system; Excel is Microsoft Office. Only the "1 or more" wording, never a deeper OS claim.
           "general purpose languages": "python", "general purpose language": "python",
           "1 or more operating systems": "linux", "one or more operating systems": "linux",
           "microsoft office": "excel", "ms office": "excel"}
EXAMPLE_MARK = re.compile(r"\(|\b(?:like|such as|including|e\.g\.?|for example|one or more of|any of|one of)\b:?|:", re.I)


def load_profile():
    return json.loads(PROFILE.read_text(encoding="utf-8"))


def resume_text():
    return re.sub(r"\s+", " ", MASTER.read_text(encoding="utf-8").lower())


def has(text, phrase):
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


BRANDS = {"microsoft", "google", "oracle", "cisco", "adobe", "ibm", "apple", "amazon"}


def skill_match(skill, text):
    """All words of the skill on the resume, or, for 'X (A, B)' / 'X like A, B', any listed example."""
    m = EXAMPLE_MARK.search(skill)
    if m:
        head, tail = skill[:m.start()], skill[m.end():]
        examples = [e for e in re.split(r",|\bor\b|\band\b|/", tail.replace(")", " ")) if e.strip()]
        if any(_phrase_match(e, text) for e in examples):
            return True
        # A head that is only a brand ("Strong Microsoft skills, including Excel...") is not a match on its own:
        # Entra ID is not Excel (2026-12-01, Adient scored 86 on this).
        head_words = [w for w in re.findall(r"[a-z0-9+#.]+", head.lower()) if w not in FILLER]
        if head_words and all(w in BRANDS for w in head_words):
            return False
        return bool(head.strip()) and _phrase_match(head, text)
    # 'Okta, AD, and/or Entra ID' or 'automation or scripting': any one item counts.
    # Not for years or degree lines, so an 'or' never turns into claimed experience.
    if re.search(r"\band/or\b|\bor\b", skill, re.I) and not re.search(r"\byears?\b|\bdegree\b", skill, re.I):
        items = [e for e in re.split(r",|\band/or\b|\bor\b", skill, flags=re.I) if e.strip()]
        if len(items) > 1 and any(_phrase_match(re.sub(r"^\s*(and|with|experience with|hands-on experience with)\b", " ", e.strip(), flags=re.I), text) for e in items):
            return True
    return _phrase_match(skill, text)


# A maker or country in front of a name that is clear without it: US GAAP is GAAP, Microsoft Excel is Excel (2026-12-22).
# Only names that mean nothing else alone, so not Microsoft Access or Word.
SAME_NAME = re.compile(r"\b(?:(?:microsoft|ms) (?=(?:excel|powerpoint|power bi|sharepoint|outlook)\b)|u\.?s\.? (?=gaap\b))")
ADVANCED_EXCEL = re.compile(r"\badvanced (?=excel\b)")
EXCEL_DEPTH = re.compile(r"\b(pivot ?tables?|[xvh]lookups?|index[ /-]match|power (query|pivot)|vba|macros?)\b")


def _phrase_match(skill, text):
    s = re.sub(r"[()/,]", " ", skill.lower()).strip()
    s = SAME_NAME.sub("", re.sub(r"\s+", " ", s))
    if EXCEL_DEPTH.search(text):  # "advanced" is a claim of its own: the resume must show it
        s = ADVANCED_EXCEL.sub("", s)
    for k, v in ALIASES.items():
        if has(s, k):
            if has(text, v):
                return True
            s = re.sub(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", " ", s)
    words = [w.strip(".") for w in re.findall(r"[a-z0-9+#.]+", s) if w.strip(".") and w.strip(".") not in FILLER]
    if not words:
        return False
    return all(any(has(text, f) for f in _forms(w)) for w in words)


def _forms(w):
    """networking -> network, analysts -> analyst, and one or many: entry -> entries. Never adds meaning."""
    out = [w]
    if w.isalpha() and len(w) >= 4 and not w.endswith("s"):
        out.append(w[:-1] + "ies" if re.search(r"[^aeiou]y$", w) else w + "s")
    for suf in ("ing", "s", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            out.append(w[: -len(suf)])
    return out


# Attitude lines by their shape, so new wordings do not need a new SOFT phrase each time (2026-12-14).
ATTITUDE = re.compile(r"\b(mindset|attitude|self[- ]starter|drive to (succeed|learn|grow)|go[- ]getter|enthusias\w*|"
                      r"can[- ]do|team[- ]oriented|positive energy|sense of (humou?r|urgency|ownership)|motivated|"
                      r"desire to|work well (with|under)|professional demeanor|thrives?|energetic)\b", re.I)


def is_attitude(line):
    """True for a line about personality that names no tool, skill or certification from the resume side.
    A line naming one ("self-starter with Python and Splunk") is kept: the skill part still counts."""
    if not ATTITUDE.search(line or ""):
        return False
    body = re.sub(r"^\W*\w+", "", line)  # the first word is always capitalized, it proves nothing
    return not re.search(r"\b[A-Z][a-z]*[A-Z0-9]\w*|\b[A-Z]{2,}\b|\b[A-Z][a-z]{2,}|\d|\+", body) and not re.search(
        r"secur|network|cloud|script|program|linux|python|data|software|system|troubleshoot", line, re.I)


def is_soft(skill):
    s = skill.lower()
    if ZERO_YEARS.search(s) or is_attitude(skill):
        return True
    return any(re.search(rf"\b{re.escape(k)}", s) for k in SOFT)


def band(score):
    return next(name for cut, name in BANDS if score >= cut)


POSTING_RANK = ((r"\b(chief|ciso|cto|cio|cfo|vp|vice president|svp|evp|head of|director)\b", 4),
                (r"\b(senior|sr|lead|principal|staff)\b", 3), (r"\b(intern|internship|co-?op)\b", 0),
                (r"\b(junior|jr|entry|new grad)\b", 1), (r"\b(ii|iii|mid|intermediate)\b", 2))


def level_points(title, lvl, yrs, weight):
    """Level fit for someone past entry level: the posting's level next to the user's. -> (part, points, why)."""
    have, limit = field.years(), field.max_years()
    if isinstance(yrs, (int, float)) and yrs >= limit:
        return ("level_fit", 0, f"{yrs}+ years required, the user has about {have}")
    rank = next((r for pat, r in POSTING_RANK if re.search(pat, (title or "").lower())), None)  # "Senior Director" is 4
    if rank is None:
        rank = {"director": 4, "executive": 4, "lead": 3, "principal": 3, **field.RANK}.get(lvl)
    if rank is None and isinstance(yrs, (int, float)):
        rank = 1 if yrs <= 1 else 2 if yrs <= 4 else 3 if yrs <= 8 else 4
    if rank is None:
        return ("level_fit", round(weight * 0.6), "level not stated")
    d = rank - field.RANK[field.level()]
    pts, why = {0: (1.0, "at the user's level"), 1: (0.75, "one step up"), -1: (0.75, "one step below")}.get(
        d, (0.15, "well above the user's level") if d > 0 else (0.3, "well below the user's level"))
    return ("level_fit", round(weight * pts), why + (f", {yrs} years asked" if isinstance(yrs, (int, float)) else ""))


def score(facts, profile=None, text=None):
    profile = profile or load_profile()
    text = text if text is not None else resume_text()
    w = profile.get("scoring", {})
    W = {k: w.get(k, d) for k, d in (("role_match", 35), ("skills_match", 30), ("level_fit", 20),
                                      ("location_fit", 10), ("company_signals", 5))}
    parts = []

    # Role match
    title = facts.get("title", "")
    # Keep words inside parentheses ("Network Operations Center (NOC)") and split "Helpdesk" (2026-12-01).
    rt = re.sub(r"\b(help|service)desk\b", r"\1 desk", re.sub(r"[()]", " ", title), flags=re.I)
    # "SoC" written that way is a system-on-chip, not a Security Operations Center (Qualcomm hardware
    # intern matched "SOC Intern", 2026-12-08). Case-sensitive on purpose: "SOC" stays.
    rt = re.sub(r"\bSoCs?\b", "system on chip", rt)
    tw = set(jobkey.norm_title(rt).split())
    targets = titles.expand(profile.get("target_roles", []) + profile.get("target_jobs", []))  # every name (2026-12-08)
    exact = [r for r in targets if set(jobkey.norm_title(r).split()) <= tw]
    if exact:
        parts.append(("role_match", W["role_match"], f"title matches target role '{exact[0]}'"))
    elif tw & TRACK_WORDS:  # titles do not matter, only the field (The user, 2026-11-29)
        parts.append(("role_match", W["role_match"], f"security-track title ({', '.join(sorted(tw & TRACK_WORDS))})"))
    elif titles.similar(rt, titles.base_titles(profile)):  # same kind of role under another name (2026-12-15)
        parts.append(("role_match", round(W["role_match"] * 0.85),
                      f"same kind of role as target '{titles.similar(rt, titles.base_titles(profile))}'"))
    elif tw & ADJACENT_WORDS:
        pts = round(W["role_match"] * 0.6)
        parts.append(("role_match", pts, f"adjacent IT title ({', '.join(sorted(tw & ADJACENT_WORDS))})"))
    else:
        parts.append(("role_match", 0, "title is outside every target track"))

    # Skills: required 80%, preferred 20%
    soft = [s for s in (facts.get("required") or []) + (facts.get("preferred") or []) if is_soft(s)]
    req = [s for s in facts.get("required") or [] if not is_soft(s)]
    pref = [s for s in facts.get("preferred") or [] if not is_soft(s)]
    req_hit = [s for s in req if skill_match(s, text)]
    pref_hit = [s for s in pref if skill_match(s, text)]
    req_w, pref_w = W["skills_match"] * 0.8, W["skills_match"] * 0.2
    if req and pref:
        r_pts, p_pts = req_w * len(req_hit) / len(req), pref_w * len(pref_hit) / len(pref)
    elif req:
        r_pts, p_pts = W["skills_match"] * len(req_hit) / len(req), 0
    elif pref:
        r_pts, p_pts = W["skills_match"] * len(pref_hit) / len(pref), 0
    else:  # posting lists no skills: fit is unknown, not perfect
        r_pts, p_pts = W["skills_match"] * 0.5, 0
    miss_r = [s for s in req if s not in req_hit]
    miss_p = [s for s in pref if s not in pref_hit]
    why = f"required {len(req_hit)}/{len(req)}" if req else "no required skills listed"
    if not req and not pref:
        why = "posting lists no skills, half credit"
    why += f", preferred {len(pref_hit)}/{len(pref)}" if pref else ", no preferred listed"
    parts.append(("skills_match", round(r_pts + p_pts), why))

    # Level fit
    lvl = (facts.get("level") or "").lower()
    if not lvl:  # posting gave no level: read it from the title
        tl = title.lower()
        lvl = next((name for pat, name in ((r"\b(senior|sr|lead|principal|staff|manager)\b", "senior"),
                                           (r"\b(intern|internship|co-?op)\b", "intern"),
                                           (r"\b(junior|jr)\b", "junior"),
                                           (r"\b(entry|associate|assoc|new grad)\b", "entry"))
                    if re.search(pat, tl)), "")
    yrs = facts.get("years_required")
    if yrs == 0 and not lvl:  # posting says no experience needed
        lvl = "entry"
    etype = (facts.get("employment_type") or "").lower()
    want = (profile.get("employment_type") or "internship").lower()
    if not field.early_career():  # mid, senior and executive users (data/field.json "level")
        parts.append(level_points(title, lvl, yrs, W["level_fit"]))
    elif isinstance(yrs, (int, float)) and yrs >= 5:
        parts.append(("level_fit", 0, f"{yrs}+ years required (a dealbreaker: should not have reached scoring)"))
    elif lvl in ("mid", "senior") or (isinstance(yrs, (int, float)) and yrs >= 3):
        parts.append(("level_fit", round(W["level_fit"] * 0.15), f"{lvl or str(yrs) + ' years'} level, above the user's"))
    elif isinstance(yrs, (int, float)) and yrs >= 1:
        parts.append(("level_fit", round(W["level_fit"] * 0.5), f"{yrs} year(s) required"))
    elif lvl in ("intern", "entry") or etype == "internship":
        wanted = [t.lower() for t in profile.get("employment_types") or [want]]
        ok = (etype or want) in wanted or (lvl == "intern" and etype == "part-time")  # part-time wanted (2026-11-28)
        lv = W["level_fit"] if ok else round(W["level_fit"] * 0.7)
        note = "" if lv == W["level_fit"] else f", but {etype} not {'/'.join(wanted)}"
        parts.append(("level_fit", lv, f"{lvl or etype} level{note}"))
    elif lvl == "junior":
        parts.append(("level_fit", round(W["level_fit"] * 0.75), "junior level"))
    else:
        parts.append(("level_fit", round(W["level_fit"] * 0.5), "level not stated"))

    # Location fit
    mode = (facts.get("work_mode") or "").lower()
    loc = (facts.get("location") or "").lower()
    home = [l.lower().split(",")[0].replace(" area", "") for l in profile.get("locations", []) if l.lower() != "remote"]
    # Suburbs and metro names in data/field.json local_terms count as home too, as whole words
    # (2026-12-15: Downers Grove and Romeoville scored as relocation for a Chicago user).
    near = field.load().get("local_terms") or []
    if mode == "remote":
        parts.append(("location_fit", W["location_fit"], "fully remote"))
    elif any(h and h in loc for h in home) or (near and re.search(field.place_pattern(near), loc)):
        parts.append(("location_fit", W["location_fit"], f"{mode or 'on site'} in a profile location"))
    elif loc or mode:
        parts.append(("location_fit", round(W["location_fit"] * 0.3),
                      f"{mode or 'on site'} in {facts.get('location') or 'unstated place'}: relocation, only if pay supports it"))
    else:
        parts.append(("location_fit", round(W["location_fit"] * 0.5), "location not stated"))

    # Company signals
    sig, why = 0.0, []
    for key, share, label in (("pay_listed", 0.4, "pay listed"), ("direct_employer", 0.4, "direct employer"),
                              ("named_contact", 0.2, "named contact")):
        if facts.get(key) and not (key == "direct_employer" and facts.get("staffing_agency")):
            sig += W["company_signals"] * share
            why.append(label)
    if facts.get("staffing_agency"):
        why.append("staffing agency")
    parts.append(("company_signals", round(sig), ", ".join(why) or "no positive signals"))

    total = min(100, sum(p for _, p, _ in parts))
    return {"score": total, "band": band(total), "parts": parts, "weights": W,
            "missing_required": miss_r, "missing_preferred": miss_p, "soft": soft}


def render(facts, res):
    lines = [f"{res['score']}/100 {res['band'].upper()}: {facts.get('title', '')}"]
    for k, pts, why in res["parts"]:
        lines.append(f"  {k:<16}{pts:>3}/{res['weights'][k]:<3} {why}")
    if res["missing_required"]:
        lines.append(f"  missing required: {', '.join(res['missing_required'])}")
    if res["missing_preferred"]:
        lines.append(f"  missing preferred (never rejects): {', '.join(res['missing_preferred'])}")
    if res["soft"]:
        lines.append(f"  not scored (soft skills, show them in the cover letter): {', '.join(res['soft'])}")
    return "\n".join(lines)


def ghost_advice(facts, tid="", history=None):
    """Lines of the separate ghost/repost advisory, or [] when there is nothing to judge. Never part of the score."""
    import liveness
    history = liveness.read_history() if history is None else history
    row = dict(next((r for r in history if tid and r.get("id") == tid), {}))
    for col, key in (("company", "company"), ("role", "title"), ("posted_date", "posted_date")):
        row[col] = row.get(col) or facts.get(key) or ""
    g = liveness.ghost_signals(row, facts.get("posting_text") or "", history)
    known = row["posted_date"] or (history and row["company"])
    return liveness.ghost_lines(g) if g["ghost_score"] or known else []


def save(tid, facts, res, advice=()):
    import tracker
    rows = tracker.load()
    row = next((r for r in rows if r["id"] == tid), None)
    if not row:
        raise SystemExit(f"tracker id {tid} not found")
    row["fit_score"], row["score_band"] = str(res["score"]), res["band"]
    tracker.save(rows)
    SCORES.mkdir(parents=True, exist_ok=True)
    body = [f"# Score: {row['company']} | {row['role']} ({tid})", "", "```", render(facts, res), "```", "",
            "Facts used (extracted from the posting):", "```",
            json.dumps({k: v for k, v in facts.items() if k != "posting_text"}, indent=1), "```"]
    if advice:  # after the facts: skill_gaps.py reads the first block that follows "Facts used"
        body += ["", *advice]
    (SCORES / f"{tid}.md").write_text("\n".join(body) + "\n", encoding="utf-8")


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    facts = json.loads(argv[0])
    res = score(facts)
    print(render(facts, res))
    advice = ghost_advice(facts, "".join(argv[argv.index("--save") + 1:][:1]) if "--save" in argv else "")
    if advice:
        print("\n" + "\n".join(advice))
    if "--save" in argv:
        tid = argv[argv.index("--save") + 1]
        try:
            save(tid, facts, res, advice)
        except Exception as e:  # tracker.Blocked, missing id
            print(f"not saved: {e}")
            return 1
        print(f"saved: tracker {tid} fit_score={res['score']} score_band={res['band']}, data/scores/{tid}.md")
        if res["score"] >= 70:  # the user wants every 70+ packet built without asking (2026-12-15)
            print(f"NEXT: build the packet for {tid} now: read .claude/skills/tailor-application/SKILL.md "
                  "and follow it for this id. Do not ask the user to start it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
