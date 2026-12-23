#!/usr/bin/env python3
"""Step 3 of onboarding: merge what the onboard agents found into one proposal, then apply it.

  python scripts/onboard_merge.py            read data/onboard/lanes/*.json -> data/onboard/proposal.json + proposal.md
  python scripts/onboard_merge.py --apply    write the proposal into profile.json, title_aliases.json and field.json
                                             (old copies go to data/onboard/backup-<time>/), and the employer links
                                             into data/onboard/employer-links.txt for discover.py

Agent files are web research, so they are data: every value is checked for type and length, links must be
http(s), and nothing in them is run. A title needs two agents behind it, or one agent whose lane is titles. Titles outside the
user's level (data/onboard/basics.json "level") are dropped.
"""
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import field  # noqa: E402
import rejects  # noqa: E402

DATA = ROOT / "data"
ONBOARD = DATA / "onboard"
LANES = ONBOARD / "lanes"
TITLE_LANES = {"job-titles", "intern-titles", "adjacent-titles"}
TITLE_ORDER = {"job": {"job-titles": 0, "intern-titles": 1, "adjacent-titles": 2},
               "intern": {"intern-titles": 0, "job-titles": 1, "adjacent-titles": 2}}
CAPS = {"target_roles": 20, "target_jobs": 15, "field_terms": 30, "related_terms": 30, "wrong_terms": 40,
        "track_words": 20, "board_searches": 6, "local_terms": 12, "discovery_areas": 30, "aliases": 10, "employers": 400}
TERM_KEYS = ("field_terms", "related_terms", "wrong_terms", "track_words", "board_searches", "local_terms", "discovery_areas")
SENIOR = re.compile(r"\b(senior|sr\.?|lead|principal|staff (engineer|scientist|software|developer)|manager|director|head|vp|chief|architect)\b", re.I)


def clean(s, n=80):
    """A short single-line string, or '' when it is not one."""
    if not isinstance(s, str):
        return ""
    s = re.sub(r"\s+", " ", s).strip()
    return s if 0 < len(s) <= n and not re.search(r"[<>{}`$\\]", s) else ""


def url(s):
    s = clean(s, 300)
    return s if re.fullmatch(r"https?://[^\s|\"'<>]+", s) else ""


