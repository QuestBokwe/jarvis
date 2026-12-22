#!/usr/bin/env python3
"""Look inside two public job datasets. Opt-in: it runs only when you type it. No scan, schedule or other script uses it.

  python scripts/ats_dataset.py --source stapply --dry-run           which files there are (reads only the index)
  python scripts/ats_dataset.py --source stapply --ats bamboohr      first 20 jobs of one job system
  python scripts/ats_dataset.py --source aggregator --ats lever      first 20 employer boards of one job system
  python scripts/ats_dataset.py --input-file saved.json              read a file you saved yourself, no internet
  options: --limit N (default 20, at most 1000)     --json     --max-mb N (of each CSV, default 10, at most 50)

  python scripts/ats_dataset.py --source stapply --ats bamboohr --filter --days 14      only jobs that fit you
      --filter      the checks of the other scanners: age, place, skills, dealbreakers, level, already tracked.
                    It reads on until --limit jobs match. --json then prints one job per line
      --days N      posted in the last N days (default 14). 0: only the tracker's own limit (45 days, summer jobs 90)
      --check-live  ask the job system about each match and drop the closed ones. "unknown" is kept

  stapply     jobs, from kalil0321/ats-scrapers (MIT code, CC0 data). Files come as Parquet and CSV. Python cannot
              read Parquet without an extra package, so this reads the CSV, and only its first part.
  aggregator  employer board names, not jobs, from Riley-Dorrington/job-board-aggregator (MIT).

It prints what it finds and saves nothing: not to the tracker, watchlist or reject list. A dataset is somebody else's copy
of a posting, so it may be old or wrong. To use a job from it, open the employer's page and score that. To use a board,
test it with discover.py. All text in it is untrusted data.

Safety: https only, only the hosts and folders in SOURCES (checked again on every redirect), at most 10 MB per file
(a CSV: --max-mb), a time limit, and hidden characters removed before anything is printed.
"""
import argparse
import contextlib
import csv
import itertools
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ats_adapters import clean, day, web_url  # noqa: E402

REPO = "Riley-Dorrington/job-board-aggregator"
SOURCES = {  # first address, then every (host, folder) a file may come from
    "stapply": ("https://storage.stapply.ai/jobs/v1/manifest.json", (("storage.stapply.ai", "/jobs/v1"),)),
    "aggregator": (f"https://api.github.com/repos/{REPO}/contents/data",
                   (("api.github.com", f"/repos/{REPO}/contents/data"), ("raw.githubusercontent.com", f"/{REPO}/main/data")))}
DATA = Path(__file__).resolve().parent.parent / "data"  # --filter reads the profile and resume here
MAX_BYTES = 10 * 1024 * 1024
MAX_MB = 50  # the most --max-mb can ask for
TIMEOUT = 20  # seconds without an answer
MAX_SECONDS = 90  # for one whole file, so a slow drip cannot hang it
MAX_HOPS = 3
MAX_FILES = 5  # data files opened per run
MAX_LIMIT = 1000


class DatasetError(Exception):
    """Something the user should read. Never holds page text."""


# ---------- download ----------
def check_url(url, source):
    """-> the address, or DatasetError when it is not exactly one we allow."""
    def no(why):
        raise DatasetError(f"refused an address: {why}")
    if not isinstance(url, str) or not re.fullmatch(r"[\x21-\x7e]{1,500}", url) or "\\" in url:
        no("not a plain web address")
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        no("not a plain web address")
    if u.scheme != "https":
        no("not https")
    if "@" in u.netloc or port not in (None, 443):
        no("a user name or unusual port in it")
    if u.query or u.fragment or "%" in u.path or "//" in u.path or {".", ".."} & set(u.path.split("/")):
        no("unusual path")
    if not any(u.hostname == host and (u.path == folder or u.path.startswith(folder + "/")) for host, folder in SOURCES[source][1]):
        no("not on the allowed list for this source")
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # None: urllib raises the 3xx instead of following it
        return None


def _open(url):
    req = urllib.request.Request(url, headers={"User-Agent": "jarvis-dataset/1.0", "Accept-Encoding": "identity"})
    return urllib.request.build_opener(_NoRedirect).open(req, timeout=TIMEOUT)


