"""jarvis_run: every headless run carries the dontAsk shell rule. No Claude launch.
Run: python -m pytest -q
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jarvis_run  # noqa: E402


class HeadlessRules(unittest.TestCase):
    """2026-12-06: the 6:30 scout chained shell commands, dontAsk denied them, and the run gave up."""

    def test_rule_is_prepended_but_not_logged(self):
        seen = {}

        def fake_once(prompt, *a, **k):
            seen["prompt"] = prompt
            return jarvis_run._Done(0, json.dumps({"result": "done", "usage": {}}), "")

        with mock.patch.object(jarvis_run, "_once", fake_once), \
             mock.patch.object(jarvis_run.runlog, "start", return_value=1) as start, \
             mock.patch.object(jarvis_run.runlog, "finish"), \
             mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_CHILD", None)
            res = jarvis_run.run("Use the job-scout skill.", source="test")
        self.assertEqual(res["status"], "ok")
        self.assertTrue(seen["prompt"].startswith(jarvis_run.HEADLESS_RULES))
        self.assertTrue(seen["prompt"].endswith("Use the job-scout skill."))
        self.assertEqual(start.call_args[0][1], "Use the job-scout skill.")  # log keeps the user's words

    def test_rule_matches_settings_allow_list(self):
        allow = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
        self.assertIn("Bash(python scripts/tracker.py *)", allow)
        self.assertIn("`python scripts/`", jarvis_run.HEADLESS_RULES)
        for word in ("&&", "PowerShell", "Read"):
            self.assertIn(word, jarvis_run.HEADLESS_RULES)


if __name__ == "__main__":
    unittest.main()
