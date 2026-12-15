#!/usr/bin/env python3
"""The user's confirmed answers to questions that keep coming back on application forms. Added 2026-12-14.
Only answers the user gave themselves go in, with the date. Nothing is guessed or copied from a posting.

  python scripts/answers.py open                       questions still open across the waiting packets
  python scripts/answers.py find "<form question>"     the saved answer, or "none"
  python scripts/answers.py add <topic> "<answer>"     save what the user said (topics: see `topics`)
  python scripts/answers.py add-new <key> "<question>" "<answer>"    a question outside the topics
  python scripts/answers.py list | topics | remove <key>

`python scripts/answers.py open` lists the open ones.
Answers older than 180 days are marked OLD: ask the user again before using them.
Facts already in data/profile.json (graduation date, work authorization, GPA, salary) stay there, not here.
A saved answer is for form questions. It never becomes a resume claim: only master_resume.md does that.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
FILE = ROOT / "data" / "answers.json"
OLD_DAYS = 180
# topic: (question to the user, pattern for form questions and packet notes)
TOPICS = {  # the first match wins
    "housing": ("If the job is in another city, what is your plan (relocate, commute, housing)?", r"housing|relocat\w+ .*(plan|stipend)|cover(s)? .*summer"),
    "standing": ("What is your year in school or class standing, if you are a student (for example, rising senior)?",
               r"rising[- ]senior|class standing|year in school|academic standing"),
    "onsite": ("Would you work on site in another city if the pay covers it?",
               r"work(ing)? (on[- ]?site|hybrid)|on[- ]?site (for|five|5)|days in office"),
    "sql": ("Have you used SQL? Where?", r"\bsql\b"),
    "git": ("Do you use Git, and may I say so?", r"\bgit\b(?!hub)|version control"),
    "word": ("Do you use Microsoft Word?", r"\bword\b(?!ing)"),
    "excel": ("Do you use Microsoft Excel?", r"\bexcel\b"),
    "customer": ("Have you had any customer-facing work (retail, support, tutoring)?", r"customer[- ](facing|experience)|customer experience"),
    "portfolio": ("Do you have a portfolio, projects or work samples to point to? Where?", r"portfolio|work samples?|writing samples?|github|home ?lab"),
    "adult": ("Are you 18 or older?", r"\b18\b.*(older|age|years)|at least 18"),
    "background": ("Will you agree to a background check if you get an offer?", r"background check"),
    "oncall": ("Can you be on call some evenings or weekends?", r"on[- ]call|evenings|weekend"),
    "hours": ("How many hours a week can you work (during the semester, if you are a student)?", r"hours per week|hours a week"),
    "semester": ("If you are a student: can you keep working part time in fall or spring?", r"fall and spring|extend(ing)? (past|beyond|remotely)|past summer"),
}
ASK = re.compile(r"OWNER TO (ANSWER|CONFIRM)", re.I)
# Not stored here, by rule: health, demographic and immigration details, ID numbers.
PRIVATE = re.compile(r"\b(asylum|visa|green card|i-?94|disabilit\w+|diagnos\w+|medication|race|ethnicity|religion|"
                     r"gender|veteran|pregnan\w+|ssn|social security)\b", re.I)


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def add(key, answer, question="", today=None):
    """-> message. Raises ValueError with the reason when it will not save."""
    import quick
    key, answer = key.strip().lower(), re.sub(r"\s+", " ", answer or "").strip()[:500]
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", key):
        raise ValueError("The topic is one short word, like sql.")
    if key not in TOPICS and not question:
        raise ValueError(f"I do not know the topic '{key}'. Topics: {', '.join(TOPICS)}")
    if not answer:
        raise ValueError("What is the answer? Example: jarvis answer sql I used it in a database class")
    if PRIVATE.search(answer + " " + question) or quick.SECRET.search(answer):
        raise ValueError("That looks like a private detail, so I did not save it. Answer that one on the form yourself.")
    d = load()
    d[key] = {"question": question or TOPICS[key][0], "answer": answer, "verified": (today or date.today()).isoformat()}
    _save(d)
    return f"Saved: {d[key]['question']} {answer}"


def is_old(item, today=None):
    return ((today or date.today()) - date.fromisoformat(item["verified"])).days > OLD_DAYS


def topics_in(text):
    return [k for k, (_, pat) in TOPICS.items() if re.search(pat, text or "", re.I)]


_STOP = set("a an the do does did you your are is will would can could have has had be been to of in on for with and or "
            "this that at any if it we our as by from".split())


def _words(s):
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in _STOP}


def find(question):
    """Saved answers that fit a form question: by topic, else by most words in common. -> [(key, item)]."""
    d = load()
    hit = [(k, d[k]) for k in topics_in(question) if k in d]
    if hit:
        return hit
    q = _words(question)
    for k, it in d.items():
        w = _words(it["question"])
        if k not in TOPICS and q and w and len(q & w) / len(q | w) >= 0.6:
            hit.append((k, it))
    return hit


def asks(folder):
    """Open questions in one packet. -> [(topic or '', line)]"""
    out = []
    for name in ("answers.md", "gaps.md"):
        f = folder / name
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []:
            if ASK.search(ln):
                text = re.sub(r"^\s*[-*\d.]+\s*", "", ln).strip()
                out.append((next(iter(topics_in(text)), ""), text))
    return out


def open_questions(rows=None):
    """Across packets that wait for the user. -> ({topic: [ids]}, [(id, line)] that belong to one job only)."""
    import applied
    import packet_audit
    import tracker
    rows = tracker.load() if rows is None else rows
    ids, saved = applied.folder_ids(), load()
    topics, single = {}, []
    for i in packet_audit.audit(rows, check_resumes=False)["ready"]:
        for topic, text in asks(ids[i]):
            if not topic:
                single.append((i, text))
            elif (topic not in saved or is_old(saved[topic])) and i not in topics.setdefault(topic, []):
                topics[topic].append(i)
    return {k: v for k, v in sorted(topics.items(), key=lambda kv: -len(kv[1])) if v}, single


def report():
    topics, single = open_questions()
    out = [f"{len(topics)} questions to answer once:"] if topics else ["No repeat questions open."]
    out += [f"- {k}: {TOPICS[k][0]} ({len(v)} packet{'s' if len(v) > 1 else ''})" for k, v in topics.items()]
    if topics:
        out.append(f"Reply like: jarvis answer {next(iter(topics))} your answer")
    if single:
        out.append(f"{len(single)} more belong to one job only. They are in that job's answers.md.")
    return "\n".join(out)


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd, a = argv[0] if argv else "", argv[1:]
    try:
        if cmd == "open":
            print(report())
        elif cmd == "topics":
            print("\n".join(f"{k}: {q}" for k, (q, _) in TOPICS.items()))
        elif cmd == "list":
            print("\n".join(f"{k} ({it['verified']}{', OLD' if is_old(it) else ''}): {it['question']} {it['answer']}"
                            for k, it in load().items()) or "No saved answers yet.")
        elif cmd == "find" and a:
            print("\n".join(f"{'OLD, ask the user again' if is_old(it) else 'CONFIRMED ' + it['verified']}: {it['answer']}"
                            f"   (asked as: {it['question']})" for _, it in find(" ".join(a))) or "none")
        elif cmd == "add" and len(a) >= 2:
            print(add(a[0], " ".join(a[1:])))
        elif cmd == "add-new" and len(a) == 3:
            print(add(a[0], a[2], question=a[1]))
        elif cmd == "remove" and len(a) == 1:
            d = load()
            print("removed" if d.pop(a[0], None) else "no such answer")
            _save(d)
        else:
            print(__doc__)
            return 1
    except ValueError as e:
        print(f"Not saved: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
