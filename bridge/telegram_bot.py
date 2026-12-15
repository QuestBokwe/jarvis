#!/usr/bin/env python3
"""Telegram front door for Jarvis.

Runs on your PC. It POLLS Telegram, so no inbound ports and no public IP.
Each message from YOU becomes one logged headless Claude run in this folder
(scripts/jarvis_run.py). Anyone else is silently ignored.
"""
import asyncio
import logging
import logging.handlers
import os
import re
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from telegram import BotCommand, BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import answers  # noqa: E402
import daily  # noqa: E402
import drill  # noqa: E402
import fresh_alert  # noqa: E402
import health  # noqa: E402
import jarvis_run  # noqa: E402
import local_llm  # noqa: E402
import memory  # noqa: E402
import preflight  # noqa: E402
import quick  # noqa: E402
import remind  # noqa: E402
import runlog  # noqa: E402
import start_bridge  # noqa: E402
import taskq  # noqa: E402
import voice  # noqa: E402

load_dotenv(ROOT / ".env")
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ALLOWED_ID = int(os.environ["TELEGRAM_USER_ID"])

log = logging.getLogger("jarvis")


def setup_logging():
    """logs/bridge.log, 2 MB at most plus two old copies (it had grown to 19.5 MB by 2026-12-14)."""
    (ROOT / "logs").mkdir(exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(ROOT / "logs" / "bridge.log", maxBytes=2_000_000, backupCount=2,
                                                     encoding="utf-8")]
    if sys.stderr and sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=handlers)


# httpx logs every request URL at INFO, and Telegram URLs contain the bot token. Keep it out of logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)  # job-run noise every 15 seconds
run_lock = asyncio.Lock()
busy = {}  # what holds run_lock: {"what": text, "since": epoch seconds}
last_chat = [0.0]  # when the user last wrote, so background tasks wait for a quiet moment
IDLE_SECONDS = 120
STARTED = time.time()
local_lock = asyncio.Lock()  # separate from Claude, so local chat never waits on a Claude run
MODE_FILE = ROOT / "data" / "chat_mode.txt"  # "local" or "claude": where plain messages go


def get_mode() -> str:
    try:
        return "local" if MODE_FILE.read_text().strip() == "local" else "claude"
    except OSError:
        return "claude"

# Messages the user sends are trusted. Content Jarvis reads from email or the web is not.
CHANNEL_NOTE = (
    "[Channel: Telegram, message typed by the user himself. Reply for a phone screen: "
    "short, lists, no tables, under 250 words unless he asked for detail.]\n\n"
)


def keyboard(rows):
    return InlineKeyboardMarkup([[InlineKeyboardButton(t, callback_data=d) for t, d in row] for row in rows]) if rows else None


async def send_long(update: Update, text: str, buttons=None):
    """update.effective_message also works for a pressed button, where update.message is empty."""
    parts = [text[i:i + 3900] for i in range(0, len(text), 3900)] or ["(empty)"]
    for i, part in enumerate(parts):
        await update.effective_message.reply_text(part, disable_web_page_preview=True,
                                                  reply_markup=keyboard(buttons) if i == len(parts) - 1 else None)


class holding:
    """async with holding("chat"): one Claude run at a time, and /status can say which one."""
    def __init__(self, what):
        self.what = what

    async def __aenter__(self):
        await run_lock.acquire()
        busy.update(what=self.what, since=time.time())

    async def __aexit__(self, *exc):
        busy.clear()
        run_lock.release()


def authorized(update: Update) -> bool:
    return bool(update.effective_user and update.effective_user.id == ALLOWED_ID
                and update.effective_chat.type == "private")


async def ask(update: Update, prompt: str):
    last_chat[0] = time.time()
    if run_lock.locked():
        await update.effective_message.reply_text(f"Busy with {busy.get('what', 'something')}. Yours is next. /status")
    async with holding("your message"):
        await update.effective_chat.send_action(ChatAction.TYPING)
        log.info("prompt: %s", prompt[:120])
        res = await asyncio.to_thread(jarvis_run.run, CHANNEL_NOTE + prompt, "telegram",
                                      True, prompt)
        last_chat[0] = time.time()
        await send_long(update, res["text"])


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    if get_mode() == "local":
        await local_reply(update, update.message.text)
    else:
        await ask(update, update.message.text)


