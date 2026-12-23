#!/usr/bin/env python3
"""Grow the employer watchlist by itself. Added 2026-12-14 (The user: "if the job scan finds a new employer job
website, add it", and "a lot of AI agents to search the web for job boards").

  python scripts/discover.py                     every link the scans and the GitHub lists have seen -> new employers
  python scripts/discover.py --file <list.txt>   links an agent found, one per line: Company | URL
  python scripts/discover.py check <url>         what one link is, and whether it is already on the list
  python scripts/discover.py slices [n]          this run's search areas for the board-hunt skill (they rotate)
  python scripts/discover.py added [days]        employers added lately
  options: --max N  boards tested per run (default 40)     --dry  test, add nothing
           --by-hand  with --file: save the employers whose careers page Jarvis can't scan to data/job-boards.md

A link only counts when it is on a job system Jarvis can read. Before an employer is added, its own public
feed is read once, and it must list a US job in the user's field (data/field.json) at the user's level. Staffing
agencies are left out. Links come from web pages, so they are data: only the board name is taken from
them, and only known job-system addresses are ever opened.
"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jobkey  # noqa: E402
import rejects  # noqa: E402
import field  # noqa: E402

STATE = ROOT / "data" / "discover_state.json"
ONBOARD_LINKS = ROOT / "data" / "onboard" / "employer-links.txt"  # what onboarding found for this user
BY_HAND = ROOT / "data" / "job-boards.md"
MAX_TESTS = 40
MAX_WORKDAY = 220  # each one adds about 10 slow seconds to every morning scan
MAX_WORKDAY_OWN = 260  # the shipped list nearly fills the first 220: places for employers found for this user (2026-12-22)
MAX_SECONDS = 420  # then stop testing and save; the rest waits for the next run
RETRY_DAYS = {"no match": 45, "empty": 21, "error": 5, "staffing": 365}
SLUG = r"[A-Za-z0-9][A-Za-z0-9_.%+-]{0,80}"
# Words that are pages of the job system itself, not an employer.
NOT_A_BOARD = {"embed", "v1", "api", "jobs", "job", "search", "company", "static", "careers", "assets", "j", "o", "widget"}
STAFFING = re.compile(r"\b(staffing|recruit(ing|ment|ers?)|talent (solutions|partners)|temp(orary)? agency|jobot|cybercoders|"
                      r"robert half|insight global|teksystems|apex systems|randstad|kforce|adecco|manpower|motion recruitment|"
                      r"collabera|revature|dice|lensa|jobgether|crossing hurdles)\b", re.I)
WANTED = field.regex("field_terms", r"\b(security|cyber\w*|soc|iam|identity|access management|grc|information technology|it|help ?desk|service desk|"
                    r"desktop|technical support|network\w*|systems? (admin\w*|analyst|engineer)|cloud|devops|site reliability|"
                    r"infrastructure|noc|data (analyst|science)|software engineer\w*|backend)\b")


# ---------- a link -> the board behind it ----------
def parse(url):
    """-> watchlist entry without the company name, or None. Nothing here is guessed."""
    u = urlparse((url or "").strip())
    host, parts = (u.hostname or "").lower(), [unquote(p) for p in u.path.split("/") if p]
    own = re.fullmatch(r"([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.(bamboohr\.com|recruitee\.com|pinpointhq\.com|breezy\.hr)", host)
    if u.scheme not in ("http", "https") or not parts and not own and not host.endswith(".icims.com"):
        return None

    def slug(ats, s):
        return {"ats": ats, "slug": s} if re.fullmatch(SLUG, s or "") and s.lower() not in NOT_A_BOARD else None
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        m = re.search(r"[?&]for=([A-Za-z0-9_-]+)", url)
        return slug("greenhouse", m[1] if m else parts[0])
    if host == "boards-api.greenhouse.io" and parts[:2] == ["v1", "boards"] and len(parts) > 2:
        return slug("greenhouse", parts[2])
    if host == "jobs.lever.co":
        return slug("lever", parts[0])
    if host == "jobs.ashbyhq.com":
        return slug("ashby", parts[0])
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
        return slug("smartrecruiters", parts[0])
    if host == "apply.workable.com":
        return slug("workable", parts[0])
    if host == "ats.rippling.com":
        rest = parts[1:] if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]) else parts  # /en-GB/acme/jobs
        return slug("rippling", rest[0]) if rest else None
    if own and own[1] not in ("www", "app", "support", "help", "docs", "developer", "developers", "blog", "status", "marketing"):
        return slug({"bamboohr.com": "bamboohr", "recruitee.com": "recruitee", "pinpointhq.com": "pinpoint", "breezy.hr": "breezy"}[own[2]], own[1])
    if re.fullmatch(r"[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com", host):
        rest = [p for p in parts if not re.fullmatch(r"[a-z]{2}(-[A-Za-z]{2})?", p)]
        if rest[:2] == ["wday", "cxs"]:
            rest = rest[3:]
        if rest and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", rest[0]) and rest[0].lower() not in ("job", "wday"):
            return {"ats": "workday", "host": host, "tenant": host.split(".")[0], "site": rest[0]}
    if re.fullmatch(r"[a-z0-9-]+\.icims\.com", host) and host not in ("www.icims.com", "login.icims.com", "media.icims.com"):
        return {"ats": "icims", "host": host}
    if re.fullmatch(r"recruiting\d*\.(ultipro|ukg)\.(com|ca)", host) and len(parts) >= 3 and parts[1] == "JobBoard" \
            and re.fullmatch(r"[A-Za-z0-9]{3,30}", parts[0]) and re.fullmatch(r"[0-9a-f-]{36}", parts[2]):
        return {"ats": "ukg", "host": host, "tenant": parts[0], "board": parts[2]}
    m = re.search(r"/hcmUI/CandidateExperience/[^/]+/sites/([A-Za-z0-9_-]{1,60})(/|$|\?)", u.path)
    if re.fullmatch(r"[a-z0-9.-]+\.oraclecloud\.com", host) and m:
        return {"ats": "oracle", "host": host, "site": m[1]}
    return None


def key(e):
    """Same board, whatever the spelling of the link."""
    return ":".join(str(e.get(k, "")).lower() for k in ("ats", "slug", "host", "tenant", "site", "board") if e.get(k))


def name_for(company, e):
    """The name from the scan, else the board's own name made readable."""
    c = re.sub(r"\s+", " ", re.sub(r"[^\w\s&.,'()/+-]", "", company or "")).strip(" -.,")
    if c and len(c) <= 60 and not c.lower().startswith("http"):
        return c
    s = e.get("slug") or e.get("tenant") or re.sub(r"^(careers|jobs|us)-", "", e.get("host", "").split(".")[0])
    return re.sub(r"[-_.]+", " ", s).strip().title() if s.islower() else s


