from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.db import Database
from src.onboarding import format_setup_status, seed_default_accounts, setup_status
from src.rates import RateStore


class OnboardingTest(unittest.TestCase):
    def test_seed_default_accounts_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")

            first = seed_default_accounts(db, actor_id=1)
            second = seed_default_accounts(db, actor_id=1)

            self.assertEqual(len(first), 6)
            self.assertEqual(second, [])

    def test_setup_status_reports_missing_partner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            rate_store = RateStore(db)
            seed_default_accounts(db, actor_id=1)

            status = setup_status(db, rate_store)
            text = format_setup_status(status)

            self.assertEqual(status["missing_accounts"], [])
            self.assertEqual(status["missing_rates"], [])
            self.assertIn("/partner Desk1", text)


if __name__ == "__main__":
    unittest.main()
