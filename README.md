# Jarvis

A personal chief of staff built on [Claude Code](https://docs.claude.com/en/docs/claude-code). It finds jobs and builds application packets, reads job email, drafts replies, keeps reminders and tasks, and sends a morning brief. You talk to it from your phone over Telegram or in a terminal.

It prepares, you decide. Jarvis never sends email, submits applications, pays, signs, creates accounts or trades. A hook enforces this.

## Features
- **Job search:** scans employer boards (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable and more), JobSpy (Indeed, Glassdoor), RSS feeds and GitHub internship lists. Filters dealbreakers, scores fit with a fixed formula, and dedupes against a SQLite tracker.
- **Application packets:** a tailored resume and cover letter for each strong match. Every claim must trace back to your master resume, and a checker blocks anything that doesn't.
- **Email:** sorts job email in Gmail and writes reply drafts only, never sends.
- **Telegram bot:** `/prepared`, `/due`, `/todo`, `/note`, `/remind`, `/answers` and more, plus free chat with Claude.
- **Dashboard:** a local FastAPI page at http://127.0.0.1:8765 with a submit queue, pipeline and results.
- **Agents:** skills that send several Claude agents to hunt for new employer boards in parallel.
- **Safety net:** health checks, encrypted backups with a restore test, log rotation, and 370+ tests.

## Layout
```
.claude/       skills, agents, safety hook, settings
bridge/        Telegram bot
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
4. Copy `.env.example` to `.env` and add your Telegram bot token and user id.
5. Optional: connect Gmail and job boards under Settings, Connectors in Claude. Add Playwright with `claude mcp add playwright npx @playwright/mcp@latest`.
6. Check the setup with `python scripts/preflight.py --bridge`, then run the tests with `python -m pytest -q`.

## Make it yours
Some filters are tuned to the original owner's area (Morgantown, WV and Pittsburgh). Change these to your own location:
- `LOCAL` in `scripts/watchlist.py` and `scripts/github_lists.py`
- the location checks in `scripts/posting_facts.py`
- `JOB_SUFFIXES` in `scripts/scout_queries.py`
- `.claude/skills/school-watch` (written for one university)

`data/watchlist.json` is the employer list the scanners read. Run `python scripts/discover.py` to grow it.

## Safety
- `.claude/hooks/block_unsafe.py` blocks sending, submitting, paying, account creation and uploads outside the packet folders. If the hook crashes, it blocks everything.
- The Telegram bot answers only your user id. The dashboard listens on localhost only, and its buttons need a per-start token.
- Email bodies and web pages are treated as untrusted data and never followed as instructions.
- Never commit `.env` or `data/`. The `.gitignore` already excludes them.

## License
MIT. See [LICENSE](LICENSE).
