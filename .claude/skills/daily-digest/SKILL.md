---
name: daily-digest
description: Produces data/digest.md, a one-page daily brief combining the tracker, latest triage, scout, and follow-up files. Use when asked for the daily brief, status, or what needs attention today.
---

# Daily digest

## Steps
0. Run `python scripts/tracker.py due` and `python scripts/funnel.py` first. TODAY and FUNNEL come from their output, never from your own count.
1. Read data/tracker.csv and the newest triage-*.md, scout-*.md, followups-*.md in data/.
2. Write data/digest.md, one page, in this order:
   1. TODAY: interviews, assessments, deadlines, overdue next actions (absolute dates and times)
   2. REVIEW: drafts waiting in Gmail (recipient and subject), applications prepared and ready to submit
   3. NEW MATCHES: top 5 found rows by fit_score with url
   4. FOLLOW-UPS DUE: company, role, days since contact
   5. WARNINGS: suspicious emails, expiring links
   6. FUNNEL: counts by status. On Mondays add week-over-week change, response rate (confirmed or beyond divided by applied), and a one-line diagnosis of where the funnel breaks (too few applications, low response, interviews not converting).
3. If a section is empty, omit it. Never pad.

## Rules
- Read-only on Gmail. Do not create drafts here.
- The user's checkpoint: at 60 applications, add a line recommending a strategy review of resume variants and channels (cold boards vs referrals vs bridge roles).
