#!/usr/bin/env python3
"""The `jarvis` command: one entry point for everything, so nobody has to remember script names.

Install once, from the jarvis folder:   pip install -e .
Then run from anywhere:                 jarvis help
Without installing:                     python jarvis_cli.py help
"""
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"

GROUPS = [
    ("Get started", [
        ("setup [resume file] [--force]", "Read your resume (from my-resume/ if no file is given) and set up data/"),
        ("onboard", "Open Claude and tune Jarvis to your resume with 13 research agents"),
        ("skills [list]", "Find skills your work proves (or you forgot) and add the ones you approve"),
        ("check", "Check the setup and Jarvis's health"),
        ("settings [check]", "Show (or validate) your field, area and career level"),
    ]),
    ("Talk to Jarvis", [
        ("chat [message]", "Open Claude in the jarvis folder, optionally with a first message"),
    ]),
    ("Find jobs", [
        ("find [--free] [--agents N] [--auto] [--check]", "Find jobs with a team of agents (3 unless you pick), score them, build "
                                       "packets for 70+ (uses Claude). Shows how many agents your free memory can handle and "
                                       "asks. --agents N: team size (1 = one Claude). --auto: team grows and shrinks with "
                                       "free memory. --check: only show what memory can handle. --free: score only, no Claude"),
        ("add-board <url> [company]", "Test an employer's job board and add it if it has jobs that fit"),
    ]),
    ("Your applications", [
        ("today", "One screen: news, deadlines, packets ready, reminders, tasks"),
        ("ready", "Packets ready to submit, best first"),
        ("jobs [status]", "Every job in the tracker, or one status (applied, interview...)"),
        ("job <id>", "Everything about one job"),
        ("due [days]", "Deadlines, interviews and follow-ups coming up (default 7 days)"),
        ("applied <id or company> [--earlier]", "You sent it: record it (--earlier: not today)"),
        ("skip <id or company>", "Drop a job you will not apply to"),
        ("outcome <id> <assessment|interview|offer|rejected|ghosted>", "What happened after you applied"),
        ("undo <id>", "Undo the last applied, skip or outcome for a job"),
        ("questions", "Form questions Jarvis needs you to answer once"),
        ("answer <topic> <your answer>", "Save an answer for every packet (see `jarvis questions`)"),
        ("stats", "Response rates by source, score band and job type"),
    ]),
    ("Everyday", [
        ("news", "Latest alerts, reminders and scan reports"),
        ("brief", "Morning brief with Claude: email, follow-ups, today's plan"),
        ("remind <when> <text>", "when: 30m, 2h, 1d, 2026-12-20T15:00, or daily|weekdays|weekly 08:00"),
        ("reminders", "List reminders"),
        ("todo [text]", "Add a task (end with: due 2026-12-20), or list open tasks"),
        ("note <text>", "Save a note"),
        ("practice [answer|got|miss]", "Interview practice: a question, then its model answer, then grade yourself"),
    ]),
    ("Upkeep", [
        ("run-due", "Deliver due reminders and daily alerts (schedule this every 15 minutes)"),
        ("schedule", "Show the exact commands to run Jarvis automatically on this computer"),
        ("backup [verify|setup]", "Back up your data (verify: test the newest backup)"),
        ("test", "Run Jarvis's own tests"),
    ]),
]


def out(text):
    print(text, flush=True)


def script(name, *args):
    """Run scripts/<name>.py from the jarvis folder. -> exit code."""
    return subprocess.call([sys.executable, str(SCRIPTS / f"{name}.py"), *map(str, args)], cwd=ROOT)


