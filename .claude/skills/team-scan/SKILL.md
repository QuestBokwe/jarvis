---
name: team-scan
description: A big job hunt with up to 20 AI agents that share one board, plus scripts that read every employer on the watchlist. Use when the user asks for "20 agents", "team scan", "send the team", or a deep job search. Uses a lot of their Claude limit, so never on a schedule.
---

# Team scan

1. Scripts first, they cost nothing. Run each with `--days 14 --json` and save the output to `data/scout_runs/<today>-all-*.jsonl`: `watchlist.py`, `github_lists.py`, `feeds.py`.
2. `python scripts/team.py new`.
3. Launch the agents in groups of 7 or fewer (Agent tool, general-purpose, model sonnet). Each gets a name (a1 to a20), one area, "use at least 6 different searches", and: "Read .claude/skills/team-scan/brief.md in the jarvis folder and follow it exactly." About 75,000 tokens each: say so when the user asks for more than 10.
   Areas: build up to 20 from the user's settings (`python scripts/field.py`: field terms, level, local terms, discovery areas) and data/profile.json titles. Mix: the field's main titles on Workday | on Greenhouse, Lever, Ashby | on iCIMS, Oracle, UKG and others | each top title group | remote roles | the user's local area | nearby cities | each discovery area | large companies with their own sites | gap filler. Example for a security student: cyber interns on Workday, IAM, remote SOC jobs, Morgantown area, healthcare, banks and insurers.
4. Between groups, read what each agent says nobody covered and give that to the next group. The gap filler goes last.
5. `python scripts/team.py export data/scout_runs/<today>-team.jsonl`, then `python scripts/posting_facts.py` on it. Agents' claims about a job are leads. The score comes only from the employer's page.
6. Every 70+: job-scout steps 4 to 8 (gate, tracker row, score saved, packet built without asking). Never submit.
7. `python scripts/discover.py --file` on the exported links, so new employers join the daily scan.
8. Report in under 20 lines: jobs found, scored, 70+, what could not be read, what is still uncovered.
