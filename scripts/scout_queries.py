#!/usr/bin/env python3
"""Web search queries for job-scout, built from profile.json and master_resume.md.
Covers every internship term (summer, spring, fall, co-op, part-time, year-round), not only summer.

Every query targets employers' own hiring sites (ATS pages), so results come with the
employer URL, posted date, and requisition id the tracker gate needs. Nothing about
The user leaves this machine except role titles and skill names already on their resume.

  python scripts/scout_queries.py [max]      print up to max queries (default 12), one per line
  python scripts/scout_queries.py --jobs [max]  print non-intern job queries built from resume skills (default 10)
  python scripts/scout_queries.py --domains  print the ATS domains, for WebSearch allowed_domains
  python scripts/scout_queries.py --batches  print how many batches cover every title (daily run)
  python scripts/scout_queries.py --batch K  print batch K (1-based): 6 titles each, then resume-skill
                                             batches; prints nothing past the last batch
  python scripts/scout_queries.py --done K N record that every query of batch K (or "jobs") was searched, N hits
  python scripts/scout_queries.py --pending  print what is still unsearched today; exit 1 if anything is

--done / --pending (2026-12-13): a scan quit after batch 1 of 7 with hours left. run_task.py now reads
--pending after the scan and sends it back to finish.

Batches (The user 2026-12-04): the daily scout searches ALL titles, 6 at a time, batch after batch.
The order rotates daily, so if a run hits its time limit, different titles miss out each day.

Run each query with WebSearch and allowed_domains set to the --domains list. That keeps
results on employer pages (no aggregators, no blogs).
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import titles  # noqa: E402
import field  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "data" / "profile.json"
MASTER = ROOT / "data" / "master_resume.md"

ATS_SITES = ["boards.greenhouse.io", "job-boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com",
             "myworkdayjobs.com", "jobs.smartrecruiters.com", "apply.workable.com", "icims.com"]


def season_year(today=None):
    """Internship season being hired for: next summer once August arrives."""
    t = today or date.today()
    return t.year + 1 if t.month >= 8 else t.year


def terms(today=None):
    """Every kind of internship, not only summer: the next summer, spring and fall terms,
    plus co-op, part-time, and no term word at all (year-round and unlabeled postings)."""
    t = today or date.today()
    spring = t.year + 1 if t.month >= 5 else t.year
    fall = t.year + 1 if t.month >= 9 else t.year
    return [f"summer {season_year(t)}", "", f"spring {spring}", f"fall {fall}", "co-op", "part-time"]


def resume_skills(text, limit=6):
    """A few resume skills worth searching on, whatever the resume's layout (scripts/resume_skills.py)."""
    import resume_skills as rs
    return rs.top(text, limit)


def field_word():
    """The word that keeps a skill search inside the user's field: their first track word or field word
    (data/field.json), "security" for the default setup. 'Excel' alone finds every job on earth."""
    cfg = field.load()
    for key in ("track_words", "field_terms"):
        for w in cfg.get(key) or []:
            w = w.replace("*", "").strip()
            if w:
                return w
    return "security"


def build(profile, resume_text, max_q=12, today=None):
    tl = terms(today)
    roles = [re.sub(r"\s*intern\s*$", "", r, flags=re.I).strip() for r in profile.get("target_roles", [])]
    roles = [r for r in roles if r]
    if roles:  # rotate daily so a long title list is fully covered over a few runs (2026-12-04)
        k = (today or date.today()).toordinal() % len(roles)
        roles = roles[k:] + roles[:k]
    # rotate terms across roles so any cap still covers several terms
    role_q = [f'"{r} intern" {tl[i % len(tl)]}'.strip() for i, r in enumerate(roles)]
    role_q += [f'"{roles[0]} intern" {t}'.strip() for t in tl if roles and f'"{roles[0]} intern" {t}'.strip() not in role_q]
    skill_q = [f'intern "{skill}" {field_word()}' for skill in resume_skills(resume_text)]
    q = [x for pair in zip(role_q, skill_q) for x in pair]  # alternate so a small max gets both kinds
    q += role_q[len(skill_q):] + skill_q[len(role_q):]
    seen, out = set(), []
    for x in q:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out[:max_q]


ROLE_CAP = 36  # title queries per day (6 batches of 6); about 120 names are covered every 4 days


def _quoted(title):
    """'SOC Analyst Intern' -> '"SOC Analyst intern"'; 'Cybersecurity Co-op' stays as written."""
    t = re.sub(r"\s*intern\s*$", "", title, flags=re.I).strip()
    return f'"{t} intern"' if t != title.strip() else f'"{title.strip()}"'


