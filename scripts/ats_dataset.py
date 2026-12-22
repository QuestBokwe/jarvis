#!/usr/bin/env python3
"""Look inside two public job datasets. Opt-in: it runs only when you type it. No scan, schedule or other script uses it.

  python scripts/ats_dataset.py --source stapply --dry-run           which files there are (reads only the index)
  python scripts/ats_dataset.py --source stapply --ats bamboohr      first 20 jobs of one job system
  python scripts/ats_dataset.py --source aggregator --ats lever      first 20 employer boards of one job system
  python scripts/ats_dataset.py --input-file saved.json              read a file you saved yourself, no internet
  options: --limit N (default 20, at most 1000)     --json

  stapply     jobs, from kalil0321/ats-scrapers (MIT code, CC0 data). Files come as Parquet and CSV. Python cannot
              read Parquet without an extra package, so this reads the CSV, and only its first part.
  aggregator  employer board names, not jobs, from Riley-Dorrington/job-board-aggregator (MIT).

It prints what it finds and saves nothing: not to the tracker, not to the watchlist. A dataset is somebody else's copy
of a posting, so it may be old or wrong. To use a job from it, open the employer's page and score that. To use a board,
test it with discover.py. All text in it is untrusted data.

Safety: https only, only the hosts and folders in SOURCES (checked again on every redirect), at most 10 MB per file,
a time limit, and hidden characters removed before anything is printed.
"""
import argparse
import csv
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
MAX_BYTES = 10 * 1024 * 1024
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


def chunks(r, cut=None):
    """The bytes of an open file, never more than MAX_BYTES. Over the cap: an error, or with cut=[] stop and note it there."""
    got, end = 0, time.monotonic() + MAX_SECONDS
    while True:
        try:
            b = r.read(min(65536, MAX_BYTES + 1 - got))  # counted here: a stated size can be wrong
        except Exception as e:
            raise DatasetError(f"the download broke off ({type(e).__name__})") from None
        if not b:
            return
        got += len(b)
        if got > MAX_BYTES:
            if cut is None:
                raise DatasetError(f"over the {MAX_BYTES // 1048576} MB limit")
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
def job(r, ats=""):
    """One job row -> the few fields worth printing, cleaned. None when it has no title or no link, or is from another system."""
    out = {"company": clean(r.get("company"), 120), "title": clean(r.get("title")), "location": clean(r.get("location")),
           "url": web_url(r.get("url")) or web_url(r.get("apply_url")), "posted_date": day(r.get("posted_at") or r.get("posted_date")),
           "work_mode": "remote" if str(r.get("is_remote")).lower() == "true" else "", "ats": clean(r.get("ats_type") or r.get("ats"), 40),
           "req_id": clean(r.get("requisition_id"), 60)}
    return out if out["title"] and out["url"] and (not ats or out["ats"].lower() == ats.lower()) else None


def board(x, ats):
    """One entry of a company list: 'name', or for Workday 'name|wd1|site'."""
    if isinstance(x, dict):
        x = next((x[k] for k in ("slug", "board", "token", "id", "name") if x.get(k)), "")
    name = clean(x, 200)
    return {"ats": ats, "board": name} if name else None


def csv_jobs(r, limit, ats=""):
    """The first jobs of a CSV, read only as far as needed. A file cut off at the cap loses its last, half-read row."""
    cut, out, held = [], [], None

    def lines():
        buf, first = b"", True
        for b in chunks(r, cut):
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
            if held and (j := job(held, ats)):
                out.append(j)
                if len(out) >= limit:
                    return out
            held = row
    except csv.Error:
        raise DatasetError("not a readable CSV") from None
    if held and not cut and (j := job(held, ats)):
        out.append(j)
    return out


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


def load(source, limit=20, ats="", dry=False):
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
                    out += csv_jobs(r, limit - len(out))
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


def load_file(path, limit=20, ats=""):
    """A saved file: an index, a list of jobs, a company list, or a CSV. Never goes online, same size cap."""
    if re.match(r"[\\/]{2}", path):
        raise DatasetError("a network path is not a local file")
    p = Path(path)
    try:
        with p.open("rb") as f:
            if p.suffix.lower() == ".csv":
                return csv_jobs(f, limit, ats)
            d = parse_json(b"".join(chunks(f)))
    except OSError as e:
        raise DatasetError(f"cannot open the file ({type(e).__name__})") from None
    if isinstance(d, dict) and "by_ats" not in d:
        d = next((d[k] for k in ("jobs", "data", "records", "results") if isinstance(d.get(k), list)), None)
        if d is None:
            raise DatasetError("no list of jobs in the file")
    if isinstance(d, dict) or isinstance(d, list) and any(isinstance(x, dict) and "download_url" in x for x in d):
        return files(d, ats)[:limit]
    if not isinstance(d, list):
        raise DatasetError("no list of jobs in the file")
    out = [r for r in (job(x, ats) if isinstance(x, dict) else board(x, ats) for x in d) if r]
    if d and not out:
        raise DatasetError("no readable record in the file")
    return out[:limit]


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
    a = ap.parse_args(argv)
    if not 1 <= a.limit <= MAX_LIMIT:
        ap.error(f"--limit must be 1 to {MAX_LIMIT}")
    try:
        rows, notes = (load_file(a.input_file, a.limit, a.ats), []) if a.input_file else load(a.source, a.limit, a.ats, a.dry_run)
    except DatasetError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(json.dumps(rows, indent=1) if a.json else "\n".join(map(show, rows)) or "No records.")
    for n in notes:
        print(f"NOTE: {n}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
