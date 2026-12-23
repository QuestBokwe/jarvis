#!/usr/bin/env python3
"""What field and what place the scanners look for. One file, data/field.json, written by the onboard skill
from the user's resume (or by hand). With no file, the field words fall back to a
built-in example (security and IT, student level) and no place counts as local: only remote jobs pass the
place check until the user's area is set. `jarvis onboard` writes the real settings.

  python scripts/field.py          show what the scanners use now
  python scripts/field.py check    validate data/field.json

data/field.json keys (all optional; a missing key keeps its default):
  field_terms      words or phrases that put a job title in the user's field ("nurs*" means nurse, nursing...)
  related_terms    nearby work that is still worth a look
  wrong_terms      titles that are never the user's field
  track_words      the user's core words, for the scorer's title match
  board_searches   short search words sent to Workday, Oracle and Himalayas boards
  local_terms      cities, counties or metro names the user can travel to
  home_state       full state name, e.g. "Texas" (remote jobs limited to it still count)
  search_location  "City, ST" for job-board searches
  school_note      what to say when an on-site fall or spring job clashes with classes
  level            student | entry | mid | senior | executive (default student)
  years_experience the user's years of work in the field (default: typical for the level)
  discovery_areas  kinds of employers the board-hunt agents look through
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "field.json"
LISTS = ("field_terms", "related_terms", "wrong_terms", "track_words", "board_searches", "local_terms", "discovery_areas")
TEXTS = ("home_state", "search_location", "school_note", "level")
STATE_ABBR = {"Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
              "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA",
              "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
              "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
              "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
              "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
              "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
              "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD",
              "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
              "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY"}


def load(path=None):
    """-> the saved settings, or {} when there are none or the file is broken (defaults then apply)."""
    try:
        cfg = json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def problems(cfg):
    """-> list of problems in a settings dict ([] = fine)."""
    out = []
    for k, v in cfg.items():
        if k.startswith("_"):
            continue
        if k in LISTS:
            cap = 120 if k == "discovery_areas" else 80
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() and len(x) <= cap for x in v):
                out.append(f"{k} must be a list of short strings")
            elif k != "discovery_areas" and not v:
                out.append(f"{k} is empty: leave it out to keep the default")
        elif k in TEXTS:
            if not isinstance(v, str) or len(v) > 120:
                out.append(f"{k} must be a short string")
            elif k == "home_state" and v and v not in STATE_ABBR:
                out.append(f"home_state {v!r} is not a US state name")
            elif k == "level" and v not in ("student", "entry", "mid", "senior", "executive"):
                out.append("level must be student, entry, mid, senior or executive")
        elif k == "years_experience":
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 60:
                out.append("years_experience must be a number from 0 to 60")
        else:
            out.append(f"unknown key {k}")
    return out


def _term(t):
    """One term -> regex text. Letters stay literal, '*' means any word ending, a space matches any spacing."""
    if t.strip().lower() == "intern*":  # internships, not "internal audit" or "international" (2026-12-22)
        return r"intern(?:s|ships?)?"
    return re.sub(r"(\\ )+", r"\\s+", re.escape(t.strip().lower())).replace(r"\*", r"\w*")


def terms_pattern(terms):
    return r"\b(" + "|".join(_term(t) for t in terms) + r")\b"


def get(key, default, cfg=None):
    cfg = load() if cfg is None else cfg
    v = cfg.get(key)
    return v if v else default


def regex(key, default, cfg=None, extra=(), flags=re.I):
    """The user's terms for key (plus extra keys) as one regex; the default pattern when key is not set."""
    cfg = load() if cfg is None else cfg
    if not cfg.get(key):
        return re.compile(default, flags)
    terms = list(cfg[key]) + [t for k in extra for t in cfg.get(k) or []]
    return re.compile(terms_pattern(terms), flags)


def words(key, default, cfg=None):
    """A set of single lower-case words (multi-word terms are split)."""
    cfg = load() if cfg is None else cfg
    if not cfg.get(key):
        return set(default)
    return {w for t in cfg[key] for w in re.findall(r"[a-z0-9+#]+", t.lower())}


# ---- place ----
NOWHERE = r"(?!x)x"  # matches nothing
DEFAULT_LOCAL = NOWHERE  # no area set yet: only remote counts as near
DEFAULT_HOME = NOWHERE
DEFAULT_SEARCH = "United States"


def _place(t):
    """One local term -> regex text. A town or county named like a state is not that state: "delaware" (the Ohio county)
    is not "Wilmington, Delaware" (2026-12-22). New York keeps both: the city's jobs often name only the state."""
    if t.strip().lower() in {s.lower() for s in STATE_ABBR} - {"new york"}:
        return rf"(?<!, )(?<!,)\b{_term(t)}\b(?!,?\s*(?:united states|usa?)\b)"
    return _term(t)


def place_pattern(terms):
    return r"\b(" + "|".join(_place(t) for t in terms) + r")\b"


def local_pattern(cfg=None):
    """Places near the user, as regex text (no 'remote')."""
    cfg = load() if cfg is None else cfg
    terms = list(cfg.get("local_terms") or [])
    state = cfg.get("home_state")
    if not terms and not state:
        return DEFAULT_LOCAL
    parts = [_place(t) for t in terms if t.strip().lower() != (state or "").lower()]
    if state:
        parts += [_term(state), r"\b" + STATE_ABBR[state].lower() + r"\b"]
    return "|".join(parts)


def home_pattern(cfg=None):
    """The home state, full name or two-letter code."""
    cfg = load() if cfg is None else cfg
    state = cfg.get("home_state")
    return rf"{_term(state)}|\b{STATE_ABBR[state]}\b" if state in STATE_ABBR else DEFAULT_HOME


