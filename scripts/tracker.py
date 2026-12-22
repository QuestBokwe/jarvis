#!/usr/bin/env python3
"""The job tracker. SQLite (data/tracker.db) is the source of truth; data/tracker.csv is a
read-only mirror rewritten after every change, so skills can keep reading the CSV.
Never hand-edit either file. If tracker.csv is edited by hand anyway, writes stop until
you run import-csv (keep the hand edits) or export (discard them).

  python scripts/tracker.py add '{"id":"acm-soc-261112","company":"Acme","role":"SOC Analyst","status":"found"}'
  python scripts/tracker.py update acm-soc-261112 status=applied date_applied=2026-11-12
  python scripts/tracker.py list [status]
  python scripts/tracker.py check                 row count, plus data problems
  python scripts/tracker.py match '{"company":..,"role":..,"url":..,"posted_date":..}'
        gate a candidate BEFORE scoring or tailoring: duplicate, stale, aggregator-only
  python scripts/tracker.py dupes                 duplicate pairs already in the tracker
  python scripts/tracker.py dupes --fuzzy [--threshold 88]
        look-alike pairs with a score (0 to 100) that plain dupes misses. Advice only, changes nothing
  python scripts/tracker.py search <words>        jobs containing every word, best match first
  python scripts/tracker.py show <id>             every field of one row
  python scripts/tracker.py due [days]            deadlines, interviews, follow-ups, next actions, soonest first
  python scripts/tracker.py export [path]         write the CSV mirror (default data/tracker.csv)
  python scripts/tracker.py import-csv            replace the database from tracker.csv (backs up first)

Identity rules live in scripts/jobkey.py (normalized company + req id or normalized title).
"""
import contextlib
import csv
import difflib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jobkey  # noqa: E402
import rejects  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
FILE = DATA / "tracker.csv"
DB = DATA / "tracker.db"
COLS = ["id", "company", "role", "source", "url", "date_found", "date_applied", "status",
        "contact_name", "contact_email", "last_contact", "next_action", "next_action_date",
        "fit_score", "notes", "employer_url", "req_id", "posted_date", "verified_date", "deadline",
        "location", "pay", "work_mode", "resume_version", "interview_date", "follow_up_date", "score_band"]
DATE_COLS = {"date_found", "date_applied", "last_contact", "next_action_date", "posted_date",
             "verified_date", "deadline", "interview_date", "follow_up_date"}
WORK_MODES = {"", "remote", "hybrid", "onsite"}
ACTIVE = {"found", "shortlisted", "prepared", "awaiting_approval", "applied", "confirmed",
          "assessment", "interview", "offer"}
MAX_AGE_DAYS = 45
# Summer internships open in early fall and stay open for months (The user, 2026-12-01).
SUMMER_MAX_AGE_DAYS = 90
STATUSES = {"found", "shortlisted", "prepared", "applied", "confirmed", "assessment",
            "interview", "offer", "rejected", "ghosted", "skipped", "awaiting_approval", "withdrawn"}


COLDEF = "TEXT NOT NULL DEFAULT ''"


class Blocked(Exception):
    pass


class _Closing(sqlite3.Connection):
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def _conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10, factory=_Closing)
    cols = ", ".join(f'"{x}" {COLDEF}' for x in COLS[1:])
    c.execute(f'CREATE TABLE IF NOT EXISTS jobs (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, {cols})')
    c.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    have = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    for x in COLS:  # schema grows in place when a column is added later
        if x not in have:
            c.execute(f'ALTER TABLE jobs ADD COLUMN "{x}" {COLDEF}')
    return c


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def _read_csv(path):
    with path.open(newline="", encoding="utf-8") as f:
        return [{c: (r.get(c) or "") for c in COLS} for r in csv.DictReader(f)]


def _write_db(rows):
    with _conn() as c:
        c.execute("DELETE FROM jobs")
        q = f'INSERT INTO jobs ({", ".join(chr(34) + x + chr(34) for x in COLS)}) VALUES ({", ".join("?" * len(COLS))})'  # fixed column names, values are bound  # nosec B608
        c.executemany(q, [[r.get(x, "") or "" for x in COLS] for r in rows])


def export(path=None):
    path = Path(path) if path else FILE
    rows = _read_db()
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)
    if path == FILE:
        with _conn() as c:
            c.execute("INSERT OR REPLACE INTO meta VALUES ('csv_sha', ?)", (_sha(FILE),))
    return len(rows)


def _read_db():
    with _conn() as c:
        cur = c.execute(f'SELECT {", ".join(chr(34) + x + chr(34) for x in COLS)} FROM jobs ORDER BY seq')  # fixed column names, values are bound  # nosec B608
        return [dict(zip(COLS, r)) for r in cur.fetchall()]


