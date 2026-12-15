#!/usr/bin/env python3
"""A private page on this PC to run the job search. Rebuilt 2026-12-14.

  Double-click "Jarvis Dashboard.pyw" in the jarvis folder, or:
  python scripts/dashboard.py            then open http://127.0.0.1:8765   (Ctrl+C stops it)
  python scripts/dashboard.py --open     start it if needed and open the browser (stops itself after 3 idle hours)

Today (the next thing to do), submit queue, pipeline board, results, one page per job, rejects, job sources, activity.
Only this PC can open it (127.0.0.1, other host names are refused).

Its buttons only write down what the user did or decided: sent, skipped, a reply, an answer. Nothing here contacts an
employer or submits anything. Every change needs a POST with this server's own secret token, so another website
cannot press a button. Posting text is untrusted: every word is escaped, and the only script allowed is dashboard.js.
"""
import json
import os
import re
import secrets
import sys
import time
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import answers  # noqa: E402
import applied  # noqa: E402
import funnel  # noqa: E402
import jobkey  # noqa: E402
import packet_audit  # noqa: E402
import quick  # noqa: E402
import rejects  # noqa: E402
import source_health  # noqa: E402
import tracker  # noqa: E402

PORT = int(os.environ.get("JARVIS_DASHBOARD_PORT") or 8765)
SCORES = ROOT / "data" / "scores"
TYPES = {".png": "image/png", ".pdf": "application/pdf", ".docx":
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
HEADERS = {"Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
                                      "frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "Cache-Control": "no-store"}
NAV = (("/", "Today"), ("/queue", "Submit queue"), ("/board", "Pipeline"), ("/results", "Results"),
       ("/rejects", "Rejected"), ("/sources", "Job sources"), ("/activity", "Activity"))
TOKEN = secrets.token_urlsafe(24)  # new on every start; every button carries it
ORIGINS = {f"http://{h}:{PORT}" for h in ("127.0.0.1", "localhost")}
WAITING = {"applied", "confirmed"}
TALKING = {"assessment", "interview", "offer"}
IDLE_HOURS = 3
_flash = []  # one message for the next page: (text, undo id)
_seen = [time.time()]  # last request, for the idle stop
PARTS = {"role_match": "Job title", "skills_match": "Skills", "level_fit": "Level", "location_fit": "Location",
         "company_signals": "Employer"}
MAX_COMPARE = 4

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


# ---------- small pieces ----------
def e(v):
    return escape(str(v if v is not None else ""), quote=True)


def page(title, body, here=""):
    nav = "".join(f'<a href="{u}"{" aria-current=page" if u == here else ""}>{t}</a>' for u, t in NAV)
    note = ""
    if _flash:
        text, undo_id = _flash.pop()
        _flash.clear()
        note = f"<div class=flash role=status><span>{e(text)}</span>{act('undo', 'Undo', here or '/', id=undo_id) if undo_id else ''}</div>"
    return HTMLResponse(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(title)} - Jarvis</title>'
                        '<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/dashboard.css">'
                        '<script src="/static/dashboard.js" defer></script></head>'
                        f'<body><a class=skip href="#main">Skip to content</a><header><a class=brand href="/">Jarvis</a><nav>{nav}</nav></header>'
                        f"<main id=main>{note}{body}</main></body></html>", headers=HEADERS)


def act(action, label, back, cls="", **fields):
    """A button that records something. Always a POST with the secret token."""
    hidden = "".join(f'<input type=hidden name="{k}" value="{e(v)}">' for k, v in (fields | {"token": TOKEN, "back": back}).items())
    return f'<form method=post action="/do/{action}">{hidden}<button class="{cls}">{e(label)}</button></form>'


def link(url, text, cls=""):
    """Only real web addresses become links."""
    if not str(url).startswith(("https://", "http://")):
        return ""
    return f'<a class="{cls}" href="{e(url)}" rel="noreferrer noopener" target="_blank">{e(text)}</a>'


ICONS = {"good": ("var(--good)", "M8 1a7 7 0 100 14A7 7 0 008 1zm-1 10L4 8l1.2-1.2L7 8.6l3.8-3.8L12 6z", "OK"),
         "warn": ("var(--warn)", "M8 1L15.5 15H.5zM7.2 6v4.5h1.6V6zm0 5.7v1.6h1.6v-1.6z", "Check"),
         "bad": ("var(--bad)", "M5 1h6l4 4v6l-4 4H5l-4-4V5zm2.2 3v5h1.6V4zm0 6.3v1.7h1.6v-1.7z", "Problem"),
         "none": ("var(--dim)", "M8 1a7 7 0 100 14A7 7 0 008 1zM4 7.2h8v1.6H4z", "Not set up")}


def state(kind, html):
    color, path, label = ICONS[kind]
    return (f'<li class=st><svg viewBox="0 0 16 16" role=img aria-label="{label}"><title>{label}</title>'
            f'<path fill="{color}" fill-rule=evenodd d="{path}"/></svg><div>{html}</div></li>')


def items(rows):
    return "<ul class=plain>" + "".join(rows) + "</ul>"


def panel(title, html):
    return f"<section><h2>{title}</h2>{html}</section>"


def meter(got, top, label):
    pct = max(0, min(100, 100 * got / top)) if top else 0
    said = f"{e(label)}: {got:g} of {top:g}"
    return f'<span class=m role=img aria-label="{said}" title="{said}"><i style="width:{pct:.0f}%"></i></span>'


def md(text):
    """A little markdown (headings, lists, bold). Escaped first, so posting text can never become HTML."""
    out, in_list = [], False
    for raw in (text or "").splitlines():
        ln = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(raw.strip()))
        item = re.match(r"(?:[-*]|\d+\.)\s+(.*)", ln)
        if bool(item) != in_list:
            out.append("<ul>" if item else "</ul>")
            in_list = bool(item)
        if item:
            out.append(f"<li>{item[1]}</li>")
        elif ln.startswith("#"):
            out.append(f"<h3>{ln.lstrip('# ')}</h3>")
        elif ln and ln != "```":
            out.append(f"<p>{ln}</p>")
    return "".join(out) + ("</ul>" if in_list else "")


def copy(text, label="Copy"):
    return f'<button type=button class="copy" data-copy="{e(text)}">{label}</button>'


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def days_ago(d):
    n = tracker._age(d)
    return "date unknown" if n is None else "today" if n <= 0 else "yesterday" if n == 1 else f"{n} days ago"