def search_location(cfg=None):
    return get("search_location", DEFAULT_SEARCH, cfg)


def school_note(cfg=None):
    return get("school_note", "term overlaps your classes and it is on site", cfg)


# ---- career level ----
LEVELS = ("student", "entry", "mid", "senior", "executive")
DEFAULT_YEARS = {"student": 0, "entry": 1, "mid": 4, "senior": 8, "executive": 12}
RANK = {"intern": 0, "student": 0, "entry": 1, "junior": 1, "mid": 2, "senior": 3, "executive": 4}
# Title words above each level. Student and entry keep the original list exactly.
ABOVE = {
    "student": r"\b(senior|sr|lead|principal|staff|manager|director|architect|head|iii|iv"
               r"|vice|president|vp|avp|svp|evp|chief|ciso|supervisor)\b|\b(level|tier) (3|4|iii|iv)\b",
    "mid": r"\b(principal|distinguished|fellow|director|head|vice|president|vp|avp|svp|evp|chief(?! of staff)|ciso|cto|cio|cfo|ceo|coo)\b",
    "senior": r"\b(vice|president|vp|avp|svp|evp|chief(?! of staff)|ciso|cto|cio|cfo|ceo|coo)\b",  # Chief of Staff is not C-suite
    "executive": r"(?!x)x",  # nothing is above
}
ABOVE["entry"] = ABOVE["student"]
# Title words below each level (a senior person does not want internships).
BELOW = {
    "student": r"(?!x)x", "entry": r"\b(intern|internship|co-?op|apprentice\w*|externship)\b",
    "mid": r"\b(intern|internship|co-?op|apprentice\w*|externship|trainee|new grad\w*|graduate program|entry[- ]level|junior|jr)\b",
}
# Senior and up: analyst, associate, coordinator and assistant titles are too junior too, unless a senior
# word sits right before them ("Principal Analyst", "Associate Director" and "Assistant Vice President" stay).
BELOW["senior"] = BELOW["executive"] = (BELOW["mid"][:-3] + r"|(?<!principal )(?<!lead )(?<!staff )analyst"
                                        r"|associate(?! (director|vice|general|partner|principal))|coordinator"
                                        r"|assistant(?! (director|vice|general|manager))|representative|specialist)\b")
SUFFIXES = {"student": ["entry level", "remote", "junior", "part-time"], "entry": ["entry level", "remote", "junior", "associate"],
            "mid": ["remote", "II", "experienced", "specialist"], "senior": ["senior", "lead", "remote", "principal"],
            "executive": ["director", "head of", "vice president", "remote"]}


def level(cfg=None):
    """The user's career level. Default 'student'."""
    cfg = load() if cfg is None else cfg
    lv = cfg.get("level")
    return lv if lv in LEVELS else "student"


def years(cfg=None):
    """Years of experience the user has (given, or typical for the level)."""
    cfg = load() if cfg is None else cfg
    y = cfg.get("years_experience")
    return int(y) if isinstance(y, (int, float)) and 0 <= y <= 60 else DEFAULT_YEARS[level(cfg)]


def max_years(cfg=None):
    """A posting that requires this many years or more is out of reach: rejected. Student default: 3."""
    return years(cfg) + 3 if level(cfg) != "student" else 3


def above_regex(cfg=None):
    return re.compile(ABOVE[level(cfg)])


def below_regex(cfg=None):
    return re.compile(BELOW[level(cfg)])


def early_career(cfg=None):
    return level(cfg) in ("student", "entry")


def query_suffixes(cfg=None):
    where = search_location(cfg)
    return SUFFIXES[level(cfg)] + ([where.replace(",", "")] if where != "United States" else [])


def main(argv):
    cfg = load()
    if argv[:1] == ["check"]:
        if not CONFIG.exists():
            print(f"No {CONFIG.relative_to(ROOT)}: the built-in example field (security and IT) is used and no area is set. Run: jarvis onboard")
            return 0
        bad = problems(cfg) if cfg else ["not valid JSON"]
        print("\n".join(bad) if bad else "field.json is fine.")
        return 1 if bad else 0
    print(f"settings file: {'data/field.json' if cfg else 'none, built-in defaults'}")
    for k in LISTS + TEXTS:
        print(f"{k}: {cfg[k] if cfg.get(k) else '(default)'}")
    print(f"level in use: {level(cfg)}, {years(cfg)} years; postings needing {max_years(cfg)}+ years are rejected")
    return 0


def sample_left(data=None):
    """What in data/profile.json is still the made-up example, and how to fix it. [] when it is the user's own.
    Onboarding sets the job titles only, so the name and contact details are fixed by hand."""
    data = Path(data or ROOT / "data")
    try:
        p = json.loads((data / "profile.json").read_text(encoding="utf-8"))
        s = json.loads((ROOT / "examples" / "data" / "profile.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    if p.get("name") == s["name"]:
        out.append(f"the name is the example, {s['name']} (put yours in data/profile.json)")
    elif "_setup_note" in p and p.get("name") in ("", None, "OWNER TO ANSWER"):
        out.append("your name is missing (add it in data/profile.json)")
    mine = p.get("contact") or {}
    if any(mine.get(k) == s["contact"][k] for k in ("email", "phone", "linkedin", "github")):
        out.append("the contact details are the example's (put yours in data/profile.json)")
    if "_setup_note" in p and all(p.get(k) == s[k] for k in ("target_roles", "target_jobs")):
        out.append("the job titles are the examples (run: jarvis onboard)")
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
