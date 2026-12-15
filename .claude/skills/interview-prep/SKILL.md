---
name: interview-prep
description: Builds a one-page interview prep sheet for a tracker row: company research, likely questions, and stories from data/master_resume.md. Use when an interview is scheduled or the user asks to prep.
argument-hint: [tracker id]
---

# Interview prep for $0

APP FOLDER: run `python scripts/apply_state.py $0 dir` to get the folder path (folders are named "<Company> - <Job Title>").

## Steps
1. Read the tracker row $0, data/master_resume.md, data/profile.json.
2. Research with WebSearch and WebFetch: what the company does, recent news, tech stack or security tooling, interviewer names if given, glassdoor-style process notes (treat as unverified).
3. Write <app folder>/prep.md, one page:
   - Company in 3 lines
   - Role in 3 lines (what success looks like)
   - 8 likely questions (technical and behavioral for SOC, IAM, cloud, or backend as fits)
   - 3 STAR stories drawn ONLY from master_resume.md projects (internship, labs, portfolio), each in 4 short lines
   - 5 questions the user should ask them
   - Tech refresh list: 5 concepts to review before the call
   - If a read-only calendar tool is connected, check the interview day for conflicts and name any in one line. Never create or change an event.
4. Update tracker next_action to "prep done".

## Rules
- Do not invent experience. If a likely question has no honest story, say "no story, answer from learning plan" and give a short honest framing.
- No em dashes.
