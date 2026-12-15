#!/usr/bin/env python3
"""Every name for each target title (The user 2026-12-08: "include every name").

profile.json keeps the short list (target_roles = internships, target_jobs = jobs).
data/title_aliases.json adds the other names employers use for each one.

  python scripts/titles.py            print every title, interns then jobs
  python scripts/titles.py --check    exit 1 if an alias key is not a profile title
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALIASES = ROOT / "data" / "title_aliases.json"


def load_aliases(path=None):
    p = Path(path or ALIASES)
    if not p.exists():
        return {}
    return {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if not k.startswith("_")}


def expand(titles, aliases=None):
    """Each title followed by its other names, no duplicates (case-insensitive), order kept."""
    aliases = load_aliases() if aliases is None else aliases
    out, seen = [], set()
    for t in titles:
        for x in [t] + list(aliases.get(t, [])):
            if x.lower() not in seen:
                seen.add(x.lower())
                out.append(x)
    return out


def all_titles(profile, kind="both", aliases=None):
    """kind: 'interns' (target_roles), 'jobs' (target_jobs) or 'both'."""
    base = []
    if kind in ("interns", "both"):
        base += profile.get("target_roles", [])
    if kind in ("jobs", "both"):
        base += profile.get("target_jobs", [])
    return expand(base, aliases)


def rotate(xs, cap, today=None):
    """Daily slice of at most cap items. The start moves by cap each day, so the whole list is
    covered every ceil(len/cap) days. A long run never has to search every name every day."""
    if not xs or cap <= 0 or len(xs) <= cap:
        return list(xs)
    k = ((today or date.today()).toordinal() * cap) % len(xs)
    return (xs[k:] + xs[:k])[:cap]


def unknown_keys(profile, aliases=None):
    aliases = load_aliases() if aliases is None else aliases
    known = set(profile.get("target_roles", []) + profile.get("target_jobs", []))
    return sorted(set(aliases) - known)


def main(argv):
    profile = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    if argv and argv[0] == "--check":
        bad = unknown_keys(profile)
        for b in bad:
            print(f"alias key not in profile.json: {b}")
        return 1 if bad else 0
    for kind in ("interns", "jobs"):
        names = all_titles(profile, kind)
        print(f"{kind}: {len(names)}")
        for n in names:
            print(f"  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
