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


class HookMustStart(unittest.TestCase):
    """A hook that cannot start does not block: Claude Code only treats exit code 2 as "no"."""

    def test_the_real_command_works(self):
        self.assertEqual(jarvis_run.hook_problem(), "")

    def test_no_python_on_path_refuses_the_run(self):
        with mock.patch.object(jarvis_run.shutil, "which", return_value=None), \
             mock.patch.object(jarvis_run, "_once") as once, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_CHILD", None)
            res = jarvis_run.run("hello", source="test")
        self.assertEqual(res["status"], "refused")
        self.assertIn("not on PATH", res["text"])
        once.assert_not_called()

    def test_a_hook_that_answers_wrong_is_reported(self):
        for code in (0, 1, 127):
            with mock.patch.object(jarvis_run.subprocess, "run", return_value=mock.Mock(returncode=code)):
                self.assertIn("safety hook answered", jarvis_run.hook_problem())


class SettingsFiles(unittest.TestCase):
    def matchers(self, name):
        cfg = json.loads((ROOT / ".claude" / name).read_text(encoding="utf-8"))
        return [(g["matcher"], g["hooks"][0]["command"]) for g in cfg["hooks"]["PreToolUse"]]

    def test_unattended_covers_mcp_tools_on_its_own(self):
        """Claude Code merges --settings with settings.json (seen 2026-12-21). If that ever became "replace",
        MCP tools would still be checked; keeping mcp__.* separate preserves exact matching for local tools."""
        matchers = dict(self.matchers("unattended.json"))
        self.assertEqual(set(matchers), {"mcp__.*", "Bash|PowerShell|Write|Edit|NotebookEdit"})
        for command in matchers.values():
            self.assertEqual(self.matchers("settings.json"), [("mcp__.*", command)])

    def test_main_model_is_the_newest_opus(self):
        """With no model set, Claude Code fell back to an older Opus (2026-12-22). The short name follows new
        releases; a full id (claude-opus-X-Y) would go stale. JARVIS_MODEL still overrides unattended runs."""
        cfg = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg.get("model"), "opus")
        self.assertNotIn("model", json.loads((ROOT / ".claude" / "unattended.json").read_text(encoding="utf-8")))

    def test_secrets_are_denied(self):
        deny = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]
        for path in (".env", ".env.*", ".browser-profile/**", "backups/**"):
            self.assertIn(f"Read({path})", deny)
            self.assertIn(f"Read(**/{path})", deny)


if __name__ == "__main__":
    unittest.main()