def import_csv():
    if DB.exists():
        shutil.copy2(DB, DB.with_name(f"tracker.db.before-import-{today().isoformat()}"))
    rows = _read_csv(FILE) if FILE.exists() else []
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)) or not all(ids):
        raise Blocked("tracker.csv has blank or repeated ids. Fix them, then rerun import-csv.")
    _write_db(rows)
    export()
    return len(rows)


def load():
    """Rows from the database. First run migrates tracker.csv. Refuses if the CSV was hand-edited."""
    if not DB.exists():
        if FILE.exists():
            shutil.copy2(FILE, FILE.with_name(f"tracker.backup-{today().isoformat()}.csv"))
            n = import_csv()
            print(f"migrated {n} rows from tracker.csv into tracker.db (CSV backed up)", file=sys.stderr)
        return _read_db()
    with _conn() as c:
        r = c.execute("SELECT v FROM meta WHERE k='csv_sha'").fetchone()
    if FILE.exists() and r and r[0] != _sha(FILE):
        raise Blocked("tracker.csv was changed outside tracker.py. Run `tracker.py import-csv` to keep "
                      "those edits, or `tracker.py export` to discard them.")
    return _read_db()


def bad_value(k, v):
    if k in DATE_COLS and v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return f"{k} must be YYYY-MM-DD, got '{v}'"
    if k == "work_mode" and v not in WORK_MODES:
        return "work_mode must be remote, hybrid, or onsite"
    if k == "status" and v not in STATUSES:
        return f"bad status {v}"
    return ""


def today():
    return date.fromisoformat(os.environ["JARVIS_TODAY"]) if os.environ.get("JARVIS_TODAY") else date.today()


def enrich(row):
    """Fill employer_url and req_id from the url when the url is the employer's own page."""
    if not row.get("employer_url") and jobkey.source_kind(row.get("url")) == "employer":
        row["employer_url"] = row["url"]
    if not row.get("req_id"):
        row["req_id"] = jobkey.req_id(row.get("employer_url") or "")
    return row


def find_dup(rows, cand):
    return next((r for r in rows if r["id"] == cand.get("id") or jobkey.same_job(r, cand)), None)


def _age(d):
    try:
        return (today() - date.fromisoformat(d)).days
    except (TypeError, ValueError):
        return None


def max_age(cand):
    """90 days for a summer internship (summer in the title, or term "summer" from the employer page), else 45."""
    summer = "summer" in (cand.get("role") or "").lower() or (cand.get("term") or "").lower() == "summer"
    return SUMMER_MAX_AGE_DAYS if summer else MAX_AGE_DAYS


def needs_packet(rows):
    """Open 70+ rows with an employer page and no packet yet: The user wants each one built without being asked."""
    out = []
    for r in rows:
        try:
            score = float(r.get("fit_score") or 0)
        except ValueError:
            continue
        late = r.get("deadline") and r["deadline"] < today().isoformat()
        age = _age(r.get("posted_date"))
        if (r["status"] == "found" and score >= 70 and r.get("employer_url") and not late
                and (age is None or age <= max_age(r))):
            out.append(r)
    return sorted(out, key=lambda r: -float(r["fit_score"]))


def gate(rows, cand):
    """Fixed order: duplicate, then freshness, then source. Returns (exit_code, lines)."""
    cand = enrich({c: "" for c in COLS} | cand)
    if site := rejects.banned_job(cand):
        return 4, [f"BANNED: {site} is on the user's banned list. Do not score or show it."]
    dup = find_dup(rows, cand)
    if dup:
        return 3, [f"DUPLICATE of {dup['id']} (status {dup['status']}). Do not score or tailor."]
    out = []
    if cand["deadline"] and _age(cand["deadline"]) is not None and _age(cand["deadline"]) > 0:
        return 4, [f"STALE: deadline {cand['deadline']} has passed."]
    age = _age(cand["posted_date"])
    if age is None:
        return 4, ["STALE: no posted_date. Confirm it on the employer's page before scoring."]
    limit = max_age(cand)
    if age > limit:
        return 4, [f"STALE: posted {age} days ago (limit {limit})."]
    if not cand["employer_url"]:
        out.append("WARN: aggregator or unknown link only. Find the employer's own posting before tailoring.")
    return 0, out + [f"PASS: new job, posted {age} days ago. Score it next."]


def save(rows):
    _write_db(rows)
    export()


