"""Tests for scripts that hold state. Each test works on a temp copy, never on real data.
Run: python -m pytest -q
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "jarvis"
        (self.root / "data" / "applications" / "acme-soc-260101").mkdir(parents=True)
        shutil.copytree(ROOT / "scripts", self.root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, str(self.root / "scripts" / name), *args],
                              capture_output=True, text=True)


class ApplyState(Sandbox):
    ID = "acme-soc-260101"

    def state(self):
        return json.loads((self.root / "data" / "applications" / self.ID / "apply-state.json").read_text())

    def test_progress_survives_and_resumes(self):
        self.run_script("apply_state.py", self.ID, "start", "workday", "https://x.example/job/1")
        self.run_script("apply_state.py", self.ID, "page", "2", "My", "Experience")
        self.run_script("apply_state.py", self.ID, "filled", "profile", "First", "name")
        self.run_script("apply_state.py", self.ID, "filled", "profile", "First", "name")  # no duplicate
        s = self.state()
        self.assertEqual((s["page"], s["page_title"], s["ats"]), (2, "My Experience", "workday"))
        self.assertEqual(len(s["filled"]), 1)
        self.assertEqual(s["filled"][0], {"page": 2, "field": "First name", "source": "profile"})

    def test_halt_sets_blocked_and_replaces_same_field(self):
        self.run_script("apply_state.py", self.ID, "halt", "GPA", "::", "school not stated")
        self.run_script("apply_state.py", self.ID, "halt", "GPA", "::", "still unknown")
        s = self.state()
        self.assertEqual(s["status"], "blocked")
        self.assertEqual([h["reason"] for h in s["halts"]], ["still unknown"])

    def test_rejects_bad_input(self):
        self.assertNotEqual(self.run_script("apply_state.py", "../../etc", "show").returncode, 0)
        self.assertNotEqual(self.run_script("apply_state.py", "no-such-app-000", "show").returncode, 0)
        self.assertNotEqual(self.run_script("apply_state.py", self.ID, "status", "submitted").returncode, 0)
        self.assertNotEqual(self.run_script("apply_state.py", self.ID, "filled", "guessed", "GPA").returncode, 0)


class Tracker(Sandbox):
    def add(self, **row):
        return self.run_script("tracker.py", "add", json.dumps(row))

    def test_add_update_and_duplicates(self):
        self.assertIn("added", self.add(id="acme-soc-260101", company="Acme", role="SOC Analyst", status="found", url="https://a/1").stdout)
        self.assertIn("duplicate", self.add(id="other-1", company="ACME", role="soc analyst", status="found").stdout)
        self.assertIn("duplicate", self.add(id="other-2", company="Acme Inc", role="Analyst", status="found", url="https://a/1").stdout)
        self.assertEqual(self.run_script("tracker.py", "update", "acme-soc-260101", "status=applied").returncode, 0)
        self.assertNotEqual(self.run_script("tracker.py", "update", "acme-soc-260101", "status=bogus").returncode, 0)
        self.assertNotEqual(self.run_script("tracker.py", "update", "acme-soc-260101", "nope=1").returncode, 0)
        self.assertIn("ok, 1 rows", self.run_script("tracker.py", "check").stdout)


class Backup(Sandbox):
    def test_backup_verifies_and_excludes_secrets(self):
        (self.root / ".env").write_text("TELEGRAM_BOT_TOKEN=secret")
        (self.root / "data" / "keep.md").write_text("x")
        r = self.run_script("backup.py", "t")
        self.assertIn("KB, verified", r.stdout, r.stderr)  # the restore test rightly fails: this sandbox has no databases
        zips = list((self.root / "backups").glob("jarvis-*.zip"))
        self.assertEqual(len(zips), 1)
        names = zipfile.ZipFile(zips[0]).namelist()
        self.assertIn("data/keep.md", names)
        self.assertNotIn(".env", names)
        self.assertFalse(any(n.startswith("backups/") for n in names))


if __name__ == "__main__":
    unittest.main()
