---
name: capture
description: Files whatever the user throws at it: a task, idea, note, reminder, fact about himself, decision, or project update. Use when a Telegram or chat message states something to remember, do, or track rather than asking a question.
---

# Capture

Route the message to the right place, confirm in one line, done.

## Routing
- Actionable with or without a date: append to data/tasks.md as `- [ ] text (due YYYY-MM-DD)` if dated
- "Remind me at/in X": run `python scripts/remind.py add <iso-time> "<text>"`. "Every day / weekday / week": add `--repeat daily`, `weekdays` or `weekly`
- Idea: append to data/notes/ideas.md with date
- Raw note or link: append to data/notes/inbox.md with date
- Durable fact about the user: `python scripts/memory.py add fact stated user "<one sentence>"`
- Preference about Jarvis behavior: same command with kind `preference`
- Decision: same command with kind `decision`
- Project status change: `python scripts/memory.py search <project>`, then `update <id> "<new status and next step>"` (or add kind `project` if new)
- "Forget X": `python scripts/memory.py search X`, then `forget <id>`
- Job search event ("applied to X", "heard back from Y"): update the tracker with `python scripts/tracker.py`
- Trade ("long MES at ..."): use the trade-journal skill

## Rules
- One message can hit several routes. File each part.
- "Done with X" or "finished X": mark the task `- [x]`, update projects.md if it was a project step.
- Never file card numbers, SSN, passwords, health details, or private details about other people. Say you left it out.
- Confirm like: "Filed: task (due Fri), reminder 3pm, idea logged." Nothing more.
