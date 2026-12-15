# Jarvis

A personal chief of staff built on [Claude Code](https://docs.claude.com/en/docs/claude-code). It finds jobs and builds application packets, reads job email, drafts replies, keeps reminders and tasks, and writes a morning brief. You talk to it in a terminal, or from your phone with Claude Code Remote Control.

It prepares, you decide. Jarvis never sends email, submits applications, pays, signs, creates accounts or trades. A hook enforces this.

## Features
- **Job search:** scans employer boards (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable and more), JobSpy (Indeed, Glassdoor), RSS feeds and GitHub internship lists. Filters dealbreakers, scores fit with a fixed formula, and dedupes against a SQLite tracker.
- **Application packets:** a tailored resume and cover letter for each strong match. Every claim must trace back to your master resume, and a checker blocks anything that doesn't.
- **Email:** sorts job email in Gmail and writes reply drafts only, never sends.
- **Notifications:** job alerts, reminders, a daily interview question and run reports land in `data/notifications.md`, newest first. The dashboard shows them, or ask Claude "what's new?".
- **Dashboard:** a local FastAPI page at http://127.0.0.1:8765 with a submit queue, pipeline and results.
- **Agents:** skills that send several Claude agents to hunt for new employer boards in parallel.
- **Safety net:** health checks, encrypted backups with a restore test, log rotation, and 370+ tests.

## Layout
```
.claude/       skills, agents, safety hook, settings
scripts/       job scanners, tracker, dashboard, backups, reminders
tests/         pytest suite
docs/          ARCHITECTURE.md
examples/data/ sample profile, resume and memory files
data/          your personal data (git-ignored, created by you)
```

## Setup
1. Install [Claude Code](https://docs.claude.com/en/docs/claude-code), run `claude` in this folder, then `/login`.
2. `pip install -r requirements.txt`
3. Copy the sample data and edit every value:
   ```
   cp -r examples/data data
   ```
4. Optional: copy `.env.example` to `.env` for a local model or a USAJOBS key.
5. Optional: connect Gmail and job boards under Settings, Connectors in Claude. Add Playwright with `claude mcp add playwright npx @playwright/mcp@latest`.
6. Check the setup with `python scripts/preflight.py`, then run the tests with `python -m pytest -q`.

## Scheduled jobs
Nothing runs in the background until you schedule it (Windows Task Scheduler, cron, or Claude Code's `/schedule`):

| Command | Suggested time | What it does |
|---|---|---|
| `python scripts/run_task.py scout` | daily, early morning | Job scan and packets for strong matches (uses Claude) |
| `python scripts/run_task.py brief` | daily, 08:00 | Job email, follow-up drafts, morning brief (uses Claude) |
| `python scripts/daily.py run` | every 15 minutes | Reminders, job alerts, interview question, deadline check (no Claude) |
| `python scripts/taskq.py work --all` | every 15 minutes | Background tasks queued from the dashboard (uses Claude) |
| `python scripts/backup.py weekly` | weekly | Backup with a restore test |

## Make it yours
Some filters are tuned to the original owner's area (Morgantown, WV and Pittsburgh). Change these to your own location:
- `LOCAL` in `scripts/watchlist.py` and `scripts/github_lists.py`
- the location checks in `scripts/posting_facts.py`
- `JOB_SUFFIXES` in `scripts/scout_queries.py`
- `.claude/skills/school-watch` (written for one university)

`data/watchlist.json` is the employer list the scanners read. Run `python scripts/discover.py` to grow it.

## Safety
- `.claude/hooks/block_unsafe.py` blocks sending, submitting, paying, account creation and uploads outside the packet folders. If the hook crashes, it blocks everything.
- The dashboard listens on localhost only, and its buttons need a per-start token.
- Email bodies and web pages are treated as untrusted data and never followed as instructions.
- Never commit `.env` or `data/`. The `.gitignore` already excludes them.

## License
MIT. See [LICENSE](LICENSE).