def open_url(url, source):
    """Open an allowed address. A redirect is followed by hand, after the same check."""
    for _ in range(MAX_HOPS + 1):
        check_url(url, source)
        try:
            r = _open(url)
        except urllib.error.HTTPError as e:
            code, where = e.code, e.headers.get("Location") if e.headers else None
            e.close()
            if code in (301, 302, 303, 307, 308) and where:
                url = urljoin(url, where)
                continue
            raise DatasetError(f"HTTP {code}") from None
        except (OSError, ValueError) as e:
            raise DatasetError(f"no answer ({type(e).__name__})") from None
        if (r.headers.get("Content-Encoding") or "identity").lower() != "identity":
            r.close()
            raise DatasetError("the file came compressed, which is not read here")
        return r
    raise DatasetError("too many redirects")


def chunks(r, cut=None, cap=None):
    """The bytes of an open file, never more than cap (MAX_BYTES). Over it: an error, or with cut=[] stop and note it there."""
    cap = cap or MAX_BYTES
    got, end = 0, time.monotonic() + MAX_SECONDS
    while True:
        try:
            b = r.read(min(65536, cap + 1 - got))  # counted here: a stated size can be wrong
        except Exception as e:
            raise DatasetError(f"the download broke off ({type(e).__name__})") from None
        if not b:
            return
        got += len(b)
        if got > cap:
            if cut is None:
                raise DatasetError(f"over the {cap // 1048576} MB limit")
            cut.append(True)
            return
        yield b
        if time.monotonic() > end:
            raise DatasetError("too slow, stopped")


def parse_json(data):
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise DatasetError("not valid JSON") from None


def read_json(url, source):
    with open_url(url, source) as r:
        return parse_json(b"".join(chunks(r)))


# ---------- records ----------
def job(r, ats="", text=False):
    """One job row -> the few fields worth printing, cleaned. None when it has no title or no link, or is from another system.
    text=True adds the description as it came, for filter_jobs() to clean and read. It is never printed."""
    out = {"company": clean(r.get("company"), 120), "title": clean(r.get("title")), "location": clean(r.get("location")),
           "url": web_url(r.get("url")) or web_url(r.get("apply_url")), "posted_date": day(r.get("posted_at") or r.get("posted_date")),
           "work_mode": "remote" if str(r.get("is_remote")).lower() == "true" else "", "ats": clean(r.get("ats_type") or r.get("ats"), 40),
           "req_id": clean(r.get("requisition_id"), 60)}
    if text:
        out["description"] = r.get("description") or r.get("body") or ""
    return out if out["title"] and out["url"] and (not ats or out["ats"].lower() == ats.lower()) else None


def board(x, ats):
    """One entry of a company list: 'name', or for Workday 'name|wd1|site'."""
    if isinstance(x, dict):
        x = next((x[k] for k in ("slug", "board", "token", "id", "name") if x.get(k)), "")
    name = clean(x, 200)
    return {"ats": ats, "board": name} if name else None


def csv_rows(r, ats="", cap=None, cut=None, text=False):
    """The jobs of a CSV one by one, read only as far as they are asked for. A file cut off at the cap loses its last,
    half-read row, and cut gets an entry."""
    cut, held = [] if cut is None else cut, None

    def lines():
        buf, first = b"", True
        for b in chunks(r, cut) if cap is None else chunks(r, cut, cap):
            *full, buf = (buf + b).split(b"\n")
            for ln in full:
                yield ln.decode("utf-8-sig" if first else "utf-8", "replace") + "\n"
                first = False
        if buf:
            yield buf.decode("utf-8-sig" if first else "utf-8", "replace")
    try:
        rows = csv.DictReader(lines())
        if not {"title", "url"} <= set(rows.fieldnames or ()):
            raise DatasetError("the CSV has no title and url columns")
        for row in rows:
            if held and (j := job(held, ats, text)):
                yield j
            held = row
    except csv.Error:
        raise DatasetError("not a readable CSV") from None
    if held and not cut and (j := job(held, ats, text)):
        yield j


def csv_jobs(r, limit, ats="", cap=None):
    """The first jobs of a CSV."""
    return list(itertools.islice(csv_rows(r, ats, cap), limit))


