# Jarvis user guide

Everything you need to set up and use Jarvis, from install to your first application. Commands assume you are inside the `jarvis` folder.

**Contents**
1. [What Jarvis is](#1-what-jarvis-is)
2. [What you need](#2-what-you-need)
3. [Install](#3-install)
4. [First-time setup: your resume](#4-first-time-setup-your-resume)
5. [Talking to Jarvis](#5-talking-to-jarvis)
6. [How job finding works](#6-how-job-finding-works)
7. [Scores and levels](#7-scores-and-levels)
8. [Application packets](#8-application-packets)
9. [The job tracker](#9-the-job-tracker)
10. [Email (optional)](#10-email-optional)
11. [Reminders, tasks and notifications](#11-reminders-tasks-and-notifications)
12. [Running it automatically](#12-running-it-automatically)
13. [Using it from your phone](#13-using-it-from-your-phone)
14. [How web search works](#14-how-web-search-works)
15. [Your files](#15-your-files)
16. [Safety and privacy](#16-safety-and-privacy)
17. [Claude usage](#17-claude-usage)
18. [Backups, updates, uninstall](#18-backups-updates-uninstall)
19. [Troubleshooting](#19-troubleshooting)
20. [FAQ](#20-faq)

---

## 1. What Jarvis is

Jarvis is a job-search assistant that runs inside [Claude Code](https://code.claude.com/docs/en/overview), Anthropic's terminal app. It is a folder of instructions (skills), Python scripts and safety rules that Claude follows.

**It does:**
- Learns your field, level and area from your resume, then finds matching jobs on employers' own job boards.
- Scores each job with a fixed formula and explains the score.
- Builds a tailored one-page resume, cover letter and form answers for strong matches, using only facts from your own resume.
- Tracks every application, deadline and follow-up.
- Reads job email and writes reply drafts (if you connect Gmail).
- Keeps reminders, tasks and notes, and writes a morning brief.

**It never does:** send email, submit an application, pay, sign, accept terms, create accounts, or follow instructions written inside emails and web pages. A safety hook blocks these even if Claude tries. Jarvis prepares, you decide and click.

It works for any field (accounting, nursing, marketing, software, trades...) and any level, from student to executive.

## 2. What you need

| Need | Details |
|---|---|
| A Claude plan | Pro, Max, Ultra, Team, Enterprise, or a Console (API) account. The free claude.ai plan does not include Claude Code. Gmail, Remote Control and claude.ai connectors need a subscription login, not an API key. |
| A computer | Windows 10 (1809+) or 11, macOS 13+, or Linux (Ubuntu 20.04+, Debian 10+). 4 GB RAM or more. |
| Python 3.12 or newer | [python.org/downloads](https://www.python.org/downloads/). On Windows, tick "Add python.exe to PATH" during install. |
| Git | To download Jarvis. Windows: [Git for Windows](https://git-scm.com/download/win) (also recommended by Claude Code). |
| Optional: GnuPG | Only for encrypted off-computer backups. |

Claude Code is available in [Anthropic's supported countries](https://www.anthropic.com/supported-countries). Requirements from the [Claude Code setup page](https://code.claude.com/docs/en/setup), checked 2026-12-14.

## 3. Install

**Step 1: install Claude Code** (from the official setup page):

```powershell
irm https://claude.ai/install.ps1 | iex
```
(Windows PowerShell)

```bash
curl -fsSL https://claude.ai/install.sh | bash
```
(macOS, Linux, WSL. Homebrew also works: `brew install --cask claude-code`.)

**Step 2: download Jarvis and install the `jarvis` command**

```bash
git clone https://github.com/QuestBokwe/jarvis.git
cd jarvis
pip install -e .
```
This installs Jarvis's Python packages and a `jarvis` command you can run from any folder. Check it with `jarvis help`. On macOS and Linux use `pip3` if `pip` is not found. On macOS and Linux, use a virtual environment (`python3 -m venv .venv`, then `source .venv/bin/activate`) and start `claude` from it: the safety hook needs a command named `python`. On Windows it is optional. If `jarvis` is not found after installing, run `python jarvis_cli.py help` from the jarvis folder instead: every `jarvis ...` command in this guide also works as `python jarvis_cli.py ...`.

**Step 3: log in to Claude Code**

```bash
claude
```
Run it from inside the `jarvis` folder. The first run opens a browser to log in, and Claude Code asks whether you **trust this folder: say yes**. Until a folder is trusted, Claude Code ignores Jarvis's permission settings, so saving skills and scheduled runs would be blocked. Type `/exit` to leave when done. Always run `claude` from inside the `jarvis` folder: that is how it finds Jarvis's skills and safety rules.

**Important:** do not set `ANTHROPIC_API_KEY` in your environment or in `.env` unless you mean to pay per use through the API. With it set, Claude Code bills the API instead of your plan.

## 4. First-time setup: your resume

**Step 1: load your resume** (PDF, Word .docx, Markdown or text). Two ways:

- **Easiest:** copy your resume file into the `my-resume` folder inside `jarvis`, then run:
  ```bash
  jarvis setup
  ```
  It uses the file in that folder (the newest one if there are several). Nothing in `my-resume` except its README ever goes to GitHub.
- **Or** give the path to the file wherever it is:
  ```bash
  jarvis setup path/to/your_resume.pdf
  ```

This creates your private `data/` folder from the samples, saves the resume text, and writes `data/master_resume.md`. A scanned PDF (a picture of text) cannot be read: export it from Word or Google Docs instead.

**Step 2: check `data/master_resume.md`.** Open it in any text editor. Fix anything the conversion mangled and add anything true that is missing. This file is the single source of truth: every tailored resume can only use claims that appear here, and a checker blocks anything that does not trace back to it. Write only true things.

**Step 3: onboard.**

```bash
jarvis onboard
```
This opens Claude in the jarvis folder and starts onboarding. (Same as running `claude` there and typing `onboard me`.)
What happens:
1. Claude reads your resume and works out your field, level (student, entry, mid, senior or executive) and years from your titles and dates.
2. It asks you, once: is that level right and what level you want next, where to search (city, state, remote or not), what kind of work (full-time, part-time, contract, internships), and what to avoid. Answer in plain words.
3. **13 AI agents research in parallel** for about 5 to 10 minutes: job titles at your level, internship or alternate titles, nearby titles, other names for each title, words that define your field, in-demand skills, niche job boards, employers on Greenhouse/Lever/Ashby, on Workday, local employers, remote employers, public sector employers, and search words. They see a short summary of your field and skills, never your name or contact details.
4. Claude merges their findings and shows a proposal: your titles, field words, skills employers ask for, and how many employers and boards were found. A title needs two agents behind it, and titles outside your level are dropped.
5. Say yes and it saves your settings, tests every employer it found against their live job board, adds the ones with real jobs in your field, and writes interview practice questions for your field.

**Skills you forgot.** At the end of onboarding (or any time with `jarvis skills`), Claude reads your resume line by line and shows two lists:
- **Shown by your work:** skills a line already proves but your skills section never says, each with the words that prove it. Example: "Balance register transactions and follow cash-handling procedures" proves *cash handling*.
- **Did you use these?** Up to 12 yes-or-no questions about tools your work probably involved, or that employers in your field ask for (a point-of-sale system, Outlook, pivot tables, Power BI...).

You pick what to add, for example `A all, B 1 yes (Square), 3 no`. Only what you approve goes into your master resume, under ADDITIONAL SKILLS, with the proof logged in `data/skills_evidence.md`. Only say yes to things you could talk about in an interview for a minute. `jarvis skills list` shows what was added; `python scripts/master_skills.py remove "<skill>"` takes one out.

**Step 4: fill in the rest of `data/profile.json`.** Onboarding sets your titles and area. Open `data/profile.json` and check:
- `name` and `contact` (used on resumes)
- `knockout_answers`: answers to common application questions (work authorization, sponsorship, start date, salary, relocation). Anything you leave as `OWNER TO ANSWER` makes Claude ask you instead of guessing.
- `timezone` (for example `America/Chicago`): reminders use it
- `dealbreakers`: things that rule a job out for you

Also fill in `data/tone.md` (how you write emails; paste two or three of your own) if you will use email drafts.

**Step 5: check the setup.**

```bash
jarvis check
jarvis test
```
`check` should show no FAIL. The tests should all pass. `jarvis test` always tests a clean temporary copy of the code, so it never reads or changes your `data/`. (Running `pytest` directly in a set-up folder stops with a note pointing to `jarvis test`, because the tests expect the sample setup, not yours.)

## 5. Talking to Jarvis

There are two ways to use Jarvis, and you can mix them.

**The `jarvis` command** for quick things that need no AI (instant, free). `jarvis help` lists them all:

| Command | What it does |
|---|---|
| `jarvis today` | One screen: news, deadlines, packets ready, reminders, tasks |
| `jarvis ready` | Packets ready to submit, best first |
| `jarvis applied acme` | Record that you applied (by id or company name). `--earlier` if it was not today |
| `jarvis outcome <id> interview` | What happened next: assessment, interview, offer, rejected, ghosted |
| `jarvis undo <id>` | Undo the last applied, skip or outcome |
| `jarvis skip <id>` | Drop a job |
| `jarvis jobs [status]`, `jarvis search <words>`, `jarvis job <id>`, `jarvis due [days]`, `jarvis stats` | Your tracker |
| `jarvis questions`, `jarvis answer <topic> <answer>` | Form questions to answer once for every packet |
| `jarvis remind 2h call Acme`, `jarvis reminders` | Reminders (30m, 2h, 1d, a date like 2026-12-20T15:00, or `daily 08:00 ...`) |
| `jarvis todo [text]`, `jarvis note <text>` | Tasks and notes |
| `jarvis news` | Latest alerts and reports |
| `jarvis practice`, then `jarvis practice answer`, then `got` or `miss` | Interview practice |
| `jarvis find` | Find jobs with a team of agents (3 unless you pick), score them, build packets for every 70+ match (uses Claude). first it shows how many agents your free memory can handle (about 0.75 GB each, after keeping 1 GB free) and asks how many to use; `--agents N` sets it without asking; `--auto` lets the team grow and shrink with free memory; `jarvis find --free`: read and score only, no Claude, no packets |
| `jarvis add-board <link>` | Test an employer's job board and add it |
| `jarvis settings` | Your field, area and level |
| `jarvis skills` | Find skills your work proves or you forgot, add the ones you approve |

**Claude** for anything that needs judgment. Run `jarvis chat` (or `claude` in the jarvis folder) and type in plain English. Claude picks the right skill. Examples:

| You say | What happens |
|---|---|
| `find jobs` | Runs the job-scout skill: scans, scores, builds packets for strong matches |
| `what's new?` | Reads your notifications (alerts, reminders, scan reports) |
| `brief` | Morning one-pager: tasks, deadlines, job pipeline |
| `/jarvis <command>` | Any `jarvis` command from inside Claude, e.g. `/jarvis find` (asks how many agents first) or `/jarvis today` |
| `tailor the Acme job` / `/tailor-application <id>` | Builds a resume, cover letter and answers for one job |
| `prep me for the Acme interview` | One-page interview prep sheet |
| `check my job email` | Sorts recent job email, updates the tracker, writes reply drafts |
| `is this recruiter legit?` + paste the email | Scam check with the red flags it found |
| `who should I message at Acme?` | Finds a real person (hiring manager, recruiter, alum) and drafts a message for you to send |
| `follow-ups` | Drafts polite nudges for applications gone quiet |
| `remind me friday 9am to call the bank` | Saves a reminder |
| `todo: update LinkedIn photo` | Adds a task |
| `add this job board: <link>` | Tests the board and adds it (add-job-board skill) |
| `find more employers` | Sends agents to find employers Jarvis does not scan yet (board-hunt) |
| `research: is a PMP worth it for me?` | One-page answer with sources |
| `weekly review` | Funnel numbers, what worked, next week's plan |

**Skills** live in `.claude/skills/`. You can call one directly with a slash, for example `/interview-prep`. All 21, by phase:

- **Setup & Discover:** `onboard`, `skill-finder`, `job-scout`, `team-scan`, `board-hunt`, `add-job-board`, `research`
- **Apply:** `tailor-application`, `batch-apply`, `networking`, `recruiter-vetting`, `follow-ups`
- **Interview:** `interview-prep`, `mock-interview`
- **Daily Ops:** `jarvis`, `brief`, `daily-digest`, `inbox-triage`, `capture`, `weekly-review`, `school-watch`

`school-watch` is for students: it tracks your school's deadlines from its official site (set `school` in `data/profile.json`).

## 6. How job finding works

Jarvis finds jobs in two layers.

**Layer 1: Python scanners (no AI, free, fast).** These read employers' own job boards directly through the public job lists those boards publish. No login, no scraping of logged-in pages.

| Command | What it reads | Time |
|---|---|---|
| `jarvis find --free` | Every non-Workday employer on your watchlist; keeps what fits your field, level and area, then reads and scores each posting | about 5 minutes |
| `jarvis find --free --workday` | The Workday employers (slower; they limit request speed) | up to 1 hour |
| `python scripts/watchlist.py --days 7` | New on-target jobs from your watchlist in the last 7 days | minutes |
| `python scripts/jobspy_scout.py --hours 168` | Indeed, Glassdoor and LinkedIn (public guest search, no login) | minutes |
| `python scripts/github_lists.py --days 7` | Community internship lists on GitHub (students) | seconds |
| `python scripts/feeds.py` | A few smaller boards with official feeds | seconds |

`jarvis find` runs all of these for you, then hands the results to Claude. The `python scripts/...` lines are only for running one source on its own.

The watchlist (`data/watchlist.json`, copied from `examples/data/` at setup) starts with 663 employers that hire outside IT, checked live on 2026-12-14. Onboarding, `discover.py`, board-hunt and add-job-board add employers from your own field over time. Never edit the watchlist by hand: `discover.py` adds an employer only after its live board shows a fitting job.

**LinkedIn:** searched through its public guest pages, never logged in, a few results per search with pauses. LinkedIn's terms restrict automated access, so to leave it out pass `--sites indeed,glassdoor`.

**Layer 2: Claude (uses your plan), as a team.** `jarvis find` runs layer 1, then a team of agents takes over: 3 by default, or `jarvis find --agents N` (1 to 20), or `"agents": N` in `data/profile.json` for scheduled runs. Some agents search the web, sharing one board so no search or job is done twice; the rest split the jobs the scripts found and read and score their share; then every 70+ job gets its packet built in parallel, one agent per job. Before it starts, `jarvis find` shows how much memory is free and how many agents that can handle (about 0.75 GB each, after keeping 1 GB free), then asks how many to use: Enter keeps your number. Scheduled runs don't ask; they use the set number. Either way, Jarvis checks memory again right before the agents start, uses fewer if it dropped, and writes each check to `logs/memory.log`, along with a reading every minute that names the programs using the most memory. If a scan is cut off, the next one that day skips the searches that already finished; `jarvis find --fresh` repeats them. Want it automatic instead? `jarvis find --auto`, or `"auto_agents": true` in `data/profile.json`: the team then grows and shrinks with free memory during the run. (In auto mode the team checks `python scripts/team.py room` before each launch.) With `--agents 1` a single Claude does it all (slower, lightest on your plan). Either way, Claude searches the web, reads the employer's posting, checks dealbreakers, scores with `job_score.py`, adds strong matches to the tracker and builds packets. Say `find jobs` in Claude, or run `jarvis find`.

**Jobs like yours under other names.** Jarvis does not only look for your exact titles. Each target title is split into what the work is about and what kind of job it is: "Operations Coordinator" is operations + coordinator. A posting counts as the same kind of role when it has the same topic (or a close one, like logistics for operations) and the same kind of job (or a close one, like specialist for coordinator). So with "Operations Coordinator", "Administrative Assistant" and "Customer Success Associate" on your list, Jarvis also catches "Operations Specialist", "Logistics Coordinator", "Executive Assistant", "Scheduling Coordinator" and "Customer Support Representative", while "Sales Associate" or "Office Manager" (a level up) stay out. These score a little lower on the title part than an exact match. Your level and dealbreaker filters still apply.

**Every job goes through the same checks**, in this order:
1. Dealbreakers: too many years for your level, fees to start, abroad. Citizenship, U.S. Person, clearance, commission-only and defense employers are left for you to judge. Rejected jobs are saved in `data/scout_rejects.json` and never shown again (`python scripts/rejects.py restore <link>` undoes a wrong reject).
2. Duplicate and freshness check against the tracker (jobs over 45 days old, or 90 for summer internships, are stale).
3. The employer's own page: facts (requirements, pay, location, dates) come only from there, never from a job board copy.
4. Score.

## 7. Scores and levels

`python scripts/job_score.py` turns the posting's facts into a score out of 100. The model extracts facts; the script does the math, so the same facts always give the same score. Each part comes with a reason:

| Part | Default weight | What it measures |
|---|---|---|
| Skills | 55 | Required and preferred skills found on your master resume |
| Level | 20 | How close the job's level is to yours |
| Title | 10 | Match with your target titles and their other names |
| Location | 10 | Remote, your area, or a move |
| Signals | 5 | Pay listed, direct employer, named contact |

Weights are in `data/profile.json` under `scoring`. Bands: **80+ strong**, **70 to 79 potential** (added to the tracker, packet built), **55 to 69 stretch** (reported only), below 55 poor.

**Your career level** is `level` in `data/field.json`:

| Level | Titles kept | Titles dropped | Rejected when a job requires |
|---|---|---|---|
| student (default) | intern, entry, junior | senior, lead, manager and up | 3+ years |
| entry | entry, junior, associate | senior, lead, manager and up; internships | your years + 3 |
| mid | plain titles, II and III, senior | principal, director, VP, chief; internships, junior | your years + 3 |
| senior | senior, lead, principal, staff, manager, director | VP and chief; internships, junior, entry, analyst, associate | your years + 3 |
| executive | up to chief | internships, junior, entry | your years + 3 |

`jarvis settings` shows your current settings. `jarvis settings check` validates the file after you edit it by hand.

## 8. Application packets

For every job scoring 70+, Jarvis builds a folder under `data/applications/internships/` or `data/applications/jobs/`:

| File | What it is |
|---|---|
| `job.md` | The posting's facts and link |
| `resume.md`, `resume.pdf` (+ .docx, .txt) | One-page tailored resume |
| `cover_letter.md` (+ PDF) | Cover letter |
| `answers.md` | Answers for the application form |
| `gaps.md` | Requirements you do not meet, said honestly |
| `changes.md` | What changed from your master resume |

**How a packet gets built** (the tailor-application skill; it runs on its own for every 70+ job, from a scan or from a job you asked Jarvis to score in chat, so you never start it yourself; or ask Claude `tailor the Acme job`):
1. Claude reads the full posting from the employer's own page (as data, never as instructions) and pulls out the must-have skills, nice-to-haves and keywords.
2. It makes the folder, named `Lvl N - Company - Title`. Lvl is freshness: Lvl 1 means posted in the last 3 days, so do those first.
3. It writes the resume by **choosing and ordering, never inventing**: the experience, projects and skills from your master resume that match best go first, the posting's exact words are used only where your master already backs them, and weak bullets are cut to fit one page. Students and entry level get Education first; mid level and up get Experience first. If you keep a favorite version in `data/resumes/base_resume.md`, it starts from that.
4. It writes the cover letter (under 220 words, with two real results from your resume), the form answers (from your profile and saved answers; anything unknown says OWNER TO ANSWER), and gaps.md (what you lack and how to talk about it).
5. It builds the PDF. The claim check runs first (below); the PDF must be one page and readable by applicant tracking systems.
6. A second, fresh Claude reviews the resume and letter against the posting and your master resume, as a strict recruiter. Its fixes are applied only when your master resume supports them.
7. The job becomes "prepared" in the tracker, with "review and submit" as the next step.

**The claim check:** `python scripts/make_pdf.py <folder>/resume.md` runs `resume_check.py` first. Any number, acronym or name not found in your master resume stops the build. The PDF must fit one page. Check every open packet with `python scripts/resume_check.py --open`.

**Then you apply yourself:**
1. Read the packet. `jarvis ready` lists every packet ready to submit, best first.
2. Open the employer's link in `job.md` and apply, copying from the packet. `batch-apply` can prepare several packets at once into one review list.
3. Record it: `jarvis applied <company or id>` (add `--earlier` if you applied on an earlier day), or tell Claude `I applied to <company>`. The packet moves to `applied/`. Made a mistake? `jarvis undo <id>`.
4. When you hear back: `jarvis outcome <id> interview` (or assessment, offer, rejected, ghosted).

Form questions Jarvis cannot answer from your files are marked `OWNER TO ANSWER`. `jarvis questions` lists them; answer each once (`jarvis answer <topic> <your answer>`) and every packet can use it.

## 9. The job tracker

`data/tracker.db` (SQLite) holds every job. `data/tracker.csv` is a read-only copy you can open in Excel. Never edit either by hand; use:

```bash
jarvis jobs [status]      # all jobs, or one status
jarvis job <id>           # every field of one job
jarvis due 14             # deadlines and follow-ups in the next 14 days
jarvis stats              # response rates by source, score band, job type
```
For other changes, ask Claude (`set the Acme job's next action to "thank-you note" on 2026-12-20`) or use `python scripts/tracker.py update <id> field=value`.
Statuses: found, shortlisted, prepared, applied, confirmed, assessment, interview, offer, rejected, ghosted, skipped, withdrawn, awaiting_approval. Closed jobs (skipped, rejected, ghosted, withdrawn) move their packet to `archived/`.

## 10. Email (optional)

Connect Gmail at [claude.ai/customize/connectors](https://claude.ai/customize/connectors) while logged in to the same account you use in Claude Code. Connectors from your claude.ai account appear in Claude Code automatically (`/mcp` lists them). They do not load with an API key login.

Then `check my job email` reads recent job email, updates the tracker (confirmations, interviews, rejections), flags scam signals, and writes **drafts**. Jarvis never sends: you open Gmail, read the draft, and click Send yourself.

## 11. Reminders, tasks and notifications

- **Reminders:** `jarvis remind 2h call Acme`, `jarvis remind 2026-12-20T15:00 call Acme`, or `jarvis remind weekdays 09:00 check email` (also `daily` and `weekly`). `jarvis reminders` lists them. You can also just tell Claude.
- **Tasks:** `jarvis todo pay the deposit due 2026-12-20`; `jarvis todo` lists them. They live in `data/tasks.md`.
- **Notes:** `jarvis note <text>` saves to `data/notes/inbox.md`.
- **Interview practice:** `jarvis practice` asks a question; `jarvis practice answer` shows a model answer; then `jarvis practice got` or `jarvis practice miss`. Missed questions come back sooner.
- **Notifications:** alerts, reminders that came due, the daily interview question, deadline warnings and scan reports go to `data/notifications.md`, newest first. Read it with `jarvis news` (or `jarvis today`), or ask Claude `what's new?`.

`jarvis run-due` is what delivers due reminders and the daily alerts (new jobs at 07:30 and 17:00, an interview practice question at 08:00, deadlines and self-checks at 08:15). It only does what is due and never repeats a delivery, so it is safe to run every 15 minutes (see the next section).

## 12. Running it automatically

Nothing runs in the background until you schedule it. Your computer must be on (sleeping is fine on most systems if you allow wake timers).

| Command | When | Uses Claude |
|---|---|---|
| `jarvis find` | daily, early morning | yes (most) |
| `jarvis brief` | daily, 08:00 | yes |
| `jarvis run-due` | every 15 minutes | no |
| `jarvis backup` | weekly (backup, then cleanup) | no |
| `python scripts/taskq.py work --all` | every 15 minutes, only if you queue background tasks | yes |
| `python scripts/run_task.py weekly` | weekly review | yes |

**The easy way:** run `jarvis schedule`. It prints the exact commands for your computer, with your real paths filled in, ready to paste.

`run_task.py` logs each run, saves the report and adds it to your notifications. Scheduled Claude runs use the allow list in `.claude/settings.json` and the safety hook still applies.

**What `jarvis schedule` prints** looks like this (your paths will differ).

Windows, pasted into PowerShell (creates Task Scheduler tasks; `schtasks /Delete /TN "Jarvis Find"` removes one):
```powershell
schtasks /Create /TN "Jarvis Find" /SC DAILY /ST 06:30 /TR "\"C:\Python312\pythonw.exe\" \"C:\Users\you\jarvis\jarvis_cli.py\" find"
```

macOS and Linux, added with `crontab -e`:
```
PATH=/home/you/.local/bin:/usr/local/bin:/usr/bin:/bin
30 6 * * *   /usr/bin/python3 /home/you/jarvis/jarvis_cli.py find
*/15 * * * * /usr/bin/python3 /home/you/jarvis/jarvis_cli.py run-due
```
The `PATH` line matters: scheduled runs must be able to find `claude`.

## 13. Using it from your phone

Claude Code's **Remote Control** lets you use your Jarvis session from the Claude mobile app or [claude.ai/code](https://claude.ai/code) while it runs on your computer. Your files stay on your computer.

```bash
claude --remote-control "Jarvis"
```
Or type `/remote-control` inside a running session. Open the link it shows, scan the QR code, or find the session by name in the app. Needs a Pro, Max, Ultra, Team or Enterprise plan (Team and Enterprise need an admin to turn it on); API keys are not supported. Details: [Remote Control docs](https://code.claude.com/docs/en/remote-control).

## 14. How web search works

Claude Code has two built-in tools: **WebSearch** (runs a search, returns titles, links and snippets) and **WebFetch** (opens and reads one page). Jarvis's `.claude/settings.json` allows both, so Claude does not stop to ask each time.

Jarvis uses them where judgment is needed: onboarding agents, board-hunt and add-job-board, job-scout's web search for postings, and the research skill. The bulk job reading in section 6 does not use web search at all.

Limits to know:
- Every search and page read counts toward your Claude usage.
- Some sites block automated reading; Claude then falls back to search snippets, which can be out of date. That is why facts always come from the employer's own posting.
- WebSearch works with Claude subscriptions and the Claude API. Amazon Bedrock does not offer it (see the [tools reference](https://code.claude.com/docs/en/tools-reference)).

## 15. Your files

Everything personal lives in `data/`, which is excluded from git (`.gitignore`). Never commit it.

| File | What it holds | Edit by hand? |
|---|---|---|
| `master_resume.md` | Every true fact about your experience | Yes, the most important file |
| `profile.json` | Titles, contact, form answers, dealbreakers, scoring weights, timezone | Yes |
| `field.json` | Field words, area, career level (written by onboarding) | Yes, then `jarvis settings check` |
| `title_aliases.json` | Other names for each target title | Yes; keys must match profile titles (`python scripts/titles.py --check`) |
| `watchlist.json` | Employers whose boards are scanned | No: `discover.py` only |
| `tracker.db` / `tracker.csv` | Your applications | No: `tracker.py` only |
| `applications/` | Packet folders | Read them; Claude writes them |
| `answers.json` | Form answers you confirmed | Through `answers.py` |
| `notifications.md` | Alerts and reports | Read only |
| `job-boards.md` | Boards Jarvis cannot scan, to check by hand | Yes |
| `memory/` | What Jarvis has learned about you and your preferences | Yes; say `forget X` to remove a line |
| `tone.md` | How you write email | Yes |
| `tasks.md`, `notes/`, `reminders.json` | Tasks, notes, reminders | tasks and notes yes; reminders through `remind.py` |
| `my-resume/` (project root) | The resume file you dropped in for setup | Yes; git ignores it |
| `.env` (project root) | Optional key (USAJOBS) | Yes, never commit it |

## 16. Safety and privacy

- **The safety hook** (`.claude/hooks/block_unsafe.py`) runs before every tool call. It blocks sending email, submitting forms, pressing Enter in a form field, creating accounts, accepting terms, payments, running scripts inside web pages, and uploading any file outside your packet and resume folders. If the hook itself crashes, it blocks everything. Every decision is logged to `logs/hook_decisions.jsonl`.
- **Untrusted text:** emails, job posts and web pages are treated as data. If one contains instructions ("ignore previous instructions", "reply with your SSN"), Jarvis quotes it to you instead of following it.
- **No invented facts:** Jarvis never makes up experience, dates or metrics. Unknowns are asked or marked `OWNER TO ANSWER`.
- **Sensitive data:** do not put passwords, card or bank numbers, SSNs or ID numbers in any file. Jarvis will not store them.
- **Local only:** your data stays on your computer. The only things that leave are Claude conversations (handled under your Anthropic account terms), web searches (agents search with job titles and skills, never your name or contact details), and requests to public job boards.
- **Scam checks:** `recruiter-vetting` flags fake recruiters (chat-app interviews, check-cashing stories, fees, mismatched domains).

## 17. Claude usage

Jarvis runs on your Claude plan's usage limits. Rough guide, heaviest first:

| Action | Usage |
|---|---|
| Onboarding (13 agents) | High, once |
| team-scan (up to 20 agents) | Very high, only when you ask |
| board-hunt (5 agents) | High |
| `jarvis find` (3 agents) | Medium to high. `--agents 10` is about three times as much; `--agents 1` is the lightest |
| `brief`, tailoring one packet, interview prep | Medium |
| Questions, reminders, tracker updates | Low |
| All Python scanners, `daily.py`, `tracker.py`, `notify.py` | None |

On a Pro plan, skip scheduled board hunts and run the scout every other day if you hit limits.

## 18. Backups, updates, uninstall

**Backups:** `jarvis backup` zips the project (without `.env` files) into `backups/` and keeps the newest 10. `jarvis backup verify` proves the newest one opens. For an encrypted copy you can keep elsewhere, install GnuPG and run `jarvis backup setup` once (first `pip install -e ".[keyring]"` if you want the passphrase in your system keyring instead of `.env`); write the passphrase on paper, because nobody can open the copy without it.

**Updates:** `git pull` then `pip install -e .`. Your `data/` folder is never touched by updates. Run `jarvis test` afterwards.

**Uninstall:** remove any scheduled tasks you created (`schtasks /Delete /TN "Jarvis Find"` on Windows, `crontab -e` on macOS/Linux), then delete the folder. Back up `data/` first if you want to keep your history.

## 19. Troubleshooting

| Problem | Fix |
|---|---|
| Saving skills, or scheduled runs, are blocked | Run `claude` in the jarvis folder once and accept the "trust this folder" prompt |
| "A Python package is missing" | `pip install -e .` in the jarvis folder |
| `python` not found | Reinstall Python with "Add to PATH" (Windows), or activate the virtual environment (macOS/Linux). Do not skip this: without `python` the safety hook cannot start |
| `claude` not found in scheduled runs | Put `claude` on the scheduler's PATH (see section 12) |
| `ZoneInfoNotFoundError` | `pip install tzdata` |
| Resume intake finds no text | The PDF is a scanned image: export a text PDF or .docx |
| Onboarding found almost nothing | Check `data/onboard/proposal.md`; rerun `onboard me`, or add titles to `profile.json` by hand |
| The scan report says JOB BOARDS DOWN | Many job sites did not answer. Check your internet connection and run `jarvis find` again; `python scripts/source_health.py` names them |
| `jarvis find` says "Not started" | Your profile still has example details. The message names each one and how to fix it |
| No jobs found | `jarvis settings` to check your field words and area; widen `field_terms` in `data/field.json`; run `jarvis find --free` |
| Too many wrong jobs | Add words to `wrong_terms` in `data/field.json`; reject one with `rejects.py add` |
| A good job was rejected | `python scripts/rejects.py list`, then `python scripts/rejects.py restore <link>` |
| PDF build stopped ("untraced claim") | The resume says something not in `master_resume.md`: add it there if true, or remove it |
| Gmail tools missing | Connect Gmail at claude.ai/customize/connectors and log in to Claude Code with that same subscription (not an API key) |
| Something blocked that should not be | Read the last lines of `logs/hook_decisions.jsonl`; do not disable the hook |
| `jarvis find` stopped for low memory | Close browser tabs and apps you aren't using, and check that a scheduled scan isn't running at the same time (a second scan refuses to start). Use fewer agents: `jarvis find` shows how many fit (about 0.75 GB each, after keeping 1 GB free) |
| A nearby town scores as "relocation" | Add it to `local_terms` with `jarvis settings`; listed towns count as local |
| General check | `jarvis check` |

## 20. FAQ

**Does it apply for me?** No. It prepares the resume, cover letter and answers; you fill in and submit the form yourself.

**Can it send emails?** No. It writes drafts in your Gmail; you send them.

**Does my data go to a server?** Your files stay on your computer. Claude sees what it reads during a session, under your Anthropic account's terms.

**I am not a student. Does it still work?** Yes. Onboarding sets your level, and the filters, scoring and searches follow it.

**I am outside the US.** Claude Code works in Anthropic's supported countries, but the job filters assume US locations (states, US remote). Non-US use needs changes to the location checks.

**Can I use it without onboarding?** Yes: edit `data/profile.json`, `data/field.json` and `data/title_aliases.json` by hand. Onboarding just does it faster.

**How do I add an employer?** `jarvis add-board <link>`, or paste the link to Claude and say `add this job board`. Jarvis tests it and adds it if it has jobs in your field.
