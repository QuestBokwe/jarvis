---
name: batch-apply
description: Prepares several applications end to end and builds one review queue so the user can approve and submit them in a single sitting. Use when asked to apply to multiple jobs, run a batch, or do a weekly application push.
argument-hint: [count, default 5]
disable-model-invocation: true
---

# Batch apply: $0 jobs (default 5)

Goal: The user sits down once and submits N applications in 15 minutes instead of 3 hours.

## Steps
1. Read data/tracker.csv. Select rows with status found, highest fit_score first, that have no application folder yet. Cap at $0 (default 5, hard max 10).
2. For each, in order:
   a. Run tailor-application to build resume.md, cover_letter.md, answers.md, gaps.md.
   b. Build resume.pdf with `python scripts/make_pdf.py "<folder>/resume.md"` (tailor-application step 5). If it does not exit 0, fix it there; if it still fails, record it in the review queue and skip to the next job.
   c. Run apply-assist to fill the form and screenshot it.
   d. If apply-assist halts on missing profile values, record it and continue to the next job. Do not stall the batch.
3. Write data/review-queue-YYYY-MM-DD.md, one page, ordered best fit first:

   For each job: company, role, fit score, ATS, url, screenshot path, one line on the strongest match, and a status of READY or BLOCKED (with the blocking fields named).

4. End with a BLOCKERS section listing every distinct profile.json field that blocked anything, so the user fills them once and unblocks the rest.

## Rules
- Nothing is submitted. Every row in the queue waits on the user.
- Run interactively, never from Task Scheduler. Browser automation is slow, token heavy, and should not run unattended.
- Stop the batch and report if three jobs in a row halt on the same missing field. Fixing profile.json first is faster.
- Quality over count. Five well-tailored applications beat twenty generic ones, and the funnel data says generic is not working.