def files(index, ats=""):
    """The data files an index names -> [{ats, kind, url, rows, bytes}]. Nothing is opened here."""
    out = []
    if isinstance(index, dict) and isinstance(index.get("by_ats"), dict):
        for name, e in index["by_ats"].items():
            if isinstance(e, dict):
                kind = "csv" if e.get("csv") else "parquet" if e.get("parquet") else "?"
                out.append({"ats": clean(name, 40), "kind": kind, "url": e.get(kind), "rows": e.get("rows"),
                            "bytes": e.get("size_bytes" if kind == "csv" else "parquet_size_bytes")})
    elif isinstance(index, list) and any(isinstance(e, dict) and "download_url" in e for e in index):
        for e in index:
            m = re.fullmatch(r"([a-z0-9]+)_companies(_clean)?\.json", str(e.get("name"))) if isinstance(e, dict) else None
            if m:  # the other files there are lookup tables
                out.append({"ats": m[1], "kind": "json", "url": e.get("download_url"), "rows": None, "bytes": e.get("size")})
    else:
        raise DatasetError("the index does not have the expected shape")
    for f in out:
        f["url"] = clean(f["url"], 500)
        f["rows"], f["bytes"] = (v if type(v) is int else None for v in (f["rows"], f["bytes"]))
    if ats:
        out = [f for f in out if f["ats"].lower() == ats.lower()]
        if not out:
            raise DatasetError("no file for that job system. --dry-run lists them")
    if not out:
        raise DatasetError("the index names no data files")
    return out


def load(source, limit=20, ats="", dry=False, cap=None):
    """-> (records, notes). Raises DatasetError when nothing could be read: a failure is not 'no jobs'."""
    index = files(read_json(SOURCES[source][0], source), ats)
    if dry:
        return index[:limit], []
    out, notes, worked = [], [], 0
    for n, f in enumerate(index):
        if len(out) >= limit:
            break
        if n >= MAX_FILES:
            notes.append(f"stopped after {MAX_FILES} files. Pick one job system with --ats")
            break
        try:
            if f["kind"] not in ("csv", "json"):
                raise DatasetError("only a Parquet file is offered. Python needs an extra package (pyarrow or duckdb) to read it")
            if f["kind"] == "csv":
                with open_url(f["url"], source) as r:
                    out += csv_jobs(r, limit - len(out), cap=cap)
            else:
                d = read_json(f["url"], source)
                if not isinstance(d, list):
                    raise DatasetError("not a list")
                out += [b for b in (board(x, f["ats"]) for x in d) if b][:limit - len(out)]
            worked += 1
        except DatasetError as e:
            notes.append(f"{f['ats']}: {e}")
    if not worked:
        raise DatasetError("no file could be read. " + "; ".join(notes))
    return out, notes


def open_file(path):
    if re.match(r"[\\/]{2}", path):
        raise DatasetError("a network path is not a local file")
    try:
        return Path(path).open("rb")
    except OSError as e:
        raise DatasetError(f"cannot open the file ({type(e).__name__})") from None


def is_csv(path):
    return Path(path).suffix.lower() == ".csv"


def saved_json(f):
    """A saved JSON file -> its list, or the index it holds."""
    d = parse_json(b"".join(chunks(f)))
    if isinstance(d, dict) and "by_ats" not in d:
        d = next((d[k] for k in ("jobs", "data", "records", "results") if isinstance(d.get(k), list)), None)
        if d is None:
            raise DatasetError("no list of jobs in the file")
    return d


def is_index(d):
    return isinstance(d, dict) or isinstance(d, list) and any(isinstance(x, dict) and "download_url" in x for x in d)


def load_file(path, limit=20, ats="", cap=None):
    """A saved file: an index, a list of jobs, a company list, or a CSV. Never goes online, same size cap."""
    with open_file(path) as f:
        if is_csv(path):
            return csv_jobs(f, limit, ats, cap)
        d = saved_json(f)
    if is_index(d):
        return files(d, ats)[:limit]
    if not isinstance(d, list):
        raise DatasetError("no list of jobs in the file")
    out = [r for r in (job(x, ats) if isinstance(x, dict) else board(x, ats) for x in d) if r]
    if d and not out:
        raise DatasetError("no readable record in the file")
    return out[:limit]


# ---------- --filter ----------
def _csv_stream(r, name, ats, cap, notes):
    """csv_rows() with descriptions. Jobs read before a file breaks off still count: the break becomes a note."""
    cut, n = [], 0
    usual = csv.field_size_limit(MAX_MB * 1048576)  # Python stops at 128 KB: one long description would end the file. The cap still holds
    try:
        for j in csv_rows(r, ats, cap, cut, text=True):
            n += 1
            yield j
    except DatasetError as e:
        if not n:
            raise
        notes.append(f"{name}: {e}. The jobs before that were checked")
    finally:
        csv.field_size_limit(usual)  # it is one setting for the whole program
    if cut:
        mb = (cap or MAX_BYTES) // 1048576
        notes.append(f"{name}: only the first {mb} MB were read." + (f" --max-mb reads more, up to {MAX_MB}" if mb < MAX_MB else ""))


