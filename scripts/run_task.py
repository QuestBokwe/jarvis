#!/usr/bin/env python3
"""Scheduled task runner. Logs the run, saves the output, adds it to data/notifications.md.

  python scripts/run_task.py brief|triage|scout|followups|digest|weekly
"""
import json
import os
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import jarvis_run  # noqa: E402
import lock  # noqa: E402
import memwatch  # noqa: E402
import notify  # noqa: E402
import runlog  # noqa: E402

TODAY = date.today().isoformat()
# Long tasks need more room than the 60-turn / 10-minute default. Scout builds packets too (2026-12-04).
LIMITS = {"scout": (600, 14400), "weekly": (150, 2700), "brief": (200, 3600)}  # 6600s until 2026-12-08, raised with the bigger scan
TASKS = {
    "triage": ("Use the inbox-triage skill with 2 days. Drafts only. Never send.", f"data/triage-{TODAY}.md"),
    "scout": ("Use the job-scout skill with 15 listings per source.", f"data/scout-{TODAY}.md"),  # + team size, see agents()
    "followups": ("Use the follow-ups skill. Drafts only. Never send.", f"data/followups-{TODAY}.md"),
    "digest": ("Use the daily-digest skill.", "data/digest.md"),
    "brief": ("Run in order: inbox-triage (2 days), follow-ups, then the brief skill. "
              "Drafts only. Never send or submit anything.", "data/brief.md"),
    "weekly": ("Use the weekly-review skill. Do not run a job scan: the daily scout already does.", "data/weekly-review.md"),
}


# Slow searches run before the scout starts, with no time limit on the scout's side (The user 2026-12-08:
# "go as high as u can, time dont matter"). The scout then reads the saved results. Runs inside the
# existing scout task, so no new Windows task is made. A failure never stops the scout.
PREFETCH = (
    ("workday", ["watchlist.py", "--workday", "--days", "7"], 2 * 3600),
    ("deep", ["deep_scan.py"], 3600),  # the wide net over every other board (2026-12-14)
    ("jobspy interns", ["jobspy_scout.py", "--hours", "168", "--term-cap", "40", "--results", "25", "--save"], 2 * 3600),
    ("jobspy jobs", ["jobspy_scout.py", "--jobs", "--hours", "168", "--term-cap", "40", "--results", "25", "--save"], 2 * 3600),
)


STAGE = ROOT / "logs" / "run_stage.json"
SCAN_LOCK = ROOT / "logs" / "scan.lock"
MEMORY_LOG = memwatch.LOG
PROGRESS = ROOT / "data" / "scan_progress.json"


def stage(task, text):
    """What a scheduled run is doing right now, for status checks. text='' = finished."""
    import json
    import os
    try:
        if text:
            STAGE.parent.mkdir(exist_ok=True)
            STAGE.write_text(json.dumps({"task": task, "stage": text, "pid": os.getpid(),
                                         "since": datetime.now().isoformat(timespec="seconds")}), encoding="utf-8")
        elif json.loads(STAGE.read_text(encoding="utf-8")).get("pid") == os.getpid():
            STAGE.unlink()
    except (OSError, ValueError):
        pass


def running_stage():
    """The saved stage if that run is still alive, else None."""
    import json
    try:
        s = json.loads(STAGE.read_text(encoding="utf-8"))
        return s if runlog.alive(s["pid"]) else None
    except (OSError, ValueError, KeyError):
        return None


def progress():
    """Searches that already finished today in a scan that was cut off. Empty after a scan that ended well."""
    try:
        p = json.loads(PROGRESS.read_text(encoding="utf-8"))
        return list(p["done"]) if p["date"] == date.today().isoformat() else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def finished(name):
    try:
        PROGRESS.parent.mkdir(exist_ok=True)
        PROGRESS.write_text(json.dumps({"date": date.today().isoformat(), "done": sorted({*progress(), name})}), encoding="utf-8")
    except OSError:  # worst case the search runs again
        pass


