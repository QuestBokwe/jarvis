---
name: school-watch
description: Tracks the user's school items: deadlines, registration windows, transfer credits, residency, financial aid, and drafts emails to advisors. Use for anything about enrollment, transfer, classes, or school deadlines.
---

# School watch

## Which school
Read `school` in data/profile.json: `{"name": "...", "website": "example.edu"}`. If it is missing, ask the user for the school's name, find its official site, confirm it with them, and save both with one edit to profile.json. Never guess the school.

## Steps
1. Run `python scripts/memory.py search school enrollment <school name>` and read data/notes/inbox.md for school context already on file.
2. For date questions (registration, tuition due, add/drop, aid): WebSearch the school's current academic calendar and registrar pages, limited to its website (allowed_domains). Cite the exact page. If a date is not on an official page of that site, say so rather than guessing.
3. For email: search Gmail for the relevant thread first (advisors, enrollment, residency office), then draft a reply or new email in the user's tone. Drafts only.
4. File any new deadline as a task with a due date, and a reminder 3 days before via scripts/remind.py.
5. Keep a running section in data/notes/inbox.md under "## School" with dated facts found.

## Rules
- Deadlines only from the school's official website or the user's own email. Never from memory or third-party sites.
- Money items (tuition, aid, residency status) are flagged to the user, never acted on.
