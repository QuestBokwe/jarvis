---
name: brief
description: Builds data/brief.md, the morning one-pager covering tasks, reminders, job search, school deadlines, and projects. Use for "brief", "morning", "what's my day", or the scheduled morning run.
---

# Morning brief

## Steps
1. Read data/tasks.md, data/reminders.json, data/memory/projects.md, data/tracker.csv, and the newest triage/followups files.
2. Run `python scripts/tracker.py due 7` (deadlines, interviews, next steps), `python scripts/quick.py prepared` (packets ready to submit, best first) and `python scripts/funnel.py`. Use their output as is. Never recount from the CSV.
   If a read-only calendar tool is connected (list_events), read today and the next 7 days. Never create or change an event. No calendar tool: skip it, do not mention it.
3. Run `python scripts/memory.py context` and check it for anything time-bound (enrollment dates, deadlines).
4. Write data/brief.md, under 30 lines:
   1. TOP 3: the three things that matter most today, one line each with why
   2. TIMED: calendar events, reminders and tracker items due today, with times. Flag two things at the same hour. Overdue items: one line with the count and the newest three
   3. JOB SEARCH: top 3 packets to submit, drafts waiting, interviews, new strong matches (one line each)
   4. SCHOOL: upcoming school dates within 14 days, if any are on file
   5. OPEN TASKS: from tasks.md, due-dated first, cap at 8
5. If a section is empty, omit it.

## Rules
- Read-only on Gmail. No drafts from this skill.
- No motivation quotes, no filler. If the day is light, say so in one line.