def when(iso):
    try:
        t = datetime.fromisoformat(iso).replace(tzinfo=None)
    except (TypeError, ValueError):
        return "never"
    day = {0: "Today", 1: "Yesterday"}.get((date.today() - t.date()).days, t.strftime("%Y-%m-%d"))
    return f"{day} {t:%H:%M}"


# ---------- job facts ----------
def num(v):
    try:
        return float(v or 0)
    except ValueError:
        return 0.0


def hourly(pay):
    """Low end of the pay as dollars an hour, for sorting only. 0 = not listed."""
    m = re.search(r"\$\s?([\d,]+(?:\.\d+)?)\s*(k\b)?", pay or "", re.I)
    if not m:
        return 0.0
    v = float(m[1].replace(",", "")) * (1000 if m[2] else 1)
    if re.search(r"month|/\s?mo", pay, re.I):
        return v / 173
    return v / 2080 if v > 1000 or re.search(r"year|annual|/\s?yr", pay, re.I) else v


def gap(r):
    m = re.search(r"\(gaps?: (.*)\)\s*$", r.get("next_action") or "")
    return m[1] if m else ""


def place(r):
    return ", ".join(x for x in (r["work_mode"].title(), r["location"]) if x)


def left(r):
    """Days until the deadline, or None."""
    n = tracker._age(r.get("deadline"))
    return None if n is None else -n


def age(r):
    return tracker._age(r.get("posted_date"))


def timing(r):
    n = left(r)
    if n is not None:
        return f"Apply by {r['deadline']} ({'passed' if n < 0 else 'today' if n == 0 else plural(n, 'day') + ' left'})"
    if age(r) is not None and age(r) >= 30:
        return f"Posted {age(r)} days ago, may close soon"
    return f"Posted {days_ago(r.get('posted_date'))}"


def score_of(job_id):
    """data/scores/<id>.md -> {parts: [(name, got, top, why)], required: text, preferred: text}"""
    out = {"parts": [], "required": "", "preferred": ""}
    f = SCORES / f"{job_id}.md"
    if not re.fullmatch(r"[\w-]+", job_id) or not f.is_file():
        return out
    for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.startswith("Facts used"):
            break
        m = re.match(r"\s+(\w+)\s+(\d+)/(\d+)\s+(.*)", ln)
        if m and m[1] in PARTS:
            out["parts"].append((PARTS[m[1]], int(m[2]), int(m[3]), m[4]))
        m = re.match(r"\s*missing (required|preferred)[^:]*:\s*(.*)", ln)
        if m:
            out[m[1]] = m[2]
    return out


def best_first(r):
    """Same order as /prepared, with a deadline in the next two weeks on top."""
    n = left(r)
    soon = n is not None and 0 <= n <= 14
    return not soon, n if soon else 0, applied.level(r["posted_date"], tracker.today()), r["work_mode"] != "remote", -num(r["fit_score"])


def _age_or(r, default):
    return default if age(r) is None else age(r)


SORTS = {"best": ("Best first", best_first), "score": ("Score", lambda r: -num(r["fit_score"])),
         "pay": ("Pay", lambda r: -hourly(r["pay"])), "new": ("Newest", lambda r: _age_or(r, 999)),
         "old": ("Oldest", lambda r: -_age_or(r, -1))}
SHOWS = {"all": ("All", lambda r: True),
         "due": ("Due in 14 days", lambda r: left(r) is not None and 0 <= left(r) <= 14),
         "fresh": ("Posted this week", lambda r: _age_or(r, 999) <= 7),
         "aging": ("May close soon", lambda r: left(r) is None and _age_or(r, 0) >= 30),
         "strong": ("80 or more", lambda r: num(r["fit_score"]) >= 80),
         "paid": ("Pay listed", lambda r: bool(r["pay"])),
         "remote": ("Remote", lambda r: r["work_mode"] == "remote")}


def ready_rows(rows, check=False):
    a = packet_audit.audit(rows, check_resumes=check)
    return sorted((r for r in rows if r["id"] in set(a["ready"])), key=best_first), a


# ---------- status ----------
def runs(n=15, failed=False):
    import runlog
    q = ("SELECT started, source, status, duration_s, error, result FROM runs "
         + ("WHERE status NOT IN ('ok','running') " if failed else "") + "ORDER BY id DESC LIMIT ?")
    with runlog._conn() as c:
        return c.execute(q, (n,)).fetchall()


def run_error(status, error, result):
    """The useful half: the log stores 'success' as the error type of an API failure."""
    text = result if status == "error" and result else error or result
    return re.sub(r"\s+", " ", text or "no details").strip()[:200]


