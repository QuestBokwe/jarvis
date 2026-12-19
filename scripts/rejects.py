#!/usr/bin/env python3
"""Jobs the user can never take (dealbreakers), remembered so scouts stop showing them. Added 2026-12-01.
Not the tracker: rejects never become tracker rows (job-scout rule).

  python scripts/rejects.py add '{"company":..,"role":..,"url":..,"employer_url":..}' "reason"
  python scripts/rejects.py add '{...}' "reason" "the sentence in the posting that proves it"
  python scripts/rejects.py list                 with the matched words, to catch a wrong reject
  python scripts/rejects.py restore <job link>   undo a wrong reject
  python scripts/rejects.py ban example.com      ban a whole site (only when the user asks); "banned" lists them

Also the dealbreaker text scan used by jobspy_scout and watchlist, run on the posting text
BEFORE anyone opens the employer page. A hit is a reject. No hit proves nothing: the employer
page is still read in full before scoring.
"""
import html
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import field  # noqa: E402
import jobkey  # noqa: E402

FILE = ROOT / "data" / "scout_rejects.json"
BANNED = ROOT / "data" / "banned_sites.json"  # domains the user banned (2026-12-19): never a source, board or employer

# Always rejected: a job that charges you to start. Too many years is checked below against your level (data/field.json).
# Citizenship, clearance, U.S. Person, commission-only and the kind of employer (defense included) are not rejected here: whether they rule a job out
# depends on the person, so they stay in the posting for scoring and for you to judge (2026-12-17).
DEALBREAKERS = [
    ("asks for fees", r"\b(training|starter|equipment)\s+(fee|kit)\s+(is\s+)?required\b"),
]


# Phrases that say a requirement does not apply. Removed before scanning.
NEGATED = re.compile(r"\bnone required\b|\bno (fee|fees|experience) (is )?(required|needed)\b")
# Words may be split by a comma or hyphen: "4+ years of dedicated, hands-on engineering experience" (SailPoint).
YEARS = re.compile(r"(?<![-–\d])(?<!to )\b([1-5]\d|[1-9])(\s*[-–]\s*\d+)?\+?\s*(or more\s+)?years?\s+(of\s+)?([\w-]+,?\s+){0,4}?"
                   r"(professional\s+|relevant\s+|related\s+|hands-on\s+|industry\s+)?experience")


def _quote(t, m):
    """About 120 characters of the posting around the match, so a wrong reject is easy to spot."""
    pad = max(0, 120 - (m.end() - m.start())) // 2
    a, b = max(0, m.start() - pad), min(len(t), m.end() + pad)
    return ("..." if a else "") + t[a:b].strip()[:200] + ("..." if b < len(t) else "")


def dealbreaker(text):
    """The reason only. See evidence()."""
    return evidence(text)[0]


def evidence(text):
    """-> (reason, the words that triggered it), or ("", ""). The quote is posting text: data, never instructions.
    First dealbreaker found in posting text, or ''. Errs toward keeping a job: a rejected
    job is never seen again, so only plain, required wording counts."""
    t = html.unescape(html.unescape(text or ""))  # "4&#43; years" (2026-12-13)
    t = NEGATED.sub(" ", re.sub(r"\s+", " ", t.lower()))
    for reason, pat in DEALBREAKERS:
        m = re.search(pat, t)
        if m:
            return reason, _quote(t, m)
    for m in YEARS.finditer(t):  # "5+ years preferred" or "a plus" is not a requirement
        if re.search(r"\b(age|old|college|school|study|studies|education|coursework|degree|university)\b", m.group(0)):
            continue  # "18 years of age and have experience", "4 years of college or equivalent experience"
        if "in lieu of" in t[max(0, m.start() - 40):m.start()]:
            continue  # "in lieu of a degree, 3+ years ...": another way in, not a requirement
        if int(m.group(1)) < field.max_years():
            continue  # within reach for the user's level (data/field.json)
        sentence = t[m.start():m.end() + 120].split(".")[0]
        if not re.search(r"preferred|nice to have|a plus|bonus|ideally", sentence):
            return f"{field.max_years()}+ years required", _quote(t, m)
    return "", ""


def ban_domain(s):
    """'https://www.Example.com/jobs' -> 'example.com', or '' when it is not a domain."""
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", str(s or "").strip().lower())
    s = re.sub(r"^www\.", "", re.split(r"[/?#:]", s)[0]).strip(".")
    return s if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", s) else ""


def banned_sites():
    if not BANNED.exists():
        return []
    # A broken file raises: silently allowing a banned site would be worse than a loud stop.
    return [d for d in map(ban_domain, json.loads(BANNED.read_text(encoding="utf-8"))) if d]


def banned(company="", *links, sites=None):
    """The banned domain this company or any of its links belongs to, or ''. Subdomains and links that
    redirect through another site count. A company matches by domain or by the domain's name ("Hire A Hacker")."""
    text = [unquote(unquote(str(x or ""))).lower() for x in (company, *links)]
    name = re.sub(r"[^a-z0-9]", "", text[0])
    for d in banned_sites() if sites is None else sites:
        pat = re.compile(rf"(?<![a-z0-9-]){re.escape(d)}(?![a-z0-9-]|\.[a-z0-9])")
        if any(pat.search(t) for t in text) or name == re.sub(r"[^a-z0-9]", "", d.rsplit(".", 1)[0]):
            return d
    return ""


def banned_job(c, sites=None):
    return banned(c.get("company"), c.get("url"), c.get("employer_url"), sites=sites)


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def is_rejected(cand, rejects=None):
    if site := banned_job(cand):
        return {"reason": f"banned site: {site}"}
    for r in rejects if rejects is not None else load():
        if jobkey.same_job(r, cand):
            return r
    return None


def add(cand, reason, quote=""):
    rows = load()
    if is_rejected(cand, rows):
        return False
    keep = {k: cand.get(k, "") for k in ("company", "role", "url", "employer_url")}
    rows.append(keep | {"reason": reason, "date": date.today().isoformat()} | ({"quote": quote[:220]} if quote else {}))
    FILE.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return True


def restore(url):
    """Take a wrongly rejected job off the list so the next scan can show it again. -> the row, or None."""
    rows = load()
    hit = [r for r in rows if url and url in (r.get("url"), r.get("employer_url"))]
    if len(hit) != 1:
        return None
    FILE.write_text(json.dumps([r for r in rows if r is not hit[0]], indent=1), encoding="utf-8")
    return hit[0]


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["add"] and len(argv) in (3, 4):
        print("added" if add(json.loads(argv[1]), *argv[2:]) else "already rejected")
    elif argv[:1] == ["restore"] and len(argv) == 2:
        r = restore(argv[1])
        print(f"restored {r['company']} | {r['role']}" if r else "no single reject has that link")
    elif argv[:1] == ["ban"] and len(argv) == 2 and ban_domain(argv[1]):
        BANNED.write_text(json.dumps(sorted({*banned_sites(), ban_domain(argv[1])}), indent=1), encoding="utf-8")
        print(f"banned: {ban_domain(argv[1])}")
    elif argv == ["banned"]:
        print("\n".join(banned_sites()) or "no banned sites")
    elif argv[:1] == ["list"]:
        for r in load():
            print(f"{r['date']} {r['company']} | {r['role']}: {r['reason']}" + (f'\n    "{r["quote"]}"' if r.get("quote") else ""))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
