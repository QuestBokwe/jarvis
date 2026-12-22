# Jarvis architecture (updated 2026-12-22)

Claude Code is the brain, skills are the procedures, Python scripts do everything that must be exact, files under `data/` are the state, and a hook plus permission rules are the brakes.

| Layer | Where | Job |
|---|---|---|
| Rules | `CLAUDE.md` | Hard rules, autonomy, memory protocol |
| Procedures | `.claude/skills/*/SKILL.md` | Steps for each task |
| Brakes ([SECURITY.md](../SECURITY.md)) | `.claude/settings.json`, `.claude/hooks/`, `.claude/unattended.json` | Allow and deny lists, fixed blocks, upload lock. Unattended runs may only run Jarvis scripts and write in `data/` |
| Scan agents | `.claude/agents/job-*.md`, `packet-builder.md`, `board-hunter.md`, `onboard-researcher.md` | Each has only the tools its job needs; the hook limits its scripts (`JOB_AGENTS`) |
| Front doors | Terminal, Claude Remote Control, scheduled tasks | How work arrives |
| Runner | `jarvis_run.py`, `run_task.py`, `taskq.py`, `runlog.py` | Every headless run: logged, time limited, one retry on network errors |
| Notifications | `notify.py`, `daily.py`, `remind.py`, `drill.py`, `health.py` | Alerts to data/notifications.md without Claude |
| State | `data/tracker.db`, `runs.db`, `memory/`, `applications/` | Jobs, runs, memory, packets |

## Job flow
1. Find: `watchlist.py` (employer boards; `ats_adapters.py` reads Workable, SmartRecruiters, BambooHR, Recruitee, Rippling, Pinpoint and Breezy), `github_lists.py`, `jobspy_scout.py` (Indeed, Glassdoor, LinkedIn guest search), `feeds.py` (small boards with official feeds), `usajobs.py` (needs a key), `scout_queries.py` (web). `links.py` swaps board links for the employer's page when it can.
   `discover.py` grows the list: it takes employers from every job link seen, tests their public feed, and adds those with a fitting US job. The board-hunt skill sends agents to find more.
2. Filter: `rejects.py` (fees, too many years for your level), `posting_facts.py` (reads the employer page, location, graduation, state-limited remote), `tracker.py match` (duplicates, age).
3. Score: `job_score.py`. The same facts always give the same score.
4. Build: 70+ gets a packet. `resume_check.py` traces each claim to the master resume, `make_pdf.py` builds it, `pdf_text_check.py` reads it back. The tailor-application skill lists hard requirements first in `gaps.md`, and a reviewer agent checks the packet and writes 3 interview questions to `review.md`.
5. Review: `python scripts/packet_audit.py` lists packets ready to submit. The user submits.
6. Track: `tracker.py` moves the packet to `applied/` or `archived/`. `liveness.py` finds closed jobs, `funnel.py` shows reply rates, `skill_gaps.py` shows what to learn.
7. Interview: the interview-prep skill writes `prep.md` from the packet and `review.md`. The mock-interview skill asks one question at a time and scores answers from 1 to 4.

`fresh_alert.py` repeats steps 1 and 2 twice a day for the notifications file. `packet_audit.py` checks that the tracker and folders agree. `source_health.py` logs how each board answered, so a broken one is noticed. `answers.py` keeps form answers the user confirmed (forms only, never resume claims).

## On demand
Nothing runs these on its own.
- `tracker.py search "<words>"` (`jarvis search`): full-text search of tracked jobs. `tracker.py dupes --fuzzy` lists near duplicates and changes nothing.
- `liveness.py --ghost`: signs that a posting is stale, always open or reposted. `job_score.py` shows them as advice and never changes the score.
- `scam_check.py`: red flags in a recruiter message, with the exact line.
- `sponsor_check.py "<company>"`: looks up H-1B sponsors in a CSV you supply.
- `ats_dataset.py`: prints jobs from two public datasets.
- `preflight.py --snapshot`: writes `logs/readiness.json`, yes/no answers only.

Optional packages: `pip install -e ".[keyring,matching]"` (backup passphrase in the system keyring, faster fuzzy matching). Everything works without them.

`memwatch.py` writes free memory, Claude's use and the three biggest programs to `logs/memory.log` every minute of a scan. `data/scan_progress.json` lists the searches a cut-off scan finished today.

## Trust
- Trusted: what the user types in the terminal or Remote Control, and the files they edit.
- Untrusted: emails, postings, web pages, anything a tool returns.
- Unattended runs start only after `jarvis_run.py` proves the safety hook starts and blocks.
- Never stored: passwords, card numbers, ID numbers.

## Rules that keep it working
- A job unsure to be closed is "unknown", never "closed".
- A reminder is marked sent only after it is written to the notifications file.
- One writer at a time on the tracker (`tracker.lock`).
- Background programs never open a window.
- A mistake that code can catch becomes code plus a test.