def ops():
    """-> [(kind, html)] for the status box. Each line stands alone, so one broken check hides nothing."""
    import backup
    import health
    import run_task
    import start_bridge

    def scan():
        now, last = run_task.running_stage(), health._last_ok("scheduled:scout")
        if now:
            return "good", f"<b>Running now:</b> {e(now['task'])}. {e(now['stage'])}, since {e(now['since'][11:16])}"
        hours = (datetime.now() - last.replace(tzinfo=None)).total_seconds() / 3600 if last else 999
        return "good" if hours < health.SCAN_HOURS else "bad", f"Last good job scan: {when(last.isoformat()) if last else 'never'}"

    def bridge():
        if not start_bridge.running_pid():
            return "bad", "Telegram bridge is <b>off</b>. Open Claude in the jarvis folder to start it"
        m = int((datetime.now() - datetime.fromtimestamp(start_bridge.PID.stat().st_mtime)).total_seconds() // 60)
        return "good", "Telegram bridge on for " + (f"{m // 1440}d {m % 1440 // 60}h" if m >= 1440 else f"{m // 60}h {m % 60}m")

    def failures():
        bad = [r for r in runs(9, failed=True) if (tracker._age(r[0][:10]) or 0) <= 7]
        if not bad:
            return "good", "No failed runs in 7 days"
        r = bad[0]
        return "warn", (f'<a href="/activity">{plural(len(bad), "failed run")} in 7 days</a>. Latest: {e(r[1].split(":")[-1])}, '
                        f"{when(r[0])}. {e(run_error(r[2], r[4], r[5])[:110])}")

    def sources():
        s = source_health.summary()
        bad = [x for x in s if x["state"] in ("broken", "error")]
        if not s:
            return "none", "Job sources: logged from the next scan on"
        return ("bad" if any(x["state"] == "broken" for x in bad) else "warn" if bad else "good",
                f'<a href="/sources">{len(s) - len(bad)} of {len(s)} job sources answered</a>')

    def saved():
        st, d = backup.status(), backup.age_days()
        if d is None:
            return "bad", "No backup yet"
        tested = ("restore test <b>failed</b>" if st.get("problems") else
                  f"restore tested {when(st['verified'])}" if st.get("verified") else "restore not tested")
        return ("bad" if st.get("problems") else "warn" if d > health.BACKUP_DAYS else "good",
                f"Backup from {'today' if d == 0 else plural(d, 'day') + ' ago'}, {tested}")

    def offsite():
        st = backup.status()
        if backup.offsite()[0] is None:
            return "none", "No backup outside this PC. Run <code>python scripts/backup.py setup</code>"
        if st.get("copy_error"):
            return "bad", f"Encrypted copy failed: {e(st['copy_error'][:120])}"
        return "good", f"Encrypted copy saved {when(st.get('copied'))}"

    out = []
    for check in (scan, bridge, failures, sources, saved, offsite):
        try:
            out.append(check())
        except Exception as ex:
            out.append(("warn", f"The {check.__name__} check broke: {type(ex).__name__}"))
    return out


def status_box():
    return panel("Jarvis status", "<div id=status>" + items(state(*x) for x in ops()) + "</div>")


# ---------- submit queue ----------
def choices(group, key, now, other, ready):
    """Filter or sort links. Filters show how many jobs they match; empty ones are left out."""
    out = []
    for k, (label, test) in group.items():
        n = sum(1 for r in ready if test(r)) if key == "show" else 1
        if not n and k != now:
            continue
        q = urlencode({"show": k, "sort": other} if key == "show" else {"show": other, "sort": k})
        out.append(f'<a href="/queue?{e(q)}"{" aria-current=true" if k == now else ""}>{label}{f" ({n})" if key == "show" else ""}</a>')
    return "".join(out)


def queue_item(r, first, asks, broken):
    notes = ([f"Gap: {e(gap(r))}"] if gap(r) else []) + ([plural(asks, "question") + " to answer"] if asks else [])
    notes += ["<b>Fails the fact check, fix first</b>"] if broken else []
    return (f'<li{" class=next" if first else ""}><input type=checkbox name=id value="{e(r["id"])}" aria-label="Compare {e(r["company"])}, {e(r["role"])}">'
            f'<div>{"<b class=small>Submit this one next</b><br>" if first else ""}<a class=name href="/job/{e(r["id"])}">{e(r["company"])}</a>'
            f'<span class=role>{e(r["role"])}</span><span class="dim small">{". ".join(notes)}</span></div>'
            f'<div class=num><b>{e(r["fit_score"] or "?")}</b> <span class="dim small">of 100</span>{meter(num(r["fit_score"]), 100, "Score")}</div>'
            f'<div class=small>{e(timing(r))}<br><span class=dim>{e(place(r)) or "Place not listed"}<br>{e(r["pay"]) or "Pay not listed"}</span></div></li>')


@app.get("/queue")
def queue(show: str = "all", sort: str = "best"):
    show, sort = show if show in SHOWS else "all", sort if sort in SORTS else "best"
    rows = tracker.load()
    ready, a = ready_rows(rows, check=True)
    picked = sorted((r for r in ready if SHOWS[show][1](r)), key=SORTS[sort][1])
    folders, (open_q, _) = applied.folder_ids(), answers.open_questions(rows)
    body = [f"<h1>{plural(len(ready), 'packet')} ready to submit</h1><p class=dim>Tick two or more to compare them.</p>"]
    if ready:
        body.append(f"<div class=bar><span>Show</span>{choices(SHOWS, 'show', show, sort, ready)}</div>"
                    f"<div class=bar><span>Sort</span>{choices(SORTS, 'sort', sort, show, ready)}</div><form action=/compare><ol class=queue>")
        for n, r in enumerate(picked):
            asks = len({t or x for t, x in answers.asks(folders[r["id"]]) if not t or t in open_q})
            body.append(queue_item(r, n == 0 and (show, sort) == ("all", "best"), asks, r["id"] in a["broken"]))
        body.append("</ol>" + ("" if picked else "<p>No packet fits this filter.</p>")
                    + f"<div class=row><button>Compare ticked jobs</button><span class='dim small'>Tick 2 to {MAX_COMPARE}.</span></div></form>")
    else:
        body.append("<p>Nothing is waiting. New packets show up here after the 6:30 scan.</p>")
    return page("Submit queue", "".join(body), "/queue")


# ---------- today ----------
def quiet_days(r):
    """Days since the last sign of life from an employer, or since the user applied."""
    return tracker._age(r["last_contact"]) if r["last_contact"] else tracker._age(r["date_applied"])


def sent_between(rows, start, end):
    """Applications with a date in [start, end)."""
    return sum(1 for r in rows if start.isoformat() <= r["date_applied"] < end.isoformat())


def new_jobs(rows, limit=6):
    """Jobs from the last alert that are not tracked, not rejected."""
    d, known = quick._fresh(), rejects.load()
    out = []
    for k in d["latest"]:
        c = d["items"].get(k)
        if c and not rejects.is_rejected(c, known) and not any(jobkey.same_job(r, c) for r in rows):
            out.append((k, c))
    return out[:limit]


def answer_form(topic, back, note=""):
    return (f'<form method=post action="/do/answer" class=ask><input type=hidden name=token value="{TOKEN}"><input type=hidden name=back value="{e(back)}">'
            f'<input type=hidden name=topic value="{e(topic)}"><label for="a-{e(topic)}">{e(answers.TOPICS[topic][0])}</label>'
            f'<div><input id="a-{e(topic)}" name=text type=text required maxlength=500 autocomplete=off><button>Save</button></div>{note}</form>')


def hero(ready):
    if not ready:
        return ("<section class=hero><h1>Nothing to submit right now</h1><p>New packets show up after the 6:30 scan. "
                "A good moment to follow up or practice an interview question.</p></section>")
    r = ready[0]
    facts = ". ".join(x for x in (place(r), r["pay"], timing(r)) if x)
    u = r["id"]
    return (f"<section class=hero><p class=small>Do this next</p><h1>Submit {e(r['company'])}</h1><p>{e(r['role'])}<br><span class=soft>{e(facts)}</span></p>"
            f'<div class=row><a class="btn gold" href="/job/{e(u)}">Review the packet</a>{link(r["employer_url"], "Open the posting", "btn clear")}'
            f"{act('applied', 'I sent it', '/', 'clear', id=u)}{act('skipped', 'Skip it', '/', 'clear', id=u)}</div></section>")


@app.get("/")
def today():
    rows = tracker.load()
    ready, a = ready_rows(rows)
    now = tracker.today()
    week = now - timedelta(days=7)
    waiting = [r for r in rows if r["status"] in WAITING]
    talking = [r for r in rows if r["status"] in TALKING]
    stats = (("Ready to submit", len(ready), "/queue"), ("Sent in the last 7 days", sent_between(rows, week + timedelta(days=1), now + timedelta(days=1)), "/results"),
             ("Waiting for a reply", len(waiting), "/board"), ("Interviewing", len(talking), "/board"))
    body = [hero(ready), "<ul class=stats>" + "".join(f'<li><a href="{u}"><b>{n}</b> {t}</a></li>' for t, n, u in stats) + "</ul><div class=cols><div>"]

    todo = []
    for r in talking:
        when_ = f"Interview on {r['interview_date']}. " if r["interview_date"] else ""
        todo.append(state("good", f"<b>{e(r['company'])}</b>, {e(r['status'])}<br><span class=small>{e(when_)}{e(r['next_action'])}</span>"))
    soon = [r for r in rows if r["status"] in packet_audit.OPEN and left(r) is not None and 0 <= left(r) <= 7]
    todo += [state("warn", f"<b>{e(r['company'])}</b>, {e(r['role'])}<br><span class=small>{e(timing(r))}</span>") for r in sorted(soon, key=left)]
    nudge = [r for r in waiting if quiet_days(r) is not None and 7 <= quiet_days(r) <= 20]
    if nudge:
        names = ", ".join(e(r["company"]) for r in sorted(nudge, key=lambda r: -quiet_days(r))[:4])
        todo.append(state("warn", f'<a href="/board">{plural(len(nudge), "application")} quiet for a week or more</a><br><span class=small>{names}'
                          f"{f' and {len(nudge) - 4} more' if len(nudge) > 4 else ''}. Text Jarvis \"do my follow-ups\" to get drafts.</span>"))
    gone = [r for r in waiting if (quiet_days(r) or 0) >= 21]
    if gone:
        todo.append(state("none", f'<a href="/board">{plural(len(gone), "application")} silent for 3 weeks</a><br><span class=small>Mark them No reply so your numbers stay honest.</span>'))
    odd = a["filed"] + a["missing"]
    if odd:
        todo.append(state("none", f'<a href="/cleanup">{plural(len(odd), "old row")} to clear</a><br><span class=small>One tap each: sent or skipped.</span>'))
    body.append(panel("Also needs you", items(todo) if todo else "<p>Nothing else today.</p>"))

    jobs = new_jobs(rows)
    if jobs:
        body.append(panel("New jobs from the last alert", "<ul class=plain>" + "".join(
            f"<li class=split><div><b>{e(c['company'])}</b>, {e(c['role'])}<br><span class='dim small'>{e(c.get('location') or 'Place not listed')}. Posted {days_ago(c.get('posted_date'))}</span></div>"
            f"<div class=row>{link(c.get('employer_url') or c.get('url'), 'Posting')}{act('score', 'Score it', '/', key=k)}{act('hide', 'Skip', '/', key=k)}</div></li>"
            for k, c in jobs) + "</ul><p class='dim small'>Score it uses Claude, in the background. The result comes to Telegram.</p>"))
    body.append("</div><aside>")
    open_q, _ = answers.open_questions(rows)
    if open_q:
        body.append(panel(f"{plural(len(open_q), 'question')} holding up your packets", "".join(
            answer_form(k, "/", f"<span class='dim small'>Used in {plural(len(v), 'packet')}</span>") for k, v in list(open_q.items())[:3])
            + (f'<p class=small><a href="/questions">See all {len(open_q)}</a></p>' if len(open_q) > 3 else "")))
    body.append(status_box() + "</aside></div>")
    return page("Today", "".join(body), "/")


@app.get("/questions")
def questions():
    open_q, _ = answers.open_questions()
    body = ["<h1>Form questions</h1><p class=dim>Answer once. Jarvis uses it on every form, with the date you said it. It never goes on your resume.</p>"]
    if open_q:
        body.append(panel("Open", "".join(answer_form(k, "/questions", f"<span class='dim small'>Used in {plural(len(v), 'packet')}</span>") for k, v in open_q.items())))
    saved = answers.load()
    if saved:
        body.append(panel("Saved", items(f"<li><span class=dim>{e(it['question'])}</span><br><b>{e(it['answer'])}</b> <span class='dim small'>"
                                         f"{e(it['verified'])}{', check it again' if answers.is_old(it) else ''}</span></li>" for it in saved.values())))
    return page("Form questions", "".join(body) or "<p>None open.</p>", "/questions")


@app.get("/cleanup")
def cleanup():
    rows = tracker.load()
    by, a = {r["id"]: r for r in rows}, packet_audit.audit(rows, check_resumes=False)
    ids = a["filed"] + a["missing"]
    lis = []
    for i in ids:
        r = by[i]
        hint = "Its folder is in applied, so you probably sent it" if i in a["filed"] else "Its packet folder is gone"
        lis.append(f"<li class=split><div><b>{e(r['company'])}</b>, {e(r['role'])}<br><span class='dim small'>{hint}. Found {e(r['date_found'] or 'earlier')}</span></div>"
                   f"<div class=row>{link(r['employer_url'] or r['url'], 'Posting')}{act('sent-earlier', 'I sent it', '/cleanup', id=i)}{act('skipped', 'Never sent', '/cleanup', id=i)}</div></li>")
    return page("Clean up", f"<h1>{plural(len(ids), 'old row')} to clear</h1><p class=dim>The tracker says these packets are ready, but they are gone or already filed. "
                "\"I sent it\" leaves the date empty, because Jarvis does not know the day.</p>"
                + ("<ul class=plain>" + "".join(lis) + "</ul>" if lis else "<p>All clear.</p>"), "/cleanup")


# ---------- pipeline ----------
def card(r, folders, note="", buttons=""):
    name = f'<a href="/job/{e(r["id"])}">{e(r["company"])}</a>' if r["id"] in folders else f"<b>{e(r['company'])}</b>"
    return f'<li class=card>{name}<span class=small>{e(r["role"])}</span>{f"<span class=small>{note}</span>" if note else ""}{buttons}</li>'


@app.get("/board")
def board():
    rows = tracker.load()
    ready, _ = ready_rows(rows)
    waiting = sorted((r for r in rows if r["status"] in WAITING), key=lambda r: -(quiet_days(r) if quiet_days(r) is not None else -1))
    talking = [r for r in rows if r["status"] in TALKING]
    closed = [r for r in rows if r["status"] in ("rejected", "ghosted", "withdrawn")][::-1]
    has = applied.folder_ids()

    def update(r):
        picks = "".join(act("outcome", label, "/board", id=r["id"], status=s) for s, label in quick.OUTCOMES.items() if s != r["status"])
        return f"<details><summary class=small>What happened?</summary><div class=row>{picks}</div></details>"

    def wait_note(r):
        n = quiet_days(r)
        if n is None:
            return "No date on file"
        return (f"<b>Silent {n} days</b>" if n >= 21 else f"<b>Follow up</b>, quiet {n} days" if n >= 7 else
                f"Last news {days_ago(r['last_contact'] or r['date_applied'])}")
    cols = (("Ready", len(ready), "".join(card(r, has, f"{e(r['fit_score'])} of 100. {e(timing(r))}") for r in ready), "Nothing to submit."),
            ("Applied", len(waiting), "".join(card(r, has, wait_note(r), update(r)) for r in waiting), "Nothing waiting for a reply."),
            ("Interviewing", len(talking), "".join(card(r, has, e(f"{r['status'].capitalize()}. {r['interview_date']}".strip(". ")), update(r)) for r in talking), "No interviews yet."),
            ("Closed", len(closed), "".join(card(r, has, e(quick.OUTCOMES.get(r["status"], r["status"].capitalize()))) for r in closed[:12]), "Nothing closed."))
    return page("Pipeline", "<h1>Pipeline</h1><p class=dim>Every application and where it stands. Open a card's menu when an employer answers.</p><div class=board>"
                + "".join(f"<section><h2>{t} <span class=dim>{n}</span></h2>" + (f"<ul>{c}</ul>" if c else f"<p class='dim small'>{empty}</p>") + "</section>"
                          for t, n, c, empty in cols) + "</div>", "/board")


# ---------- results ----------
@app.get("/results")
def results():
    rows = tracker.load()
    sent = [r for r in rows if funnel.applied(r)]
    replied, good = [r for r in sent if r["status"] in funnel.REPLY], [r for r in sent if r["status"] in funnel.POSITIVE]
    body = ["<h1>Results</h1>"]
    if not sent:
        return page("Results", body[0] + "<p>Nothing sent yet, so there is nothing to measure.</p>", "/results")
    body.append(f"<p class=dim>{plural(len(sent), 'application')} sent. " + ("Under 20, so treat every rate as a hint." if len(sent) < 20 else
                "Still a small sample, so small differences mean little.") + "</p><div class=cols><div>")
    monday = tracker.today() - timedelta(days=tracker.today().weekday())
    weeks = [(monday - timedelta(weeks=n), sent_between(rows, monday - timedelta(weeks=n), monday - timedelta(weeks=n - 1))) for n in range(7, -1, -1)]
    top = max(n for _, n in weeks) or 1
    body.append(panel("Applications sent each week", "<div class=cols-chart role=img aria-label=\"" + e("; ".join(f"week of {d.isoformat()}: {n}" for d, n in weeks)) + "\">"
                + "".join(f'<div title="Week of {d.isoformat()}: {n} sent"><span class=num>{n}</span><i style="height:{100 * n / top:.0f}%"></i></div>' for d, n in weeks)
                + "</div><div class=cols-axis aria-hidden=true>" + "".join(f"<span>{d:%b} {d.day}</span>" for d, _ in weeks) + "</div>"
                f"<p class='dim small'>Weeks start on Monday. {len(sent) - sum(1 for r in sent if r['date_applied'])} sent without a date are not shown.</p>"))
    steps = (("Sent", len(sent)), ("Got a human reply", len(replied)), ("Interview, test or offer", len(good)))
    body.append(panel("From sent to interview", "<dl class=steps>" + "".join(
        f"<dt>{t}</dt><dd>{meter(n, len(sent), t)}<span class=num>{n}{'' if t == 'Sent' else f' ({n / len(sent):.0%})'}</span></dd>" for t, n in steps) + "</dl>"
        f"<p class='dim small'>An automatic \"we got it\" email is not a reply. {sum(1 for r in sent if r['status'] in WAITING)} are still waiting.</p>"))
    groups = {}
    for r in sent:
        g = groups.setdefault(r["source"] or "unknown", [0, 0, 0])
        g[0] += 1
        g[1] += r["status"] in funnel.REPLY
        g[2] += r["status"] in funnel.POSITIVE
    body.append(panel("By source", "<div class=scroll><table><thead><tr><th>Source</th><th>Sent</th><th>Replies</th><th>Interviews</th></tr></thead><tbody>" + "".join(
        f"<tr><td>{e(k)}</td><td class=num>{n}</td><td class=num>{rep}</td><td class=num>{pos}</td></tr>" for k, (n, rep, pos) in sorted(groups.items(), key=lambda kv: -kv[1][0])) + "</tbody></table></div>"))
    body.append("</div><aside>" + gaps_box() + "</aside></div>")
    return page("Results", "".join(body), "/results")


def gaps_box():
    """Skills the scored jobs keep asking for that the master resume lacks."""
    try:
        import skill_gaps
        n, gaps = skill_gaps.rollup()
        rows = [(k, len(v["req"] | v["pref"])) for k, v in skill_gaps.ranked(gaps)[:6]]
    except Exception as ex:
        return panel("What to learn next", f"<p class=small>Could not read the scored jobs: {type(ex).__name__}</p>")
    return panel("What to learn next", items(f"<li>{e(k[:70])}<br><span class='dim small'>asked in {c} of {n} scored jobs</span></li>" for k, c in rows)
                 if rows else "<p class=small>No gaps found yet.</p>")


# ---------- changes: the only place this page writes ----------
def _apply(action, f):
    """-> (message, undo id). f: the form fields."""
    i = f.get("id", "")
    if action in ("applied", "skipped", "sent-earlier"):
        if not any(r["id"] == i for r in tracker.load()):
            return "That job is not in the tracker.", ""
        msg, undo_rows = quick.mark(i, "skipped" if action == "skipped" else "applied", sent_today=action == "applied")
        return msg, i if undo_rows else ""
    if action == "outcome":
        msg, undo_rows = quick.outcome(i, f.get("status", ""))
        return msg, i if undo_rows else ""
    if action == "undo":
        return quick.undo(i), ""
    if action == "answer":
        try:
            return answers.add(f.get("topic", ""), f.get("text", "")), ""
        except ValueError as ex:
            return str(ex), ""
    if action == "hide":
        return quick.skip_fresh(f.get("key", "")), ""
    if action == "score":
        import taskq
        prompt = quick.score_prompt(f.get("key", ""))
        if not prompt:
            return "That alert is too old.", ""
        n = taskq.add(prompt, "dashboard", timeout_s=1800)
        return f"Queued as task {n}. It starts when Jarvis is free, and the result comes to Telegram.", ""
    raise HTTPException(404)


@app.post("/do/{action}")
async def do(action: str, request: Request):
    """Refuses anything that did not come from a button on this server's own pages."""
    body = await request.body()
    if len(body) > 10_000:
        raise HTTPException(413)
    f = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}
    origin = request.headers.get("origin")
    if (origin and origin not in ORIGINS) or request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403)
    back = f.get("back", "/")
    if not re.fullmatch(r"/[\w/-]*", back) or back.startswith("//"):
        back = "/"
    if not secrets.compare_digest(f.get("token", "").encode(), TOKEN.encode()):
        _flash[:] = [("This page was open from before a restart, so nothing was saved. Try again now.", "")]
        return RedirectResponse(back, status_code=303)
    _flash[:] = [await run_in_threadpool(_apply, action, f)]
    return RedirectResponse(back, status_code=303)