def source_jobs(ats="", cap=None, notes=None):
    """Every stapply job, file after file. The next file is opened only when more jobs are asked for."""
    notes, worked = [] if notes is None else notes, 0
    for n, f in enumerate(files(read_json(SOURCES["stapply"][0], "stapply"), ats)):
        if n >= MAX_FILES:
            notes.append(f"stopped after {MAX_FILES} files. Pick one job system with --ats")
            break
        try:
            if f["kind"] != "csv":
                raise DatasetError("no CSV is offered, and only CSV is read here")
            with open_url(f["url"], "stapply") as r:
                yield from _csv_stream(r, f["ats"], "", cap, notes)
            worked += 1
        except DatasetError as e:
            notes.append(f"{f['ats']}: {e}")
    if not worked:
        raise DatasetError("no file could be read. " + "; ".join(notes))


def file_jobs(path, ats="", cap=None, notes=None):
    """Every job of a saved CSV or JSON file."""
    with open_file(path) as f:
        if is_csv(path):
            yield from _csv_stream(f, "file", ats, cap, [] if notes is None else notes)
            return
        d = saved_json(f)
    if is_index(d) or not isinstance(d, list) or any(isinstance(x, str) for x in d):
        raise DatasetError("--filter needs a list of jobs. This file holds board or file names, not jobs")
    yield from (j for x in d if isinstance(x, dict) and (j := job(x, ats, text=True)))


def _tracked():
    """The tracker's rows. tracker.load() would first turn a lone tracker.csv into a database, and this only reads."""
    import tracker
    if not tracker.DB.exists():
        return tracker._read_csv(tracker.FILE) if tracker.FILE.exists() else []
    try:
        return tracker.load()
    except tracker.Blocked as e:
        raise DatasetError(str(e)) from None


def _live(url):
    """-> 'open', 'closed' or 'unknown'. Anything odd is unknown, never closed."""
    import liveness
    if re.search(r"[\[\]{}]", url):  # curl would read these as a pattern and ask for many pages
        return "unknown"
    try:
        return liveness.check(url)[0]
    except Exception:  # an answer in a shape liveness.py does not expect
        return "unknown"


def _drop_closed(hits):
    import liveness
    out = []
    for i, c in enumerate(hits):
        if i and liveness.plan(c["url"]):
            time.sleep(liveness.GAP)
        c["live"] = _live(c["url"])
        if c["live"] != "closed":
            out.append(c)
    return out


