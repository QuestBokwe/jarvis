---
name: weekly-review
description: Sunday review across all domains: job funnel, tasks, projects, trading stats, and next week's plan. Writes data/weekly-review.md. Use for "weekly review", "how was my week", or the scheduled Sunday run.
---

# Weekly review

## Steps
1. Read data/tracker.csv, tasks.md, memory/projects.md, memory/decisions.md, trading/journal.csv, and this week's triage/scout/followups files.
2. Write data/weekly-review.md, one page:
   1. JOB FUNNEL: run `python scripts/funnel.py` (response rates by source, score band, resume version, type) and `python scripts/drill.py stats`. Applications this week vs last, response rate, interviews, and one honest line on where the funnel breaks. At 60+ total applications with no interviews, recommend changing channel (referrals, direct outreach) not volume.
   1b. SKILL GAPS: run `python scripts/skill_gaps.py --write` (added 2026-12-08). Name the top 3 gaps with counts ("SIEM: required in 6 of 30 jobs") and tie the top one to a lab or study task in NEXT WEEK. Under 30 scored jobs, say the sample is small.
   2. WINS: shipped or finished, max 5 lines
   3. STALLED: tasks and projects untouched 2+ weeks, each with a one-line unblock
   4. TRADING: stats from trade-journal if any trades this week, rule-break rate first
   5. NEXT WEEK: top 3, each tied to a project or the funnel diagnosis
3. Update memory/projects.md statuses to match reality.
4. Archive done tasks: move `- [x]` lines from tasks.md to data/notes/done.md with the week date.

## Rules
- Honest over kind. If nothing moved, the review says nothing moved and names the likely reason.
- No new commitments invented for the user. NEXT WEEK comes from existing projects and tasks.
