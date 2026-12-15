#!/usr/bin/env python3
"""Skills the user approved that their resume did not list. Used by the skill-finder skill.

  python scripts/master_skills.py add "<skill>" --from "<words copied from master_resume.md>"   shown by the work
  python scripts/master_skills.py add "<skill>" --confirmed                                     the user said yes
  python scripts/master_skills.py list
  python scripts/master_skills.py remove "<skill>"

Approved skills go into data/master_resume.md under "## ADDITIONAL SKILLS", so tailored resumes may use them and
the claim check accepts them. Each one is logged with its proof in data/skills_evidence.md.
--from must quote the master resume word for word (spacing aside): a skill is "shown" only when a real line backs it.
Nothing is added without the user's yes: the skill-finder skill asks first.
"""
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "data" / "master_resume.md"
EVIDENCE = ROOT / "data" / "skills_evidence.md"
HEADER = "## ADDITIONAL SKILLS"
NOTE = "<!-- Skills you approved with the skill-finder. Proof for each: data/skills_evidence.md -->"
SECRET = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]?){13,19}\b|password|passcode", re.I)


def norm(s):
    return re.sub(r"\s+", " ", (s or "").replace("•", " ")).strip().lower()


def _split(text):
    """-> (text before the section, list of skills in it, text after it)."""
    i = text.find(HEADER)
    if i < 0:
        return text.rstrip("\n"), [], ""
    rest = text[i + len(HEADER):]
    m = re.search(r"\n#{1,2} ", rest)
    body, after = (rest[:m.start()], rest[m.start():]) if m else (rest, "")
    items = [ln[2:].strip() for ln in body.splitlines() if ln.startswith("- ")]
    return text[:i].rstrip("\n"), items, after


def _write(before, items, after):
    section = f"\n\n{HEADER}\n{NOTE}\n" + "".join(f"- {s}\n" for s in items) if items else "\n"
    MASTER.write_text(before + section + after, encoding="utf-8")


def listed(skill, text):
    """Already on the resume as a whole phrase (any case)."""
    return re.search(r"(?<![\w])" + re.escape(norm(skill)) + r"(?![\w])", norm(text)) is not None


def add(skill, proof=None, confirmed=False, today=None):
    """-> message. Raises ValueError when the skill cannot be added."""
    skill = re.sub(r"\s+", " ", skill or "").strip()
    if not skill or len(skill) > 60 or SECRET.search(skill) or re.search(r"[<>`$\\]", skill):
        raise ValueError("a skill is a short phrase, 60 characters at most")
    if not proof and not confirmed:
        raise ValueError("say why: --from \"<words from your resume>\" or --confirmed (you said yes)")
    if not MASTER.exists():
        raise ValueError("no data/master_resume.md yet. Run: jarvis setup")
    text = MASTER.read_text(encoding="utf-8")
    before, items, after = _split(text)
    if any(norm(s) == norm(skill) for s in items) or listed(skill, before + after):
        return f"Already on your resume: {skill}"
    if proof and norm(proof) not in norm(before + after):
        raise ValueError("--from must be words copied from your master resume. That quote is not in it.")
    _write(before, items + [skill], after)
    why = f'shown by: "{re.sub(r"\s+", " ", proof).strip()[:200]}"' if proof else "you confirmed it"
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    old = EVIDENCE.read_text(encoding="utf-8") if EVIDENCE.exists() else "# Skills added to your master resume, and why\n\n"
    EVIDENCE.write_text(old + f"- {(today or date.today()).isoformat()} | {skill} | {why}\n", encoding="utf-8")
    return f"Added: {skill} ({why})"


def remove(skill):
    before, items, after = _split(MASTER.read_text(encoding="utf-8"))
    keep = [s for s in items if norm(s) != norm(skill)]
    if len(keep) == len(items):
        return f"Not in ADDITIONAL SKILLS: {skill}"
    _write(before, keep, after)
    return f"Removed: {skill}"


def items():
    return _split(MASTER.read_text(encoding="utf-8"))[1] if MASTER.exists() else []


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["list"]:
        got = items()
        print("Skills you added:\n" + "\n".join(f"- {s}" for s in got) if got else "No added skills yet. Run: jarvis skills")
        if EVIDENCE.exists():
            print(f"Proof for each: {EVIDENCE.relative_to(ROOT)}")
        return 0
    if argv[:1] == ["remove"] and len(argv) > 1:
        print(remove(" ".join(argv[1:])))
        return 0
    if argv[:1] == ["add"] and len(argv) > 1:
        a = argv[1:]
        proof = a[a.index("--from") + 1] if "--from" in a and a.index("--from") + 1 < len(a) else None
        words = [x for i, x in enumerate(a) if not x.startswith("--") and not (i > 0 and a[i - 1] == "--from")]
        try:
            print(add(" ".join(words), proof, "--confirmed" in a))
        except ValueError as e:
            print(f"Not added: {e}")
            return 2
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
