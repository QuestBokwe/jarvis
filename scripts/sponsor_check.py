#!/usr/bin/env python3
"""Has this employer filed for H-1B workers before? Looks the name up in a CSV you downloaded. Offline, optional.

  python scripts/sponsor_check.py "Acme Robotics"
  python scripts/sponsor_check.py "Acme Robotics" --csv C:/Downloads/sponsors.csv --json

The file is yours to add: data/h1b_sponsors.csv (nothing is bundled). One header row, then one row per employer or
filing. The employer column may be called employer_name, employer, company_name, company, sponsor_name, sponsor,
petitioner_name, petitioner, organization or name, in any case, with spaces or underscores ("Employer (Petitioner)
Name" works too). Every other column is shown as it is. Commas, semicolons and tabs all work as separators.
Employer lists such as specstream/us-h1b-visa-sponsors-python (data CC BY 4.0, keep its credit) fit this shape.

An exact match ignores case, punctuation and endings such as Inc or LLC. Only when there is none are similar names
shown, labelled FUZZY: they may be other companies. Past filings do not prove that a role sponsors today.
Exit 0 when the lookup ran or no file is set up, 1 when the file cannot be used, 2 for a usage error.
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from jobkey import norm_company  # noqa: E402

try:
    from rapidfuzz import fuzz
except ImportError:
    fuzz = None  # optional: difflib does the same job, slower

CSV = ROOT / "data" / "h1b_sponsors.csv"
COLUMNS = ("employer_name", "employer", "company_name", "company", "sponsor_name", "sponsor", "petitioner_name",
           "petitioner", "employer_petitioner_name", "organization", "name")
FUZZY = 88
MAX_ROWS = 10
CAVEAT = "Past filings do not prove this role sponsors today. Ask the recruiter."


class BadCsv(Exception):
    pass


def plain(s):
    return " ".join("".join(c if unicodedata.category(c) not in ("Cc", "Cf", "Cs") else " " for c in str(s)).split())


def key(name):
    name = unicodedata.normalize("NFKC", str(name or "")[:200])
    return norm_company(name) or " ".join(name.lower().split())  # names with no Latin letters


def header_key(h):
    return re.sub(r"[^a-z0-9]+", "_", (h or "").lower()).strip("_")


def read_rows(path):
    """-> (employer column, rows as dicts). BadCsv with a plain reason when the file does not fit."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            first = f.readline(100_000)
            if not first.strip():
                raise BadCsv("the file is empty or starts with a blank line")
            f.seek(0)
            reader = csv.DictReader(f, delimiter=max(",;\t", key=first.count))
            names = {header_key(h): h for h in reversed(reader.fieldnames or [])}
            col = next((names[c] for c in COLUMNS if c in names), None)
            if col is None:
                found = ", ".join(plain(h)[:40] for h in (reader.fieldnames or [])[:8])
                raise BadCsv(f"no employer column. Found: {found}. Rename one to employer_name")
            return col, [r for r in reader if (r.get(col) or "").strip()]
    except csv.Error as e:
        raise BadCsv(f"not a readable CSV ({e})") from e
    except OSError as e:
        raise BadCsv(e.strerror or "it cannot be opened") from e


def similarity(a, b):
    """0 to 100, word order ignored."""
    if fuzz:
        return round(fuzz.token_sort_ratio(a, b))
    m = SequenceMatcher(None, " ".join(sorted(a.split())), " ".join(sorted(b.split())), autojunk=False)
    return round(100 * m.ratio()) if m.real_quick_ratio() * 100 >= FUZZY - 1 else 0


def lookup(company, path):
    """-> {status, matches: [{match, score, employer, row}], total}. status: exact, fuzzy, none."""
    col, rows = read_rows(path)
    want, by_key = key(company), {}
    for r in rows:
        by_key.setdefault(key(r[col]), []).append(r)
    if want in by_key:
        status, hits = "exact", [(100, r) for r in by_key[want]]
    else:
        near = []
        for k in by_key:
            score = similarity(want, k)
            if score >= FUZZY or (len(want) >= 4 and k.startswith(want + " ")):  # Amazon -> Amazon.com Services
                near.append((score or similarity_floor(want, k), k))
        near.sort(key=lambda x: (-x[0], x[1]))
        hits = [(s, r) for s, k in near for r in by_key[k]]
        status = "fuzzy" if hits else "none"
    return {"status": status, "total": len(hits), "matches": [
        {"match": status, "score": s, "employer": plain(r[col]),
         "row": {plain(h): plain(v) for h, v in r.items() if h and isinstance(v, str) and v.strip()}} for s, r in hits[:MAX_ROWS]]}


def similarity_floor(a, b):
    """Score for a name that only starts the same: the share of letters they have in common."""
    return round(200 * len(a) / (len(a) + len(b)))


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("company")
    ap.add_argument("--csv", default="", metavar="PATH")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not key(a.company):
        print("Give a company name.", file=sys.stderr)
        return 2
    path = Path(a.csv) if a.csv else CSV
    res = {"company": a.company, "status": "not configured", "total": 0, "matches": [], "note": CAVEAT}
    if not path.exists():
        res["note"] = f"No sponsor list at {plain(path)}. This check is optional: add a CSV with an employer_name column there, or use --csv."
        print(json.dumps(res, indent=2) if a.json else f"H-1B lookup not configured. {res['note']}")
        return 0
    try:
        res.update(lookup(a.company, path))
    except BadCsv as e:
        res.update(status="error", note=f"Cannot use {plain(path)}: {e}.")
        print(json.dumps(res, indent=2) if a.json else res["note"], file=sys.stdout if a.json else sys.stderr)
        return 1
    if a.json:
        print(json.dumps(res, indent=2))
        return 0
    name = plain(a.company)
    if res["status"] == "none":
        print(f"No match for {name} in {plain(path.name)}. It may file under another legal name.")
    elif res["status"] == "exact":
        print(f"EXACT match for {name}: {res['total']} row(s)")
    else:
        print(f"No exact match for {name}. FUZZY: {res['total']} row(s) with a similar name, maybe other companies")
    for m in res["matches"]:
        tag = f"[fuzzy {m['score']}] " if m["match"] == "fuzzy" else ""
        print(f"- {tag}{m['employer']}")
        rest = " | ".join(f"{h}: {v[:80]}" for h, v in list(m["row"].items())[:12] if v != m["employer"])
        if rest:
            print(f"    {rest}")
    if res["total"] > len(res["matches"]):
        print(f"({res['total'] - len(res['matches'])} more not shown)")
    print(CAVEAT)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