@app.middleware("http")
async def note_use(request: Request, call_next):
    if not request.url.path.startswith("/status"):  # the page asks for its own status box, that is not the user
        _seen[0] = time.time()
    return await call_next(request)


@app.get("/status")
def status_only():
    return HTMLResponse(items(state(*x) for x in ops()), headers=HEADERS)


@app.get("/static/{name}")
def static(name: str):
    kind = {"dashboard.css": "text/css", "dashboard.js": "text/javascript"}.get(name)
    if not kind:
        raise HTTPException(404)
    return Response((ROOT / "scripts" / name).read_text(encoding="utf-8"), media_type=kind, headers=HEADERS)


@app.get("/compare")
def compare(id: list[str] = Query(default=[])):
    by = {r["id"]: r for r in tracker.load()}
    rows = [by[i] for i in dict.fromkeys(id) if i in by][:MAX_COMPARE]
    if len(rows) < 2:
        return page("Compare", '<h1>Pick at least two jobs</h1><p>Tick them in the <a href="/queue">submit queue</a>, then press Compare.</p>')
    folders, scores = applied.folder_ids(), {r["id"]: score_of(r["id"]) for r in rows}

    def line(label, cell, value=None):
        """One row. With value, the highest job is marked best, unless all are equal."""
        vals = [value(r) for r in rows] if value else []
        top = max(vals) if vals and len(set(vals)) > 1 and max(vals) > 0 else None
        tds = []
        for r in rows:
            mark = " <b class=small>(best)</b>" if top is not None and value(r) == top else ""
            tds.append(f"<td>{cell(r) or '<span class=dim>not listed</span>'}{mark}</td>")
        return f"<tr><th scope=row>{label}</th>{''.join(tds)}</tr>"

    def part(r, name):
        return next(((g, t, w) for n, g, t, w in scores[r["id"]]["parts"] if n == name), None)

    def part_line(name):
        def cell(r):
            p = part(r, name)
            return f"<span class=num>{p[0]} of {p[1]}</span>{meter(p[0], p[1], name)}<span class='dim small'>{e(p[2])}</span>" if p else ""
        return line(name, cell)
    head = "".join(f'<th scope=col><a href="/job/{e(r["id"])}">{e(r["company"])}</a><br><span class=small>{e(r["role"])}</span></th>' for r in rows)
    body = ["<h1>Side by side</h1><div class=scroll><table class=cmp><thead><tr><td></td>" + head + "</tr></thead><tbody>",
            line("Score", lambda r: f"<span class=num>{e(r['fit_score'])}</span>", lambda r: num(r["fit_score"])),
            line("Pay", lambda r: e(r["pay"]), lambda r: hourly(r["pay"])),
            line("Where", lambda r: e(place(r))), line("Timing", lambda r: e(timing(r))),
            line("Main gap", lambda r: e(gap(r)) or "none noted"),
            line("Missing, required", lambda r: e(scores[r["id"]]["required"]) or "nothing"),
            line("Missing, preferred", lambda r: e(scores[r["id"]]["preferred"]) or "nothing"),
            line("Open questions", lambda r: str(len(answers.asks(folders[r["id"]]))) if r["id"] in folders else ""),
            line("Notes", lambda r: e(r["notes"]))] + [part_line(n) for n in PARTS.values()]
    body.append(line("Apply", lambda r: link(r["employer_url"], "Open the posting")) + "</tbody></table></div>"
                "<p class='dim small'>Best pay compares the low end of each range.</p>")
    return page("Compare", "".join(body))


