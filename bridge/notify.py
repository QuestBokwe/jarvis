#!/usr/bin/env python3
"""Push a text file (or text) to the user on Telegram. Stdlib only.

  python bridge/notify.py data/digest.md
  python bridge/notify.py --text "Backup finished"
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def env(key):
    if key in os.environ:
        return os.environ[key]
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit(f"{key} missing from .env")


def send(text: str):
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_USER_ID")
    for i in range(0, len(text), 3900):
        data = urllib.parse.urlencode({"chat_id": chat, "text": text[i:i + 3900]}).encode()
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30) as r:
            json.load(r)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--text":
        send(" ".join(sys.argv[2:]))
    elif len(sys.argv) == 2:
        p = Path(sys.argv[1])
        if not p.exists():
            raise SystemExit(f"{p} not found")
        send(p.read_text(encoding="utf-8"))
    else:
        print(__doc__)
        sys.exit(1)
