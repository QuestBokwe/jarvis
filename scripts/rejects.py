#!/usr/bin/env python3
"""Jobs the user can never take (dealbreakers), remembered so scouts stop showing them. Added 2026-12-01.
Not the tracker: rejects never become tracker rows (job-scout rule).

  python scripts/rejects.py add '{"company":..,"role":..,"url":..,"employer_url":..}' "reason"
  python scripts/rejects.py add '{...}' "reason" "the sentence in the posting that proves it"
  python scripts/rejects.py list                 with the matched words, to catch a wrong reject
  python scripts/rejects.py restore <job link>   undo a wrong reject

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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import field  # noqa: E402
import jobkey  # noqa: E402

FILE = ROOT / "data" / "scout_rejects.json"

# From profile.json dealbreakers and the job-scout rule (jobs: reject 3+ years, 2026-11-29). Clearance work is out too (profile choice).
DEALBREAKERS = [
    ("US citizenship required", r"\bu\.?\s?s\.?\s+citizens?(hip)?\s+(only|required|is required)\b"
                                r"|\bmust\s+(be|have)\s+(a\s+)?(u\.?\s?s\.?|united states)\s+citizen"
                                # Standard Aero 2026-12-08: "must qualify as a U.S. Citizen under ... export control laws"
                                r"|\bmust\s+qualify\s+as\s+(a\s+)?(u\.?\s?s\.?|united states)\s+citizen"
                                r"|\b(u\.?\s?s\.?|united states)\s+citizenship\s+(is\s+)?(required|needed|mandatory)"
                                r"|\bcitizenship\s+requirement:\s*u\.?\s?s\.?\s+citizens?"
                                # Apollo and Technatomy wording, 2026-12-01:
                                r"|\brequires?\s+(u\.?\s?s\.?|united states)\s+citizenship\b"
                                r"|^\s*(u\.?\s?s\.?|united states)\s+citizenship\s+(and|\(|is|required)"
                                r"|[.:;•·\-]\s*(u\.?\s?s\.?|united states)\s+citizenship\s+(and|\(|is|required)"),
    ("security clearance", r"\b(active|current|secret|top secret|ts/sci|ts)\s+(security\s+)?clearance\b"
                           r"|\b(ability|able|eligible|eligibility)\s+to\s+obtain\s+(a\s+)?(dod\s+|us\s+|u\.s\.\s+|government\s+)?"
                           r"(security\s+)?clearance\b|\bclearance\s+(is\s+)?required\b"),
    ("U.S. Person required (export control)", r"\bmust\s+be\s+a\s+u\.?\s?s\.?\s+person\b|\bu\.?\s?s\.?\s+persons?\s+(only|status\s+(is\s+)?required|required)\b"
                                             r"|\bitar\b|\bexport[- ]controlled\s+(information|technology|data)\b"),
    ("commission only", r"\bcommission[-\s]only\b"),
    ("asks for fees", r"\b(training|starter|equipment)\s+(fee|kit)\s+(is\s+)?required\b"),
]


# Owner's choice: no defense contractors. Their jobs nearly always need a "U.S. Person" for export
# control (Lockheed's form asked it), and the user is not one yet. Name match on the company field.
DEFENSE = re.compile(r"\b(lockheed( martin)?|raytheon|rtx|collins aerospace|pratt (&|and) whitney|northrop( grumman)?|"
                     r"general dynamics|gdit|electric boat|l3 ?harris|bae systems|huntington ingalls|leidos|saic|"
                     r"science applications international|booz allen|caci|mantech|peraton|parsons|anduril|"
                     r"aerospace corp(oration)?|johns hopkins (university )?applied physics|jhu ?apl|mitre|"
                     r"skydio|saronic|shield ai|aevex|epirus|palantir usg|peraton labs|"  # 2026-12-14, found by the board hunt
                     r"sierra nevada|textron|general atomics|kbr)\b", re.I)


def defense_employer(company):
    """'defense contractor (U.S. Person)' when the company is on the list, else ''."""
    return "defense contractor (U.S. Person)" if DEFENSE.search(company or "") else ""


# Phrases that mention a dealbreaker word but say the opposite. Removed before scanning.
NEGATED = re.compile(r"\bno (security )?clearance (is )?(required|needed)\b|\bclearance (is )?not required\b"
                     r"|\bnone required\b|\bcitizenship (is )?not required\b")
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


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def is_rejected(cand, rejects=None):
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
    elif argv[:1] == ["list"]:
        for r in load():
            print(f"{r['date']} {r['company']} | {r['role']}: {r['reason']}" + (f'\n    "{r["quote"]}"' if r.get("quote") else ""))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