# ---------- one job ----------
def _folder(job_id):
    d = applied.folder_ids().get(job_id)  # looked up by tracker id, never built from the address
    if d is None:
        raise HTTPException(404)
    return d


def _text(d, name):
    """A packet file without its own title line."""
    f = d / name
    return re.sub(r"\A\s*# .*\n", "", f.read_text(encoding="utf-8", errors="replace")) if f.is_file() else ""


def checklist(d, r, broken):
    if packet_audit.is_open(d):
        out = [("bad", "Resume fails the fact check. Do not submit it yet") if broken else
               ("good", "Every resume claim traces to your master resume")]
    else:
        out = [("none", f"This packet is filed under {e(d.parent.name)}")]
    v = tracker._age(r["verified_date"])
    out.append(("good" if v is not None and v <= 3 else "warn",
                f"Posting was open {days_ago(r['verified_date'])}" if v is not None else "Nobody checked that the posting is still open"))
    saved, seen = answers.load(), set()
    for topic, text in answers.asks(d):
        if (topic or text) in seen:
            continue
        seen.add(topic or text)
        if topic in saved:
            it = saved[topic]
            out.append(("warn" if answers.is_old(it) else "good", f"{e(it['question'])}<br><b>{e(it['answer'])}</b> "
                                                                  f"<span class='dim small'>you said on {e(it['verified'])}</span>"))
        elif topic:
            out.append(("warn", answer_form(topic, f"/job/{r['id']}")))
        else:
            out.append(("warn", e(text)))
    return out


