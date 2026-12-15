#!/usr/bin/env python3
"""Resume quality gate (roadmap Priority 3). Every claim must trace to data/master_resume.md.

  python scripts/resume_check.py "data/applications/<internships|jobs>/<folder>"     check one packet, write changes.md
  python scripts/resume_check.py --all                            check every packet, summary only
  python scripts/resume_check.py --open                           only packets still waiting to be submitted

Checks
  FAIL  a number, acronym, or proper name in resume.md that is not in master_resume.md
  FAIL  a required section missing (EXPERIENCE, EDUCATION, SKILLS)
  FAIL  a character the PDF font cannot draw (it would print as a black box)
  WARN  a bullet whose wording is far from every master line (reworded: The user should read it)
Exit 1 on any FAIL. Writes changes.md next to resume.md: kept, reworded, reordered, dropped.
"""
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "data" / "master_resume.md"
APPS = ROOT / "data" / "applications"
REQUIRED = ("EXPERIENCE", "EDUCATION", "SKILLS")  # no summary in the 2026-12-01 layout
WARN_BELOW = 0.45
# Short forms of facts that ARE in the master. Add a pair here only for a true abbreviation.
ALIASES = {"wvu": "west virginia university", "aas": "a.a.s.", "bs": "b.s."}
# Words that may be capitalized in a resume without being a claim.
COMMON = {"i", "a", "an", "the", "and", "or", "of", "in", "on", "for", "to", "with", "by", "at",
          "lab", "labs", "intern", "internship", "student", "seeking", "built", "planned",
          "present", "expected", "summer", "fall", "spring", "winter"}


def clean(line):
    line = line.replace("&#x20;", " ").replace("\t", " ")
    line = re.sub(r"^\s*#+\s*", "", line)
    line = re.sub(r"^(\s*[-*•]\s*)?\*\*(.+?)\*\*", r"\1\2", line).replace("**", "")
    line = re.sub(r"^\s*[-*•]\s*", "", line)
    return re.sub(r"\s+", " ", line.replace("–", "-").replace("—", "-")).strip()


def master_lines(text):
    return [c for c in (clean(x) for x in text.splitlines()) if c]


def words(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def claim_tokens(line):
    """Numbers, acronyms, and capitalized names that a reader would take as facts."""
    out = set(re.findall(r"\d+(?:\.\d+)?%?\+?", line))
    body = re.sub(r"^[^:]{1,40}:\s", "", line)  # drop a 'Label: ' prefix (skills categories)
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9+./-]*", body):
        w, start = m.group(0).strip("./-"), m.start()
        sentence_start = start == 0 or re.search(r"[.;:!?(]\s*$", body[:start])
        if re.search(r"[A-Z].*[A-Z]|\d|\+", w) or (w[:1].isupper() and not sentence_start):
            if w.lower() not in COMMON:
                out.add(w)
    return out


def known(tok, master_text_l, master_words):
    t = tok.lower().rstrip("+")
    if t in master_words:
        return True
    if re.fullmatch(r"\d+(\.\d+)?%?", t):
        return re.search(rf"(?<![\d.]){re.escape(t)}(?![\d.])", master_text_l) is not None
    if t in ALIASES and ALIASES[t] in master_text_l:
        return True
    if t.endswith("s") and t[:-1] in master_words:  # plural of a known term (PRs, labs)
        return True
    return t in master_text_l


def best_match(line, mlines):
    best, score = None, 0.0
    for i, m in enumerate(mlines):
        s = SequenceMatcher(None, words(line), words(m)).ratio()
        if s > score:
            best, score = i, s
    return best, score


def parse_resume(text):
    """-> list of (section, kind, cleaned text). kind: head, item, text. Name and contact excluded."""
    out, section = [], ""
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw.startswith("## "):
            section = clean(raw).upper()
            out.append((section, "section", section))
        elif not section:
            continue  # name and contact block: checked separately
        elif raw.startswith("### "):
            out.append((section, "head", clean(raw)))
        elif raw.lstrip().startswith(("- ", "* ")):
            out.append((section, "item", clean(raw)))
        else:
            out.append((section, "text", clean(raw)))
    return out


