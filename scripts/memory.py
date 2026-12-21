#!/usr/bin/env python3
"""Jarvis long-term memory. SQLite with full-text search, local only (data/memory/memory.db).

  python scripts/memory.py add <kind> <tag> <source> <text...>
  python scripts/memory.py context [max_chars]        what to read at the start of a task
  python scripts/memory.py search <words...>          find memories (shows id, tag, date)
  python scripts/memory.py list [kind]
  python scripts/memory.py update <id> <new text...>  replace a memory's text
  python scripts/memory.py verify <id> <where it was checked>
  python scripts/memory.py forget <id>                deletes it for good
  python scripts/memory.py import                     one-time load of the old data/memory/*.md lines
  python scripts/memory.py export                     writes data/memory/MEMORY.md for the user to read

kind:   fact | preference | decision | project | note
tag:    stated   (The user said it themselves)
        verified (checked against a source, name the source with verify)
        assumed  (a guess or something read in an email or web page)
source: user | email | web | file | inference

Rules enforced here, not left to judgment:
- Only source "user" can be tagged stated, and only "user" can add a preference or a
  decision. Text from an email or web page can never become a rule for Jarvis.
- Anything from email, web, file, or inference is stored as assumed until verified.
- Card numbers, SSN-like numbers, passwords, keys, and tokens are refused.
- The same memory is never stored twice.
"""
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "memory"
DB = DIR / "memory.db"

def _tz():
    """The user's time zone from data/profile.json ("timezone"), else America/New_York."""
    try:
        import json
        name = json.loads((Path(__file__).resolve().parent.parent / "data" / "profile.json").read_text(encoding="utf-8")).get("timezone")
        return ZoneInfo(name or "America/New_York")
    except Exception:  # no profile yet, or an unknown zone name
        return ZoneInfo("America/New_York")


TZ = _tz()
KINDS = ("fact", "preference", "decision", "project", "note")
TAGS = ("stated", "verified", "assumed")
SOURCES = ("user", "email", "web", "file", "inference")
LEGACY = {"about_user.md": "fact", "preferences.md": "preference", "decisions.md": "decision",
          "projects.md": "project"}
MAX_LEN = 500

SECRET = [(r"\b(?:\d[ -]?){13,19}\b", "a card or account number"),
          (r"\b\d{3}-\d{2}-\d{4}\b", "an SSN-like number"),
          (r"(?i)\b(password|passwd|passphrase|pin)\b\s*(is|:|=)", "a password"),
          (r"(?i)\b(api[_ -]?key|secret|token|bearer)\b\s*(is|:|=)", "a key or token"),
          (r"\b(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{12,}|\d{8,10}:[A-Za-z0-9_-]{30,})", "a key or token")]

SCHEMA = """CREATE TABLE IF NOT EXISTS mem (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, updated TEXT, kind TEXT, tag TEXT,
  source TEXT, text TEXT, norm TEXT UNIQUE, checked TEXT)"""


class Refused(ValueError):
    pass


class _Closing(sqlite3.Connection):
    """Connection that also CLOSES on leaving a with-block (plain sqlite3 only commits)."""
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def _conn():
    DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10, factory=_Closing)
    c.execute(SCHEMA)
    try:
        c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS mem_fts USING fts5(text)")
    except sqlite3.OperationalError:
        pass  # no FTS5 in this Python build: search falls back to plain matching
    return c


def _has_fts(c):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='mem_fts'").fetchone())


def _now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def _norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _clean(text):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        raise Refused("empty text")
    if len(text) > MAX_LEN:
        raise Refused(f"too long ({len(text)} chars, max {MAX_LEN}). One fact per memory.")
    for pat, what in SECRET:
        if re.search(pat, text):
            raise Refused(f"that looks like {what}. Jarvis memory never stores those.")
    return text


def add(kind, tag, source, text):
    """Returns (id, note). Raises Refused with a plain reason."""
    if kind not in KINDS:
        raise Refused(f"kind must be one of {', '.join(KINDS)}")
    if tag not in TAGS:
        raise Refused(f"tag must be one of {', '.join(TAGS)}")
    if source not in SOURCES:
        raise Refused(f"source must be one of {', '.join(SOURCES)}")
    text = _clean(text)
    note = ""
    if source != "user":
        if kind in ("preference", "decision"):
            raise Refused(f"a {kind} can only come from the user themselves, not from {source}.")
        if tag != "assumed":
            tag, note = "assumed", f" (stored as assumed: source is {source}. Use verify once checked.)"
    elif tag == "verified":
        raise Refused("use tag stated for what the user says. verified is set with the verify command.")
    with _conn() as c:
        norm = _norm(text)
        old = c.execute("SELECT id FROM mem WHERE norm=?", (norm,)).fetchone()
        if old:
            return old[0], " (already stored)"
        now = _now()
        mid = c.execute("INSERT INTO mem (created, updated, kind, tag, source, text, norm) VALUES (?,?,?,?,?,?,?)",
                        (now, now, kind, tag, source, text, norm)).lastrowid
        if _has_fts(c):
            c.execute("INSERT INTO mem_fts (rowid, text) VALUES (?,?)", (mid, text))
    return mid, note


def update(mid, text):
    text = _clean(text)
    with _conn() as c:
        row = c.execute("SELECT tag, source FROM mem WHERE id=?", (mid,)).fetchone()
        if not row:
            raise Refused(f"no memory #{mid}")
        tag = "stated" if row[1] == "user" else "assumed"  # new text has not been checked
        c.execute("UPDATE mem SET text=?, norm=?, updated=?, tag=?, checked=NULL WHERE id=?",
                  (text, _norm(text), _now(), tag, mid))
        if _has_fts(c):
            c.execute("DELETE FROM mem_fts WHERE rowid=?", (mid,))
            c.execute("INSERT INTO mem_fts (rowid, text) VALUES (?,?)", (mid, text))