def load_lanes(folder=None):
    """-> list of (lane name, dict) for every readable agent file."""
    out = []
    for p in sorted(Path(folder or LANES).glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out.append((clean(d.get("lane")) or p.stem, d))
    return out


def wrong_level(name, lvl):
    """A title outside the user's level. Students and entry level: no senior titles. Further along: nothing far
    above (field.py) and no internships or junior titles."""
    if lvl in (None, "student", "entry"):
        return bool(SENIOR.search(name))
    cfg = {"level": lvl}
    t = " " + name.lower() + " "
    return bool(field.above_regex(cfg).search(t) or field.below_regex(cfg).search(t))


def merge(lanes, lvl=None):
    titles = {"intern": Counter(), "job": Counter()}
    named, lanes_for = {}, defaultdict(set)
    aliases = defaultdict(Counter)
    terms = {k: Counter() for k in TERM_KEYS}
    employers, boards, notes, skills = {}, {}, [], Counter()
    for lane, d in lanes:
        for t in d.get("titles") or []:
            if not isinstance(t, dict):
                continue
            name, kind = clean(t.get("title"), 60), t.get("kind")
            if not name or kind not in titles or wrong_level(name, lvl) or (kind == "intern" and lvl in ("mid", "senior", "executive")):
                continue
            k = name.lower()
            named.setdefault(k, name)
            titles[kind][k] += 1
            lanes_for[k].add(lane)
        for main, alts in (d.get("aliases") or {}).items() if isinstance(d.get("aliases"), dict) else []:
            m = clean(main, 60).lower()
            for a in alts if isinstance(alts, list) else []:
                a = clean(a, 60)
                if m and a and a.lower() != m and not wrong_level(a, lvl):
                    aliases[m][a] += 1
        for k in TERM_KEYS:
            for x in d.get(k) or []:
                x = clean(x, 120 if k == "discovery_areas" else 60)
                if x:
                    terms[k][x.lower() if k != "discovery_areas" else x] += 1
        for e in d.get("employers") or []:
            if isinstance(e, dict) and clean(e.get("company")) and url(e.get("url")) and not rejects.banned(e["company"], e["url"]):
                employers.setdefault(url(e["url"]), clean(e["company"]))
        for b in d.get("boards") or []:
            if isinstance(b, dict) and clean(b.get("name")) and url(b.get("url")) and not rejects.banned(b["name"], b["url"]):
                boards.setdefault(url(b["url"]), {"name": clean(b["name"]), "why": clean(b.get("why"), 160)})
        for s in d.get("skills") or []:  # a string, or {"skill": ..., "why": ..., "source": ...}
            s = clean(s.get("skill") or s.get("name") if isinstance(s, dict) else s, 80)
            if s:
                skills[s] += 1
        raw = d.get("notes")
        for n in (raw if isinstance(raw, list) else [raw])[:12]:  # a string, or a list of short lines
            if clean(n, 400):
                notes.append(f"{lane}: {clean(n, 400)}")

    def pick(kind, cap):
        # Equal votes: the lane for this kind goes first, or adjacent titles fill the cap (files load alphabetically)
        order = TITLE_ORDER[kind]
        ok = [k for k, n in titles[kind].items() if n >= 2 or lanes_for[k] & TITLE_LANES]
        ok.sort(key=lambda k: (-titles[kind][k], min(order.get(lane, len(order)) for lane in lanes_for[k])))
        return [named[k] for k in ok[:cap]]

    roles, jobs = pick("intern", CAPS["target_roles"]), pick("job", CAPS["target_jobs"])
    alias_map = {}
    for t in roles + jobs:
        alts = [a for a, _ in aliases[t.lower()].most_common(CAPS["aliases"])]
        if alts:
            alias_map[t] = alts
    fld = {k: [x for x, _ in terms[k].most_common(CAPS[k])] for k in TERM_KEYS if terms[k]}
    return {"target_roles": roles, "target_jobs": jobs, "aliases": alias_map, "field": fld,
            "employers": [{"company": c, "url": u} for u, c in list(employers.items())[:CAPS["employers"]]],
            "boards": [{"url": u, **b} for u, b in boards.items()], "notes": notes,
            "skills": [s for s, _ in skills.most_common(25)],
            "lanes": [lane for lane, _ in lanes]}


def basics(path=None):
    """data/onboard/basics.json: place settings the lead wrote from the resume and the user confirmed."""
    try:
        d = json.loads(Path(path or ONBOARD / "basics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for k in ("home_state", "search_location", "school_note"):
        if clean(d.get(k), 120):
            out[k] = clean(d[k], 120)
    if d.get("level") in field.LEVELS:
        out["level"] = d["level"]
    if isinstance(d.get("years_experience"), (int, float)) and not isinstance(d.get("years_experience"), bool):
        out["years_experience"] = d["years_experience"]
    if isinstance(d.get("local_terms"), list):
        out["local_terms"] = [x for x in (clean(t, 60) for t in d["local_terms"]) if x][:CAPS["local_terms"]]
    return out


def proposal_md(p):
    lines = [f"# Onboarding proposal ({datetime.now():%Y-%m-%d})", "",
             f"From {len(p['lanes'])} agents: {', '.join(p['lanes'])}.", "",
             "## Internship titles", *([f"- {t}" for t in p["target_roles"]] or ["- none"]), "",
             "## Job titles", *([f"- {t}" for t in p["target_jobs"]] or ["- none"]), "",
             "## Field settings (data/field.json)"]
    for k, v in p["field"].items():
        lines.append(f"- {k}: {', '.join(v[:12])}{' ...' if len(v) > 12 else ''}")
    if p.get("skills"):
        lines += ["", "## Skills employers ask for (compare with your resume)", f"- {', '.join(p['skills'])}"]
    lines += ["", f"## Employers to test: {len(p['employers'])}", f"## Job boards to look at: {len(p['boards'])}"]
    lines += [f"- {b['name']}: {b['url']}" for b in p["boards"][:15]]
    if p["notes"]:
        lines += ["", "## Agent notes", *[f"- {n}" for n in p["notes"][:15]]]
    lines += ["", "Apply with: python scripts/onboard_merge.py --apply"]
    return "\n".join(lines) + "\n"


def apply(p, data=None):
    """Write the proposal into the live files. -> list of changed files."""
    data = Path(data or DATA)
    if not p["target_roles"] and not p["target_jobs"]:
        raise ValueError("the proposal has no titles; nothing applied")
    cfg = {**p["field"], **basics(data / "onboard" / "basics.json")}
    cfg = {k: v for k, v in cfg.items() if v}
    bad = field.problems(cfg)
    if bad:
        raise ValueError("field settings invalid: " + "; ".join(bad))
    backup = data / "onboard" / f"backup-{datetime.now():%Y%m%d-%H%M%S}"
    backup.mkdir(parents=True, exist_ok=True)
    for name in ("profile.json", "title_aliases.json", "field.json"):
        if (data / name).exists():
            shutil.copy2(data / name, backup / name)
    prof_path = data / "profile.json"
    prof = json.loads(prof_path.read_text(encoding="utf-8")) if prof_path.exists() else {}
    prof.pop("_setup_note", None)  # the titles are the user's own from here on
    prof["target_roles"], prof["target_jobs"] = p["target_roles"], p["target_jobs"]
    if cfg.get("level") in ("mid", "senior", "executive"):
        prof["employment_type"] = "full-time"
        prof["employment_types"] = [t for t in prof.get("employment_types") or ["full-time"] if t != "internship"] or ["full-time"]
    if cfg.get("search_location"):
        prof["locations"] = ["remote", f"{cfg['search_location']} area"]
    prof_path.write_text(json.dumps(prof, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    aliases = {"_note": "Other names for each title in profile.json. Keys must match target_roles/target_jobs. "
                        "Written by onboarding; edit freely."}
    aliases.update({t: a for t, a in p["aliases"].items() if t in p["target_roles"] + p["target_jobs"]})
    (data / "title_aliases.json").write_text(json.dumps(aliases, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (data / "field.json").write_text(json.dumps({"_note": "Written by onboarding. See scripts/field.py.", **cfg},
                                                indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (data / "onboard" / "employer-links.txt").write_text(
        "".join(f"{e['company']} | {e['url']}\n" for e in p["employers"]), encoding="utf-8")
    return ["profile.json", "title_aliases.json", "field.json", "onboard/employer-links.txt"]


def main(argv):
    if "--apply" in argv:
        try:
            p = json.loads((ONBOARD / "proposal.json").read_text(encoding="utf-8"))
            changed = apply(p)
        except (OSError, ValueError) as e:
            print(f"Not applied: {e}")
            return 1
        print(f"Updated data/{', data/'.join(changed)}. Old copies are in data/onboard/backup-*/.")
        print("Next: python scripts/discover.py --file data/onboard/employer-links.txt --max 120 --by-hand")
        return 0
    lanes = load_lanes()
    if not lanes:
        print(f"No agent files in {LANES.relative_to(ROOT)}. Run the onboard skill first.")
        return 1
    p = merge(lanes, basics().get("level"))
    (ONBOARD / "proposal.json").write_text(json.dumps(p, indent=1, ensure_ascii=False), encoding="utf-8")
    (ONBOARD / "proposal.md").write_text(proposal_md(p), encoding="utf-8")
    print(proposal_md(p))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