def _due(rows, days):
    end = today() + timedelta(days=days)
    hits = []
    for r in rows:
        if r["status"] not in ACTIVE:
            continue
        for k, label in (("deadline", "deadline"), ("interview_date", "interview"),
                         ("follow_up_date", "follow-up"), ("next_action_date", r["next_action"] or "next action")):
            try:
                d = date.fromisoformat(r[k])
            except ValueError:
                continue
            if d <= end:
                hits.append((d, f"{d} {'OVERDUE ' if d < today() else ''}{label}: {r['company']} | {r['role']} ({r['id']})"))
    return [h for _, h in sorted(hits)]


# ---------- look-alike pairs (dupes --fuzzy) ----------
FUZZY_THRESHOLD = 88
FUZZY_SHOWN = 200
WORD_BAR = 80  # words that differ must still look like a spelling variant: "north" and "south" do not
NUMERALS = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5"}
LEVELS = {"intern", "co", "op", "apprentice", "trainee", "junior", "associate", "assistant", "senior", "staff", "lead",
          "principal", "supervisor", "manager", "director", "head", "chief", "vp"} | set("123456789")
SEASONS = {"summer", "fall", "autumn", "spring", "winter"}


def _scorer():
    """-> score(a, b), 0 to 100, word order ignored. rapidfuzz when installed, else the standard library."""
    try:
        from rapidfuzz import fuzz
        return fuzz.token_sort_ratio
    except ImportError:
        pass
    m = difflib.SequenceMatcher(None, autojunk=False)

    def score(a, b):
        a, b = (" ".join(sorted(s.split())) for s in (a, b))
        if b != m.b:  # difflib prepares b once, so callers keep b fixed while a changes
            m.set_seq2(b)
        m.set_seq1(a)
        return 100 * m.ratio()
    return score


def _alike(a, b, low, score):
    """Score of two normalized names, or None when they are too different."""
    if 200 * min(len(a), len(b)) < low * (len(a) + len(b)):  # the lengths alone rule it out
        return None
    s = score(a, b)
    if s < low:
        return None
    x, y = set(a.split()), set(b.split())
    if x - y and y - x and score(" ".join(sorted(x - y)), " ".join(sorted(y - x))) < min(low, WORD_BAR):
        return None
    return s


def _role_parts(role):
    """(text to compare, level words, years, seasons). Brackets stay in: "(Level II)" and "(Backend)" matter."""
    raw = re.sub(r"[()]", " ", role or "")
    words = {NUMERALS.get(w, w) for w in jobkey.norm_title(raw).split()}
    return (" ".join(sorted(words)), words & LEVELS, set(re.findall(r"\b20\d\d\b", raw)),
            set(re.findall(r"[a-z]+", raw.lower())) & SEASONS)


def _roles_alike(a, b, low, score):
    """The level must match (Engineer I is not II). A year or season only counts when both titles name one."""
    if not a[0] or not b[0] or a[1] != b[1] or any(p and q and not p & q for p, q in zip(a[2:], b[2:])):
        return None
    return _alike(a[0], b[0], low, score)


def fuzzy_dupes(rows, threshold=FUZZY_THRESHOLD):
    """[(score, row, row)], best first: company AND role both look alike, and same_job() does not already say so.
    Companies are compared first, so a few thousand rows do not mean millions of title comparisons."""
    score, groups, hits = _scorer(), {}, []
    for i, r in enumerate(rows):
        if name := jobkey.norm_company(r["company"]):
            groups.setdefault(name, []).append((i, r, _role_parts(r["role"])))
    names = sorted(groups, key=len)
    for n, b in enumerate(names):
        for a in names[n:]:
            if 200 * len(b) < threshold * (len(a) + len(b)):
                break  # sorted by length: every later name is longer still
            co = 100 if a == b else _alike(a, b, threshold, score)
            if co is None:
                continue
            for x, (i, r, p) in enumerate(groups[b]):
                for j, s, q in groups[a][x + 1 if a == b else 0:]:
                    ro = _roles_alike(q, p, threshold, score)
                    if ro is None or jobkey.same_job(r, s):
                        continue
                    if r["req_id"] and s["req_id"] and r["req_id"].upper() != s["req_id"].upper():
                        continue  # two requisition numbers are two jobs, as in jobkey.py
                    hits.append((min(co, ro), *((r, s) if i < j else (s, r))))
    return sorted(hits, key=lambda h: -h[0])