def check(resume_md, master_text):
    mlines = master_lines(master_text)
    mt_l = " ".join(mlines).lower()
    mw = set(words(mt_l)) | {w.lower().strip("./-") for w in re.findall(r"[A-Za-z0-9+./-]+", mt_l)}
    job = resume_md.parent / "job.md"  # naming the employer or the job title is not a claim about the user
    if job.exists():
        mw |= set(words(job.read_text(encoding="utf-8").splitlines()[0]))
    text = resume_md.read_text(encoding="utf-8")
    fails, warns, mapped = [], [], []
    items = parse_resume(text)
    secs = {s for s, k, _ in items if k == "section"}
    for req in REQUIRED:
        if not any(req in s for s in secs):
            fails.append(f"missing section {req}")
    contact = [clean(x) for x in text.split("\n## ", 1)[0].splitlines()[1:] if clean(x)]
    for line in contact:
        for part in re.split(r"\s*\|\s*", line):
            if part and part.lower() not in mt_l:
                fails.append(f"contact detail not in master: '{part[:40]}'")
    for sec, kind, line in items:
        if kind == "section":
            continue
        bad = sorted(t for t in claim_tokens(line) if not known(t, mt_l, mw))
        if bad:
            fails.append(f"[{sec}] untraced {', '.join(bad)}: '{line[:70]}'")
        idx, score = best_match(line, mlines)
        mapped.append((sec, kind, line, idx, score))
        if kind == "item" and score < WARN_BELOW and not bad:
            warns.append(f"[{sec}] reworded far from master ({score:.2f}): '{line[:70]}'")
    for ch in sorted(set(text)):
        if ord(ch) > 255 and ch not in "–—‘’“”•":
            fails.append(f"character U+{ord(ch):04X} '{ch}' cannot be drawn in the PDF font")
    return fails, warns, mapped, mlines


def changes_md(resume_md, mapped, mlines):
    used = {i for *_, i, s in mapped if i is not None and s >= WARN_BELOW}
    kept = [(l, s) for _, k, l, i, s in mapped if k == "item" and s >= 0.95]
    reworded = [(l, mlines[i], s) for _, k, l, i, s in mapped if k == "item" and WARN_BELOW <= s < 0.95]
    new = [l for _, k, l, i, s in mapped if k == "item" and s < WARN_BELOW]
    order = [i for _, k, _, i, s in mapped if k == "item" and s >= WARN_BELOW]
    moved = sum(1 for a, b in zip(order, order[1:]) if b < a)
    m_items = [i for i, l in enumerate(mlines) if len(words(l)) >= 8]
    dropped = [mlines[i] for i in m_items if i not in used]
    out = [f"# Changes versus master_resume.md ({resume_md.parent.name})", "",
           f"- Bullets kept as written: {len(kept)}",
           f"- Bullets reworded: {len(reworded)}",
           f"- Bullets with no close master line (The user reads these): {len(new)}",
           f"- Order changes: {moved} bullet(s) moved up versus the master order", ""]
    if reworded:
        out.append("## Reworded")
        out += [f"- ({s:.2f}) {l[:110]}\n  master: {m[:110]}" for l, m, s in reworded]
        out.append("")
    if new:
        out.append("## No close master line")
        out += [f"- {l[:140]}" for l in new]
        out.append("")
    if dropped:
        out.append("## Master lines left out")
        out += [f"- {l[:110]}" for l in dropped[:15]]
    (resume_md.parent / "changes.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def run_one(folder, master_text, write=True, quiet=False):
    resume = Path(folder) / "resume.md" if Path(folder).is_dir() else Path(folder)
    if not resume.exists():
        print(f"SKIP {resume.parent.name}: no resume.md")
        return 0
    fails, warns, mapped, mlines = check(resume, master_text)
    if write:
        changes_md(resume, mapped, mlines)
    status = "FAIL" if fails else ("WARN" if warns else "PASS")
    print(f"{status} {resume.parent.name}: {len(fails)} fail, {len(warns)} warn")
    if not quiet:
        for f in fails:
            print(f"  FAIL {f}")
        for w in warns:
            print(f"  WARN {w}")
    return 1 if fails else 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    master_text = MASTER.read_text(encoding="utf-8")
    if argv[0] in ("--all", "--open"):
        rc = 0
        sys.path.insert(0, str(Path(__file__).parent))
        from applied import packet_dirs
        for d in packet_dirs():
            if argv[0] == "--open" and d.parent.name in ("applied", "archived"):
                continue
            rc |= run_one(d, master_text, write=False, quiet="-v" not in argv)
        return rc
    return run_one(argv[0], master_text)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
