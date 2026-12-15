"""Task queue tests. Uses a temp database and a fake runner, never real Claude.
Run: python -m pytest -q
"""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jarvis_run  # noqa: E402
import runlog  # noqa: E402
import taskq  # noqa: E402


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._db = runlog.DB
        runlog.DB = Path(self.tmp.name) / "runs.db"
        self._child = os.environ.pop("JARVIS_CHILD", None)
        self.calls = []

    def tearDown(self):
        runlog.DB = self._db
        if self._child is not None:
            os.environ["JARVIS_CHILD"] = self._child
        self.tmp.cleanup()

    def runner(self, status="ok", hook=None):
        def run(prompt, source, **kw):
            self.calls.append((prompt, source, kw))
            if kw.get("on_start"):
                kw["on_start"](424242)
            if hook:
                hook()
            return {"status": status, "text": f"result:{status}", "rid": 7, "duration_s": 0.1}
        return run

    def test_fifo_and_done(self):
        a = taskq.add("first")
        b = taskq.add("second", agent="research", timeout_s=120, level=1)
        t = taskq.work_one(self.runner())
        self.assertEqual((t["id"], t["status"], t["run_id"], t["result"]), (a, "done", 7, "result:ok"))
        t = taskq.work_one(self.runner())
        self.assertEqual((t["id"], t["status"]), (b, "done"))
        prompt, source, kw = self.calls[1]
        self.assertTrue(prompt.startswith("Use the research agent"))
        self.assertEqual((source, kw["timeout"], kw["max_level"]), (f"task:{b}", 120, 1))
        self.assertIsNone(taskq.work_one(self.runner()))

    def test_validation(self):
        for bad in (dict(prompt="  "), dict(prompt="x", agent="hacker"), dict(prompt="x", level=3),
                    dict(prompt="x", level=4)):
            with self.assertRaises(ValueError):
                taskq.add(**bad)
        self.assertEqual(taskq.get(taskq.add("x", timeout_s=999999))["timeout_s"], 3600)
        self.assertEqual(taskq.get(taskq.add("x", timeout_s=1))["timeout_s"], 30)

    def test_cancel_queued_never_runs(self):
        a = taskq.add("skip me")
        b = taskq.add("run me")
        self.assertIn("before it started", taskq.cancel(a))
        t = taskq.work_one(self.runner())
        self.assertEqual(t["id"], b)
        self.assertEqual(taskq.get(a)["status"], "cancelled")
        self.assertEqual(len(self.calls), 1)

    def test_cancel_running_marks_cancelled(self):
        a = taskq.add("long one")
        killed = []
        real = jarvis_run.kill_tree
        jarvis_run.kill_tree = killed.append
        try:
            t = taskq.work_one(self.runner("no_output", hook=lambda: taskq.cancel(a)))
        finally:
            jarvis_run.kill_tree = real
        self.assertEqual(killed, [424242])
        self.assertEqual(t["status"], "cancelled")
        self.assertIn("already finished", taskq.cancel(a))

    def test_timeout_and_failure_statuses(self):
        taskq.add("slow")
        taskq.add("broken")
        taskq.add("raises")
        self.assertEqual(taskq.work_one(self.runner("timeout"))["status"], "timeout")
        self.assertEqual(taskq.work_one(self.runner("error"))["status"], "failed")

        def boom(*a, **k):
            raise RuntimeError("x")
        self.assertEqual(taskq.work_one(boom)["status"], "failed")

    def test_one_at_a_time_and_stale(self):
        a = taskq.add("one")
        taskq.add("two")
        self.assertEqual(taskq._claim(), a)
        self.assertIsNone(taskq._claim())          # one is running, nothing else starts
        self.assertEqual(taskq.mark_stale(), 1)
        self.assertEqual(taskq.get(a)["status"], "interrupted")
        self.assertIsNotNone(taskq._claim())

    def test_child_run_cannot_work_the_queue(self):
        taskq.add("x")
        os.environ["JARVIS_CHILD"] = "1"
        try:
            self.assertIsNone(taskq.work_one(self.runner()))
        finally:
            del os.environ["JARVIS_CHILD"]
        self.assertEqual(self.calls, [])

    def test_missing_task(self):
        self.assertIn("No task", taskq.cancel(999))


class RealTimeout(unittest.TestCase):
    """The runner really stops a process that runs past its timeout."""

    def test_timeout_kills_process(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / ("claude.cmd" if os.name == "nt" else "claude")
            marker = Path(d) / "pid.txt"
            sleeper = Path(d) / "sleeper.py"
            sleeper.write_text("import os,sys,time\nopen(sys.argv[1],'w').write(str(os.getpid()))\ntime.sleep(60)\n")
            if os.name == "nt":
                fake.write_text(f'@"{sys.executable}" "{sleeper}" "{marker}"\n')
            else:
                fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{sleeper}" "{marker}"\n')
                fake.chmod(0o755)
            db, runlog.DB = runlog.DB, Path(d) / "runs.db"
            path, os.environ["PATH"] = os.environ["PATH"], d + os.pathsep + os.environ["PATH"]
            child = os.environ.pop("JARVIS_CHILD", None)
            try:
                t0 = time.time()
                res = jarvis_run.run("hi", "test", timeout=3)
            finally:
                runlog.DB, os.environ["PATH"] = db, path
                if child is not None:
                    os.environ["JARVIS_CHILD"] = child
            self.assertEqual(res["status"], "timeout")
            self.assertLess(time.time() - t0, 55)  # Windows taskkill can take 20+ s; the sleeper runs 60
            time.sleep(1)
            pid = int(marker.read_text())
            if os.name != "nt":
                alive = subprocess.run(["kill", "-0", str(pid)], capture_output=True).returncode == 0
                self.assertFalse(alive, "process survived the timeout")


if __name__ == "__main__":
    unittest.main()
