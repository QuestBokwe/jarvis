"""Freshness level prefix on packet folders (The user 2026-12-04). Fake data in a temp folder.
Run: python -m unittest tests.test_packet_levels -v
"""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import applied  # noqa: E402

TODAY = date(2026, 12, 4)


class LevelTests(unittest.TestCase):
    def test_boundaries(self):
        for posted, want in [("2026-12-04", 1), ("2026-12-01", 1), ("2026-11-30", 2), ("2026-11-20", 2),
                             ("2026-11-19", 3), ("2026-09-08", 3), ("", 3), (None, 3), ("soon", 3)]:
            self.assertEqual(applied.level(posted, TODAY), want, posted)

    def test_leveled_replaces_old_prefix(self):
        self.assertEqual(applied.leveled("Acme - SOC Intern", 2), "Lvl 2 - Acme - SOC Intern")
        self.assertEqual(applied.leveled("Lvl 1 - Acme - SOC Intern", 3), "Lvl 3 - Acme - SOC Intern")

    def test_folder_for(self):
        row = {"company": "Acme", "role": "IT/Security Intern: Summer", "posted_date": "2026-12-03"}
        self.assertEqual(applied.folder_for(row, TODAY).name, "Lvl 1 - Acme - IT -Security Intern - Summer")
        self.assertEqual(applied.folder_for(row, TODAY).parent.name, "internships")

    def test_relevel_renames_open_packets_only(self):
        with tempfile.TemporaryDirectory() as d:
            old_apps, applied.APPS = applied.APPS, Path(d)
            try:
                for path, tid in [("internships/Lvl 1 - Acme - Intern", "acme-1"),
                                  ("jobs/Beta - Analyst", "beta-1"),
                                  ("jobs/applied/Lvl 1 - Gamma - Analyst", "gamma-1")]:
                    p = Path(d) / path
                    p.mkdir(parents=True)
                    (p / "job.md").write_text(f"# x\nLink: y\nTracker id: {tid}\n", encoding="utf-8")
                rows = [{"id": "acme-1", "posted_date": "2026-11-01"}, {"id": "beta-1", "posted_date": "2026-12-02"},
                        {"id": "gamma-1", "posted_date": "2026-01-01"}]
                applied.relevel(rows, TODAY)
                self.assertTrue((Path(d) / "internships/Lvl 3 - Acme - Intern").is_dir())
                self.assertTrue((Path(d) / "jobs/Lvl 1 - Beta - Analyst").is_dir())
                self.assertTrue((Path(d) / "jobs/applied/Lvl 1 - Gamma - Analyst").is_dir())  # applied: untouched
                self.assertEqual(applied.relevel(rows, TODAY), [])  # second run changes nothing
            finally:
                applied.APPS = old_apps


if __name__ == "__main__":
    unittest.main()