def verify(mid, where):
    where = _clean(where)[:200]
    with _conn() as c:
        if not c.execute("UPDATE mem SET tag='verified', checked=?, updated=? WHERE id=?",
                         (f"{where} ({_now()[:10]})", _now(), mid)).rowcount:
            raise Refused(f"no memory #{mid}")


def forget(mid):
    with _conn() as c:
        n = c.execute("DELETE FROM mem WHERE id=?", (mid,)).rowcount
        if _has_fts(c):
            c.execute("DELETE FROM mem_fts WHERE rowid=?", (mid,))
    return bool(n)


def _fmt(r):
    mid, kind, tag, text, updated, checked = r
    flag = {"assumed": " [ASSUMED, not checked]", "verified": f" [verified: {checked}]"}.get(tag, "")
    return f"#{mid} {updated[:10]} {kind}: {text}{flag}"


COLS = "id, kind, tag, text, updated, checked"


def search(query, n=8):
    words = re.findall(r"[A-Za-z0-9]+", query or "")
    if not words:
        return []
    with _conn() as c:
        rows = []
        if _has_fts(c):
            q = " OR ".join(f'"{w}"*' for w in words)
            rows = c.execute(f"SELECT {', '.join('m.' + x for x in COLS.split(', '))} FROM mem_fts f "  # fixed column names, values are bound  # nosec B608
                             "JOIN mem m ON m.id = f.rowid WHERE mem_fts MATCH ? ORDER BY rank LIMIT ?",
                             (q, n)).fetchall()
        if not rows:
            like = " OR ".join("norm LIKE ?" for _ in words)
            rows = c.execute(f"SELECT {COLS} FROM mem WHERE {like} ORDER BY updated DESC LIMIT ?",  # fixed column names, values are bound  # nosec B608
                             [f"%{w.lower()}%" for w in words] + [n]).fetchall()
    return rows


def listing(kind=None):
    with _conn() as c:
        if kind:
            return c.execute(f"SELECT {COLS} FROM mem WHERE kind=? ORDER BY id", (kind,)).fetchall()  # fixed column names, values are bound  # nosec B608
        return c.execute(f"SELECT {COLS} FROM mem ORDER BY kind, id").fetchall()  # fixed column names, values are bound  # nosec B608


def context(max_chars=3000):
    """Compact block for the start of a task: rules first, newest facts last to be cut."""
    out, used = [], 0
    heads = {"preference": "How the user wants Jarvis to behave", "decision": "Decisions",
             "project": "Projects", "fact": "Facts about the user", "note": "Notes"}
    for kind in ("preference", "decision", "project", "fact", "note"):
        rows = listing(kind)
        if not rows:
            continue
        lines = [f"{heads[kind]}:"] + ["- " + _fmt(r) for r in reversed(rows)]
        for i, line in enumerate(lines):
            if used + len(line) + 1 > max_chars:
                out.append(f"({len(lines) - i} more {kind} lines not shown. Use: memory.py search <words>)")
                return "\n".join(out)
            out.append(line)
            used += len(line) + 1
    return "\n".join(out) or "Memory is empty. Run: python scripts/memory.py import"


def import_legacy():
    added = skipped = 0
    for name, kind in LEGACY.items():
        p = DIR / name
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.startswith("- ") or line[2:].strip().upper().startswith("TODO"):
                continue
            text = re.sub(r"^\d{4}-\d{2}-\d{2}:\s*", "", line[2:].strip())
            try:
                _, note = add(kind, "stated", "user", text)
                if "already" in note:
                    skipped += 1
                else:
                    added += 1
            except Refused:
                skipped += 1
    return added, skipped


def export():
    rows = listing()
    lines = ["# Jarvis memory (generated, do not edit here)", "",
             "Change it with: python scripts/memory.py update|forget|verify <id>", ""]
    last = None
    for r in rows:
        if r[1] != last:
            lines += ["", f"## {r[1]}"]
            last = r[1]
        lines.append("- " + _fmt(r))
    out = DIR / "MEMORY.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out, len(rows)


def main(a):
    try:
        cmd = a[0] if a else ""
        if cmd == "add" and len(a) >= 5:
            mid, note = add(a[1], a[2], a[3], " ".join(a[4:]))
            print(f"Memory #{mid} saved{note}")
        elif cmd == "context":
            print(context(int(a[1]) if len(a) > 1 else 3000))
        elif cmd == "search" and len(a) > 1:
            rows = search(" ".join(a[1:]))
            print("\n".join(_fmt(r) for r in rows) or "Nothing found.")
        elif cmd == "list":
            rows = listing(a[1] if len(a) > 1 else None)
            print("\n".join(_fmt(r) for r in rows) or "Nothing stored.")
        elif cmd == "update" and len(a) >= 3:
            update(int(a[1]), " ".join(a[2:]))
            print(f"Memory #{a[1]} updated.")
        elif cmd == "verify" and len(a) >= 3:
            verify(int(a[1]), " ".join(a[2:]))
            print(f"Memory #{a[1]} marked verified.")
        elif cmd == "forget" and len(a) == 2:
            print(f"Memory #{a[1]} deleted." if forget(int(a[1])) else f"No memory #{a[1]}.")
        elif cmd == "import":
            print("Imported %d, skipped %d (duplicates or refused)." % import_legacy())
        elif cmd == "export":
            print("Wrote %s (%d memories)." % export())
        else:
            print(__doc__)
            return 1
    except Refused as e:
        print(f"Refused: {e}")
        return 2
    except ValueError:
        print("Error: the id must be a number.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
