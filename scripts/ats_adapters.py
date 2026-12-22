#!/usr/bin/env python3
"""Public job feeds of seven job systems: Workable, SmartRecruiters, BambooHR, Recruitee, Rippling, Pinpoint, Breezy.

  python scripts/ats_adapters.py <system> <board name>     read one board and list its jobs (saves nothing)

watchlist.py uses this for every employer whose "ats" is one of ADAPTERS. A watchlist entry looks like
  {"company": "Acme", "ats": "bamboohr", "slug": "acme"}
The slug is the board's own name: acme.bamboohr.com, or the first part of the path after ats.rippling.com.

Read only, no key, no login. Everything a feed returns is untrusted data: tags and hidden characters are removed,
links must be http(s), and a date that cannot be read stays empty. A feed that fails or has the wrong shape
raises an error, so source_health can report it. It never looks like "no jobs".
"""
import html
import re
import sys
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

SR_MAX = 500  # SmartRecruiters postings read per employer per run
DETAIL_MAX = 30  # newest job pages opened per employer per run, for feeds that list no dates
DETAIL_FAILS = 3  # this many failures in a row: the site is refusing, stop asking

HOST_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")  # goes in front of a domain: one plain label
PATH_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.%+-]{0,80}")  # same rule as discover.SLUG
JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,120}")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
HIDDEN = re.compile(r"[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb\ud800-\udfff\U000e0000-\U000e007f]")


class BadFeed(ValueError):
    """The board answered, but not with the list it should have."""