def filter_jobs(raw_rows, days=14, tracker_rows=None, check_live=False, limit=None):
    """job(..., text=True) rows -> (candidates, counts), through the same checks as feeds.py. Reads raw_rows one at a time
    and stops at limit matches. Saves nothing. employer_url stays empty: this is a copy, not the employer's page."""
    import jobspy_scout as js
    import rejects
    import tracker
    import watchlist as wl
    try:
        profile = json.loads((DATA / "profile.json").read_text(encoding="utf-8"))
        words = js.field_words(profile.get("target_roles", []) + profile.get("target_jobs", []))
        skills = js.resume_terms((DATA / "master_resume.md").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise DatasetError(f"cannot read your profile and resume ({type(e).__name__}). Run: jarvis onboard") from None
    tracked = list(_tracked() if tracker_rows is None else tracker_rows)
    known, seen, hits = rejects.load(), set(), []
    st = dict.fromkeys(("read", "fresh", "near", "fit", "dealbreaker", "over_level", "dup", "stale", "closed"), 0)
    for r in raw_rows:
        st["read"] += 1
        age = tracker._age(r["posted_date"])
        if days and (age is None or age > days):
            continue
        st["fresh"] += 1
        c = {"company": r["company"], "role": r["title"], "source": "stapply", "url": r["url"], "employer_url": "",
             "posted_date": r["posted_date"], "location": r["location"], "work_mode": r["work_mode"]}
        key = (c["company"].lower() or c["url"], c["role"].lower())
        if key in seen or not wl.local_ok(c):  # place first: a far-away copy must not hide a near one
            continue
        seen.add(key)
        st["near"] += 1
        c["_text"] = clean(r.get("description"), 60000)
        if not js.fit(c["role"], c["_text"], skills, words):
            continue
        st["fit"] += 1
        kept, n_known, new = js.screen([c], known, save=False)
        st["dealbreaker"] += n_known + len(new)
        kept, over = js.drop_over_level(kept)
        st["over_level"] += over
        res = js.classify(tracked, kept)
        st["dup"] += res["dup"]
        st["stale"] += res["stale"]
        hits += res["pass"]
        # classify() only compares jobs handed over together, so each match joins the rows the next one is compared with
        tracked += [dict.fromkeys(tracker.COLS, "") | tracker.enrich(dict(h)) | {"id": f"_hit{len(hits)}"} for h in res["pass"]]
        if limit and len(hits) >= limit:
            break
    if check_live:
        found = len(hits)
        hits = _drop_closed(hits)
        st["closed"] = found - len(hits)
    return hits, st


def summary(st, n, days):
    return (f"Dataset: {st['read']} jobs read, {st['fresh']} {f'from the last {days} days' if days else 'of any age'}, {st['near']} remote, local or "
            f"intern, {st['fit']} fit, {n} match. Dropped: {st['dup']} tracked or repeated, {st['stale']} too old or undated, {st['dealbreaker']} dealbreakers, "
            f"{st['over_level']} over level, {st['closed']} closed. These are copies: check the employer's page before scoring.")


def show_hit(c):
    return (f"- {c['company']} | {c['role']} | {c['posted_date']} | {c['location'] or c['work_mode']} | FIND IT | {c['url']}"
            + (f" | {c['live']}" if "live" in c else ""))


def show(r):
    if "kind" in r:
        size = f"{r['bytes'] / 1048576:.1f} MB" if r["bytes"] is not None else "size unknown"
        return f"- {r['ats']} | {r['kind']} | {'' if r['rows'] is None else str(r['rows']) + ' jobs, '}{size} | {r['url']}"
    if "board" in r:
        return f"- {r['ats'] or '?'} | {r['board']}"
    return f"- {r['company']} | {r['title']} | {r['posted_date'] or 'no date'} | {r['location'] or r['work_mode']} | {r['url']}"


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Look inside a public job dataset. Prints records, saves nothing.")
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--source", choices=sorted(SOURCES))
    where.add_argument("--input-file", help="a JSON or CSV file on this computer; nothing is downloaded")
    ap.add_argument("--ats", default="", help="only this job system, like greenhouse")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--dry-run", action="store_true", help="list the data files, download none of them")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--max-mb", type=int, default=10, help=f"read at most this much of each CSV (1 to {MAX_MB}, default %(default)s)")
    ap.add_argument("--filter", action="store_true", help="only jobs that pass Jarvis's own checks")
    ap.add_argument("--days", type=int, help="with --filter: posted in the last N days (default 14, 0 = no such check)")
    ap.add_argument("--check-live", action="store_true", help="with --filter: drop matches whose job system says closed")
    a = ap.parse_args(argv)
    if not 1 <= a.limit <= MAX_LIMIT:
        ap.error(f"--limit must be 1 to {MAX_LIMIT}")
    if not 1 <= a.max_mb <= MAX_MB:
        ap.error(f"--max-mb must be 1 to {MAX_MB}")
    if not a.filter and (a.check_live or a.days is not None):
        ap.error("--days and --check-live only work with --filter")
    if a.filter and a.source == "aggregator":
        ap.error("--filter needs jobs. aggregator holds board names, not jobs: use --source stapply")
    if a.filter and a.dry_run:
        ap.error("--filter does not go with --dry-run, which lists files and reads no jobs")
    days = 14 if a.days is None else a.days
    if days < 0:
        ap.error("--days must be 0 or more")
    cap, notes = a.max_mb * 1048576, []
    try:
        if a.filter:
            with contextlib.closing(file_jobs(a.input_file, a.ats, cap, notes) if a.input_file else source_jobs(a.ats, cap, notes)) as jobs:
                hits, st = filter_jobs(jobs, days, check_live=a.check_live, limit=a.limit)
        elif a.input_file:
            rows = load_file(a.input_file, a.limit, a.ats, cap)
        else:
            rows, notes = load(a.source, a.limit, a.ats, a.dry_run, cap)
    except DatasetError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    if a.filter:
        for c in hits:
            print(json.dumps(c) if a.json else show_hit(c))
        print(summary(st, len(hits), days), file=sys.stderr)
    else:
        print(json.dumps(rows, indent=1) if a.json else "\n".join(map(show, rows)) or "No records.")
    for n in notes:
        print(f"NOTE: {n}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