def batches(profile, resume_text, size=6, today=None):
    """One query per title (terms rotate across titles), in chunks of size, then resume-skill chunks.
    Students search internship titles; everyone else searches their job titles with level words."""
    if not field.early_career() or not profile.get("target_roles"):
        roles = titles.rotate(titles.all_titles(profile, "jobs"), ROLE_CAP, today)
        sfx = field.query_suffixes()
        role_q = list(dict.fromkeys(f'"{r}" {sfx[i % len(sfx)]}'.strip() for i, r in enumerate(roles)))
        skill_q = [f'"{skill}" {field_word()} {sfx[i % len(sfx)]}' for i, skill in enumerate(resume_skills(resume_text))]
        chunk = lambda xs: [xs[i:i + size] for i in range(0, len(xs), size)]  # noqa: E731
        return chunk(role_q) + chunk(skill_q)
    tl = terms(today)
    # Every name for every intern title (data/title_aliases.json, the user 2026-12-08), a daily slice of
    # ROLE_CAP so a run fits its time limit; the slice moves each day so all names get searched.
    roles = titles.rotate(titles.all_titles(profile, "interns"), ROLE_CAP, today)
    role_q = list(dict.fromkeys(f'{_quoted(r)} {tl[i % len(tl)]}'.strip() for i, r in enumerate(roles)))
    skill_q = [f'intern "{skill}" {field_word()}' for skill in resume_skills(resume_text)]
    chunk = lambda xs: [xs[i:i + size] for i in range(0, len(xs), size)]  # noqa: E731
    return chunk(role_q) + chunk(skill_q)


RUNS = ROOT / "data" / "scout_runs"


def _done_file(today=None):
    return RUNS / f"{(today or date.today()).isoformat()}-batches.json"


def load_done(today=None):
    try:
        return json.loads(_done_file(today).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mark_done(key, hits, total, today=None):
    """Record one searched batch. key is 1..total or 'jobs'."""
    key = str(key)
    if key != "jobs" and not (key.isdigit() and 1 <= int(key) <= total):
        raise ValueError(f"no batch {key}: use 1 to {total}, or jobs")
    done = load_done(today) | {key: int(hits)}
    RUNS.mkdir(parents=True, exist_ok=True)
    _done_file(today).write_text(json.dumps(done, indent=1), encoding="utf-8")
    return done


def pending(total, today=None):
    done = load_done(today)
    return [k for k in [str(i) for i in range(1, total + 1)] + ["jobs"] if k not in done]


JOB_SUFFIXES = field.query_suffixes()  # by level: "entry level, junior" for students, "senior, lead" for seniors


def build_jobs(profile, resume_text, max_q=10):
    """Non-intern jobs found by resume skills, not titles (The user: titles do not matter, 2026-11-29)."""
    skills = resume_skills(resume_text, limit=8)
    q = [f'"{sk}" {field_word()} {JOB_SUFFIXES[i % len(JOB_SUFFIXES)]}' for i, sk in enumerate(skills)]
    q += [f'"{skills[0]}" {t}' for t in JOB_SUFFIXES if skills]
    return list(dict.fromkeys(q))[:max_q]


def main(argv):
    if argv and argv[0] == "--domains":
        print(json.dumps(ATS_SITES))
        return 0
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    if argv and argv[0] in ("--batch", "--batches"):
        b = batches(profile, MASTER.read_text(encoding="utf-8"))
        if argv[0] == "--batches":
            print(len(b))
        elif len(argv) > 1 and 1 <= int(argv[1]) <= len(b):
            print("\n".join(b[int(argv[1]) - 1]))
        return 0
    if argv and argv[0] in ("--done", "--pending"):
        total = len(batches(profile, MASTER.read_text(encoding="utf-8")))
        if argv[0] == "--done":
            if len(argv) != 3:
                print("usage: --done <batch number or jobs> <hits>")
                return 2
            try:
                mark_done(argv[1], argv[2], total)
            except ValueError as e:
                print(e)
                return 2
        left = pending(total)
        print("pending: " + (", ".join(left) if left else "none"))
        return 1 if left and argv[0] == "--pending" else 0
    if argv and argv[0] == "--jobs":
        for line in build_jobs(profile, MASTER.read_text(encoding="utf-8"), int(argv[1]) if len(argv) > 1 else 10):
            print(line)
        return 0
    max_q = int(argv[0]) if argv else 12
    for line in build(profile, MASTER.read_text(encoding="utf-8"), max_q):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
