#!/usr/bin/env python3
"""The user runs this himself to fill .env. It asks for the two Telegram values and saves them.

  python scripts/set_env.py

The token is hidden while you paste it and is never printed or logged.
"""
import getpass
import re
import sys
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"


def check(token, uid):
    if not re.fullmatch(r"\d{6,12}:[A-Za-z0-9_-]{30,}", token):
        return "That does not look like a bot token. It looks like 1234567890:AAH... (from @BotFather)."
    if not re.fullmatch(r"[1-9]\d{4,14}", uid):
        return ("That is not a personal id. It must be a positive number from a private chat with "
                "@userinfobot. A number starting with - is a group.")
    return ""


def write(token, uid, path=ENV):
    keep = []
    if path.exists():
        keep = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                if not ln.startswith(("TELEGRAM_BOT_TOKEN=", "TELEGRAM_USER_ID="))]
    path.write_text("\n".join(keep + [f"TELEGRAM_BOT_TOKEN={token}", f"TELEGRAM_USER_ID={uid}"]) + "\n",
                    encoding="utf-8")


if __name__ == "__main__":
    if not sys.stdin.isatty():
        sys.exit("Run this yourself in a terminal. It will not take the token from a script or from Jarvis.")
    token = getpass.getpass("Paste the bot token (hidden), then Enter: ").strip()
    uid = input("Your numeric Telegram id: ").strip()
    err = check(token, uid)
    if err:
        sys.exit(err)
    write(token, uid)
    print("Saved to .env. Now reopen claude, or run: python scripts\\start_bridge.py")
