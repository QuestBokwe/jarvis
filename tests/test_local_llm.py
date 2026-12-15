"""Tests for scripts/local_llm.py. No real model is called; the HTTP post is faked.
Run: python -m pytest -q
"""
import os
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import local_llm as ll  # noqa: E402

KEYS = ("LOCAL_LLM_URL", "LOCAL_LLM_MODEL", "LOCAL_LLM_SYSTEM")


def fake(reply="hi"):
    calls = []

    def post(url, body):
        calls.append((url, body))
        return {"choices": [{"message": {"content": reply}}]}
    return post, calls


class Local(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in KEYS}
        ll.reset()

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        ll.reset()

    def test_defaults(self):
        post, calls = fake()
        self.assertEqual(ll.chat("hello", post), "hi")
        url, body = calls[0]
        self.assertEqual(url, "http://localhost:1234/v1")
        self.assertEqual(body["messages"][0], {"role": "system", "content": ll.DEFAULT_SYSTEM})
        self.assertEqual(body["messages"][-1], {"role": "user", "content": "hello"})

    def test_remote_url_refused(self):
        for bad in ("https://api.openai.com/v1", "http://192.168.1.5:1234/v1", "http://localhost.evil.com/v1"):
            os.environ["LOCAL_LLM_URL"] = bad
            post, calls = fake()
            self.assertIn("Local mode off", ll.chat("hello", post), bad)
            self.assertEqual(calls, [], bad)

    def test_ollama_url_and_custom_prompt(self):
        os.environ.update(LOCAL_LLM_URL="http://127.0.0.1:11434/v1/", LOCAL_LLM_MODEL="dolphin",
                          LOCAL_LLM_SYSTEM="Be blunt.")
        post, calls = fake()
        ll.chat("x", post)
        url, body = calls[0]
        self.assertEqual((url, body["model"], body["messages"][0]["content"]),
                         ("http://127.0.0.1:11434/v1", "dolphin", "Be blunt."))

    def test_history_kept_capped_and_reset(self):
        post, calls = fake("ok")
        for i in range(ll.MAX_TURNS + 5):
            ll.chat(f"m{i}", post)
        self.assertEqual(len(ll._history), ll.MAX_TURNS * 2)
        self.assertEqual(ll._history[-2]["content"], f"m{ll.MAX_TURNS + 4}")
        ll.reset()
        ll.chat("fresh", post)
        self.assertEqual(len(calls[-1][1]["messages"]), 2)

    def test_thinking_is_stripped(self):
        post, _ = fake("<think>\nplanning the answer...\n</think>\n\nThe answer.")
        self.assertEqual(ll.chat("q", post), "The answer.")
        self.assertEqual(ll._history[-1]["content"], "The answer.")
        self.assertEqual(ll.strip_thinking("<think>never finished"), "")
        self.assertEqual(ll.strip_thinking("plain"), "plain")

    def test_errors_are_plain_and_not_saved(self):
        def down(url, body):
            raise urllib.error.URLError("refused")

        self.assertIn("not reachable", ll.chat("hi", down))
        self.assertIn("unexpected reply", ll.chat("hi", lambda u, b: {"nope": 1}))
        self.assertEqual(ll._history, [])
        self.assertIn("Usage", ll.chat("   ", fake()[0]))


if __name__ == "__main__":
    unittest.main()
