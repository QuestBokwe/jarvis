#!/usr/bin/env python3
"""Daily interview question with spaced repetition (Leitner boxes). Added 2026-12-01.
Bank: data/drill/questions.json (edit freely). State: data/drill/state.json.

  python scripts/drill.py next      pick today's question (gap topics first, missed ones come back sooner)
  python scripts/drill.py answer    model answer for the current question
  python scripts/drill.py grade ok|miss
  python scripts/drill.py stats

Telegram: the bridge sends one question each morning; /a shows the answer, /got or /miss grades it, /q asks another.
Box intervals in days: 1, 3, 7, 21. A miss sends the question back to box 1.
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "drill"
BANK, STATE = DIR / "questions.json", DIR / "state.json"
INTERVAL = {1: 1, 2: 3, 3: 7, 4: 21}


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
    return f"Interview question ({', '.join(t for t in q['tags'] if t != 'gap')}):\n{q['q']}\n\nAnswer it out loud, then /a for the model answer."


def answer():
    bank, st = load()
    if st.get("current") not in bank:
        return "No question open. /q for one."
    return bank[st["current"]]["a"] + "\n\nDid you get it? /got or /miss"


def grade(result, d=None):
    bank, st = load()
    qid = st.get("current")
    if qid not in bank:
        return "No question open. /q for one."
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
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
