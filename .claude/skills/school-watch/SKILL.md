---
name: school-watch
description: Tracks WVU transfer and enrollment items: deadlines, registration windows, residency, financial aid, and drafts emails to advisors. Use for anything about WVU, enrollment, transfer credits, or school deadlines.
---

# School watch

## Steps
1. Run `python scripts/memory.py search WVU school enrollment` and read data/notes/inbox.md for school context already on file.
2. For date questions (registration, tuition due, add/drop, aid): WebSearch the current WVU academic calendar and registrar pages. Cite the exact page. If a date is not on an official wvu.edu page, say so rather than guessing.
3. For email: search Gmail for the relevant thread first (advisors, enrollment, residency office), then draft a reply or new email in the user's tone. Drafts only.
4. File any new deadline as a task with a due date, and a reminder 3 days before via scripts/remind.py.
5. Keep a running section in data/notes/inbox.md under "## School" with dated facts found.

## Rules
- Deadlines only from official wvu.edu sources or the user's own email. Never from memory or third-party sites.
- Money items (tuition, aid, residency status) are flagged to the user, never acted on.