# ---------- where links come from ----------
def _walk(obj):
    """Every dict inside a saved scan file."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def saved_links():
    """(company, url) from every file a scan left behind, and from the tracker."""
    data = ROOT / "data"
    files = [f for pat in ("*.jsonl", "scout_runs/*.jsonl", "jobspy_hits_*.json", "workday_hits.json", "fresh_items.json",
                           "scout_rejects.json") for f in data.glob(pat) if not f.name.endswith("-sources.jsonl")]
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
            docs = [json.loads(ln) for ln in text.splitlines() if ln.strip()] if f.suffix == ".jsonl" else [json.loads(text)]
        except (OSError, ValueError):
            continue
        for d in _walk(docs):
            for k in ("employer_url", "url"):
                if isinstance(d.get(k), str) and d[k].startswith("http"):
                    yield str(d.get("company") or ""), d[k]
    import tracker
    for r in tracker.load():
        yield r["company"], r["employer_url"] or r["url"]


def list_links():
    """(company, url) for every open security or IT internship on the GitHub lists, fresh or not."""
    import github_lists as gl
    import tracker
    for label, url, kind in gl.LISTS:
        try:
            rows = gl.normalize(kind, gl.get(url), tracker.today())
        except Exception as ex:
            print(f"WARN: {label}: {type(ex).__name__}", file=sys.stderr)
            continue
        for r in rows:
            if r.get("active") and (label in gl.CYBER_ONLY or WANTED.search(r.get("title", ""))):
                yield r.get("company_name", ""), gl.clean_url(r.get("url"))


def file_links(path):
    """Company | URL lines from an agent. Anything else on a line is ignored."""
    for ln in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r"https?://[^\s|)\]>\"']+", ln)
        if m:
            yield re.sub(r"^\s*(?:[*#|-]+\s*)?(?:\d+[.)]\s+)?", "", ln[:m.start()]).strip(" |-\t"), m[0]


def onboard_links():
    """The employers onboarding found. Every scan offers them again: tested ones are skipped, the rest get their turn."""
    return list(file_links(ONBOARD_LINKS)) if ONBOARD_LINKS.exists() else []


def by_hand(links):
    """[(company, url)]: employers Jarvis can't scan at all, each once."""
    links = [(c, u) for c, u in links if c and re.match(r"https?://", u or "")]
    done = {jobkey.norm_company(c) for c, u in links if parse(u)}
    done |= {jobkey.norm_company(e["company"]) for e in _read(watchlist_file(), {"employers": []})["employers"]}  # scanned already
    out = []
    for company, url in links:
        name = jobkey.norm_company(company)
        if name not in done and not rejects.banned(company, url):
            done.add(name)
            out.append((company, url))
    return out


