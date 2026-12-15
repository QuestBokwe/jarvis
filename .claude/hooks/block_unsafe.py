#!/usr/bin/env python3
"""PreToolUse hook v2: deterministic brakes for Jarvis. Exit 2 blocks, 0 allows.

Email and sharing
  Drafts yes. Send, reply, forward, trash, delete, share: always blocked.

Browser (Playwright), state-aware
  - Page JavaScript tools: always blocked (they can submit a form directly).
  - Only http and https pages may be opened (no file:, javascript:, data:).
  - Final-submit buttons (Submit, Finish, Easy Apply, Quick Apply, Send application,
    payment buttons): always blocked.
  - "Apply": allowed to OPEN a form, blocked once anything has been typed, selected,
    or uploaded on the page (then it behaves like a final submit). browser_navigate
    resets that state.
  - Next, Continue, Save, Update, Add: allowed. This is what lets a multi-page form
    get past page 1.
  - Enter key and browser_type submit=true: blocked (both submit a form from a field).
  - Account creation (Create account, Sign up, Register) and consent (I agree,
    Accept): blocked. These need the user.
  - What a click really targets is read from the newest Playwright snapshot by ref,
    so a misleading element description cannot hide a Submit button.

Permission levels (Stage B). Every tool call has a level; the run has a ceiling.
  1 read only    2 reversible local prep (drafts, typing into forms, labels)
  3 external action (send, submit, calendar write, any unknown tool)
  4 sensitive or destructive (delete, share, account creation, consent, page JS)
JARVIS_MAX_LEVEL sets the ceiling for the run (default 2, so level 3 and 4 are blocked).
Level 4 is never allowed by this hook. Email send/reply/forward stay blocked at every
ceiling until the approval flow exists (Stage D).

JARVIS_ALLOW_SUBMIT=1 lifts ONLY the submit, Enter, and Apply-after-typing blocks, for
one supervised session. Account creation, consent, email send, and page JS stay blocked.

Money and credentials: tools that order, pay, refund, spend ad budget, or log in with a
password (CJ MCP create_order, add_to_cart, verify_credentials, ...) are level 4: always blocked.

File uploads: only .pdf, .docx and .txt files inside data/applications/ or data/resumes/ may be
attached to a page, so a web page can never trick a run into uploading .env or profile.json (2026-12-14).

Every decision is appended to logs/hook_decisions.jsonl (time, tool, element label,
decision, reason). Typed text and field values are never logged.
Fails closed on unreadable input.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
DIR = Path(os.environ.get("JARVIS_HOOK_DIR") or ROOT / "logs")
SNAP_DIR = Path(os.environ.get("JARVIS_SNAPSHOT_DIR") or ROOT / ".playwright-mcp")
LOG = DIR / "hook_decisions.jsonl"
LOG_MAX = 2_000_000  # then it becomes hook_decisions.jsonl.1 (one old copy kept)
UPLOAD_DIRS = (ROOT / "data" / "applications", ROOT / "data" / "resumes")
UPLOAD_EXT = {".pdf", ".docx", ".txt"}
STATE = DIR / "browser_state.json"

EMAIL_BLOCK = ("send", "reply", "forward", "trash", "delete", "share",
               "mark_message_spam", "mark_thread_spam")
EMAIL_OK = {"create_draft", "update_draft", "list_drafts", "get_draft"}
JS_TOOLS = {"browser_run_code_unsafe", "browser_evaluate"}
DIRTY_TOOLS = {"browser_type", "browser_fill_form", "browser_select_option", "browser_file_upload"}

SUBMIT = (r"\bsubmit", r"\bsend\s+(my\s+)?application\b", r"\bfinish\b",
          r"\bcomplete\s+(my\s+)?application\b", r"\bconfirm\s+and\s+(send|apply)\b",
          r"\beasy[\s-]*apply\b", r"\bquick[\s-]*apply\b", r"\b(1|one)[\s-]*click\b", r"\bapply\s+with\b")
# Payment and order buttons: blocked at every level, JARVIS_ALLOW_SUBMIT does not lift these.
PAY_BUTTON = (r"\bplace\s+(my\s+)?order\b", r"\bbuy\s+now\b", r"\bpay\b", r"\bcheck\s*out\b",
              r"\bcomplete\s+(my\s+)?(purchase|order|payment)\b", r"\bconfirm\s+(and\s+)?pay", r"\bpurchase\b")
APPLY = r"\bapply\b"
ACCOUNT = (r"\bcreate\s+(an\s+|your\s+|new\s+)*account\b", r"\bsign[\s-]*up\b", r"\bregister\b")
CONSENT = (r"\b(i\s+)?(agree|accept|consent)\b",)
READ_VERB = re.compile(r"^(get|list|search|read|find|fetch|query|view|check(_|$)|calculate|lookup|connection_status|status)")
# Money, orders, ad spend, and credential tools (CJ MCP, Shopify, ads servers). Level 4 = never by the hook,
# at any ceiling, even with JARVIS_ALLOW_SUBMIT. The user does these themselves.
MONEY_NAMES = {"create_order", "add_to_cart", "merge_orders", "create_dispute", "cancel_dispute",
               "verify_credentials", "create_service_order", "resubmit_service_order", "apply_service_product",
               "update_service_product_inventory_cost", "cancel_service_order", "add_service_order_tracking_numbers"}
MONEY_RE = re.compile(r"(^|_)(pay|payment|purchase|checkout|buy|refund|transfer|charge|payout)(_|$)"
                      r"|^(create|update|set|edit|pause|enable|launch)_(campaign|budget|bid|ad|adset|ad_set|ad_group)s?(_|$)")
READ_ONLY_PREFIX = re.compile(r"^(get|list|search|query|view|fetch|find|read)_")
LABEL_VERB = re.compile(r"^(create_label|update_label|label|unlabel|apply_sensitive)")
BROWSER_L1 = {"browser_navigate", "browser_snapshot", "browser_take_screenshot", "browser_wait_for",
              "browser_tabs", "browser_navigate_back", "browser_hover", "browser_close",
              "browser_console_messages", "browser_network_requests",
              "preview_start", "navigate", "get_page_text", "read_page", "find", "tabs_context"}
# Desktop-app UI tools: task list, wrap-up box, chapters, panes, inline widgets.
# They only change what the user sees in the app, never anything outside it. Matched by FULL
# name so a look-alike tool on another server stays level 3. Session control, settings,
# and anything that starts, stops, or deletes stays out of this list.
APP_UI = {"mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up", "mcp__ccd_session__mark_chapter",
          "mcp__ccd_view__show_pane", "mcp__ccd_view__close_pane", "mcp__ccd_view__get_layout",
          "mcp__ccd_view__set_transcript_view", "mcp__visualize__read_me", "mcp__visualize__show_widget"}
ENTER = re.compile(r"(^|\+)(enter|return|numpadenter)$")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(tool, decision, reason="", element="", dirty=None, level=None):
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        rec = {"ts": _now(), "tool": tool, "decision": decision}
        if reason:
            rec["reason"] = reason
        if element:
            rec["element"] = element[:80]
        if dirty is not None:
            rec["dirty"] = dirty
        if level is not None:
            rec["level"] = level
        try:
            if LOG.exists() and LOG.stat().st_size > LOG_MAX:
                LOG.replace(LOG.with_name(LOG.name + ".1"))
        except OSError:
            pass  # rotation is a nicety, the record below still gets written
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:
        pass


def deny(tool, reason, element="", dirty=None, level=None):
    log(tool, "block", reason, element, dirty, level)
    print(f"Blocked by Jarvis: {reason} Stop, add it to the halt list, and tell the user what to click.",
          file=sys.stderr)
    return 2


def read_dirty():
    try:
        return bool(json.loads(STATE.read_text(encoding="utf-8")).get("dirty", True))
    except FileNotFoundError:
        return False
    except Exception:
        return True  # unreadable state: assume the page has data on it (fail safe)


def write_dirty(v):
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"dirty": v, "updated": _now()}), encoding="utf-8")
    except Exception:
        pass


def resolve_ref(ref):
    """Look up the accessible name of a snapshot ref in the newest Playwright snapshot."""
    if not ref or not isinstance(ref, str) or not SNAP_DIR.is_dir():
        return ""
    try:
        files = sorted(SNAP_DIR.glob("page-*.yml"), key=lambda p: p.stat().st_mtime)
        if not files:
            return ""
        lines = files[-1].read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return ""
    tag = f"[ref={ref}]"
    for i, line in enumerate(lines):
        if tag in line:
            parts = re.findall(r'"([^"]*)"', line.split(tag)[0])
            tail = re.search(r"\]:\s+(.+)$", line)
            if tail:
                parts.append(tail.group(1))
            indent = len(line) - len(line.lstrip())
            for nxt in lines[i + 1:i + 8]:
                if len(nxt) - len(nxt.lstrip()) <= indent:
                    break
                parts += re.findall(r'"([^"]*)"', nxt)
                t = re.search(r"\]:\s+(.+)$", nxt)
                if t:
                    parts.append(t.group(1))
            return " ".join(parts)
    return ""


def ceiling(optin):
    try:
        c = int(os.environ.get("JARVIS_MAX_LEVEL", "2"))
    except ValueError:
        c = 2  # junk value: use the safe default
    c = min(max(c, 1), 3)  # level 4 is never allowed by the hook
    return max(c, 3) if optin else c


def level_of(tool):
    """Level of a non-browser MCP tool. Unknown tools are level 3 (fail safe)."""
    if tool in BROWSER_L1:
        return 1
    if tool in EMAIL_OK:
        return 2
    if any(re.search(v, tool) for v in ("trash", "delete", "share", "spam")):
        return 4
    if READ_VERB.search(tool):
        return 1
    if LABEL_VERB.search(tool):
        return 2
    return 3


def any_match(patterns, text):
    return any(re.search(p, text) for p in patterns)


def bad_upload(inp):
    """First file that may not be attached to a page, or ''. Links and '..' are resolved first."""
    paths = []
    for k in ("paths", "path", "files", "file"):
        v = inp.get(k)
        paths += v if isinstance(v, list) else [v] if v else []
    for p in paths:
        try:
            full = (ROOT / str(p)).resolve()  # an absolute p replaces ROOT
        except Exception:
            return str(p)
        inside = any(full.is_relative_to(d.resolve()) for d in UPLOAD_DIRS)
        # ":" after the drive letter is an alternate data stream ("notes.env:x.pdf").
        if not inside or full.suffix.lower() not in UPLOAD_EXT or ":" in str(full)[2:]:
            return full.name or str(p)
    return ""


def browser_rules(tool, inp, optin):
    dirty = read_dirty()

    if ceiling(optin) < 2 and tool not in BROWSER_L1:
        return deny(tool, "this run is read-only (level 1). Filling or clicking is level 2.", level=2)

    if tool == "browser_navigate":
        url = str(inp.get("url", ""))
        scheme = urlparse(url).scheme.lower()
        if scheme not in ("http", "https") and url != "about:blank":
            return deny(tool, "only http and https pages may be opened.", url[:60])
        write_dirty(False)
        log(tool, "allow", element=url[:60])
        return 0

    if tool == "browser_tabs":
        if str(inp.get("action", "")).lower() == "new":
            write_dirty(False)
        log(tool, "allow")
        return 0

    if tool == "browser_press_key":
        key = str(inp.get("key", "")).lower()
        if ENTER.search(key) and not optin:
            return deny(tool, "Enter submits a form from a field. Use Tab to move between fields.", key, dirty)
        log(tool, "allow", element=key, dirty=dirty)
        return 0

    if tool == "browser_type":
        if inp.get("submit") and not optin:
            return deny(tool, "browser_type with submit=true presses Enter and can submit the form.", "", dirty)
        write_dirty(True)
        log(tool, "allow", element=str(inp.get("element", "")), dirty=True)
        return 0

    if tool == "browser_fill_form":
        for fld in inp.get("fields") or []:
            if not isinstance(fld, dict):
                continue
            label = " ".join([str(fld.get("name", "")), resolve_ref(fld.get("ref"))]).lower()
            if str(fld.get("type", "")).lower() in ("checkbox", "radio") and any_match(CONSENT, label):
                return deny(tool, "agreeing to terms or consent needs the user.", label, dirty)
        write_dirty(True)
        log(tool, "allow", element=f"{len(inp.get('fields') or [])} fields", dirty=True)
        return 0

    if tool in ("browser_file_upload", "browser_drop"):
        bad = bad_upload(inp)
        if bad:
            return deny(tool, "only .pdf, .docx and .txt files in data/applications/ or data/resumes/ may be uploaded.",
                        bad, dirty, 4)

    if tool in DIRTY_TOOLS or tool == "browser_drop":  # select_option, file_upload
        write_dirty(True)
        log(tool, "allow", element=str(inp.get("element", "")), dirty=True)
        return 0

    if tool == "browser_click":
        ref = inp.get("ref") or inp.get("target")
        desc = " ".join(str(inp.get(k, "")) for k in ("element", "selector"))
        resolved = resolve_ref(ref)
        blob = f"{desc} {resolved}".lower()
        shown = (resolved or desc).strip()
        if any_match(PAY_BUTTON, blob):
            return deny(tool, "that control pays or places an order. The user clicks it, always.", shown, dirty)
        if not optin and any_match(SUBMIT, blob):
            return deny(tool, "that control submits or finishes an application. The user clicks it.", shown, dirty)
        if any_match(ACCOUNT, blob):
            return deny(tool, "creating an account is the user's job.", shown, dirty)
        if any_match(CONSENT, blob):
            return deny(tool, "agreeing to terms or consent needs the user.", shown, dirty)
        if re.search(APPLY, blob) and dirty and not optin:
            return deny(tool, "Apply after the form has data on it acts as the final submit.", shown, dirty)
        log(tool, "allow", element=shown, dirty=dirty)
        return 0

    log(tool, "allow", dirty=dirty)
    return 0


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("Blocked by Jarvis: could not parse the tool call. Failing closed.", file=sys.stderr)
        return 2
    name = str(payload.get("tool_name", ""))
    if not name.startswith("mcp__"):
        return 0
    if name in APP_UI:
        log(name.split("__")[-1], "allow", "app UI", level=1)
        return 0
    tool = name.split("__")[-1].lower()
    inp = payload.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    optin = os.environ.get("JARVIS_ALLOW_SUBMIT") == "1"

    if tool in JS_TOOLS:
        return deny(tool, "page JavaScript can submit a form directly.")
    if tool.startswith("browser_"):
        return browser_rules(tool, inp, optin)
    if tool in MONEY_NAMES or (MONEY_RE.search(tool) and not READ_ONLY_PREFIX.search(tool)):
        return deny(tool, f"'{tool}' orders, pays, spends ad money, or takes a password. The user does this themselves.", level=4)
    lvl = level_of(tool)
    if tool in EMAIL_OK:
        if lvl > ceiling(optin):
            return deny(tool, f"level {lvl} action, this run's ceiling is {ceiling(optin)}.", level=lvl)
        log(tool, "allow", level=lvl)
        return 0
    for verb in EMAIL_BLOCK:
        if re.search(verb, tool):
            return deny(tool, f"'{tool}' sends, shares, or deletes. Jarvis only creates drafts.", level=max(lvl, 3))
    if lvl > ceiling(optin):
        return deny(tool, f"level {lvl} action, this run's ceiling is {ceiling(optin)}. The user approves these.", level=lvl)
    log(tool, "allow", level=lvl)
    return 0


if __name__ == "__main__":
    sys.exit(main())