def progress(d):
    """apply-state.json: how far the form got. It holds field labels only, never the values."""
    f = d / "apply-state.json"
    if not f.is_file():
        return ""
    try:
        s = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return panel("Form progress", "<p>The saved progress file cannot be read.</p>")
    kind = {"ready_for_review": "good", "submitted_by_user": "good"}.get(s.get("status"), "warn")
    rows = [state(kind, f"{e(str(s.get('status', '')).replace('_', ' ').capitalize())}. Page {e(s.get('page', '?'))}, "
                        f"{e(s.get('page_title', ''))}. {plural(len(s.get('filled') or []), 'field')} filled")]
    rows += [state("warn", f"<b>{e(h.get('field'))}</b><br>{e(h.get('reason'))}") for h in s.get("halts") or []]
    return panel("Form progress", items(rows))


@app.get("/job/{job_id}")
def job(job_id: str):
    d, rows = _folder(job_id), tracker.load()
    ready, a = ready_rows(rows, check=True)
    order = [r["id"] for r in ready]
    r = next((r for r in rows if r["id"] == job_id), None) or dict.fromkeys(tracker.COLS, "") | {"company": d.name}
    u, at = e(job_id), order.index(job_id) if job_id in order else -1
    more = [f'<a class=btn href="/file/{u}/{n}">{t}</a>' for n, t in (("resume.pdf", "Resume PDF"), ("resume.docx", "Resume Word")) if (d / n).is_file()]
    more += [f'<a href="/job/{e(order[at - 1])}">Previous packet</a>'] if at > 0 else []
    more += [f'<a href="/job/{e(order[at + 1])}">Next packet</a>'] if 0 <= at < len(order) - 1 else []
    facts = [x for x in (place(r), r["pay"] or "Pay not listed", timing(r)) if x]
    nxt = f"/job/{order[at + 1]}" if 0 <= at < len(order) - 1 else "/queue"
    decide = (act("applied", "I sent it", nxt, "gold", id=job_id) + act("skipped", "Skip it", nxt, id=job_id)) if r["status"] == "prepared" else ""
    body = [f"<h1>{e(r['company'])}</h1><p>{e(r['role'])}<br><span class=dim>{e('. '.join(facts))}</span></p>"
            f"<div class=row>{link(r['employer_url'], 'Open the posting', 'btn main')}{''.join(more)}</div><div class=review><div class=sticky>",
            f'<iframe title="Resume" src="/file/{u}/resume.pdf#toolbar=0&amp;navpanes=0&amp;view=FitH"></iframe>'
            if (d / "resume.pdf").is_file() else "<p>No resume PDF in this packet yet.</p>",
            "</div><div><section class=panel><h2>Check before you submit</h2>" + items(state(*c) for c in checklist(d, r, job_id in a["broken"]))
            + (f"<div class=row>{decide}</div><p class='dim small'>Press I sent it after you submit on the employer's page. You can undo it.</p>" if decide else "") + "</section>"]
    qa = [m for m in (re.match(r"\s*-\s*([^:]{2,120}):\s*(.+)", ln) for ln in _text(d, "answers.md").splitlines()) if m]
    if qa:
        body.append(panel("Answers for the form", "<dl class=qa>" + "".join(f'<dt>{e(m[1])}</dt><dd><span>{e(m[2])}</span>{copy(m[2])}</dd>' for m in qa) + "</dl>"))
    if _text(d, "gaps.md"):
        body.append(panel("Gaps and what to say", md(_text(d, "gaps.md"))))
    s = score_of(job_id)
    if s["parts"]:
        body.append(panel(f"Why it scored {e(r['fit_score'])}", "<dl class=parts>" + "".join(
            f"<dt>{e(n)}</dt><dd><span class=num>{g} of {t}</span>{meter(g, t, n)}<span class='dim small'>{e(w)}</span></dd>" for n, g, t, w in s["parts"])
            + "</dl>" + "".join(f"<p class=small><b>Missing, {k}:</b> {e(s[k])}</p>" for k in ("required", "preferred") if s[k])))
    body.append(progress(d))
    if _text(d, "cover_letter.md"):
        letter = re.sub(r"\*\*", "", _text(d, "cover_letter.md")).strip()
        body.append(panel("Cover letter " + copy(letter, "Copy letter"), md(_text(d, "cover_letter.md"))))
    for name, label in (("job.md", "Posting notes"), ("review.md", "Second reviewer"), ("changes.md", "Changes from the master resume"),
                        ("apply-log.md", "Form log")):
        if _text(d, name):
            body.append(f"<details><summary>{label}</summary>{md(_text(d, name))}</details>")
    body.append("</div></div>")
    for p in sorted(d.glob("*.png")):
        body.append(panel(e(p.name), f'<img alt="Screenshot {e(p.name)}" src="/file/{u}/{e(p.name)}">'))
    return page(r["company"], "".join(body))


