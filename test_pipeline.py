"""Integration tests using isolated copies of the checked-in synthetic data."""
import csv
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


class PaymentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "demo project"
        self.project.mkdir()
        for name in ("pipeline.py", "record_decision.py", "schema.sql", "checks.sql",
                     "internal_payments.csv", "bank_statement.csv"):
            shutil.copy(ROOT / name, self.project)
        self.db = self.project / "payments.db"

    def cli(self, script, *args, success=True):
        result = subprocess.run([sys.executable, str(self.project / script), *args],
                                cwd=self.project.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def test_demo(self):
        self.cli("pipeline.py")
        run, = (self.project / "output").iterdir()
        evidence = json.loads((run / "evidence.json").read_text())
        self.assertEqual(evidence["payment_statuses"], {"VERIFIED": 3, "NEEDS_REVIEW": 6})
        self.assertEqual(evidence["exceptions_by_severity"], {"HIGH": 6, "MEDIUM": 1, "LOW": 0})
        self.assertEqual(evidence["name_differences_auto_cleared"][0]["payment_ref"], "DEMO-001")
        with (run / "exceptions_report.csv").open(encoding="utf-8") as f:
            issues = {r["payment_ref"]: r["issue"] for r in csv.DictReader(f)}
        self.assertEqual(issues, {
            "DEMO-002": "AMOUNT_MISMATCH", "DEMO-004": "BENEFICIARY_NAME_MISMATCH",
            "DEMO-005": "MISSING_AT_BANK", "DEMO-007": "POSSIBLE_DUPLICATE",
            "DEMO-010": "ACCOUNT_MISMATCH", "DEMO-011": "NAME_SIMILAR",
            "DEMO-099": "UNEXPECTED_AT_BANK"})
        with (run / "rejected_records.csv").open(encoding="utf-8") as f:
            self.assertEqual([r["reference"] for r in csv.DictReader(f)], ["DEMO-008", "DEMO-009"])
        self.assertIn("£10.00", (run / "alert.txt").read_text(encoding="utf-8"))

    def test_history_and_status(self):
        self.cli("record_decision.py", "--history", success=False)
        self.cli("pipeline.py")
        for action, status in (("HOLD", "HELD"), ("ESCALATE", "ESCALATED"), ("APPROVE", "APPROVED")):
            self.cli("record_decision.py", "DEMO-002", action, "Demo", "Review")
            db = sqlite3.connect(self.db)
            self.addCleanup(db.close)
            self.assertEqual(db.execute("SELECT status FROM internal_payments WHERE payment_id='DEMO-002'").fetchone()[0], status)
        self.assertEqual(len(self.cli("record_decision.py", "--history").splitlines()), 3)
        for sql in ("UPDATE decisions SET reason='changed'", "DELETE FROM decisions"):
            with self.assertRaises(sqlite3.IntegrityError), db:
                db.execute(sql)

    def test_invalid_decisions(self):
        self.cli("pipeline.py")
        for ref, reviewer, reason in (("DEMO-001", "Demo", "Check"), ("DEMO-002", "", "Check"),
                                      ("DEMO-002", "Demo", "  "), ("UNKNOWN", "Demo", "Check")):
            self.cli("record_decision.py", ref, "HOLD", reviewer, reason, success=False)

    def test_rerun_cannot_use_stale_exception(self):
        self.cli("pipeline.py")
        self.cli("record_decision.py", "DEMO-002", "HOLD", "Demo", "Review")
        bank = self.project / "bank_statement.csv"
        bank.write_text(bank.read_text().replace("135.50", "125.50"))
        self.cli("pipeline.py")
        self.assertEqual(len(list((self.project / "output").iterdir())), 2)
        self.cli("record_decision.py", "DEMO-002", "HOLD", "Demo", "Review", success=False)
        self.assertIn("DEMO-002", self.cli("record_decision.py", "--history"))


if __name__ == "__main__":
    unittest.main()
