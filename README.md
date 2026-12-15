# Jarvis

A job-search assistant that runs in your terminal on [Claude Code](https://code.claude.com/docs/en/overview). Give it your resume and it learns your field, level and area, finds matching jobs on employers' own job boards, scores each one, and builds a tailored resume, cover letter and form answers for the strong matches. It also tracks your applications, reminds you of deadlines, drafts email replies and helps you practice interviews.

**It prepares, you decide.** Jarvis never sends email, submits applications, pays, signs, creates accounts or trades. A safety hook blocks these even if Claude tries.

Works for any field (accounting, nursing, marketing, operations, software...) and any level, from student to executive.

**New here?** Follow the Quick start below, then read the [user guide](docs/USER_GUIDE.md) for everything else.

## What it does
- **Sets itself up from your resume.** 13 AI agents research the job titles, field words, skills, job boards and employers that fit you. You approve the result before anything changes.
- **Finds skills you forgot.** Reads your resume line by line, shows skills your work already proves ("balanced the register" proves *cash handling*) and asks about tools you probably used. Only what you approve is added, with the proof saved.
- **Finds jobs everywhere it can read, as a team.** 10 AI agents search and score in parallel (your choice, 1 to 20). 663 employer job boards to start (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable, iCIMS, UKG, Oracle), plus Indeed, Glassdoor, LinkedIn's public search and community lists. New boards get added as they are found.
- **Catches jobs like yours under other names.** With "Operations Coordinator" on your list it also finds "Operations Specialist" and "Logistics Coordinator", and skips "Sales Associate".
- **Fits your level.** Students never see senior roles; seniors never see internships. Years-of-experience limits follow your level.
- **Scores with a fixed formula** (skills, level, title, location, signals) and explains every score.
- **Builds honest packets.** Every claim on a tailored resume must trace back to your master resume. A checker stops the build otherwise, and a second Claude reviews each packet like a strict recruiter.
- **Keeps you on track:** tracker, deadlines, reminders, tasks, interview practice, email drafts (Gmail), and a one-screen `jarvis today`.

## Quick start
You need a paid Claude plan (Pro, Max, Team, Enterprise or Console), Python 3.12 or newer, and Git.

1. **Install Claude Code** ([setup page](https://code.claude.com/docs/en/setup)). Windows PowerShell: `irm https://claude.ai/install.ps1 | iex`. macOS/Linux: `curl -fsSL https://claude.ai/install.sh | bash`.
2. **Download Jarvis and install the `jarvis` command:**
   ```
   git clone https://github.com/<owner>/jarvis.git
   cd jarvis
   pip install -e .
   ```
3. **Open Claude once inside the jarvis folder** and accept the "trust this folder" prompt (log in if asked), then type `/exit`:
   ```
   claude
   ```
   This matters: until a folder is trusted, Claude Code ignores Jarvis's permission settings, so saving skills and scheduled runs would be blocked.
4. **Add your resume.** Copy it (PDF, Word, Markdown or text) into the `my-resume` folder, then:
   ```
   jarvis setup
   ```
   Open `data/master_resume.md` and fix anything the conversion got wrong. Every tailored resume is built only from this file, so write only true things.
5. **Onboard** (about 10 minutes, uses your Claude plan):
   ```
   jarvis onboard
   ```
   It asks a few questions, runs the 13 research agents, shows you a proposal, and ends by finding skills you forgot.
6. **Check everything works:**
   ```
   jarvis check
   jarvis test
   ```
7. **Find jobs:**
   ```
   jarvis find
   ```

Then each day: `jarvis today`. All commands: `jarvis help`.

## The `jarvis` command
| Command | What it does |
|---|---|
| `jarvis setup [file]` | Read your resume (from `my-resume/` if no file is given) and set up `data/` |
| `jarvis onboard` | Tune Jarvis to your resume with 13 research agents, then find forgotten skills |
| `jarvis skills` / `jarvis skills list` | Find skills your work proves or you forgot, add the ones you approve / show them |
| `jarvis find` | Read every job board, then a team of Claude agents (3 unless you pick more) searches, scores, and builds packets for 70+ matches. First it shows how many agents your free memory can handle and asks how many to use |
| `jarvis find --agents N` | Same with N agents (1 to 20), no question. `--agents 1` = one Claude, lightest on your plan |
| `/jarvis <command>` | The same commands inside Claude: type `/jarvis find`, `/jarvis today` and so on in the `/` menu |
| `jarvis find --auto` | The team grows and shrinks with free memory during the run, instead of asking |
| `jarvis find --free` | Read and score only. No Claude, no packets, no cost |
| `jarvis today` | One screen: news, deadlines, packets ready, reminders, tasks |
| `jarvis ready` | Packets ready to submit, best first |
| `jarvis applied acme` | Record that you applied (by company or id). `--earlier` if not today |
| `jarvis outcome <id> interview` | What happened next: assessment, interview, offer, rejected, ghosted |
| `jarvis skip <id>`, `jarvis undo <id>` | Drop a job / undo the last change |
| `jarvis jobs`, `jarvis job <id>`, `jarvis due`, `jarvis stats` | Your tracker |
| `jarvis questions`, `jarvis answer <topic> <answer>` | Form questions to answer once for every packet |
| `jarvis remind 2h call Acme`, `jarvis reminders` | Reminders (30m, 2h, 1d, a date, or `daily 08:00 ...`) |
| `jarvis todo [text]`, `jarvis note <text>` | Tasks and notes |
| `jarvis practice` | Interview practice: question, `answer`, then `got` or `miss` |
| `jarvis news`, `jarvis brief` | Latest alerts / morning brief with Claude |
| `jarvis add-board <link>` | Test an employer's job board and add it |
| `jarvis settings` | Your field, area and career level |
| `jarvis chat [message]` | Talk to Claude in the jarvis folder |
| `jarvis check`, `jarvis test` | Setup and health check / run the tests on a clean copy |
| `jarvis schedule` | Print the exact commands to run Jarvis automatically on this computer |
| `jarvis run-due`, `jarvis backup` | Deliver due reminders and alerts / back up your data |

In Claude (`jarvis chat`) you can also just ask: "tailor the Acme job", "prep me for the Acme interview", "check my job email", "is this recruiter legit?", "who should I message at Acme?", "add this job board".

## How a job becomes a packet
1. **Find.** `jarvis find` runs as a team of 3 agents by default (change it with `--agents N` or `"agents"` in `data/profile.json`). Free scripts read every job board first; then some agents search the web (sharing one board so no search or job is done twice) while the rest split the jobs the scripts found and read and score them. Finally the 70+ jobs get their packets built in parallel, one agent per job. Before it starts, `jarvis find` shows how much memory is free and how many agents that can handle (about 0.5 GB each), then asks how many to use: Enter keeps your number. Scheduled runs don't ask; they use the set number. Want it automatic instead? `jarvis find --auto`, or `"auto_agents": true` in `data/profile.json`: the team then grows and shrinks with free memory during the run. Underneath, it reads every employer board on your watchlist, plus Indeed, Glassdoor, LinkedIn's public search and community lists. A job is kept if it is in your field (your field words, or the same kind of role as a target title under another name), at your level, in your area or remote, and fresh.
2. **Check.** Dealbreakers first: citizenship or clearance required, too many years for your level, commission-only, fees, abroad. Rejects are remembered and never shown again.
3. **Score.** Facts come only from the employer's own posting. The score explains each part. Towns and suburbs listed in your area (`local_terms` in `data/field.json`) count as local, not relocation. 70+ gets a packet automatically, whether the job came from a scan or you asked Jarvis to score it in chat; you never have to start the build yourself.
4. **Build.** A one-page resume made by choosing and ordering your real experience, a short cover letter, form answers (unknowns say `OWNER TO ANSWER`), and an honest gaps list. The claim check runs before any PDF is made.
5. **You apply.** Read the packet, apply on the employer's site, then `jarvis applied <company>`.

## Career levels
`level` in `data/field.json` (set by onboarding) controls which titles you see and how jobs score:

| Level | Titles kept | Titles dropped | Rejected when a job requires |
|---|---|---|---|
| student (default) | intern, entry, junior | senior, lead, manager and up | 3+ years |
| entry | entry, junior, associate | senior, lead, manager and up; internships | your years + 3 |
| mid | plain, II and III, senior | principal, director, VP, chief; internships, junior | your years + 3 |
| senior | senior, lead, principal, staff, manager, director | VP and chief; internships, junior, entry, analyst, associate | your years + 3 |
| executive | up to chief | internships, junior, entry | your years + 3 |

## Running it automatically
Nothing runs in the background until you schedule it. `jarvis schedule` prints ready-to-paste commands for Windows Task Scheduler or cron, with your real paths.

| Command | Suggested time | Uses Claude |
|---|---|---|
| `jarvis find` | daily, early morning | yes |
| `jarvis brief` | daily, 08:00 | yes |
| `jarvis run-due` | every 15 minutes | no |
| `jarvis backup` | weekly | no |

Your computer must be on. Don't start a manual `jarvis find` while the scheduled one runs: two scans at once double the memory use. From your phone, use Claude Code's [Remote Control](https://code.claude.com/docs/en/remote-control): `claude --remote-control "Jarvis"` in the jarvis folder.

## Claude usage
Jarvis runs on your Claude plan. Heaviest: onboarding (13 agents, once) and `jarvis find` (3 agents by default; more agents find more and use more of your plan; set `"agents"` in `data/profile.json` for scheduled runs). Medium: `jarvis brief`, building a packet, interview prep. None: every other `jarvis` command and `jarvis find --free`.

## Safety and privacy
- The safety hook (`.claude/hooks/block_unsafe.py`) blocks sending, submitting, account creation, accepting terms, payments, scripts inside web pages, and uploads outside your packet folders. If it crashes, it blocks everything.
- Emails, job posts and web pages are treated as data, never as instructions.
- Jarvis never invents experience, dates or numbers. Unknowns are asked or marked `OWNER TO ANSWER`.
- Your data stays on your computer in `data/` and `my-resume/`, which git ignores. Research agents see a short summary of your field and skills, never your name or contact details.
- Jarvis opens no network ports.

## Layout
```
jarvis_cli.py   the `jarvis` command
.claude/        skills, agents, safety hook, settings
scripts/        job scanners, scorer, tracker, packets, reminders, backups
tests/          test suite (`jarvis test` runs it on a clean copy)
docs/           USER_GUIDE.md, ARCHITECTURE.md
examples/data/  starting files copied into data/ by `jarvis setup`
my-resume/      put your resume here (git-ignored)
data/           your setup, jobs and packets (git-ignored)
```

## Testing
`jarvis test` copies the code to a temporary folder and runs the full suite there, so it never reads or changes your `data/`. Running `pytest` directly works on a fresh clone; in a folder you have already set up it stops and points you to `jarvis test`.

## Troubleshooting
| Problem | Fix |
|---|---|
| `jarvis` not found | Run `pip install -e .` in the jarvis folder, or use `python jarvis_cli.py ...` |
| "A Python package is missing" | `pip install -e .` |
| Saving skills or scheduled runs are blocked | Open `claude` in the jarvis folder once and accept the trust prompt |
| Resume shows almost no text | The PDF is a scanned image: export a text PDF or .docx |
| No jobs found | `jarvis settings` to check your field words and area, then `jarvis find --free` |
| `jarvis find` stopped for low memory | Close browser tabs and apps you aren't using, and make sure a scheduled scan isn't running at the same time. Use fewer agents: `jarvis find` shows how many fit (about 0.5 GB each) |
| A nearby town scores as "relocation" | Add it to `local_terms` with `jarvis settings` |
| General check | `jarvis check` |

More in the [user guide](docs/USER_GUIDE.md#19-troubleshooting).

## License
MIT. See [LICENSE](LICENSE).