def _dupes_fuzzy(rows, args):
    low = str(FUZZY_THRESHOLD)
    args = [x for a in args for x in (a.split("=", 1) if a.startswith("--threshold=") else [a])]
    if "--threshold" in args:
        i = args.index("--threshold")
        low = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
    try:
        low = float(low)
    except ValueError:
        low = -1
    if not 0 <= low <= 100:
        print("--threshold takes a number from 0 to 100. Example: tracker.py dupes --fuzzy --threshold 88")
        return 2
    if args != ["--fuzzy"]:
        print("Usage: tracker.py dupes [--fuzzy [--threshold 88]]")
        return 2
    hits = fuzzy_dupes(rows, low)
    for s, a, b in hits[:FUZZY_SHOWN]:
        print(f"{s:3.0f}  {a['id']} ~ {b['id']}  ({a['company']} | {a['role']}  ~  {b['company']} | {b['role']})")
    if len(hits) > FUZZY_SHOWN:
        print(f"showing the best {FUZZY_SHOWN}. Raise --threshold to see fewer.")
    print(f"{len(hits)} possible duplicate pairs. Check them yourself: nothing was changed. "
          "Exact duplicates are not listed here, see: tracker.py dupes")
    return 0


# ---------- search ----------
# The index is built in memory for each search. For a few thousand rows that takes a moment, it can never be out of
# date, and tracker.db needs no extra tables, so search works on old, busy and read-only databases alike.
SEARCH_COLS = ["id", "company", "role", "status", "location", "work_mode", "source", "contact_name", "next_action",
               "req_id", "notes"]
FTS_TABLE = f"CREATE VIRTUAL TABLE idx USING fts5({', '.join(SEARCH_COLS)})"


def _search_words(query):
    query = (query or "").replace("\0", " ").encode("utf-8", "replace").decode("utf-8")
    return [w for w in query.split() if any(ch.isalnum() for ch in w)]


def _fts(c, rows, words):
    c.execute(FTS_TABLE)
    c.executemany(f"INSERT INTO idx (rowid, {', '.join(SEARCH_COLS)}) VALUES (?{', ?' * len(SEARCH_COLS)})",  # fixed column names, values are bound  # nosec B608
                  ([i, *(r[k] for k in SEARCH_COLS)] for i, r in enumerate(rows)))
    terms = ['"' + w.replace('"', '""') + '"' for w in words]  # quoted, so OR, NOT, * and - are plain text
    if len(words[-1]) > 2 and words[-1][-1].isalnum():
        terms[-1] += "*"  # the last word may be unfinished: "cyb" finds cybersecurity
    return c.execute("SELECT rowid FROM idx WHERE idx MATCH ? ORDER BY bm25(idx, 5, 10, 10), rowid",
                     (" AND ".join(terms),))


def _like(c, rows, words):
    """For a Python whose SQLite has no FTS5: every word somewhere in the row, in tracker order."""
    c.execute("CREATE TABLE plain (n INTEGER PRIMARY KEY, body TEXT)")
    c.executemany("INSERT INTO plain VALUES (?, ?)",
                  ((i, "\n".join(r[k] for k in SEARCH_COLS).lower()) for i, r in enumerate(rows)))
    pats = []
    for w in words:
        w = w.lower().strip("\"'()[]{}:;,.*-")
        pats.append("%" + re.sub(r"([\\%_])", r"\\\1", w) + "%")
    where = " AND ".join([r"body LIKE ? ESCAPE '\'"] * len(pats))
    return c.execute(f"SELECT n FROM plain WHERE {where} ORDER BY n", pats)  # fixed text, values are bound  # nosec B608


def search(rows, query):
    """Rows containing every word of the query, or None when the query has no words."""
    words = _search_words(query)
    if not words:
        return None
    with contextlib.closing(sqlite3.connect(":memory:")) as c:
        try:
            hits = _fts(c, rows, words).fetchall()
        except sqlite3.Error:
            hits = _like(c, rows, words).fetchall()
    return [rows[i] for i, in hits]


