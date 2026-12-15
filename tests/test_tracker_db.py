"""Priority 4 tests: SQLite tracker, CSV mirror, one-time migration, hand-edit guard, dates.
Run: python -m pytest -q
"""
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_scripts import Sandbox  # noqa: E402

OLD_COLS = ["id", "company", "role", "source", "url", "date_found", "date_applied", "status",
            "contact_name", "contact_email", "last_contact", "next_action", "next_action_date",
            "fit_score", "notes"]


class TrackerDB(Sandbox):
    def setUp(self):
        super().setUp()
        self.csv = self.root / "data" / "tracker.csv"
        self.db = self.root / "data" / "tracker.db"
        self._today = os.environ.get("JARVIS_TODAY")
        os.environ["JARVIS_TODAY"] = "2026-11-28"

    def tearDown(self):
        if self._today is None:
            os.environ.pop("JARVIS_TODAY", None)
        else:
            os.environ["JARVIS_TODAY"] = self._today
        super().tearDown()

    def t(self, *args):
        return self.run_script("tracker.py", *args)

    def old_csv(self, rows):
        with self.csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=OLD_COLS)
            w.writeheader()
            for r in rows:
                w.writerow({c: "" for c in OLD_COLS} | r)

    def test_migrates_old_csv_once_and_keeps_every_field(self):
        self.old_csv([{"id": "a-1", "company": "Acme", "role": "SOC Intern", "status": "applied",
                       "notes": "comma, \"quote\", and\nnewline"},
                      {"id": "b-1", "company": "Beta", "role": "IAM Intern", "status": "found"}])
        r = self.t("list")
        self.assertIn("migrated 2 rows", r.stderr)
        self.assertTrue(self.db.exists())
        self.assertTrue((self.root / "data" / "tracker.backup-2026-11-28.csv").exists())
        self.assertNotIn("migrated", self.t("list").stderr)  # only once
        rows = list(csv.DictReader(self.csv.open(encoding="utf-8")))
        self.assertEqual([x["id"] for x in rows], ["a-1", "b-1"])
        self.assertEqual(rows[0]["notes"], "comma, \"quote\", and\nnewline")
        self.assertIn("follow_up_date", rows[0])

    def test_database_is_the_source_of_truth(self):
        self.t("add", json.dumps({"id": "a-1", "company": "Acme", "role": "SOC Intern", "status": "found"}))
        self.t("update", "a-1", "status=awaiting_approval", "work_mode=hybrid")
        c = sqlite3.connect(self.db)
        try:
            got = c.execute("SELECT status, work_mode FROM jobs WHERE id='a-1'").fetchone()
        finally:
            c.close()
        self.assertEqual(got, ("awaiting_approval", "hybrid"))
        self.assertIn("awaiting_approval", self.csv.read_text(encoding="utf-8"))

    def test_hand_edited_csv_blocks_writes_until_resolved(self):
        self.t("add", json.dumps({"id": "a-1", "company": "Acme", "role": "SOC Intern", "status": "found"}))
        self.csv.write_text(self.csv.read_text(encoding="utf-8").replace("found", "offer"), encoding="utf-8")
        r = self.t("update", "a-1", "status=applied")
        self.assertEqual(r.returncode, 5)
        self.assertIn("BLOCKED", r.stdout)
        self.assertEqual(self.t("import-csv").returncode, 0)  # keep the hand edit
        self.assertIn("offer", self.t("show", "a-1").stdout)
        self.assertEqual(self.t("update", "a-1", "status=applied").returncode, 0)
        self.assertTrue(list(self.db.parent.glob("tracker.db.before-import-*")))

    def test_export_discards_hand_edit(self):
        self.t("add", json.dumps({"id": "a-1", "company": "Acme", "role": "SOC Intern", "status": "found"}))
        self.csv.write_text("junk", encoding="utf-8")
        self.assertEqual(self.t("export").returncode, 0)
        self.assertIn("a-1", self.csv.read_text(encoding="utf-8"))
        self.assertEqual(self.t("check").returncode, 0)

    def test_date_and_value_validation(self):
        self.t("add", json.dumps({"id": "a-1", "company": "Acme", "role": "SOC Intern", "status": "found"}))
        self.assertNotEqual(self.t("update", "a-1", "deadline=Dec 5").returncode, 0)
        self.assertNotEqual(self.t("update", "a-1", "work_mode=sometimes").returncode, 0)
        self.assertNotEqual(self.t("update", "a-1", "id=other").returncode, 0)
        self.assertEqual(self.t("update", "a-1", "deadline=2026-12-05", "status=withdrawn").returncode, 0)
        self.assertNotEqual(self.t("add", json.dumps({"id": "", "company": "C", "role": "r"})).returncode, 0)

    def test_due_sorts_and_marks_overdue(self):
        self.t("add", json.dumps({"id": "a-1", "company": "Acme", "role": "SOC Intern", "status": "applied",
                                  "interview_date": "2026-12-02"}))
        self.t("add", json.dumps({"id": "b-1", "company": "Beta", "role": "IAM Intern", "status": "prepared",
                                  "deadline": "2026-11-20"}))
        self.t("add", json.dumps({"id": "c-1", "company": "Gone", "role": "NOC Intern", "status": "rejected",
                                  "deadline": "2026-11-29"}))
        out = self.t("due", "14").stdout.splitlines()
        self.assertEqual(len(out), 2)
        self.assertIn("OVERDUE deadline: Beta", out[0])
        self.assertIn("interview: Acme", out[1])
