# Jarvis

A personal chief of staff built on [Claude Code](https://docs.claude.com/en/docs/claude-code). It finds jobs and builds application packets, reads job email, drafts replies, keeps reminders and tasks, and writes a morning brief. You talk to it in a terminal, or from your phone with Claude Code Remote Control.

It prepares, you decide. Jarvis never sends email, submits applications, pays, signs, creates accounts or trades. A hook enforces this.

**New here? Read the [user guide](docs/USER_GUIDE.md)**: install, setup from your resume, daily use, scheduling, phone access, safety and troubleshooting.

## Features
- **Job search:** scans employer boards (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable and more), JobSpy (Indeed, Glassdoor), RSS feeds and GitHub internship lists. Filters dealbreakers, scores fit with a fixed formula, and dedupes against a SQLite tracker.
- **Finds skills you forgot:** reads your resume line by line, shows skills your work already proves and asks about tools you probably used. Only what you approve is added.
- **Catches jobs like yours under other names:** "Operations Specialist" or "Logistics Coordinator" when your list says "Operations Coordinator".
- **Application packets:** a tailored resume and cover letter for each strong match. Every claim must trace back to your master resume, and a checker blocks anything that doesn't.
- **Email:** sorts job email in Gmail and writes reply drafts only, never sends.
- **Notifications:** job alerts, reminders, a daily interview question and run reports land in `data/notifications.md`, newest first. Read them with `jarvis news` or `jarvis today`, or ask Claude "what's new?".
- **Works for any field and any level:** student, entry, mid, senior or executive. Upload a resume and 13 agents find the titles, field words, job boards and employers that fit it.
- **Agents:** skills that send several Claude agents to hunt for new employer boards in parallel.
- **Safety net:** health checks, encrypted backups with a restore test, log rotation, and 370+ tests.

## Layout
```
.claude/       skills, agents, safety hook, settings
jarvis_cli.py  the `jarvis` command
scripts/       job scanners, tracker, backups, reminders, notifications
tests/         pytest suite
docs/          ARCHITECTURE.md
examples/data/ sample profile, resume and memory files
my-resume/     drop your resume here for setup (git-ignored)
data/          your personal data (git-ignored, created by you)
```

## Setup
1. Install [Claude Code](https://code.claude.com/docs/en/setup) and log in once by running `claude`. It needs a paid Claude plan.
2. Download Jarvis and install the `jarvis` command:
   ```
   git clone https://github.com/<owner>/jarvis.git
   cd jarvis
   pip install -e .
   ```
3. Copy your resume (PDF, Word, Markdown or text) into the `my-resume` folder, then run `jarvis setup`. Or give a path: `jarvis setup path/to/resume.pdf`.
   This sets up `data/` and writes `data/master_resume.md`. Check that file: every tailored resume is built only from it.
4. `jarvis onboard`. See [Onboarding](#onboarding) below.
5. `jarvis check`, then `jarvis test`.
6. Optional: connect Gmail under Settings, Connectors on claude.ai. Copy `.env.example` to `.env` for a local model or a USAJOBS key.

Then: `jarvis today` every morning, `jarvis help` for every command, `jarvis chat` to talk to Claude. Full walkthrough: [user guide](docs/USER_GUIDE.md).

## Scheduled jobs
Nothing runs in the background until you schedule it. `jarvis schedule` prints the exact commands for your computer (Windows Task Scheduler or cron), ready to paste.

| Command | Suggested time | What it does |
|---|---|---|
| `jarvis find` | daily, early morning | Reads every job board, then Claude scores and builds packets for 70+ matches (uses Claude) |
| `jarvis brief` | daily, 08:00 | Job email, follow-up drafts, morning brief (uses Claude) |
| `jarvis run-due` | every 15 minutes | Reminders, job alerts, interview question, deadline check (no Claude) |
| `jarvis backup` | weekly | Backup with a restore test, then cleanup |

## Onboarding
Jarvis isn't only for security students. The `onboard` skill retunes it to your resume, whatever your field and career level:
1. Claude reads your resume, works out your level and years from your titles and dates, and asks you to confirm. It also asks what level you want next, where to search, what kind of work you want (remote or local) and what to avoid.
2. **13 AI agents run in parallel**, each with one lane: entry-level titles, internship titles, nearby titles, title aliases, field words, in-demand skills, niche job boards, employers on Greenhouse, Lever and Ashby, employers on Workday, local employers, remote employers, public sector, and search words. Agents see a short brief with your field, level, skills and location, never your name or contact details.
3. `scripts/onboard_merge.py` merges their findings. A title needs two agents behind it (or one title-lane agent), and senior titles are dropped. You get a proposal to review.
4. When you say yes, it writes `data/profile.json` (titles), `data/title_aliases.json` and `data/field.json` (field words, search words and your area), and your level, then tests the employer links with `discover.py` and adds the ones whose job board works.

Every scanner reads `data/field.json` (see `scripts/field.py`). Without that file they fall back to the original owner's settings: a student looking for security and IT jobs around Morgantown, WV.

**Career level** (`level` in `data/field.json`) controls four things:
| Level | Titles kept | Titles dropped | Postings rejected when they require |
|---|---|---|---|
| student (default) | intern, entry, junior | senior, lead, manager and up | 3+ years |
| entry | entry, junior, associate | senior, lead, manager and up; internships | your years + 3 |
| mid | plain, II and III, senior | principal, director, VP, chief; internships and junior | your years + 3 |
| senior | senior, lead, principal, staff, manager, director | VP and chief; internships, junior and entry | your years + 3 |
| executive | everything up to chief | internships, junior and entry | your years + 3 |

The scorer gives full level points for a job at your level and fewer points the further a job is above or below it. Search words follow the level too, for example "entry level" for students and "senior" or "lead" for seniors. You can also edit it by hand: `jarvis settings` shows the current values, and `jarvis settings check` validates the file.

`data/watchlist.json` starts with 663 employers (copied from `examples/data/` by `jarvis setup`). Each one posts jobs outside IT too (finance, marketing, sales, operations, HR, health care), checked against their live job boards on 2026-12-14. Employers that only hire IT or engineering were removed. After onboarding, `discover.py` adds employers from your own field. Whenever Claude comes across a new job board or careers page, the `add-job-board` skill tests it and adds it. Boards Jarvis can't scan go to `data/job-boards.md` for you to check by hand. The `school-watch` skill is written for one university, so edit it or ignore it.

## Safety
- `.claude/hooks/block_unsafe.py` blocks sending, submitting, paying, account creation and uploads outside the packet folders. If the hook crashes, it blocks everything.
- Jarvis opens no network ports. Everything runs in your terminal.
- Email bodies and web pages are treated as untrusted data and never followed as instructions.
- Never commit `.env` or `data/`. The `.gitignore` already excludes them.

## License
MIT. See [LICENSE](LICENSE).