def save_by_hand(rows, today=None):
    """Add them to data/job-boards.md, the list the user checks by hand. -> how many were new."""
    old = BY_HAND.read_text(encoding="utf-8") if BY_HAND.exists() else "# Job boards to check by hand\n\n"
    new = [(c, u) for c, u in rows if f"| {u} |" not in old]
    if new:
        BY_HAND.parent.mkdir(parents=True, exist_ok=True)
        BY_HAND.write_text(old.rstrip("\n") + ("\n\n" if "\n- " not in old else "\n") + "".join(
            f"- {today or date.today()} | {c.replace('|', '/')} | {u} | employer careers page | open it and search by hand\n"
            for c, u in new), encoding="utf-8")
    return len(new)


# ---------- the watchlist ----------
def _read(path, empty):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty


def _write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def titles_similar(role):
    import titles
    return titles.similar(role)


def test_board(e, fetch=None):
    """Read the employer's own feed once. -> (verdict, number of fitting US jobs, example title)."""
    import jobspy_scout as js
    import watchlist as wl
    try:
        jobs = (fetch or wl.fetch)(e, None)
    except Exception as ex:
        import source_health
        return "error", 0, source_health.why(ex)
    if not jobs:
        return "empty", 0, ""
    fit = [j for j in jobs if (WANTED.search(j["role"]) or titles_similar(j["role"])) and not js.wrong_level_or_field(" " + j["role"].lower() + " ")
           and not wl.abroad(j.get("location", ""))]
    return ("ok", len(fit), fit[0]["role"]) if fit else ("no match", 0, "")


