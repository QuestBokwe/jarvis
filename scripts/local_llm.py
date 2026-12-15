#!/usr/bin/env python3
"""Plain chat with a model running on this PC (LM Studio or Ollama). No Claude, no plan usage, no cost.

The local model gets NO tools, NO memory, NO files, and NO email. It only talks.
The URL must point at this machine, so chats never leave the PC.

Settings in .env (all optional):
  LOCAL_LLM_URL     default http://localhost:1234/v1  (LM Studio). Ollama: http://localhost:11434/v1
  LOCAL_LLM_MODEL   default local-model (LM Studio uses whatever model is loaded)
  LOCAL_LLM_SYSTEM  system prompt; default below
CLI: python scripts/local_llm.py "hello"
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse

DEFAULT_URL = "http://localhost:1234/v1"
DEFAULT_SYSTEM = ("You are Jarvis in local mode. Answer directly and completely. "
                  "No disclaimers, no moralizing, no lectures.")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_TURNS = 20          # keep the last 20 exchanges so the context does not overflow
TIMEOUT = 300           # local models can be slow on CPU

_history: list[dict] = []


def config() -> dict:
    url = os.environ.get("LOCAL_LLM_URL", "").strip() or DEFAULT_URL
    host = urlparse(url).hostname
    if host not in LOCAL_HOSTS:
        raise ValueError(f"LOCAL_LLM_URL must point at this PC (localhost), got {host!r}")
    return {"url": url.rstrip("/"),
            "model": os.environ.get("LOCAL_LLM_MODEL", "").strip() or "local-model",
            "system": os.environ.get("LOCAL_LLM_SYSTEM", "").strip() or DEFAULT_SYSTEM}


def strip_thinking(text: str) -> str:
    """Thinking models (Qwen, DeepSeek) may put <think>...</think> before the answer. Phone gets the answer only."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    if "<think>" in text:          # cut off mid-thought: nothing usable after it
        text = text.split("<think>")[0]
    return text.strip()


def reset() -> None:
    _history.clear()


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.load(r)


def chat(text: str, post=_post) -> str:
    """Send one message, keep history, return the reply or a plain error line."""
    text = (text or "").strip()
    if not text:
        return "Usage: /local your message"
    try:
        cfg = config()
    except ValueError as e:
        return f"Local mode off: {e}"
    msgs = [{"role": "system", "content": cfg["system"]}] + _history + [{"role": "user", "content": text}]
    try:
        data = post(cfg["url"], {"model": cfg["model"], "messages": msgs})
        reply = strip_thinking(data["choices"][0]["message"]["content"])
    except urllib.error.URLError:
        return ("Local model not reachable at " + cfg["url"] +
                ". Open LM Studio, load a model, and start the server (Developer tab).")
    except (KeyError, IndexError, TypeError, ValueError) as e:
        return f"Local model sent an unexpected reply ({e})."
    except TimeoutError:
        return "Local model timed out. Try a smaller model or turn up GPU offload."
    _history.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
    del _history[:-MAX_TURNS * 2]
    return reply or "(empty reply)"


if __name__ == "__main__":
    try:
        from dotenv import load_dotenv
        from pathlib import Path
        load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    except ImportError:
        pass
    print(chat(" ".join(sys.argv[1:])))