# ---------- untrusted values -> safe ones ----------
def clean(v, cap=300):
    """Any value -> one line of plain text. Lists, objects and true/false become ''."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return ""
    s = html.unescape(html.unescape(str(v)))
    s = re.sub(r"<[^<>]+>", " ", s)
    return re.sub(r"\s+", " ", HIDDEN.sub("", CONTROL.sub(" ", s))).strip()[:cap]


def day(v):
    """A date, date-time or Unix time -> YYYY-MM-DD, or '' when it is not a real date."""
    try:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if v < 1e8:  # before 1973: not a posting date
                return ""
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc).strftime("%Y-%m-%d")
        m = re.match(r"\s*(\d{4}-\d{2}-\d{2})(?!\d)", v) if isinstance(v, str) else None
        return date.fromisoformat(m[1]).isoformat() if m else ""
    except (ValueError, OverflowError, OSError):
        return ""


def web_url(v):
    """An http(s) link, or ''."""
    s = v.strip() if isinstance(v, str) else ""
    if not s or len(s) > 2000 or re.search(r"[\s\\<>\"']", s) or CONTROL.search(s) or HIDDEN.search(s):
        return ""
    try:
        u = urlsplit(s)
        return s if u.scheme.lower() in ("http", "https") and u.hostname and not u.username else ""
    except ValueError:
        return ""


def _d(v):
    return v if isinstance(v, dict) else {}


def _list(v, what):
    if not isinstance(v, list):
        raise BadFeed(f"{what}: no job list in the answer")
    return v


def _id(v):
    s = str(v) if isinstance(v, (str, int)) and not isinstance(v, bool) else ""
    return s if JOB_ID.fullmatch(s) else ""


def _join(*parts, sep=", "):
    """Cleaned parts without blanks and repeats."""
    return sep.join(dict.fromkeys(p for p in map(clean, parts) if p))


def _mode(remote=False, hybrid=False, onsite=False, text=""):
    """Only what the posting says. Nothing said = ''."""
    if remote is True or re.search(r"\bremote\b", text, re.I) and not re.search(r"\b(not|no|non)[- ]remote\b", text, re.I):
        return "remote"
    return "hybrid" if hybrid is True else "onsite" if onsite is True else ""


def _job(title, url, location="", posted="", mode="", text="", req="", **private):
    """Same row as the other boards in watchlist.py. Names that start with _ stay inside the scan."""
    role = clean(title)
    if not role:
        raise BadFeed("a job without a title")
    row = {"role": role, "source": "watchlist", "url": url, "employer_url": url, "location": location,
           "posted_date": day(posted), "work_mode": mode, "_text": clean(text, 60000)}
    if clean(req):
        row["req_id"] = clean(req, 60)
    return row | private


def _rows(items, make):
    """One bad record is skipped. When not one record can be read, the feed itself has changed: say so."""
    out = []
    for j in items:
        try:
            if isinstance(j, dict):
                out.append(make(j))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    if items and not out:
        raise BadFeed("no readable job in the answer")
    return out


# ---------- the seven systems: (board name, get) -> rows ----------
def workable(slug, get):
    def make(j):
        code = _id(j.get("shortcode"))
        return _job(j.get("title"), f"https://apply.workable.com/{slug}/j/{code}/" if code else web_url(j.get("url")),
                    _join(j.get("city"), j.get("state"), j.get("country")), j.get("published_on") or j.get("created_at"),
                    _mode(j.get("telecommuting")), j.get("description"))
    d = _d(get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"))
    return _rows(_list(d.get("jobs"), "Workable"), make)


def smartrecruiters(slug, get):
    """US postings only: big employers list thousands abroad. The text comes later, from _sr_detail in watchlist.py."""
    base, out, seen = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings", [], set()

    def make(j):
        i, loc = _id(j.get("id")), _d(j.get("location"))
        where = clean(loc.get("fullLocation")) or _join(loc.get("city"), loc.get("region"), clean(loc.get("country")).upper())
        return _job(j.get("name"), f"https://jobs.smartrecruiters.com/{slug}/{i}" if i else "", where, j.get("releasedDate"),
                    _mode(loc.get("remote"), loc.get("hybrid")), req=j.get("refNumber"),
                    **({"_sr_detail": f"{base}/{i}"} if i else {}))
    for off in range(0, SR_MAX, 100):
        page = _d(get(f"{base}?country=us&limit=100&offset={off}"))
        items = _list(page.get("content"), "SmartRecruiters")
        new = [r for r in _rows(items, make) if not r["url"] or r["url"] not in seen]
        out += new
        seen |= {r["url"] for r in new}
        total = page.get("totalFound")
        if not new or (off + 100 >= total if isinstance(total, int) else len(items) < 100):
            break
    return out


def bamboohr(slug, get):
    base = f"https://{slug}.bamboohr.com/careers"

    def make(j):
        i, loc, ats = _id(j.get("id")), _d(j.get("location")), _d(j.get("atsLocation"))
        where = _join(loc.get("city"), loc.get("state")) or _join(ats.get("city"), ats.get("state") or ats.get("province"), ats.get("country"))
        kind = clean(j.get("locationType"))  # 0 on site, 1 remote, 2 hybrid
        return _job(j.get("jobOpeningName"), f"{base}/{i}" if i else "", where, j.get("datePosted"),
                    _mode(j.get("isRemote") is True or kind == "1", kind == "2", kind == "0"),
                    **({"_more": f"{base}/{i}/detail", "_order": i} if i else {}))

    def more(row, d):
        j = _d(_d(_d(d).get("result")).get("jobOpening"))
        if not j:
            raise BadFeed("BambooHR: no job in the answer")
        row["posted_date"], row["_text"] = day(j.get("datePosted")), clean(j.get("description"), 60000)
    return _rows(_list(_d(get(f"{base}/list")).get("result"), "BambooHR"), make), more


def recruitee(slug, get):
    def make(j):
        locs = [x for x in j["locations"] if isinstance(x, dict)] if isinstance(j.get("locations"), list) else []
        where = _join(*(_join(x.get("city"), x.get("state"), x.get("country")) or x.get("name") for x in locs), sep="; ") \
            or clean(j.get("location")) or _join(j.get("city"), j.get("country"))
        name = _id(j.get("slug"))
        return _job(j.get("title"), web_url(j.get("careers_url")) or (f"https://{slug}.recruitee.com/o/{name}" if name else ""),
                    where, j.get("published_at") or j.get("created_at"), _mode(j.get("remote"), j.get("hybrid"), j.get("on_site")),
                    f"{clean(j.get('description'), 60000)} {clean(j.get('requirements'), 60000)}")
    items = _list(_d(get(f"https://{slug}.recruitee.com/api/offers/")).get("offers"), "Recruitee")
    live = [j for j in items if not isinstance(j, dict) or j.get("status") in (None, "", "published")]
    return _rows(live, make)


def rippling(slug, get):
    api = f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs"

    def make(j):
        i, where = _id(j.get("uuid")), clean(_d(j.get("workLocation")).get("label") or j.get("workLocation"))
        return _job(j.get("name"), web_url(j.get("url")) or (f"https://ats.rippling.com/{slug}/jobs/{i}" if i else ""), where,
                    j.get("createdOn"), _mode(text=where), **({"_more": f"{api}/{i}"} if i else {}))

    def more(row, d):
        d = _d(d)
        if not d.get("name") and not d.get("uuid"):
            raise BadFeed("Rippling: no job in the answer")
        text = d.get("description")  # {"company": ..., "role": ...}: the role part is the posting
        text = " ".join(clean(text.get(k), 60000) for k in ("role", "company")) if isinstance(text, dict) else text
        row["posted_date"], row["_text"] = day(d.get("createdOn")), clean(text, 60000)
    out = {}
    for r in _rows(_list(get(api), "Rippling"), make):  # a job in three cities is listed three times
        k = r.get("_more") or r["url"] or id(r)
        if k in out:
            out[k]["location"] = _join(*out[k]["location"].split("; "), r["location"], sep="; ")
            out[k]["work_mode"] = out[k]["work_mode"] or r["work_mode"]
        else:
            out[k] = r
    return list(out.values()), more


def pinpoint(slug, get):
    """The feed has the full text but no posting date. The job page is asked for that (see fill_dates)."""
    home = f"https://{slug}.pinpointhq.com"

    def make(j):
        job, loc = _d(j.get("job")), _d(j.get("location")) or _d(_d(j.get("job")).get("location"))
        path = j.get("path") if isinstance(j.get("path"), str) else ""
        own = home + path if re.fullmatch(r"(/[A-Za-z0-9_-]+){1,6}", path) else ""
        kind = re.sub(r"[^a-z]", "", clean(j.get("workplace_type")).lower())
        text = " ".join(clean(j.get(k), 60000) for k in ("description", "key_responsibilities_header", "key_responsibilities",
                                                         "skills_knowledge_expertise_header", "skills_knowledge_expertise"))
        return _job(j.get("title"), web_url(j.get("url")) or own, _join(loc.get("name"), loc.get("city"), loc.get("province")), "",
                    _mode(kind == "remote", kind == "hybrid", kind == "onsite"), text, j.get("requisition_id") or job.get("requisition_id"),
                    **({"_page": own} if own else {}))
    return _rows(_list(_d(get(f"{home}/postings.json")).get("data"), "Pinpoint"), make)


def breezy(slug, get):
    def make(j):
        loc, name = _d(j.get("location")), _id(j.get("friendly_id")) or _id(j.get("id"))
        state, country = (_d(loc.get(k)).get("name") or loc.get(k) for k in ("state", "country"))
        return _job(j.get("name"), web_url(j.get("url")) or (f"https://{slug}.breezy.hr/p/{name}" if name else ""),
                    _join(loc.get("city"), state, country) or clean(loc.get("name")), j.get("published_date"),
                    _mode(loc.get("is_remote"), text=clean(loc.get("name"))), j.get("description"))
    return _rows(_list(get(f"https://{slug}.breezy.hr/json?verbose=true"), "Breezy"), make)


# name -> (reader, rule for the board name)
ADAPTERS = {"workable": (workable, PATH_SLUG), "smartrecruiters": (smartrecruiters, PATH_SLUG), "rippling": (rippling, PATH_SLUG),
            "bamboohr": (bamboohr, HOST_SLUG), "recruitee": (recruitee, HOST_SLUG), "pinpoint": (pinpoint, HOST_SLUG),
            "breezy": (breezy, HOST_SLUG)}


def fill_dates(rows, get, more, page_date, likely):
    """Some lists carry no posting date, and a job without one never passes the scan. Open the newest likely jobs."""
    todo = [r for r in rows if not r["posted_date"] and (r.get("_more") or r.get("_page")) and likely(r["role"])]
    todo.sort(key=lambda r: int(r["_order"]) if str(r.get("_order", "")).isdecimal() else 0, reverse=True)
    worked, failed, last = 0, 0, None
    for r in todo[:DETAIL_MAX]:
        try:
            if r.get("_more"):
                more(r, get(r["_more"]))
            else:
                r["posted_date"] = day(page_date(r["_page"]))
            worked, failed = worked + 1, 0
        except Exception as ex:  # one dead job page must not lose the board
            last, failed = ex, failed + 1
            if failed >= DETAIL_FAILS:
                break
    if last and not worked:  # every page refused: that is a broken source, not a board without new jobs
        raise last


def fetch(emp, get, page_date=lambda url: "", skip=lambda title: False, likely=lambda title: True):
    """-> rows for one watchlist employer.
    get(url) -> parsed JSON, raising on any HTTP error. page_date(url) -> the date on a job page.
    skip(title): leave this job out. likely(title): worth opening the job page for its date."""
    read, rule = ADAPTERS[emp["ats"]]
    slug = str(emp.get("slug") or "")
    slug = slug.lower() if rule is HOST_SLUG else slug
    if not rule.fullmatch(slug):  # it becomes part of the address: nothing that could lead to another site
        raise BadFeed("bad board name in the watchlist")
    got = read(slug, get)
    rows, more = got if isinstance(got, tuple) else (got, None)
    rows = [{"company": emp["company"]} | r for r in rows if not skip(r["role"])]
    fill_dates(rows, get, more, page_date, likely)
    return [{k: v for k, v in r.items() if k not in ("_more", "_page", "_order")} for r in rows]


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) != 2 or argv[0] not in ADAPTERS:
        print(__doc__ + "\nSystems: " + ", ".join(ADAPTERS))
        return 1
    import source_health
    import watchlist
    try:
        rows = watchlist.fetch({"company": argv[1], "ats": argv[0], "slug": argv[1]}, None)
    except Exception as ex:
        print(f"Could not read this board: {source_health.why(ex)}")
        return 1
    for r in rows:
        print(f"- {r['role']} | {r['posted_date'] or 'no date'} | {r['location'] or r['work_mode']} | {r['url']}")
    print(f"{len(rows)} jobs.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