def run(links, why, limit=MAX_TESTS, dry=False, fetch=None, today=None, own=()):
    """own: links found for this user (onboarding, an agent, the user), which may use the extra Workday places.
    -> {"added": [...], "seen": n, "known": n, "waiting": n, "tested": n, "left out": {verdict: n}, "no room": [company]}"""
    import watchlist
    today, t0 = today or date.today(), time.monotonic()
    wl = json.loads(watchlist.FILE.read_text(encoding="utf-8"))
    have = {key(e) for e in wl["employers"]}
    names = {(jobkey.norm_company(e["company"]), e["ats"]) for e in wl["employers"]}
    state = _read(STATE, {})
    found, out = {}, {"added": [], "seen": 0, "known": 0, "waiting": 0, "tested": 0, "left out": {}, "no room": []}
    own = list(own)
    mine = {key(e) for e in (parse(url) for _, url in own) if e}
    for company, url in own + list(links):
        e = parse(url)
        if not e or rejects.banned(company or e.get("slug"), url):
            continue
        k = key(e)
        hit = found.setdefault(k, {"e": e, "names": {}, "n": 0})
        hit["n"] += 1
        if company:
            hit["names"][company] = hit["names"].get(company, 0) + 1
    out["seen"] = len(found)
    order = sorted(found.items(), key=lambda kv: -kv[1]["n"])  # boards that keep coming up are tested first
    workday = sum(e["ats"] == "workday" for e in wl["employers"])
    todo = []
    for k, hit in order:
        e = hit["e"]
        company = name_for(max(hit["names"], key=hit["names"].get) if hit["names"] else "", e)
        if k in have or (jobkey.norm_company(company), e["ats"]) in names:
            out["known"] += 1
            continue
        old = state.get(k)
        if old and today < date.fromisoformat(old["date"]) + timedelta(days=RETRY_DAYS.get(old["verdict"], 30)):
            out["known"] += 1
            continue
        if e["ats"] == "workday" and workday >= (MAX_WORKDAY_OWN if k in mine else MAX_WORKDAY):
            out["no room"].append(company)  # not "next time": nothing frees a place
            continue
        if len(todo) >= limit:
            out["waiting"] += 1
            continue
        verdict, n, example = ("staffing", 0, "") if STAFFING.search(company) else (None, 0, "")
        todo.append((k, e, company, verdict))
        have.add(k)
        names.add((jobkey.norm_company(company), e["ats"]))
        workday += e["ats"] == "workday"

    def one(t):
        k, e, company, verdict = t
        if verdict:
            return verdict, 0, ""
        if time.monotonic() - t0 > MAX_SECONDS:
            return "waiting", 0, ""
        return test_board({"company": company} | e, fetch)
    # Workday answers one request at a time, so it gets one worker and never holds up the others.
    with ThreadPoolExecutor(6) as fast, ThreadPoolExecutor(1) as slow:
        jobs = [(slow if t[1]["ats"] == "workday" else fast).submit(one, t) for t in todo]
        results = [j.result() for j in jobs]
    for (k, e, company, _), (verdict, n, example) in zip(todo, results):
        if verdict == "waiting":
            out["waiting"] += 1
            continue
        out["tested"] += verdict != "staffing"
        if not dry:
            state[k] = {"company": company, "verdict": verdict, "date": today.isoformat()}
        if verdict != "ok":
            out["left out"][verdict] = out["left out"].get(verdict, 0) + 1
            continue
        row = {"company": company} | e | {"why": f"{why}, {plural(n, 'fitting job')} on {today.isoformat()}", "added": today.isoformat()}
        out["added"].append(row | {"n": n, "example": example})
    if not dry:
        if out["added"]:  # read again right before writing: a hand edit meanwhile must survive
            now = json.loads(watchlist.FILE.read_text(encoding="utf-8"))
            mine = {key(e) for e in now["employers"]}
            now["employers"] += [{k: v for k, v in a.items() if k not in ("n", "example")} for a in out["added"] if key(a) not in mine]
            _write(watchlist.FILE, now)
        _write(STATE, state)
    return out


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def report(out, dry=False):
    lines = [f"{plural(out['seen'], 'board')} seen, {out['known']} already known, {out['tested']} tested, "
             f"{len(out['added'])} {'would be added' if dry else 'added'}"
             + (f", {out['waiting']} left for next time" if out["waiting"] else "") + "."]
    if out["left out"]:
        lines.append("Left out: " + ", ".join(f"{n} {k}" for k, n in sorted(out["left out"].items())))
    if out["no room"]:
        lines.append(f"The Workday list is full, so {plural(len(out['no room']), 'employer')} did not fit: {', '.join(out['no room'][:15])}"
                     + (" and others" if len(out["no room"]) > 15 else "") + ". Check their careers pages by hand.")
    lines += [f"+ {a['company']} ({a['ats']}): {plural(a['n'], 'fitting job')}, like \"{a['example'][:70]}\"" for a in out["added"]]
    return "\n".join(lines)