@contextlib.contextmanager
def _lock(wait=15.0):
    """One writer at a time. Each change rewrites the whole table, so the daily scan and a manual update
    made in the same moment could lose a row (2026-12-14)."""
    lock = DB.with_name("tracker.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - lock.stat().st_mtime > 60:  # left behind by a crash
                    lock.unlink()
                    continue
            except OSError:
                pass
            if time.time() - t0 > wait:
                raise Blocked("another program is changing the tracker. Try again in a minute.")
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def main(argv):
    if argv[:1] and argv[0] in ("add", "update", "import-csv", "export"):
        try:
            with _lock():
                return _main(argv)
        except Blocked as e:
            print(f"BLOCKED: {e}")
            return 5
    return _main(argv)


def _main(argv):
    if not argv:
        print(__doc__)
        return 1
    cmd = argv[0]
    try:
        if cmd == "import-csv":
            print(f"imported {import_csv()} rows from tracker.csv (old database copied first)")
            return 0
        if cmd == "export" and len(argv) == 1:
            print(f"exported {export()} rows to tracker.csv (hand edits, if any, discarded)")
            return 0
        rows = load()
    except Blocked as e:
        print(f"BLOCKED: {e}")
        return 5
    if cmd == "export":
        print(f"exported {export(argv[1])} rows to {argv[1]}")
    elif cmd == "add":
        new = json.loads(argv[1])
        bad = set(new) - set(COLS)
        if bad:
            print(f"bad column {', '.join(sorted(bad))}")
            return 1
        new = enrich({c: "" for c in COLS} | {k: str(v) for k, v in new.items()})
        if not new["id"]:
            print("id is required")
            return 1
        for k, v in new.items():
            if bad_value(k, v):
                print(bad_value(k, v))
                return 1
        if site := rejects.banned_job(new):
            print(f"{site} is banned, not added")
            return 1
        dup = find_dup(rows, new)
        if dup:
            print(f"duplicate of {dup['id']}, not added")
            return 0
        rows.append(new)
        save(rows)
        print(f"added {new['id']}")
    elif cmd == "update":
        for r in rows:
            if r["id"] == argv[1]:
                for kv in argv[2:]:
                    k, v = kv.split("=", 1)
                    if k not in COLS or k == "id":
                        print(f"bad column {k}")
                        return 1
                    if bad_value(k, v):
                        print(bad_value(k, v))
                        return 1
                    r[k] = v
                if any(kv.startswith(("url=", "employer_url=")) for kv in argv[2:]):
                    enrich(r)
                save(rows)
                print(f"updated {argv[1]}")
                if any(kv.startswith("status=") for kv in argv[2:]):
                    import applied
                    if p := applied.place(r["id"], r["status"]):
                        print(f"packet moved to {p.relative_to(applied.ROOT).as_posix()}")
                return 0
        print("id not found")
        return 1
    elif cmd == "show":
        r = next((r for r in rows if r["id"] == argv[1]), None)
        if not r:
            print("id not found")
            return 1
        for k in COLS:
            if r[k]:
                print(f"{k}: {r[k]}")
    elif cmd == "due":
        lines = _due(rows, int(argv[1]) if len(argv) > 1 else 14)
        print("\n".join(lines) if lines else "nothing due")
    elif cmd == "list":
        shown = [r for r in rows if len(argv) < 2 or r["status"] == argv[1]]
        for r in shown:
            print(r["id"], r["status"], r["fit_score"], r["company"], "|", r["role"])
        if not shown:
            print(f"no jobs with status {argv[1]}" if len(argv) > 1 else "no jobs tracked yet")
    elif cmd == "match":
        code, lines = gate(rows, json.loads(argv[1]))
        print("\n".join(lines))
        return code
    elif cmd == "search":
        query = " ".join(argv[1:])
        hits = search(rows, query)
        if hits is None:
            print("Type at least one word to search for. Example: tracker.py search acme analyst")
            return 2
        for r in hits:
            print(" ".join(f"{r['id']} {r['status']} {r['company']} | {r['role']}".split()))
        if not hits:
            print(f"no jobs match: {query}")
    elif cmd == "dupes" and any(a.startswith(("--fuzzy", "--threshold")) for a in argv[1:]):
        return _dupes_fuzzy(rows, argv[1:])
    elif cmd == "dupes":
        pairs = [(a["id"], b["id"]) for i, a in enumerate(rows) for b in rows[i + 1:] if jobkey.same_job(a, b)]
        for a, b in pairs:
            print(f"{a} == {b}")
        print(f"{len(pairs)} duplicate pairs")
    elif cmd == "check":
        print(f"ok, {len(rows)} rows")
        for r in needs_packet(rows):
            print(f"  {r['id']}: scored {r['fit_score']}, NO PACKET YET: build it now (no need to ask the user)")
        import packet_audit
        for ln in packet_audit.lines(packet_audit.audit(rows)):
            print(f"  {ln}")
        for r in rows:
            if r["status"] in ACTIVE and not enrich(dict(r))["employer_url"] and jobkey.source_kind(r["url"]) != "none":
                print(f"  {r['id']}: aggregator link only, no employer_url")
            if not r["date_found"]:
                print(f"  {r['id']}: no date_found")
            for k in DATE_COLS:
                if bad_value(k, r[k]):
                    print(f"  {r['id']}: {bad_value(k, r[k])}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a character the console lacks prints as ?, not a crash
    sys.exit(main(sys.argv[1:]))
