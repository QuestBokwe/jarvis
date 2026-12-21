"""The launcher must pass block_unsafe's decisions through and block when the hook breaks.
Run: python -m pytest -q
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / ".claude" / "hooks"


class Launcher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        shutil.copy(HOOKS / "hook_launcher.py", self.dir)
        shutil.copy(HOOKS / "block_unsafe.py", self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, tool, raw=None):
        env = {**os.environ, "JARVIS_HOOK_DIR": str(self.dir / "logs"), "JARVIS_SNAPSHOT_DIR": str(self.dir)}
        data = raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": {}})
        return subprocess.run([sys.executable, str(self.dir / "hook_launcher.py")], input=data, env=env,
                              capture_output=True, text=True)

    def break_hook(self, text):
        (self.dir / "block_unsafe.py").write_text(text, encoding="utf-8")

    def test_passes_decisions_through(self):
        self.assertEqual(self.call("mcp__claude_ai_Gmail__create_draft").returncode, 0)
        self.assertEqual(self.call("mcp__claude_ai_Gmail__send_message").returncode, 2)
        self.assertEqual(self.call("x", raw="not json").returncode, 2)

    def test_syntax_error_blocks(self):
        self.break_hook("def level_of(tool):\nif x:\n    return 1\n")  # the 2026-11-30 IndentationError
        r = self.call("mcp__claude_ai_Gmail__create_draft")
        self.assertEqual(r.returncode, 2)
        self.assertIn("Failing closed", r.stderr)

    def test_runtime_crash_blocks(self):
        self.break_hook("def main():\n    raise RuntimeError('boom')\n")
        self.assertEqual(self.call("mcp__claude_ai_Gmail__create_draft").returncode, 2)

    def test_missing_hook_blocks(self):
        (self.dir / "block_unsafe.py").unlink()
        self.assertEqual(self.call("mcp__claude_ai_Gmail__create_draft").returncode, 2)

    def test_odd_exit_code_blocks(self):
        self.break_hook("import sys\ndef main():\n    sys.exit(1)\n")
        self.assertEqual(self.call("mcp__claude_ai_Gmail__create_draft").returncode, 2)

    def test_settings_point_at_launcher(self):
        cfg = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        cmds = [h["command"] for g in cfg["hooks"]["PreToolUse"] for h in g["hooks"]]
        self.assertIn("python .claude/hooks/hook_launcher.py", cmds)

    def test_unattended_settings_cover_connectors_and_local_tools(self):
        """Unattended runs keep connector rules even if --settings hooks ever replace settings.json hooks."""
        def load(name):
            return json.loads((ROOT / ".claude" / name).read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        groups = {g["matcher"]: g["hooks"] for g in load("unattended.json")}
        self.assertEqual(set(groups), {"mcp__.*", "Bash|PowerShell|Write|Edit|NotebookEdit"})
        for hooks in groups.values():
            self.assertEqual(hooks, load("settings.json")[0]["hooks"])


if __name__ == "__main__":
    unittest.main()
