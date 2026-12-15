---
name: follow-ups
description: Finds applications and interviews that need a nudge, marks stale ones ghosted, and creates follow-up and thank-you email DRAFTS. Use when asked about follow-ups, stale applications, or thank-you notes.
---

# Follow-ups

## Steps
1. Read data/tracker.csv and data/tone.md. Today's date comes from the system.
2. Select rows:
   - applied or confirmed, last_contact (or date_applied) 7 to 20 days ago, no reply: follow-up due
   - same, 21 or more days: `python scripts/tracker.py update <id> status=ghosted`, no draft
   - interview with last_contact 0 to 2 days ago and no thank-you drafted: thank-you due
   - next_action_date today or earlier: overdue
3. Draft a Gmail draft (never send) only when contact_email exists:
   - follow-up: under 80 words, references the role, one clear question, no pressure
   - thank-you: under 100 words, one specific thing from the conversation if notes contain it, else generic but warm
4. For rows with no contact_email, list them under "Need a contact" with the company careers or LinkedIn search suggestion.
5. Update next_action and next_action_date on touched rows.
6. Write data/followups-YYYY-MM-DD.md (one page): Due now, Drafted, Need a contact, Newly ghosted.

## Rules
- Drafts only. Max one follow-up per application, then wait 14 days before a second.
- Do not contact anyone on the rejected or skipped list.
