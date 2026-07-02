from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from src.balances import account_balances, pending_exposure
from src.data_ops import export_csv, restore_drill
from src.db import Database
from src.integrity import validate_database
from src.ledger import create_transaction, daily_report, quote_transaction, transition
from src.onboarding import seed_default_accounts
from src.partners import create_partner
from src.rates import RateStore
from src.reconciliation import reconciliation_alerts


class PilotFlowTest(unittest.TestCase):
    def test_fake_day_rehearsal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            seed_default_accounts(db, actor_id=1)
            rate_store = RateStore(db)
            quote = rate_store.update("market", Decimal("126"), Decimal("128"), "test", actor_id=1)
            partner_id = create_partner(db, "Desk A", actor_id=1)

            refs = []
            for index in range(10):
                txn = quote_transaction(
                    f"Customer {index + 1}",
                    Decimal("1000"),
                    "thb",
                    quote,
                    "1",
                    partner_id=partner_id,
                    cost_rate_value=Decimal("129"),
                )
                refs.append(create_transaction(db, txn, actor_id=1))

            for ref in refs[:8]:
                transition(db, ref, "settled", actor_id=1)
            transition(db, refs[8], "cancelled", actor_id=1)

            report = daily_report(db)
            drill = restore_drill(db, Path(tmp) / "backups")
            exports = export_csv(db, Path(tmp) / "exports")

            self.assertEqual(report["deal_count"], 10)
            self.assertEqual(report["counted_profit"], 8)
            self.assertEqual(len(pending_exposure(db)), 2)
            self.assertTrue(account_balances(db))
            self.assertFalse(reconciliation_alerts(db, pending_hours=24))
            self.assertEqual(drill["issues"], [])
            self.assertTrue(exports)
            self.assertEqual(validate_database(db), [])


if __name__ == "__main__":
    unittest.main()