# ---------- the other pages ----------
@app.get("/rejects")
def rejected(q: str = ""):
    rows = [r for r in reversed(rejects.load()) if q.lower() in " ".join(str(v) for v in r.values()).lower()]
    out = []
    for r in rows[:150]:
        url, extra = r.get("employer_url") or r.get("url") or "", ""
        if r.get("quote"):
            extra = f"<blockquote>{e(r['quote'])}</blockquote>"
        elif r["reason"].startswith("auto"):
            extra = "<div class='dim small'>No quote: rejected by company name, or before quotes were saved.</div>"
        if re.fullmatch(r"https?://[\w./?=&%:~+#@,-]+", url):
            extra += f"<details><summary class=small>Undo this reject</summary><code>python scripts/rejects.py restore \"{e(url)}\"</code></details>"
        out.append(f"<li><b>{e(r['company'])}</b>, {e(r['role'])} {link(url, 'posting')}<br>{e(r['reason'])} "
                   f"<span class='dim small'>{e(r['date'])}</span>{extra}</li>")
    return page("Rejected jobs", f"<h1>{plural(len(rows), 'rejected job')}</h1><p class=dim>Jarvis never shows these again. If the quoted words "
                "do not support the reason, it was a mistake: undo it and tell Jarvis.</p>"
                f'<form class=row><input type=search name=q value="{e(q)}" aria-label="Search rejected jobs" placeholder="Company or reason">'
                "<button>Search</button></form>" + items(out)
                + (f"<p class=dim>Showing the newest 150 of {len(rows)}. Search to narrow it down.</p>" if len(rows) > 150 else ""), "/rejects")