def lib(name):
    """Import a module from scripts/."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return __import__(name)


def claude(prompt=None):
    exe = shutil.which("claude")
    if not exe:
        out("Claude Code is not installed or not on PATH. Install it: https://code.claude.com/docs/en/setup")
        return 1
    return subprocess.call([exe] + ([prompt] if prompt else []), cwd=ROOT)


def need_data():
    if not (ROOT / "data" / "profile.json").exists():
        out("Jarvis is not set up yet. Put your resume in the my-resume folder and run: jarvis setup")
        return False
    return True


def usage(cmd=None):
    if cmd:
        for _, rows in GROUPS:
            for sig, what in rows:
                if sig.split()[0] == cmd:
                    out(f"jarvis {sig}\n  {what}")
                    return 0
        out(f"No command '{cmd}'. Run: jarvis help")
        return 2
    out("Jarvis: your job-search assistant. Usage: jarvis <command>\n")
    for title, rows in GROUPS:
        out(title)
        for sig, what in rows:
            out(f"  {sig:<34} {what}")
        out("")
    out("New here? Put your resume in my-resume/, then: jarvis setup, then: jarvis onboard")
    return 0


# ---------- commands ----------
def c_setup(a):
    return script("resume_intake", *a)


def c_onboard(a):
    if not need_data():
        return 1
    return claude("onboard me")


def c_skills(a):
    if a[:1] == ["list"]:
        return script("master_skills", "list")
    return claude("Use the skill-finder skill on my resume.") if need_data() else 1


def c_check(a):
    code = script("preflight")
    out("")
    return script("health") or code


def c_settings(a):
    return script("field", *a[:1])


def c_chat(a):
    return claude(" ".join(a) or None)


def c_find(a):
    """One command for finding jobs. The full run (run_task.py scout) already starts with the free board scan."""
    if not need_data():
        return 1
    if "--free" in a:
        return script("deep_scan", *[x for x in a if x == "--workday"])
    if "--workday" in a:
        out("--workday only applies with --free. The full run already reads the Workday boards.")
    if "--agents" in a:
        i = a.index("--agents")
        n = a[i + 1] if i + 1 < len(a) else ""
        if not n.isdigit() or not 1 <= int(n) <= 20:
            out("--agents takes a number from 1 to 20. Example: jarvis find --agents 5")
            return 2
        os.environ["JARVIS_AGENTS"] = n
    if "--auto" in a:
        os.environ["JARVIS_AUTO_AGENTS"] = "1"
    rt = lib("run_task")
    if "--check" in a:  # what memory can handle, nothing runs (used by /jarvis find inside Claude)
        out(rt.memory_advice(rt.agents()))
        return 0
    if rt.auto_agents():
        out(f"Memory auto mode: up to {rt.agents()} agents, more or fewer as free memory changes.")
    else:
        pick = ask_agents(rt)
        if pick is None:
            return 2
        os.environ["JARVIS_AGENTS"] = str(pick)
    return script("run_task", "scout")


def ask_agents(rt, ask=input, tty=None):
    """Show what free memory can handle and let the user keep the team size or change it. With no one at the
    keyboard (a scheduled run), keep the set number. -> agents to use, or None when the user cancels."""
    n = rt.agents()
    out(rt.memory_advice(n))
    if not (sys.stdin.isatty() if tty is None else tty) or "JARVIS_AGENTS" in os.environ:
        return n
    while True:
        try:
            got = ask(f"How many agents? Enter keeps {n}, a number 1-20 changes it, q cancels: ").strip().lower()
        except EOFError:
            return n
        if got == "":
            return n
        if got in ("q", "quit"):
            out("Cancelled. Nothing ran.")
            return None
        if got.isdigit() and 1 <= int(got) <= 20:
            return int(got)
        out("Type a number from 1 to 20, press Enter, or q.")


def c_brief(a):
    return script("run_task", "brief") if need_data() else 1


def c_add_board(a):
    if not a:
        out("Usage: jarvis add-board <job board link> [company name]")
        return 2
    url, company = a[0], " ".join(x for x in a[1:] if not x.startswith("--"))
    d = lib("discover")
    e = d.parse(url)
    if not e:
        out("Jarvis can't scan that link. If it is a careers page, open a job and use the link behind its Apply "
            "button (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable, iCIMS, UKG or Oracle). "
            "Otherwise save it in data/job-boards.md to check by hand.")
        return 1
    f = ROOT / "data" / "new-boards.txt"
    f.parent.mkdir(exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(f"{company or e.get('slug') or e.get('tenant') or 'Employer'} | {url}\n")
    return script("discover", "--file", f)


def c_today(a):
    if not need_data():
        return 1
    notify, quick, remind = lib("notify"), lib("quick"), lib("remind")
    out(f"Jarvis, {date.today():%A %Y-%m-%d}\n")
    news = notify.latest(3)
    out("News:" if news else "News: nothing new.")
    for stamp, text in news:
        first = text.splitlines()[0] if text else ""
        out(f"  [{stamp}] {first[:110]}")
    out("\nComing up:\n" + "\n".join("  " + ln for ln in quick.due().splitlines()))
    out("\n" + quick.prepared(limit=5)[0])
    rows = remind.upcoming()[:5]
    out("\nReminders: " + ("none" if not rows else "\n" + "\n".join("  " + remind.line(it) for it in rows)))
    out("\n" + quick.todo(""))
    out("\nMore: jarvis news, jarvis due 14, jarvis ready, jarvis questions")
    return 0


def c_ready(a):
    return out(lib("quick").prepared(limit=20)[0]) or 0 if need_data() else 1


def c_jobs(a):
    return script("tracker", "list", *a[:1]) if need_data() else 1


def c_job(a):
    if not a:
        out("Usage: jarvis job <id>   (ids: jarvis jobs)")
        return 2
    return script("tracker", "show", a[0])


def c_due(a):
    return script("tracker", "due", *(a[:1] or ["7"])) if need_data() else 1


def _mark(a, status):
    if not a:
        out(f"Usage: jarvis {'applied' if status == 'applied' else 'skip'} <id or company>")
        return 2
    words = [x for x in a if x != "--earlier"]
    msg, _ = lib("quick").mark(" ".join(words), status, sent_today="--earlier" not in a)
    out(msg)
    return 0


def c_applied(a):
    return _mark(a, "applied")


def c_skip(a):
    return _mark(a, "skipped")


def c_outcome(a):
    if len(a) < 2:
        out("Usage: jarvis outcome <id> <assessment|interview|offer|rejected|ghosted>")
        return 2
    msg, _ = lib("quick").outcome(a[0], a[1].lower())
    out(msg)
    return 0


def c_undo(a):
    if not a:
        out("Usage: jarvis undo <id>")
        return 2
    out(lib("quick").undo(a[0]))
    return 0


def c_questions(a):
    return script("answers", "open")


def c_answer(a):
    if len(a) < 2:
        out("Usage: jarvis answer <topic> <your answer>.   Topics: jarvis answer topics")
        return script("answers", "topics") if a[:1] == ["topics"] else 2
    return script("answers", "add", a[0], " ".join(a[1:]))


def c_stats(a):
    return script("funnel")


def c_news(a):
    return script("notify", "--show")


def c_remind(a):
    quick, remind = lib("quick"), lib("remind")
    try:
        when, text, repeat = quick.parse_remind(a)
    except ValueError as e:
        out(str(e))
        return 2
    it = remind.add(when, text, repeat)
    out(f"Reminder set: {remind.line(it)}")
    return 0


def c_reminders(a):
    out(lib("quick").reminders()[0])
    return 0


def c_todo(a):
    out(lib("quick").todo(" ".join(a)))
    return 0


def c_note(a):
    out(lib("quick").note(" ".join(a)))
    return 0


def c_practice(a):
    drill = lib("drill")
    sub = (a[:1] or [""])[0].lower()
    if sub in ("got", "miss"):
        out(drill.grade("ok" if sub == "got" else "miss"))
    elif sub == "answer":
        out(drill.answer())
    else:
        out(drill.next_question())
    return 0


def c_run_due(a):
    return script("daily", "run")


def c_schedule(a):
    py = sys.executable
    cli = ROOT / "jarvis_cli.py"
    if os.name == "nt":
        pyw = Path(py).with_name("pythonw.exe")
        py = str(pyw) if pyw.exists() else py
        out("Run these in PowerShell (they create Windows scheduled tasks; remove one with: schtasks /Delete /TN \"<name>\"):\n")
        for name, when, cmd in (("Jarvis Find", "/SC DAILY /ST 06:30", "find"), ("Jarvis Brief", "/SC DAILY /ST 08:00", "brief"),
                                ("Jarvis Due", "/SC MINUTE /MO 15", "run-due"), ("Jarvis Backup", "/SC WEEKLY /D SUN /ST 17:00", "backup")):
            out(f'schtasks /Create /TN "{name}" {when} /TR "\\"{py}\\" \\"{cli}\\" {cmd}"\n')
    else:
        claude_dir = Path(shutil.which("claude") or "/usr/local/bin/claude").parent
        out("Run `crontab -e` and add these lines:\n")
        out(f"PATH={claude_dir}:/usr/local/bin:/usr/bin:/bin")
        out(f"30 6 * * *   {py} {cli} find")
        out(f"0 8 * * *    {py} {cli} brief")
        out(f"*/15 * * * * {py} {cli} run-due")
        out(f"0 17 * * 0   {py} {cli} backup")
    out("\nfind and brief use your Claude plan. run-due and backup do not.")
    return 0


def c_backup(a):
    if a:
        return script("backup", a[0])
    return script("backup", "weekly") or script("tidy")


# Never copied into the test copy: your data and anything big or private.
TEST_SKIP = {"data", "my-resume", ".venv", "venv", ".git", "backups", "logs", "__pycache__", ".pytest_cache",
             ".playwright-mcp", "node_modules", ".env", "build"}


def c_test(a):
    """Run Jarvis's tests on a clean temporary copy of the code, so they never read or change your data/."""
    try:
        import pytest  # noqa: F401
    except ImportError:
        out("pytest is not installed in this Python. Run: pip install -e .   (from the jarvis folder)")
        return 1
    import tempfile
    with tempfile.TemporaryDirectory(prefix="jarvis-test-") as tmp:
        copy = Path(tmp) / "jarvis"
        def skip(d, names):  # only the top-level data/ and my-resume/ are yours; examples/data is the sample
            top = Path(d).resolve() == ROOT
            return [n for n in names if n.endswith(".egg-info") or n in TEST_SKIP - {"data", "my-resume"}
                    or (top and n in ("data", "my-resume"))]
        shutil.copytree(ROOT, copy, ignore=skip)
        out("Testing a clean copy of the code (your data/ is not used or touched)...")
        return subprocess.call([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *a], cwd=copy)


def c_help(a):
    return usage(a[0] if a else None)


COMMANDS = {k[2:].replace("_", "-"): v for k, v in globals().items() if k.startswith("c_")}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not argv or argv[0] in ("-h", "--help"):
        return usage()
    cmd, rest = argv[0].lower(), argv[1:]
    if cmd not in COMMANDS:
        out(f"No command '{cmd}'. Run: jarvis help")
        return 2
    try:
        return COMMANDS[cmd](rest) or 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