def prefetch():
    """Run the long searches, except those a scan that was cut off finished today. -> names of the ones that failed
    or ran out of time."""
    import source_health
    import subprocess
    done = progress()
    bad = []
    for n, (name, args, limit) in enumerate(PREFETCH, 1):
        if name in done:
            print(f"{name} prefetch: already finished today, skipped (jarvis find --fresh searches again)", flush=True)
            continue
        began = datetime.now()
        stage("scout", f"Searching, part {n} of {len(PREFETCH)}: "
                       + ("company job boards" if name in ("workday", "deep") else f"Indeed, Glassdoor, LinkedIn ({name.split()[-1]})"))
        try:
            p = subprocess.run([sys.executable, str(HERE / args[0])] + args[1:],
                               capture_output=True, text=True, timeout=limit, cwd=ROOT,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            print(f"{name} prefetch:", (p.stdout or p.stderr).strip().splitlines()[:1])
            if p.returncode:
                bad.append(name)
            elif not source_health.outage(began):  # a search that reached nothing is worth repeating
                finished(name)
        except Exception as e:
            print(f"{name} prefetch failed: {type(e).__name__}")
            bad.append(name)
    return bad


def search_problems(since, failed):
    """Lines for the top of the report when the searches went wrong, else '' (2026-12-18: every board was down and
    the scan still looked fine). Never raises."""
    out = []
    if failed:
        out.append(f"SEARCH STOPPED EARLY: {', '.join(failed)}. Its jobs may be missing.")
    try:
        import source_health
        out += [source_health.outage(since), source_health.systems_down(since)]
    except Exception as e:
        print(f"board check failed: {type(e).__name__}: {e}")
    return "".join(f"{ln}\n\n" for ln in out if ln)


HUNT_DAYS = (0, 3)  # Monday and Thursday: AI agents look for employers nobody scans yet (The user 2026-12-14)
HUNT_SECONDS = 3000


def hunt(task):
    """After the scan, on hunt days only, once a day. Never loses a finished scan."""
    if date.today().weekday() not in HUNT_DAYS or list((ROOT / "data" / "scout_runs").glob(f"{TODAY}-hunt-*.txt")):
        return
    stage(task, "AI agents are looking for new employers")
    n, _ = team_now("board hunt", 5)
    res = jarvis_run.run(f"Use the board-hunt skill with {n} agent(s).", source=f"scheduled:{task}-hunt", max_turns=120, timeout=HUNT_SECONDS)
    print(f"board hunt: {res['status']}")


MAX_FINISH_ROUNDS = 2  # follow-up runs to finish skipped web batches, so a stuck scan cannot loop


def _pending():
    import json
    import scout_queries as sq
    profile = json.loads(sq.PROFILE.read_text(encoding="utf-8"))
    return sq.pending(len(sq.batches(profile, sq.MASTER.read_text(encoding="utf-8"))))


def finish_batches(res, secs, turns, task):
    """The scan may not stop while web batches are unsearched and time remains (The user 2026-12-13:
    it quit after 1 of 7). Sends it back with the missing batch numbers. Returns (result, still pending)."""
    used, left = res["duration_s"], _pending()
    for _ in range(MAX_FINISH_ROUNDS):
        room = secs - used
        if res["status"] != "ok" or not left or room < 600:
            break
        _, words = team_now("finish web searches")
        prompt = (f"Use the job-scout skill to FINISH today's scan. {words} Already done: every source except these web "
                  f"batches: {', '.join(left)} ('jobs' means the --jobs queries). Run only those, record each with "
                  "scout_queries.py --done, then steps 3 to 8 for the new hits. Update the existing report "
                  f"data/scout-{TODAY}.md in place (keep its rows, one page). Having enough leads is not a reason to stop.")
        more = jarvis_run.run(prompt, source=f"scheduled:{task}-finish", max_turns=turns, timeout=int(room))
        used += more["duration_s"]
        if more["status"] != "ok":
            print(f"finish round: {more['status']}")
            break
        left = _pending()
    return res | {"duration_s": used}, left


def _unpacked():
    import tracker
    return [r["id"] for r in tracker.needs_packet(tracker.load())]


def finish_packets(res, secs, turns, task):
    """Every open 70+ job gets its packet without the user asking (2026-12-14: the scan built 1 of 4).
    Returns (result, ids still without a packet)."""
    used, left = res["duration_s"], _unpacked()
    for _ in range(MAX_FINISH_ROUNDS):
        room = secs - used
        if res["status"] != "ok" or not left or room < 600:
            break
        n, _ = team_now("packets")
        how = ("Build them in parallel, one agent per id, each told to read "
               ".claude/skills/team-scan/packet-brief.md and follow it for its id. " + (
                   "Before each launch run `python scripts/team.py room {n} <agents running now>` and start at most "
                   "what it prints. ".format(n=n) if auto_agents() else "Run up to {n} at once. ".format(n=n))
               if n > 1 else "")
        prompt = ("Use the job-scout skill, step 8 only: build the application packet for each of these tracker ids, "
                  f"which scored 70+ and have none: {', '.join(left)}. {how}Once its PDF builds, do tailor-application step 5b "
                  "for each: one fresh reviewer agent per packet, one at a time. Then set it to prepared. "
                  f"Then update data/scout-{TODAY}.md in place if it exists (one page). Never submit anything.")
        more = jarvis_run.run(prompt, source=f"scheduled:{task}-packets", max_turns=turns, timeout=int(room))
        used += more["duration_s"]
        if more["status"] != "ok":
            print(f"packet round: {more['status']}")
            break
        left = _unpacked()
    return res | {"duration_s": used}, left


NETWORK = re.compile(r"ENOTFOUND|ECONNRESET|ECONNREFUSED|ETIMEDOUT|EAI_AGAIN|can.t reach the api|connection error|"
                     r"fetch failed|network error|socket hang up|\b(502|503|529)\b|overloaded", re.I)
RETRY_WAIT = 300  # seconds


def run_with_retry(prompt, secs, sleep=time.sleep, **kw):
    """One more try, five minutes later, when the run died on the network or never started (2026-12-11:
    one DNS blip lost the whole morning scan). A timeout or a real answer is never retried."""
    res = jarvis_run.run(prompt, timeout=secs, **kw)
    if res["status"] in ("error", "no_output") and NETWORK.search(res["text"][:600]):
        print(f"network problem, one retry in {RETRY_WAIT}s")
        sleep(RETRY_WAIT)
        res = jarvis_run.run(prompt, timeout=secs, **kw)
    return res


def agents():
    """How many agents a job search uses: JARVIS_AGENTS (set by `jarvis find --agents N`), else "agents" in
    data/profile.json, else 3. 1 means one Claude does everything (solo). Never more than 20."""
    raw = os.environ.get("JARVIS_AGENTS")
    if not raw:
        try:
            raw = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8")).get("agents")
        except (OSError, ValueError):
            raw = None
    try:
        return max(1, min(int(raw), 20)) if raw not in (None, "") else DEFAULT_AGENTS
    except (TypeError, ValueError):
        return DEFAULT_AGENTS


DEFAULT_AGENTS = 3  # the user 2026-12-15: 3 as the basic team; jarvis find shows what memory allows and asks


def auto_agents():
    """Auto mode: the team grows and shrinks with free memory during the run. Off unless the user turns it on
    (`jarvis find --auto`, or "auto_agents": true in data/profile.json); some people don't want it."""
    if os.environ.get("JARVIS_AUTO_AGENTS") in ("1", "0"):
        return os.environ["JARVIS_AUTO_AGENTS"] == "1"
    try:
        return json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8")).get("auto_agents") is True
    except (OSError, ValueError):
        return False


GB_PER_AGENT = 0.75  # each agent plus its searches. 0.5 until 2026-12-18: scans still ran out of memory
RESERVE_GB = 1.0  # kept free before Claude starts: the lead Claude and everything else on the computer
ROOM_RESERVE_GB = 0.5  # kept free during a run, when the lead is already counted as used


def free_memory_gb():
    """Memory the computer can still give out, in GB. None when it can't be read (then no limit)."""
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            s = Status()
            s.dwLength = ctypes.sizeof(Status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
                return s.ullAvailPhys / 1024 ** 3
            return None
        for line in Path("/proc/meminfo").read_text().splitlines():  # Linux
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024 ** 2
    except (OSError, ValueError, AttributeError):
        pass
    return None  # macOS and anything else: no check


def fits(free_gb, reserve=RESERVE_GB):
    """How many agents fit in this much free memory, after the reserve. Can be 0."""
    return max(0, int((free_gb - reserve) / GB_PER_AGENT))


def fit_to_memory(n, free_gb="check"):
    """Shrink the team so it fits in free memory. Returns (agents, note or "")."""
    free_gb = free_memory_gb() if free_gb == "check" else free_gb
    if free_gb is None or n <= 1:
        return n, ""
    room = max(1, fits(free_gb))
    if room >= n:
        return n, ""
    return room, (f"Only {free_gb:.1f} GB of memory is free, so Jarvis uses {room} agent(s) instead of {n}. "
                  "Close browser tabs or other apps for a bigger team.")


def capacity(free_gb="check"):
    """About how many agents fit in free memory now (None when memory can't be read)."""
    free_gb = free_memory_gb() if free_gb == "check" else free_gb
    return None if free_gb is None else max(1, min(20, fits(free_gb)))


def memory_advice(n, free_gb="check"):
    """One or two lines for the user before a scan: free memory, what it can handle, and the team set now."""
    free_gb = free_memory_gb() if free_gb == "check" else free_gb
    cap = capacity(free_gb)
    if cap is None:
        return f"Team: {n} agent(s). (This computer's free memory can't be read, so check it yourself.)"
    line = f"Free memory: {free_gb:.1f} GB, enough for about {cap} agent(s) right now. Team set to {n}."
    if n > cap:
        line += (f"\nThat is more than memory allows. Jarvis checks again when the agents start and uses only "
                 f"what fits then (about {cap} now).")
    elif cap > n:
        line += f"\nYou could use up to {cap} for a faster scan."
    return line


def team_words(n=None, auto=None):
    n = agents() if n is None else n
    auto = auto_agents() if auto is None else auto
    if n == 1:
        return ("Solo mode: do every step yourself, with one exception. Each packet's second opinion (tailor-application "
                "step 5b) needs a fresh reviewer agent: start one at a time.")
    if auto:
        return (f"Team mode with {n} agents, memory auto mode on: check `python scripts/team.py room` before "
                "every launch and start at most what it prints.")
    return f"Team mode with {n} agents. Memory auto mode is off: run up to {n} at once, never more."


def team_now(step, n=None):
    """Check memory right before Claude starts, not only at the beginning: the searches before it can take an
    hour or more (2026-12-18). Each check is added to logs/memory.log. -> (agents, words for the prompt)"""
    want = agents() if n is None else n
    free = free_memory_gb()
    # Auto mode keeps the full team: team.py room limits every launch, so the team can grow back. The board hunt
    # (its own n) has no such check.
    n, note = (want, "") if n is None and auto_agents() else fit_to_memory(want, free)
    if free is not None and free < RESERVE_GB:
        note = (note + " " if note else "") + f"Memory is very low ({free:.1f} GB free): this run may be stopped."
    if note:
        print(note, flush=True)
    try:
        MEMORY_LOG.parent.mkdir(parents=True, exist_ok=True)
        with MEMORY_LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {step}: free "
                    f"{'unknown' if free is None else f'{free:.2f} GB'}, agents {n} of {want}\n")
    except OSError:
        pass
    return n, team_words(n)


def main(task):
    if task not in TASKS:
        print(__doc__)
        return 2
    if task != "scout":
        return _run(task) if wait_for_scan(task) else 4
    with lock.hold(SCAN_LOCK, wait=3) as mine:  # a waiting brief touches the lock for a moment
        if not mine:
            notify.tell("A job scan is already running. Two at once can run out of memory, so this one did not start.")
            return 3
        cut = memwatch.cut_off(MEMORY_LOG)
        if cut:
            notify.tell(f"The last job scan was cut off before it finished. Last memory reading: {cut}")
        with memwatch.Watch(free_memory_gb, lambda: (running_stage() or {}).get("stage", ""), MEMORY_LOG) as watch:
            return _run(task, watch)


SHARE_GB = 2.5  # with this much free, a brief may run next to a scan
SCAN_WAIT = 4 * 3600


def scan_running():
    with lock.hold(SCAN_LOCK) as nobody:
        return not nobody


def wait_for_scan(task, sleep=time.sleep):
    """Hold other Claude tasks back while a scan runs and memory is short (2026-12-18: find at 06:30 and brief at
    08:00 could overlap). -> False when the scan was still going after SCAN_WAIT."""
    waited = 0
    while scan_running():
        free = free_memory_gb()
        if free is not None and free >= SHARE_GB:
            break
        if waited >= SCAN_WAIT:
            notify.tell(f"Jarvis {task} did not run: a job scan was still going after {SCAN_WAIT // 3600} hours. Run it later.")
            return False
        if not waited:
            print(f"A job scan is running and memory is short. {task} starts when the scan ends.", flush=True)
        sleep(60)
        waited += 60
    return True


def _run(task, watch=None):
    try:
        return _main(task, watch)
    finally:
        stage(task, "")


def _main(task, watch=None):
    prompt, out_file = TASKS[task]
    if task == "scout":
        print(memory_advice(agents()), flush=True)
    runlog.mark_stale(f"scheduled:{task}")
    turns, secs = LIMITS.get(task, (60, None))
    problems = ""
    if task == "scout":
        resumed = bool(progress())
        began = datetime.now()
        problems = search_problems(began, prefetch())
        print(problems, end="", flush=True)
        prompt = f"{prompt} {team_now('scan')[1]}"  # after the long searches, so the number is current
        if resumed:
            prompt += (" An earlier scan today was cut off. Keep what it finished: search only what "
                       "`python scripts/scout_queries.py --pending` lists, and skip jobs the tracker already has.")
    stage(task, "Claude is scoring jobs and writing the report" if task == "scout" else "Claude is working on it")
    res = run_with_retry(prompt, secs, source=f"scheduled:{task}", max_turns=turns)
    left, bare = [], []
    if task == "scout":
        stage(task, "Finishing web searches")
        try:
            res, left = finish_batches(res, secs, turns, task)
        except Exception as e:  # the check never loses a finished scan
            print(f"batch check failed: {type(e).__name__}: {e}")
        stage(task, "Building packets for 70+ jobs")
        try:
            res, bare = finish_packets(res, secs, turns, task)
        except Exception as e:
            print(f"packet check failed: {type(e).__name__}: {e}")
    if task == "scout":  # a new employer seen in today's links joins tomorrow's scan (2026-12-14)
        stage(task, "Adding new employers")
        try:
            print(new_employers())
        except Exception as e:
            print(f"new employer check failed: {type(e).__name__}: {e}")
    if task == "scout" and res["status"] == "ok":
        PROGRESS.unlink(missing_ok=True)  # the next scan starts fresh
    if watch and res["status"] != "ok":
        watch.now()  # what it looks like right after the failure
        problems += f"MEMORY: {watch.summary()}.\n\n" if watch.summary() else ""
    if task in ("scout", "weekly"):  # freshness levels age daily even when no new packet is built
        import applied
        import tracker
        for old, new in applied.relevel(tracker.load()):
            print(f"relevel: {old.name} -> {new.name}")
    (ROOT / "logs").mkdir(exist_ok=True)
    log = ROOT / "logs" / f"{task}-{datetime.now():%Y-%m-%d_%H%M}.log"
    log.write_text(f"status: {res['status']}  duration: {res['duration_s']:.0f}s\n\n{problems}{res['text']}\n",
                   encoding="utf-8")
    try:
        f = ROOT / out_file
        if res["status"] == "ok" and f.exists():
            note = problems
            note += f"NOT SEARCHED: web batches {', '.join(left)}\n\n" if left else ""
            if task == "scout":
                import discover
                new = [e["company"] for e in discover.added(0)]
                note += f"New employers added: {', '.join(new[:15])}{' and more' if len(new) > 15 else ''}\n\n" if new else ""
            note += f"NO PACKET YET (70+): {', '.join(bare)}\n\n" if bare else ""
            report = note + f.read_text(encoding="utf-8")
        else:
            report = f"{problems}Jarvis {task} run: {res['status']} after {res['duration_s']:.0f}s. {res['text'][:300]}"
        notify.send(report)
        print(f"\n{report}", flush=True)  # someone who ran it by hand is waiting for it
    except SystemExit as e:  # .env not set up yet
        print(f"notify skipped: {e}")
    except Exception as e:
        print(f"notify failed: {e}")
    if task == "scout" and res["status"] == "ok":
        try:  # last, after the report is out: it costs the most and matters least today
            before = {discover_key(e) for e in _employers()}
            hunt(task)
            new = [e["company"] for e in _employers() if discover_key(e) not in before]
            if new:
                notify.send(f"The agents found {len(new)} new employers. They join tomorrow's scan: {', '.join(new[:20])}")
        except (Exception, SystemExit) as e:
            print(f"board hunt failed: {type(e).__name__}: {e}")
    return 0 if res["status"] == "ok" else 1


def new_employers():
    """Test boards seen in today's links, and those onboarding found that are still untested. -> report text"""
    import discover
    return discover.report(discover.run(list(discover.saved_links()) + list(discover.list_links()), "found by a job scan",
                                        own=discover.onboard_links()))


def _employers():
    import json
    import watchlist
    return json.loads(watchlist.FILE.read_text(encoding="utf-8"))["employers"]


def discover_key(e):
    import discover
    return discover.key(e)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
