"""Tests for scripts/start_bridge.py. Nothing here starts a real bridge.
Run: python -m pytest -q
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import start_bridge as sb  # noqa: E402


class Start(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (sb.ROOT, sb.PID, sb.LOG)
        sb.ROOT = Path(self.tmp.name)
        sb.PID, sb.LOG = sb.ROOT / "logs" / "bridge.pid", sb.ROOT / "logs" / "bridge.log"
        self.child = os.environ.pop("JARVIS_CHILD", None)

    def tearDown(self):
        sb.ROOT, sb.PID, sb.LOG = self.old
        if self.child is not None:
            os.environ["JARVIS_CHILD"] = self.child
        self.tmp.cleanup()

    def env(self, text):
        (sb.ROOT / ".env").write_text(text, encoding="utf-8")

    def test_not_started_without_env_values(self):
        self.assertIn("not started", sb.start())
        for bad in ("TELEGRAM_BOT_TOKEN=\nTELEGRAM_USER_ID=\n", "TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_USER_ID=-5389\n",
                    "TELEGRAM_BOT_TOKEN=\nTELEGRAM_USER_ID=123\n"):
            self.env(bad)
            self.assertIn("not started", sb.start(), bad)
        self.assertFalse(sb.PID.exists())

    def test_silent_inside_a_jarvis_run(self):
        self.env("TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_USER_ID=123\n")
        os.environ["JARVIS_CHILD"] = "1"
        try:
            self.assertEqual(sb.start(), "")
        finally:
            del os.environ["JARVIS_CHILD"]

    def test_single_instance(self):
        self.assertIsNone(sb.running_pid())
        self.assertTrue(sb.claim())                      # this process is now "the bridge"
        self.assertEqual(sb.running_pid(), os.getpid())
        self.assertTrue(sb.claim())                      # same process may claim again
        self.env("TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_USER_ID=123\n")
        self.assertIn("already running", sb.start())

    def test_dead_process_is_not_alive(self):
        import subprocess
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.assertFalse(sb.alive(p.pid))
        self.assertTrue(sb.alive(os.getpid()))

    def test_stale_pid_file_is_ignored(self):
        sb.PID.parent.mkdir(parents=True)
        for junk in ("999999999", "abc", "", "-4"):
            sb.PID.write_text(junk)
            self.assertIsNone(sb.running_pid(), junk)
        self.assertIn("not running", sb.stop())

    def test_message_never_contains_the_token(self):
        self.env("TELEGRAM_BOT_TOKEN=SECRETTOKEN123\nTELEGRAM_USER_ID=notanumber\n")
        self.assertNotIn("SECRETTOKEN123", sb.start())


if __name__ == "__main__":
    unittest.main()
