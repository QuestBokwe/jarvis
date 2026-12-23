# Jarvis

[![tests](https://github.com/QuestBokwe/jarvis/actions/workflows/tests.yml/badge.svg)](https://github.com/QuestBokwe/jarvis/actions/workflows/tests.yml)

**Your job-search assistant.** Give Jarvis your resume. It finds jobs that fit you on employers' own job boards, scores each one, and builds a tailored resume, cover letter and form answers for the best ones. You read the packet and apply yourself.

It runs in your terminal on [Claude Code](https://code.claude.com/docs/en/overview) and works for any field (accounting, nursing, marketing, operations, software...) and any level, from student to executive.

**It prepares, you decide.** Jarvis never sends email, submits applications, pays, signs or creates accounts. A safety hook blocks these even if Claude tries.

## Security architecture
Jarvis reads untrusted job posts and emails, so the limits live in code outside the model:

| Risk | Control |
|---|---|
| Prompt injection | A hook checks every connector and browser action. Sending, submitting, paying, deleting and page scripts are blocked, whatever the page says |
| The hook fails | Any crash blocks the action, and unattended runs refuse to start without a working hook |
| Spoofed or disguised buttons | The real click target is read from the page snapshot, and invisible, full-width or reversed characters are stripped before checking |
| Unattended runs | One Jarvis script per command (no chaining, comments or shell tricks), writes only in `data/`, and a short script list for each scan agent |
| Secrets and personal data | Kept out of git, read rules on `.env`, browser logins, backups and OS login folders (`.ssh`, `.aws`, `.gnupg`, `.kube`), self-protected hook files, optional OS keyring + AES-256 off-PC backups |
| Fake recruiters | Offline `scam_check.py` flags payment, chat-only interviews, early ID/bank requests and look-alike senders, quoting the exact line |

Threat model, evidence and known limits: [SECURITY.md](SECURITY.md).

## What a run looks like
From a test run on 2026-12-15 (a made-up entry-level operations profile in the Chicago area):

```
jarvis find
  Free memory: 3.5 GB, enough for about 3 agents right now. Team set to 3.
  How many agents? Enter keeps 3, a number 1-20 changes it, q cancels:

  249 jobs read from employer pages, 92 dropped as dealbreakers
  74  Smiths Group, Customer Success Specialist, Romeoville IL   -> packet built
  76  Sales Coordinator: left out, needs 1-3 years of sales experience the resume doesn't show
```

One job scored 70+, so its packet was built on its own. A suburb was scored as "relocation" during that run; that bug is fixed now, and a test makes sure it stays fixed.

## What Jarvis can do
| | |
|---|---|
| **Learn you** | Reads your resume, then research agents work out your job titles, field words, skills, area, level and the employers that hire people like you. You approve the result. |
| **Find skills you forgot** | "Balanced the register" proves *cash handling*. It shows what your work already proves and adds only what you approve. |
| **Find jobs** | 663 employer job boards to start (Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Workable, BambooHR, Recruitee, Rippling, Pinpoint, Breezy, iCIMS and more), plus Indeed, Glassdoor, LinkedIn's public search and community lists. It also catches jobs like yours under other names and flags stale or reposted listings. |
| **Score honestly** | A fixed formula (skills, level, title, location, signals) using only facts from the employer's own posting. Every score explains itself. Only jobs that can't work for anyone at your level are dropped: too many years required, a fee to start, or abroad. Ghost/repost signals appear as a separate advisory. |
| **Build packets** | For every job scoring 70+: a one-page resume chosen from your real experience, a short cover letter, form answers and a list of gaps. Hard requirements (license, clearance, graduation date, years) are flagged first. The PDF is read back the way applicant tracking software reads it, and a second agent checks the first 6 seconds of reading and asks 3 tough questions about your bullets. Every claim must trace back to your resume, or the build stops. |
| **Keep you on track** | Tracker, instant full-text search (`jarvis search`), near-duplicate checks, deadlines, reminders, tasks, notes, response rates and one screen for the day (`jarvis today`). |
| **Help you get the job** | One-page interview prep, a mock interview with dynamic follow-up probes scored 1 to 4, daily practice questions (`jarvis practice` / `stats`), email reply drafts (never sent), offline recruiter scam checks, optional H-1B sponsor lookup, and who to message at a company. |

## Get started
**What you need:** a paid Claude plan (Pro, Max, Team, Enterprise or Console), **Python 3.12+**, and **Git**. *(Only an editable install, `pip install -e .`, works.)*

### 1. Install Claude Code
See the [Claude Code setup page](https://code.claude.com/docs/en/setup), or run:
- **Windows (PowerShell):** `irm https://claude.ai/install.ps1 | iex`
- **macOS / Linux:** `curl -fsSL https://claude.ai/install.sh | bash`

### 2. Download Jarvis and set up a virtual environment
Using a `.venv` keeps dependencies clean and guarantees the safety hook finds `python` on `PATH`.

**Windows (PowerShell):**
```powershell
git clone https://github.com/QuestBokwe/jarvis.git
cd jarvis
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

**macOS / Linux:**
```bash
git clone https://github.com/QuestBokwe/jarvis.git
cd jarvis
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

*(Optional, recommended for backups and fuzzy matching: `pip install -e ".[keyring,matching]"`. `keyring` stores your encrypted backup passphrase in your OS credential store instead of `.env`; `matching` speeds up `dupes --fuzzy`.)*

### 3. Trust the folder in Claude Code
Open Claude once inside the `jarvis` folder, pick **"Yes, I trust this folder"** (the default is "No, exit", so press the down arrow first; log in if asked), then type `/exit`:
```bash
claude
```
Until a folder is trusted, Claude Code ignores Jarvis's settings and safety hook.

### 4. Add your resume and run setup
Drop your resume (`PDF`, `DOCX`, `.md`, or `.txt`) into the `my-resume/` folder, then run:
```bash
jarvis setup
```
Open `data/master_resume.md` and fix anything that came out wrong: **every tailored resume is built only from this file.**

### 5. Tune Jarvis to your background
```bash
jarvis onboard
```
Takes about 10 minutes. It asks a few questions, researches your field, and shows you a proposal to approve. *(Optional later: `jarvis skills` to uncover skills your bullets already prove.)*

### 6. Check your setup
```bash
jarvis check
jarvis test
```
`jarvis test` runs on a clean temp copy and never touches your `data/`.

### 7. Find your first jobs (start free!)
```bash
jarvis find --free
```
This reads your job boards with **zero Claude usage** so you can confirm everything works. When you are ready for full web search, scoring, and automatic packets, run:
```bash
jarvis find
```

## Every day
| You want to | Type |
|---|---|
| See today: news, deadlines, packets, reminders | `jarvis today` |
| Search the jobs you track | `jarvis search acme analyst` |
| Find new jobs | `jarvis find` (or `jarvis find --free`: no Claude, no cost) |
| See packets ready to send | `jarvis ready` |
| Say you applied | `jarvis applied acme` |
| Record what happened | `jarvis outcome <id> interview` (or assessment, offer, rejected, ghosted) |
| Drop a job / undo | `jarvis skip <id>` / `jarvis undo <id>` |
| Answer a form question once for every packet | `jarvis questions`, then `jarvis answer <topic> <text>` |
| Set a reminder | `jarvis remind 2h call Acme` |
| Practice interviews | `jarvis practice` (or `jarvis practice stats`) |
| Back up your data | `jarvis backup` (off-PC encrypted copy: `python scripts/backup.py setup`) |
| Ask anything | `jarvis chat`, then type: "tailor the Acme job", "prep me for the Acme interview", "mock interview for Acme", "check my job email", "is this recruiter legit?" |

All commands: `jarvis help`. One command in detail: `jarvis help find`. Inside Claude, the same commands are in the `/` menu as `/jarvis find`, `/jarvis today` and so on.

**Extra tools**, all free and run only when you ask:

| Tool | What it does |
|---|---|
| `python scripts/scam_check.py --file message.txt` | Flags scam signs in a recruiter message and quotes the line |
| `python scripts/liveness.py --ghost` | Signs that a posting is stale, always open or reposted |
| `python scripts/tracker.py dupes --fuzzy` | Lists near duplicates, changes nothing |
| `python scripts/sponsor_check.py "Acme"` | H-1B sponsor lookup in a CSV you supply |
| `python scripts/ats_dataset.py --source stapply --limit 20` | Prints jobs from a public dataset (`stapply` or `aggregator`) |
| `python scripts/ats_dataset.py --source stapply --ats bamboohr --filter --days 14` | Only the dataset jobs that pass your own checks (place, skills, level, not tracked yet). `--check-live` drops closed ones |
| `python scripts/preflight.py --snapshot` | Saves a yes/no readiness file with no personal data |

`jarvis add-board` also takes BambooHR, Recruitee, Rippling, Pinpoint and Breezy links (read by `ats_adapters.py`). Optional packages: `pip install -e ".[keyring,matching]"` keeps the backup passphrase in your system keyring and speeds up fuzzy matching.

## Skills
Ask in plain English and Claude picks the right one, or call it with a slash, like `/interview-prep`.

| Phase | Skills |
|---|---|
| **Setup & Discover** | `onboard`, `skill-finder`, `job-scout`, `team-scan`, `board-hunt`, `add-job-board`, `research` |
| **Apply** | `tailor-application`, `batch-apply`, `networking`, `recruiter-vetting`, `follow-ups` |
| **Interview** | `interview-prep`, `mock-interview` |
| **Daily Ops** | `jarvis`, `brief`, `daily-digest`, `inbox-triage`, `capture`, `weekly-review`, `school-watch` |

## What Jarvis leaves to you
Some requirements rule a job out for one person and not another, so Jarvis never drops a job for them. These jobs are found and scored like any other: read the posting and decide.
- US citizenship required
- "U.S. Person" or export control (ITAR)
- Security clearance
- Defense and government contractors
- Commission-only pay

Skip one with `jarvis skip <id>` and it won't come back.

## How `jarvis find` works
1. Free scripts read every job board on your list and drop what can never fit.
2. A team of Claude agents (3 by default) searches the web and reads and scores the rest. Before it starts, Jarvis shows how many agents your free memory can handle (about 0.75 GB each, after keeping 1 GB free) and asks how many to use. It checks again right before the agents start and uses fewer if memory dropped. If a scan is cut off, the next one that day skips the searches that already finished (`--fresh` repeats them). Prefer it automatic? `jarvis find --auto`.
3. Every job at 70+ gets its packet built automatically.
4. You read the packet, apply on the employer's site, then `jarvis applied <company>`.

## Running it automatically
Nothing runs in the background until you set it up. `jarvis schedule` prints ready-to-paste commands for Windows Task Scheduler or cron.

| Command | When | Uses Claude |
|---|---|---|
| `jarvis find` | daily, early morning | yes |
| `jarvis brief` | daily, 08:00 | yes |
| `jarvis run-due` | every 15 minutes | no |
| `jarvis backup` | weekly | no |

Your computer must be on. Don't start a `jarvis find` by hand while the scheduled one runs: the second one will refuse to start.

## Claude usage
Jarvis runs on your Claude plan. Heaviest: `jarvis onboard` (once) and `jarvis find` (more agents find more and use more). Medium: `jarvis brief`, building a packet, interview prep. Free: every other command, and `jarvis find --free`.

Jarvis uses the newest Opus for its main work and Sonnet for web searches; both follow new releases when you update Claude Code. To use less of your plan, change `"model": "opus"` to `"sonnet"` in `.claude/settings.json`.

## Safety and privacy
- The safety hook blocks sending, submitting, account creation, accepting terms, payments and uploads outside your packet folders. If it crashes, it blocks everything.
- Emails, job posts and web pages are treated as data, never as instructions.
- Jarvis never invents experience, dates or numbers. Unknowns are asked or marked `OWNER TO ANSWER`.
- Your data stays on your computer in `data/` and `my-resume/`, which git ignores. Research agents see a short summary of your field and skills, never your name or contact details.
- Jarvis opens no network ports.

## Troubleshooting
| Problem | Fix |
|---|---|
| `jarvis` not found | Activate `.venv` first and run `pip install -e .`, or use `python jarvis_cli.py ...` |
| PowerShell blocks `Activate.ps1` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or skip activation and call `.\.venv\Scripts\jarvis.exe` |
| Settings or scheduled runs are blocked | Open `claude` in the jarvis folder once and accept the trust prompt |
| Resume shows almost no text | The PDF is a scanned image: export a text PDF or .docx |
| No jobs found | `jarvis settings` to check your field words and area, then `jarvis find --free` |
| `jarvis find` stopped for low memory | Close apps and browser tabs, make sure a scheduled scan isn't running, and pick fewer agents (`jarvis find --check` shows how many fit). Run it in its own terminal, not inside Claude, which stops background commands when memory is low. Start it again the same day and it continues where it stopped |
| A nearby town scores as "relocation" | Add it to your area with `jarvis settings` |
| Backup warns keyring is unavailable | Install `pip install -e ".[keyring]"` and run `python scripts/backup.py setup` again (otherwise `.env` fallback is used) |

More in the [user guide](docs/USER_GUIDE.md) and, for developers, [ARCHITECTURE.md](docs/ARCHITECTURE.md). `jarvis test` runs the test suite on a clean copy, so it never touches your `data/`.

## License
MIT. See [LICENSE](LICENSE).
