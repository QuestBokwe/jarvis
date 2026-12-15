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


class FindPacket(Sandbox):
    """interview-prep finds a packet folder by tracker id (was apply_state.py dir, removed with apply-assist)."""
    def test_find_by_tracker_id(self):
        d = self.root / "data" / "applications" / "jobs" / "Acme - SOC Analyst"
        d.mkdir(parents=True)
        (d / "job.md").write_text("# Acme\nTracker id: acme-soc-260102\n", encoding="utf-8")
        r = self.run_script("applied.py", "--find", "acme-soc-260102")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Acme - SOC Analyst", r.stdout)
        self.assertEqual(self.run_script("applied.py", "--find", "nope-000").returncode, 1)
        self.assertEqual(self.run_script("applied.py", "--find", "../../etc").returncode, 2)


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
        (self.root / ".env").write_text("SOME_TOKEN=secret")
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
