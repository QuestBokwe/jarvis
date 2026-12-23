---
name: jarvis
description: Runs a jarvis command from inside Claude, the same as typing it in a terminal. Use when the user types /jarvis <command> or says "jarvis find", "jarvis today", "jarvis ready" and so on. Commands - find, today, ready, jobs, search, job, due, applied, skip, outcome, undo, questions, answer, stats, news, brief, remind, reminders, todo, note, practice, setup, onboard, skills, check, settings, add-board, schedule, backup, test, help.
argument-hint: <command> [options], e.g. find, today, ready, applied <company>
---

# /jarvis $ARGUMENTS

Run the command from the jarvis folder with `python jarvis_cli.py $ARGUMENTS` (works with or without `pip install -e .`). With no command, run `python jarvis_cli.py help` and show the list. Show the output as it is, then offer one next step.

These commands need care inside Claude:
- **find** (with no `--agents`, `--free` or `--check`): first run `python jarvis_cli.py find --check` and show the user its lines (free memory, how many agents it can handle, the team set now). Ask how many agents to use, with the set number as the default and the memory suggestion as the other choice. Then give them `jarvis find --agents <N>` to run in their own terminal window. Say why: the scan takes one to a few hours, and Claude Code stops its own background commands when the computer runs low on memory (2026-12-19: a scan was stopped after 51 minutes). Run it in the background here only if the user asks for that. If it gets stopped, run the same command again the same day: it skips the company boards it already read. Never pick the number for the user. `find --auto` skips the question.
- **onboard**: you are already in Claude: use the onboard skill here instead of running the command.
- **skills** (without `list`): use the skill-finder skill here.
- **chat**: you are already in the chat; just answer the message.
- **brief**: use the brief skill here.
- **applied, skip, outcome, undo**: these change the tracker. Run them as asked; they only record what the user did.
- **setup --force**: overwrites the resume in data/, and the whole profile when the resume is someone else's: confirm with the user first.

Never add options the user did not ask for. If a command fails, show the error and the fix it prints.