def new_employers(days=30):
    """Employers the scans and the search agents added by themselves."""
    import discover
    try:
        rows, total = discover.added(days), len(json.loads(discover.watchlist_file().read_text(encoding="utf-8"))["employers"])
    except (OSError, ValueError):
        return ""
    head = f"<p class='dim small'>Jarvis checks {total} employers. It found these {len(rows)} by itself in the last {days} days.</p>"
    by = sorted(rows, key=lambda r: (r["added"], r["company"].lower()), reverse=False)
    return panel("New employers", head + (f"<details><summary>Show all {len(rows)}</summary>" + items(
        f"<li><b>{e(r['company'])}</b> <span class=dim>{e(r['ats'])}</span><br><span class='dim small'>{e(r.get('why'))}</span></li>" for r in by)
        + "</details>" if rows else "<p class=small>None yet.</p>"))


@app.get("/sources")
def sources():
    rows, fresh = source_health.summary(), new_employers()
    if not rows:
        return page("Job sources", "<h1>Job sources</h1><p>Nothing logged yet. Each scan now writes down how every board answered, "
                    "so this fills up after the next one.</p>" + fresh, "/sources")

    def kind(s):
        return f"<span class=dim>{e(s['source'].split(':')[-1])}</span>"
    body = [f"<h1>{sum(s['state'] == 'ok' for s in rows)} of {len(rows)} job sources are fine</h1><p class=dim>Broken means errors "
            f"{source_health.BROKEN_DAYS} days in a row. Quiet means no jobs for {source_health.SILENT_DAYS} days, which can be normal "
            "for a small employer.</p>", fresh]
    for st, icon, title in (("broken", "bad", "Broken"), ("error", "warn", "Failed last time"), ("silent", "none", "Quiet")):
        part = [s for s in rows if s["state"] == st]
        if part:
            body.append(panel(f"{title}: {len(part)}", items(state(icon, f"<b>{e(s['name'])}</b> {kind(s)}<br><span class=small>"
                        f"{e(source_health.said(s))}. Checked {when(s['checked'])}</span>") for s in part)))
    body.append("<details><summary>Working sources</summary><div class=scroll><table><thead><tr><th>Source</th><th>Type</th>"
                "<th>Jobs last time</th><th>Checked</th></tr></thead><tbody>" + "".join(
                    f"<tr><td>{e(s['name'])}</td><td>{kind(s)}</td><td class=num>{e(s['count'])}</td><td class=num>{when(s['checked'])}</td></tr>"
                    for s in rows if s["state"] == "ok") + "</tbody></table></div></details>")
    return page("Job sources", "".join(body), "/sources")


@app.get("/activity")
def activity():
    import daily
    import runlog
    last, trs = daily._load(), []
    said = {"ok": "Finished", "running": "Running", "no_output": "No answer"}
    for started, source, status, secs, error, result in runs(20):
        fine = status in ("ok", "running")
        text = said.get(status, status.capitalize())
        detail = text if fine else f"<b>{e(text)}</b><br><span class=small>{e(run_error(status, error, result))}</span>"
        took = f"{secs / 60:.0f} min" if secs and secs >= 60 else f"{secs:.0f} s" if secs else ""
        trs.append(f"<tr><td class=num>{when(started)}</td><td>{e(source.replace('scheduled:', 'Scheduled '))}</td><td>{detail}</td><td class=num>{took}</td></tr>")
    names = {"fresh_jobs": "New-job alert", "fresh_jobs_pm": "Evening job alert", "drill": "Interview question",
             "alerts": "Deadlines and self-check"}
    return page("Activity", "<h1>Activity</h1><div class=cols><div>" + panel("Claude runs", "<div class=scroll><table><thead><tr><th>Started</th>"
                "<th>What</th><th>Result</th><th>Time</th></tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>") + "</div><aside>"
                + status_box() + panel("Daily Telegram messages", items(
                    f"<li>{e(names.get(k, k))} after {t}<br><span class='dim small'>last sent {e(last.get(k, 'never'))}</span></li>" for k, t in daily.SCHEDULE.items()))
                + panel("Claude use", "".join(f"<p class=small>{e(ln)}</p>" for ln in runlog.usage(7).splitlines())) + "</aside></div>", "/activity")


@app.get("/file/{job_id}/{name}")
def file(job_id: str, name: str):
    f = next((p for p in _folder(job_id).iterdir() if p.is_file() and p.name == name and p.suffix.lower() in TYPES), None)
    if f is None:
        raise HTTPException(404)
    return FileResponse(f, media_type=TYPES[f.suffix.lower()],
                        # the browser's own PDF viewer breaks under the page rules, so files get only the basics
                        headers={k: v for k, v in HEADERS.items() if k != "Content-Security-Policy"}
                        | {"Content-Security-Policy": "frame-ancestors 'self'"})


def _up():
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/static/dashboard.css", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def open_in_browser(wait=15):
    """For the double-click file: start the server in this process if it is not up, then show the page."""
    import threading
    import webbrowser
    import uvicorn
    if _up():
        webbrowser.open(f"http://127.0.0.1:{PORT}")
        return
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="error", log_config=None))

    def watch():
        t0 = time.time()
        while not _up() and time.time() - t0 < wait:
            time.sleep(0.3)
        webbrowser.open(f"http://127.0.0.1:{PORT}")
        _seen[0] = time.time()
        while time.time() - _seen[0] < IDLE_HOURS * 3600:
            time.sleep(60)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()


if __name__ == "__main__":
    if "--open" in sys.argv:
        open_in_browser()
    else:
        import uvicorn
        print(f"Open http://127.0.0.1:{PORT}  (Ctrl+C stops it)")
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
