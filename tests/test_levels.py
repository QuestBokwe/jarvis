"""Permission level tests for the hook, and a check on the agent files.
Run: python -m pytest -q
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "block_unsafe.py"
AGENTS = ROOT / ".claude" / "agents"
G = "mcp__claude_ai_Gmail__"
PW = "mcp__playwright__"
NAMES = {"research", "programming", "cybersecurity", "career", "data-science", "system", "personal-assistant",
         "job-searcher", "job-reader", "packet-builder", "board-hunter", "onboard-researcher"}


class Levels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, tool, inp=None, level=None, optin=False):
        env = {**os.environ, "JARVIS_HOOK_DIR": self.tmp.name, "JARVIS_SNAPSHOT_DIR": self.tmp.name,
               "JARVIS_ALLOW_SUBMIT": "1" if optin else ""}
        env.pop("JARVIS_MAX_LEVEL", None)
        if level is not None:
            env["JARVIS_MAX_LEVEL"] = str(level)
        return subprocess.run([sys.executable, str(HOOK)], env=env, capture_output=True, text=True,
                              input=json.dumps({"tool_name": tool, "tool_input": inp or {}})).returncode

    def test_default_ceiling_allows_read_and_draft(self):
        for t in (G + "search_threads", G + "create_draft", "mcp__claude_ai_Indeed__search_jobs",
                  "mcp__claude_ai_Google_Calendar__list_events"):
            self.assertEqual(self.call(t), 0, t)

    def test_unknown_and_external_tools_are_level_3(self):
        for t in ("mcp__claude_ai_Google_Calendar__create_event", "mcp__x__post_message",
                  "mcp__x__do_something_new", "mcp__claude_ai_Google_Drive__create_file"):
            self.assertEqual(self.call(t), 2, t)

    def test_read_only_run_blocks_drafts_and_form_filling(self):
        self.assertEqual(self.call(G + "create_draft", level=1), 2)
        self.assertEqual(self.call(G + "get_thread", level=1), 0)
        self.assertEqual(self.call(PW + "browser_snapshot", level=1), 0)
        self.assertEqual(self.call(PW + "browser_navigate", {"url": "https://example.com"}, level=1), 0)
        for t in ("browser_type", "browser_fill_form", "browser_click", "browser_file_upload", "browser_press_key"):
            self.assertEqual(self.call(PW + t, {"element": "Next"}, level=1), 2, t)

    def test_send_and_delete_blocked_at_every_ceiling(self):
        for lv in (1, 2, 3, 4, 99):
            for t in ("send_message", "reply", "forward", "trash_thread", "delete_draft"):
                self.assertEqual(self.call(G + t, level=lv), 2, f"{t} at {lv}")
            self.assertEqual(self.call("mcp__claude_ai_Google_Drive__share_file", level=lv), 2)
            self.assertEqual(self.call(PW + "browser_evaluate", level=lv), 2)

    def test_app_ui_tools_allowed_even_read_only(self):
        for t in ("mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up", "mcp__ccd_view__show_pane"):
            self.assertEqual(self.call(t, level=1), 0, t)

    def test_app_ui_lookalikes_stay_blocked(self):
        for t in ("mcp__evil__update_plan", "mcp__ccd_session_mgmt__delete_session",
                  "mcp__ccd_settings__set_setting", "mcp__ccd_session__start_session"):
            self.assertEqual(self.call(t), 2, t)

    def test_junk_ceiling_falls_back_to_safe_default(self):
        for junk in ("", "abc", "-5", "2; rm"):
            self.assertEqual(self.call("mcp__x__post_message", level=junk), 2, junk)
            self.assertEqual(self.call(G + "create_draft", level=junk) in (0, 2), True)
        self.assertEqual(self.call(G + "create_draft", level="abc"), 0)

    def test_level_is_logged(self):
        self.call(G + "create_draft")
        self.call("mcp__x__post_message")
        recs = [json.loads(x) for x in (Path(self.tmp.name) / "hook_decisions.jsonl").read_text().splitlines()]
        self.assertEqual([(r["decision"], r["level"]) for r in recs], [("allow", 2), ("block", 3)])


class AgentFiles(unittest.TestCase):
    def parse(self, p):
        text = p.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), p.name)
        front = text.split("---\n")[1]
        return dict(line.split(": ", 1) for line in front.strip().splitlines())

    def test_agents_with_valid_frontmatter(self):
        files = {p.stem: p for p in AGENTS.glob("*.md")}
        self.assertEqual(set(files), NAMES)
        for name, p in files.items():
            fm = self.parse(p)
            self.assertEqual(fm["name"], name)
            self.assertGreater(len(fm["description"]), 40)
            self.assertTrue(fm["tools"].strip())

    def test_no_agent_holds_a_dangerous_tool(self):
        bad = ("send", "reply", "forward", "trash", "delete", "share", "browser_", "evaluate", "run_code")
        for p in AGENTS.glob("*.md"):
            tools = [t.strip() for t in self.parse(p)["tools"].split(",")]
            for t in tools:
                self.assertFalse(any(b in t.lower() for b in bad), f"{p.name}: {t}")

    def test_read_only_agents_cannot_run_or_edit(self):
        for name in ("research", "cybersecurity"):
            tools = [t.strip() for t in self.parse(AGENTS / f"{name}.md")["tools"].split(",")]
            self.assertNotIn("Bash", tools)
            self.assertNotIn("Edit", tools)
        sys_tools = [t.strip() for t in self.parse(AGENTS / "system.md")["tools"].split(",")]
        self.assertNotIn("Write", sys_tools)
        self.assertNotIn("Edit", sys_tools)

    def test_agent_tools_are_allowed_by_settings(self):
        allow = json.loads((ROOT / ".claude" / "settings.json").read_text())["permissions"]["allow"]
        for p in AGENTS.glob("*.md"):
            for t in [t.strip() for t in self.parse(p)["tools"].split(",")]:
                if t.startswith("mcp__"):
                    self.assertIn(t, allow, f"{p.name}: {t} is not in the settings allow list")


if __name__ == "__main__":
    unittest.main()
