#!/usr/bin/env python3
"""What field and what place the scanners look for. One file, data/field.json, written by the onboard skill
from the user's resume (or by hand). With no file, the built-in defaults are the original owner's:
security and IT, around Morgantown, WV.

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
  discovery_areas  kinds of employers the board-hunt agents look through
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "field.json"
LISTS = ("field_terms", "related_terms", "wrong_terms", "track_words", "board_searches", "local_terms", "discovery_areas")
TEXTS = ("home_state", "search_location", "school_note")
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
        else:
            out.append(f"unknown key {k}")
    return out


def _term(t):
    """One term -> regex text. Letters stay literal, '*' means any word ending, a space matches any spacing."""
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
DEFAULT_LOCAL = r"morgantown|fairmont|clarksburg|west virginia|\bwv\b|pittsburgh"


def local_pattern(cfg=None):
    """Places near the user, as regex text (no 'remote')."""
    cfg = load() if cfg is None else cfg
    terms = list(cfg.get("local_terms") or [])
    state = cfg.get("home_state")
    if not terms and not state:
        return DEFAULT_LOCAL
    parts = [_term(t) for t in terms]
    if state:
        parts += [_term(state), r"\b" + STATE_ABBR[state].lower() + r"\b"]
    return "|".join(parts)


def home_pattern(cfg=None):
    """The home state, full name or two-letter code."""
    cfg = load() if cfg is None else cfg
    state = cfg.get("home_state")
    return rf"{_term(state)}|\b{STATE_ABBR[state]}\b" if state in STATE_ABBR else r"west virginia|\bWV\b"


def search_location(cfg=None):
    return get("search_location", "Morgantown, WV", cfg)


def school_note(cfg=None):
    return get("school_note", "term overlaps WVU classes and it is on site", cfg)


def main(argv):
    cfg = load()
    if argv[:1] == ["check"]:
        if not CONFIG.exists():
            print(f"No {CONFIG.relative_to(ROOT)}: the built-in defaults (security and IT, Morgantown WV) are used.")
            return 0
        bad = problems(cfg) if cfg else ["not valid JSON"]
        print("\n".join(bad) if bad else "field.json is fine.")
        return 1 if bad else 0
    print(f"settings file: {'data/field.json' if cfg else 'none, built-in defaults'}")
    for k in LISTS + TEXTS:
        print(f"{k}: {cfg[k] if cfg.get(k) else '(default)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
