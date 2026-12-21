#!/usr/bin/env python3
"""Daily interview question with spaced repetition (Leitner boxes). Added 2026-12-01.
Bank: data/drill/questions.json (edit freely). State: data/drill/state.json.

  python scripts/drill.py next      pick today's question (gap topics first, missed ones come back sooner)
  python scripts/drill.py answer    model answer for the current question
  python scripts/drill.py grade ok|miss
  python scripts/drill.py stats
  python scripts/drill.py add <id> <question> <answer> [comma,separated,tags]
                                    add a weak spot (always tagged "gap"; an id already in the bank is refused)

daily.py writes one question to data/notifications.md each morning.
Box intervals in days: 1, 3, 7, 21. A miss sends the question back to box 1.
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "drill"
BANK, STATE = DIR / "questions.json", DIR / "state.json"
INTERVAL = {1: 1, 2: 3, 3: 7, 4: 21}
QID = re.compile(r"[a-z0-9][a-z0-9_-]{1,63}")


def today():
    import os
    return date.fromisoformat(os.environ["JARVIS_TODAY"]) if os.environ.get("JARVIS_TODAY") else date.today()


def load():
    bank = {q["id"]: q for q in json.loads(BANK.read_text(encoding="utf-8"))}
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    st.setdefault("cards", {})
    return bank, st


def save(st):
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")


def pick(bank, st, d=None):
    """Due cards first (most overdue, lowest box, gap topics first), then new cards (gap topics first)."""
    d = (d or today()).isoformat()
    due = [(c["due"], c["box"], "gap" not in bank[i]["tags"], i) for i, c in st["cards"].items() if i in bank and c["due"] <= d]
    if due:
        return min(due)[3]
    new = [("gap" not in q["tags"], i) for i, q in enumerate(bank.values()) if q["id"] not in st["cards"]]
    if new:
        return list(bank)[min(new)[1]]
    return min((c["due"], i) for i, c in st["cards"].items() if i in bank)[1]  # all learned: soonest due


def next_question():
    bank, st = load()
    qid = pick(bank, st)
    st["current"], st["asked"] = qid, today().isoformat()
    save(st)
    q = bank[qid]
    topics = ", ".join(t for t in q["tags"] if t != "gap")
    return f"Interview question{f' ({topics})' if topics else ''}:\n{q['q']}\n\nAnswer it out loud, then: jarvis practice answer"


def answer():
    bank, st = load()
    if st.get("current") not in bank:
        return "No question open. Run: jarvis practice"
    return bank[st["current"]]["a"] + "\n\nDid you get it? jarvis practice got, or jarvis practice miss"


def grade(result, d=None):
    bank, st = load()
    qid = st.get("current")
    if qid not in bank:
        return "No question open. Run: jarvis practice"
    card = st["cards"].get(qid, {"box": 0})
    box = min(card["box"] + 1, 4) if result == "ok" else 1
    st["cards"][qid] = {"box": box, "due": ((d or today()) + timedelta(days=INTERVAL[box])).isoformat(),
                        "seen": card.get("seen", 0) + 1, "missed": card.get("missed", 0) + (result != "ok")}
    st.pop("current", None)
    save(st)
    return f"Saved. Box {box}, back on {st['cards'][qid]['due']}."


def stats():
    bank, st = load()
    c = st["cards"]
    boxes = {b: sum(1 for x in c.values() if x["box"] == b) for b in INTERVAL}
    worst = sorted(c.items(), key=lambda kv: -kv[1].get("missed", 0))[:3]
    return (f"{len(c)}/{len(bank)} questions seen. Boxes 1-4: {boxes[1]}, {boxes[2]}, {boxes[3]}, {boxes[4]}.\n"
            + "Most missed: " + (", ".join(f"{i} ({x['missed']})" for i, x in worst if x.get("missed")) or "none"))


def add_question(qid, q, a, tags=None):
    """Add one gap question to the bank. ValueError (bank unchanged) on bad input, a known id or a damaged bank."""
    if not isinstance(qid, str) or not QID.fullmatch(qid):
        raise ValueError(f"Bad id: {qid!r}. Use 2 to 64 lowercase letters, digits, - or _, starting with a letter or digit.")
    if not all(isinstance(s, str) and s.strip() for s in (q, a)):
        raise ValueError("The question and the answer can't be blank.")
    try:
        bank = json.loads(BANK.read_text(encoding="utf-8"))
    except FileNotFoundError:
        bank = []
    except ValueError as e:
        raise ValueError(f"{BANK.name} is damaged, nothing added: {e}") from e
    if not isinstance(bank, list):
        raise ValueError(f"{BANK.name} is not a list, nothing added.")
    if any(card["id"] == qid for card in bank):
        raise ValueError(f"Already exists: {qid}")
    tags = [t.strip() for t in tags or [] if t.strip()]
    bank.append({"id": qid, "tags": list(dict.fromkeys([*tags, "gap"])), "q": q.strip(), "a": a.strip()})
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = BANK.with_suffix(".tmp")
    tmp.write_text(json.dumps(bank, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(BANK)
    return f"Added to the practice queue: {qid}"


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "next":
        print(next_question())
    elif cmd == "answer":
        print(answer())
    elif cmd == "grade" and len(argv) == 2 and argv[1] in ("ok", "miss"):
        print(grade(argv[1]))
    elif cmd == "stats":
        print(stats())
    elif cmd == "add" and len(argv) in (4, 5):
        try:
            print(add_question(*argv[1:4], argv[4].split(",") if len(argv) == 5 else None))
        except ValueError as e:
            print(e)
            return 1
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
