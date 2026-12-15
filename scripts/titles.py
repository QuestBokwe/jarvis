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


# ---------- title families: catch jobs that are the same kind of role under another name ----------
# A target title = domain words (what the work is about) + a role word (what kind of job it is).
# "Operations Coordinator" -> domain {operations}, role {coordinator}. A posting is in that title's family when it
# has all of the title's domain words (or a sister word of each) and its role word (or a close sibling), so
# "Operations Specialist", "Program Assistant" and "Customer Support Representative" are not missed.
ROLE_WORDS = {"assistant", "associate", "coordinator", "analyst", "specialist", "administrator", "representative",
              "consultant", "advisor", "manager", "director", "lead", "officer", "technician", "clerk", "planner",
              "scheduler", "accountant", "auditor", "engineer", "developer", "designer", "scientist", "architect",
              "intern", "apprentice", "trainee", "nurse", "therapist", "teacher", "instructor", "writer", "editor",
              "producer", "strategist", "partner", "agent", "receptionist", "secretary", "bookkeeper", "buyer",
              "recruiter", "generalist", "supervisor", "head", "programmer", "operator", "tester"}
SIBLINGS = {
    "coordinator": {"specialist", "administrator", "planner", "scheduler", "assistant", "associate"},
    "assistant": {"coordinator", "clerk", "administrator", "receptionist", "secretary", "associate"},
    "associate": {"specialist", "representative", "analyst", "coordinator", "assistant"},
    "analyst": {"specialist", "associate", "consultant"},
    "specialist": {"coordinator", "associate", "analyst"},
    "consultant": {"analyst", "advisor", "specialist"},
    "advisor": {"consultant", "specialist"},
    "representative": {"associate", "specialist", "agent"},
    "administrator": {"coordinator", "specialist", "assistant"},
    "engineer": {"developer", "programmer"},
    "developer": {"engineer", "programmer"},
    "manager": {"lead", "supervisor", "head"},
    "director": {"head"},
    "accountant": {"bookkeeper", "auditor"},
    "technician": {"specialist", "analyst"},
}
NOT_DOMAIN = {"and", "of", "the", "for", "to", "in", "a", "an", "i", "ii", "iii", "iv", "junior", "jr", "senior", "sr",
              "entry", "level", "staff", "principal", "chief", "co", "op", "coop", "summer", "fall", "spring", "remote",
              "part", "time", "full", "new", "grad", "graduate", "management", "general", "services",
              "success", "control"}  # "Customer Success", "Inventory Control": the first word carries the meaning
# Domain words that mean nearly the same work. Kept short on purpose: each one widens every search.
DOMAIN_SIBLINGS = {
    "administrative": {"admin", "executive", "office", "clerical", "scheduling", "front", "records"},
    "office": {"administrative", "admin", "front"},
    "operations": {"ops", "logistics", "fulfillment", "process"},
    "customer": {"client", "member", "guest", "patient"},
    "client": {"customer"},
    "project": {"program", "pmo"},
    "program": {"project"},
    "inventory": {"warehouse", "materials", "stock"},
    "marketing": {"brand", "growth", "communications"},
    "finance": {"financial", "fp&a", "treasury"},
    "financial": {"finance"},
    "accounting": {"accounts", "bookkeeping"},
    "security": {"cybersecurity", "cyber", "infosec"},
    "cybersecurity": {"security", "cyber", "infosec"},
    "software": {"backend", "frontend", "application"},
    "nursing": {"nurse", "clinical"},
    "sales": {"account", "business development"},
}


def _words(s):
    return [w for w in __import__("re").findall(r"[a-z0-9+#&]+", (s or "").lower()) if w != "&"]


def _parts(title):
    """-> (domain words, role words with siblings) of one target title."""
    ws = _words(title)
    roles = {w for w in ws if w in ROLE_WORDS}
    for r in list(roles):
        roles |= SIBLINGS.get(r, set())
    domains = [w for w in ws if w not in ROLE_WORDS and w not in NOT_DOMAIN and len(w) > 1]
    return domains, roles


def family(titles_list):
    """-> list of (domain word groups, role words) per target title. Each group is a domain word plus its
    sister words. A posting must match EVERY group of one title: "Security Operations Intern" needs both
    security and operations, so a logistics job never rides in on "operations"."""
    fam = []
    for t in titles_list:
        domains, roles = _parts(t)
        if domains and roles:
            fam.append(([{d} | DOMAIN_SIBLINGS.get(d, set()) for d in domains], roles, t))
    return fam


_FAMILY = {}


def base_titles(profile):
    """The user's own target titles, without the alternate names (those are for exact matching)."""
    return list(profile.get("target_roles", [])) + list(profile.get("target_jobs", []))


def similar(title, titles_list=None):
    """'' when the posting is not the same kind of role as a target title, else that target title.
    titles_list: the target titles; default data/profile.json."""
    if titles_list is None:
        if "default" not in _FAMILY:
            try:
                prof = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
                _FAMILY["default"] = family(base_titles(prof))
            except (OSError, ValueError):
                _FAMILY["default"] = []
        fam = _FAMILY["default"]
    else:
        fam = family(titles_list)
    ws = set(_words(title))
    for groups, roles, target in fam:
        if ws & roles and all(ws & g for g in groups):
            return target
    return ""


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