async def cmd_new(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if authorized(update):
        jarvis_run.reset_session()
        await update.message.reply_text("Fresh conversation started. Memory files are untouched.")


async def cmd_local(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/local text   chat with the model on this PC. No Claude run, no tools, no memory, costs nothing."""
    if authorized(update):
        await local_reply(update, " ".join(ctx.args))


async def local_reply(update: Update, text: str):
    async with local_lock:
        await update.message.chat.send_action(ChatAction.TYPING)
        reply = await asyncio.to_thread(local_llm.chat, text)
    await send_long(update, reply)


async def cmd_mode(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/mode local   plain messages go to the local model.   /mode claude   back to Jarvis.   /mode   show."""
    if not authorized(update):
        return
    want = (ctx.args[0].lower() if ctx.args else "")
    if want in ("local", "claude"):
        MODE_FILE.parent.mkdir(parents=True, exist_ok=True)
        MODE_FILE.write_text(want)
    mode = get_mode()
    other = "claude" if mode == "local" else "local"
    who = "your local model (no tools, no memory)" if mode == "local" else "Jarvis on Claude"
    await update.message.reply_text(f"Mode: {mode}. Plain messages go to {who}.\nSwitch: /mode {other}")


async def cmd_localnew(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if authorized(update):
        local_llm.reset()
        await update.message.reply_text("Local chat history cleared.")


async def cmd_usage(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if authorized(update):  # no Claude run, costs nothing
        await send_long(update, runlog.usage(7))


async def cmd_runs(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if authorized(update):
        await send_long(update, runlog.recent(8))


async def cmd_check(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if authorized(update):
        await send_long(update, preflight.format_report(await asyncio.to_thread(preflight.run_checks, True)))


async def cmd_brief(update, ctx):
    if authorized(update):
        await ask(update, "Use the brief skill.")


async def cmd_jobs(update, ctx):
    if authorized(update):
        await ask(update, "Use the inbox-triage skill with 2 days, then the daily-digest skill. Drafts only.")


async def cmd_remind(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/remind 30m text   |   /remind daily 08:00 text   |   /remind 2026-11-12T15:00 text"""
    if not authorized(update):
        return
    try:
        item = remind.add(*quick.parse_remind(ctx.args))
    except ValueError as e:
        await update.message.reply_text(str(e))
        return
    await update.message.reply_text(f"Reminder set: {remind.line(item)}")


async def cmd_reminders(update, ctx):
    if authorized(update):
        await send_long(update, *quick.reminders())


async def cmd_help(update, ctx):
    if authorized(update):
        await send_long(update, quick.HELP)


async def cmd_prepared(update, ctx):
    if authorized(update):
        await send_long(update, *await asyncio.to_thread(quick.prepared))


async def cmd_due(update, ctx):
    if authorized(update):
        await send_long(update, await asyncio.to_thread(quick.due))


async def cmd_applied(update, ctx):
    if authorized(update):
        await send_long(update, *await asyncio.to_thread(quick.mark, " ".join(ctx.args), "applied"))


async def cmd_skip(update, ctx):
    if authorized(update):
        await send_long(update, *await asyncio.to_thread(quick.mark, " ".join(ctx.args), "skipped"))


async def cmd_todo(update, ctx):
    if authorized(update):
        await send_long(update, quick.todo(" ".join(ctx.args)))


async def cmd_note(update, ctx):
    if authorized(update):
        await send_long(update, quick.note(" ".join(ctx.args)))


async def cmd_answers(update, ctx):
    if authorized(update):
        await send_long(update, await asyncio.to_thread(answers.report))


async def cmd_answer(update, ctx):
    """/answer sql I used it in my database class"""
    if not authorized(update):
        return
    if len(ctx.args) < 2:
        await send_long(update, "Usage: /answer sql I used it in class. See /answers for the open questions.")
        return
    try:
        said = answers.add(ctx.args[0], " ".join(ctx.args[1:]))
    except ValueError as e:
        said = str(e)
    await send_long(update, said)


def ago(seconds):
    m = int(seconds // 60)
    return f"{m // 60}h {m % 60}m" if m >= 60 else f"{m}m" if m else "under a minute"


async def cmd_status(update, ctx):
    """What holds the line right now. Works while a run is going."""
    if not authorized(update):
        return
    out = [f"Busy: {busy['what']}, {ago(time.time() - busy['since'])} so far." if busy else "Free. Nothing running here."]
    with runlog._conn() as c:
        rows = c.execute("SELECT source, started FROM runs WHERE status='running' AND source LIKE 'scheduled:%'").fetchall()
    import run_task
    now = run_task.running_stage()
    if now:
        out.append(f"Scheduled {now['task']}: {now['stage']}, since {now['since'][11:16]}.")
        rows = [r for r in rows if r[0] != f"scheduled:{now['task']}"]
    out += [f"Scheduled run: {src.split(':', 1)[1]}, started {when[11:16]}." for src, when in rows]
    waiting = [ln for ln in taskq.listing(50).splitlines() if " queued " in ln]
    out += [f"{len(waiting)} background task(s) waiting. They run once you have been quiet for 2 minutes."] if waiting else []
    out.append(f"Bridge up {ago(time.time() - STARTED)}. Plain messages go to {get_mode()}.")
    await send_long(update, "\n".join(out))


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """A pressed button. Buttons change only the tracker, the reject list and reminders, never a website."""
    q = update.callback_query
    if not authorized(update):
        return
    await q.answer()
    action, _, arg = (q.data or "").partition(":")
    if action in ("ap", "sk"):
        await send_long(update, *await asyncio.to_thread(quick.mark, arg, "applied" if action == "ap" else "skipped"))
    elif action == "un":
        await send_long(update, await asyncio.to_thread(quick.undo, arg))
    elif action == "fx":
        await send_long(update, quick.skip_fresh(arg))
    elif action == "fs":
        prompt = quick.score_prompt(arg)
        if prompt:
            await update.effective_message.reply_text("Scoring it from the employer page. A few minutes.")
            await ask(update, prompt)
        else:
            await send_long(update, "That alert is too old.")
    elif action == "rd":
        await q.edit_message_text(f"Done: {(q.message.text or '').removeprefix('Reminder: ')}")
    elif action in ("r1", "r24"):
        it = remind.snooze(arg, timedelta(hours=1 if action == "r1" else 24))
        await q.edit_message_text(f"Snoozed until {it['when'][:16].replace('T', ' ')}: {it['text']}" if it else "That reminder is gone.")
    elif action == "rc":
        it = remind.cancel(arg)
        await send_long(update, f"Cancelled: {it['text']}" if it else "Already gone.")


async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Voice message -> text on this PC -> same path as a typed message."""
    if not authorized(update):
        return
    v = update.message.voice
    if not await asyncio.to_thread(voice.ready):
        await update.message.reply_text("Voice is not installed yet. Type it for now, or tell me in the app to install it.")
        return
    if v.duration > voice.MAX_SECONDS:
        await update.message.reply_text("That is over 5 minutes. Send a shorter one.")
        return
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "voice.ogg"
        await (await v.get_file()).download_to_drive(f)
        text = await asyncio.to_thread(voice.transcribe, f)
    if not text:
        await update.message.reply_text("I could not make out any words.")
        return
    await update.message.reply_text(f"Heard: {text[:1000]}")
    if get_mode() == "local":
        await local_reply(update, text)
    else:
        await ask(update, text)


async def cmd_mem(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/mem words   search memory.   /mem   show everything Jarvis reads first. No Claude run."""
    if not authorized(update):
        return
    if ctx.args:
        rows = memory.search(" ".join(ctx.args))
        await send_long(update, "\n".join(memory._fmt(r) for r in rows) or "Nothing found.")
    else:
        await send_long(update, memory.context(3500))


async def cmd_forget(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text("Usage: /forget 12   (find the number with /mem words)")
        return
    ok = memory.forget(int(ctx.args[0]))
    await update.message.reply_text(f"Memory #{ctx.args[0]} deleted." if ok else f"No memory #{ctx.args[0]}.")


async def cmd_task(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/task [agent:] prompt   queue a background task. Example: /task research: compare BTL1 and CySA+"""
    if not authorized(update):
        return
    text = " ".join(ctx.args).strip()
    agent = None
    m = re.match(r"([a-z-]+):\s*(.+)", text, re.S)
    if m and m[1] in taskq.AGENTS:
        agent, text = m[1], m[2]
    try:
        tid = taskq.add(text, "telegram", agent)
    except ValueError as e:
        await update.message.reply_text(f"Usage: /task research: your question ({e})")
        return
    await update.message.reply_text(f"Task #{tid} queued{' for ' + agent if agent else ''}. /tasks to see it, /cancel {tid} to stop it.")


async def cmd_tasks(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if authorized(update):  # no Claude run, costs nothing
        await send_long(update, taskq.listing(10))


async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text("Usage: /cancel 12")
        return
    await update.message.reply_text(await asyncio.to_thread(taskq.cancel, int(ctx.args[0])))


async def work_queue(ctx: ContextTypes.DEFAULT_TYPE):
    """Runs one queued task when nothing else runs and the user has been quiet for 2 minutes, so a long
    task does not start in the middle of a chat. Same lock as chat: one Claude at a time."""
    if run_lock.locked() or time.time() - last_chat[0] < IDLE_SECONDS:
        return
    async with holding("a background task (/tasks, /cancel to stop it)"):
        t = await asyncio.to_thread(taskq.work_one)
    if t:
        await send_chunks(ctx, f"Task #{t['id']} {t['status']}.\n{t['result'] or ''}")


async def deliver_reminders(ctx: ContextTypes.DEFAULT_TYPE):
    """Marked as sent only after Telegram took it. If the PC is offline, the next try is in 30 seconds."""
    for it in remind.due():
        try:
            await ctx.bot.send_message(ALLOWED_ID, f"Reminder: {it['text']}", reply_markup=keyboard(
                [[("Done", f"rd:{it['id']}"), ("1 hour", f"r1:{it['id']}"), ("Tomorrow", f"r24:{it['id']}")]]))
        except Exception as e:
            log.warning("reminder %s not sent yet: %s", it["id"], type(e).__name__)
            return
        remind.delivered(it["id"])


async def push_fresh(ctx: ContextTypes.DEFAULT_TYPE):
    """Fresh-job alerts (07:30 and 17:00). Its own job and its own process, so a slow job site
    never delays anything else. The evening alert only has jobs the morning one did not."""
    for name in ("fresh_jobs", "fresh_jobs_pm"):
        if not daily.due(name):
            continue
        daily.mark(name)  # mark first: a crash must not resend every 10 minutes
        try:
            text = await asyncio.to_thread(fresh_alert.build_limited)
            if text:
                await send_chunks(ctx, text, quick.fresh_buttons())
        except Exception as e:
            log.exception("fresh alert failed")
            await ctx.bot.send_message(ALLOWED_ID, f"Fresh-job alert failed: {type(e).__name__}. Try /fresh later.")


async def daily_pushes(ctx: ContextTypes.DEFAULT_TYPE):
    """Interview question (08:00), then deadlines and self-checks (08:15). Scripts only, no Claude run."""
    if daily.due("drill"):
        daily.mark("drill")
        try:
            await ctx.bot.send_message(ALLOWED_ID, drill.next_question())
        except Exception:
            log.exception("drill failed")
    if daily.due("alerts"):
        daily.mark("alerts")
        for name, make in (("deadlines", quick.deadline_alert), ("health", lambda: daily.update(health.alert))):
            try:
                text = await asyncio.to_thread(make)
                if text:
                    await send_chunks(ctx, text)
            except Exception:
                log.exception("%s alert failed", name)


async def send_chunks(ctx, text, buttons=None):
    parts = [text[i:i + 3900] for i in range(0, len(text), 3900)]
    for i, part in enumerate(parts):
        await ctx.bot.send_message(ALLOWED_ID, part, disable_web_page_preview=True,
                                   reply_markup=keyboard(buttons) if i == len(parts) - 1 else None)


async def cmd_q(update, ctx):
    if authorized(update):
        await send_long(update, drill.next_question())


async def cmd_a(update, ctx):
    if authorized(update):
        await send_long(update, drill.answer())


async def cmd_got(update, ctx):
    if authorized(update):
        await send_long(update, drill.grade("ok"))


async def cmd_miss(update, ctx):
    if authorized(update):
        await send_long(update, drill.grade("miss"))


async def cmd_fresh(update, ctx):
    """Fresh-job alert on demand (about a minute)."""
    if authorized(update):
        await update.message.reply_text("Checking, a few minutes.")
        try:
            text = await asyncio.to_thread(fresh_alert.build_limited)
        except Exception as e:
            log.exception("/fresh failed")
            text = f"That did not work ({type(e).__name__}). Try again later."
            await send_long(update, text)
            return
        await send_long(update, text or "No new jobs since the last alert.", quick.fresh_buttons() if text else None)


async def set_menu(bot):
    """Fill Telegram's "/" menu, only in the user's own chat. A failure never stops the bridge."""
    try:
        await bot.set_my_commands([BotCommand(n, d) for n, d in quick.MENU], scope=BotCommandScopeChat(ALLOWED_ID))
        log.info("menu: %d commands", len(quick.MENU))
    except Exception as e:
        log.warning("menu not set: %s", type(e).__name__)


async def on_start(app: Application):
    await set_menu(app.bot)
    stale = runlog.mark_stale() + taskq.mark_stale()
    results = preflight.run_checks(bridge=True)
    log.info("preflight:\n%s", preflight.format_report(results))
    problems = [x for x in results if x[0] != "PASS"]
    if problems or stale:
        msg = "Jarvis bridge started.\n" + preflight.format_report(problems)
        if stale:
            msg += f"\n{stale} earlier run(s) were interrupted (PC restart or crash)."
        await app.bot.send_message(ALLOWED_ID, msg[:3900])


def main():
    if not start_bridge.claim():
        sys.exit("Another Jarvis bridge is already running. Stop it first: python scripts/start_bridge.py stop")
    setup_logging()
    app = Application.builder().token(TOKEN).post_init(on_start).build()
    for name, fn in (("new", cmd_new), ("brief", cmd_brief), ("jobs", cmd_jobs), ("remind", cmd_remind),
                     ("usage", cmd_usage), ("runs", cmd_runs), ("check", cmd_check),
                     ("task", cmd_task), ("mem", cmd_mem), ("forget", cmd_forget), ("tasks", cmd_tasks), ("cancel", cmd_cancel),
                     ("local", cmd_local), ("localnew", cmd_localnew), ("mode", cmd_mode),
                     ("q", cmd_q), ("a", cmd_a), ("got", cmd_got), ("miss", cmd_miss), ("fresh", cmd_fresh),
                     ("help", cmd_help), ("start", cmd_help), ("prepared", cmd_prepared), ("due", cmd_due),
                     ("applied", cmd_applied), ("skip", cmd_skip), ("todo", cmd_todo), ("note", cmd_note),
                     ("reminders", cmd_reminders), ("status", cmd_status),
                     ("answers", cmd_answers), ("answer", cmd_answer)):
        # block=False: a long Claude run must not hold up /status, /cancel or a quick note.
        app.add_handler(CommandHandler(name, fn, block=False))
    app.add_handler(CallbackQueryHandler(on_button, block=False))
    app.add_handler(MessageHandler(filters.VOICE, on_voice, block=False))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text, block=False))
    app.job_queue.run_repeating(deliver_reminders, interval=30, first=10)
    app.job_queue.run_repeating(work_queue, interval=15, first=20)
    app.job_queue.run_repeating(daily_pushes, interval=600, first=60)
    app.job_queue.run_repeating(push_fresh, interval=600, first=90)
    log.info("Jarvis bridge up. Allowed user id: %s", ALLOWED_ID)
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