def watchlist_file():
    import watchlist
    return watchlist.FILE


def added(days=7, today=None):
    import watchlist
    cut = ((today or date.today()) - timedelta(days=days)).isoformat()
    return [e for e in json.loads(watchlist.FILE.read_text(encoding="utf-8"))["employers"] if e.get("added", "") >= cut]


# ---------- search areas for the agents ----------
AREAS = tuple(field.get("discovery_areas", ("cybersecurity vendors and managed detection (MSSP) companies", "identity and access management vendors and consultancies",
         "compliance, audit and GRC companies", "hospitals and health systems", "health insurers and healthcare software",
         "property, life and auto insurers", "banks and credit unions", "fintech and payments", "universities and colleges",
         "large employers in the user's home state", "employers in the user's nearest big city",
         "electric, gas and water utilities", "retail and consumer brands", "restaurants, hotels and travel",
         "manufacturers and industrial companies", "logistics, airlines and transport", "telecom, data center and hosting companies",
         "remote-first software companies", "AI and developer-tool companies", "IT service providers (MSPs) that hire remote help desk",
         "media, gaming and sports companies", "real estate and construction companies", "pharma and biotech",
         "state, county and city agencies that do not need citizenship", "nonprofits and school systems")))
SYSTEMS = ("job-boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com", "myworkdayjobs.com", "jobs.smartrecruiters.com",
           "apply.workable.com", "icims.com", "recruiting.ultipro.com", "oraclecloud.com")


def slices(n=5, today=None):
    """n areas for this run. They move on every day, so all areas come round."""
    import titles
    today = today or date.today()
    profile = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    start = today.toordinal() * n
    roles = titles.rotate(titles.all_titles(profile, "interns"), 5) + titles.rotate(titles.all_titles(profile, "jobs"), 5)
    return [{"area": AREAS[(start + i) % len(AREAS)], "systems": [SYSTEMS[(start + i + j) % len(SYSTEMS)] for j in range(3)],
             "titles": [roles[(i * 3 + j) % len(roles)] for j in range(5)]} for i in range(n)]


def _opt(argv, name, default):
    if name in argv:
        i = argv.index(name)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return default


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = list(argv)
    limit, path = int(_opt(argv, "--max", MAX_TESTS)), _opt(argv, "--file", None)
    dry, hand = "--dry" in argv, "--by-hand" in argv
    cmd = next((a for a in argv if not a.startswith("--")), "")
    if cmd == "check":
        import watchlist
        e = parse(argv[argv.index("check") + 1])
        have = {key(x): x["company"] for x in json.loads(watchlist.FILE.read_text(encoding="utf-8"))["employers"]}
        print("Not a job system I can read." if not e else f"{e}\n" + (f"Already on the list: {have[key(e)]}" if key(e) in have else "New."))
    elif cmd == "slices":
        i = argv.index("slices")
        print(json.dumps(slices(int(argv[i + 1]) if len(argv) > i + 1 else 5), indent=1))
    elif cmd == "added":
        i = argv.index("added")
        rows = added(int(argv[i + 1]) if len(argv) > i + 1 else 7)
        print("\n".join(f"{e['added']} {e['company']} ({e['ats']}): {e['why']}" for e in rows) or "None added.")
    elif cmd:
        print(__doc__)
        return 1
    elif path:
        if not Path(path).exists():
            print(f"No such file: {path}")
            return 1
        links = list(file_links(path))
        print(report(run([], "found by a web search agent", limit, dry, own=links), dry))
        rows = by_hand(links) if hand else []
        if rows:
            if not dry:
                save_by_hand(rows)
            print(f"{plural(len(rows), 'employer')} only have a careers page Jarvis can't scan. Listed in data/job-boards.md to check by hand: "
                  + ", ".join(c for c, _ in rows))
    else:
        print(report(run(list(saved_links()) + list(list_links()), "found by a job scan", limit, dry, own=onboard_links()), dry))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
