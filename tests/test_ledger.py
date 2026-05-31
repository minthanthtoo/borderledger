from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from src.balances import account_balances, pending_exposure
from src.db import Database
from src.ledger import create_transaction, get_transaction, quote_transaction, transition
from src.partners import create_partner
from src.rates import RateStore


class LedgerTest(unittest.TestCase):
    def test_create_transaction_generates_pending_movements(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            partner_id = create_partner(db, "Desk A", actor_id=1)
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1", partner_id)

            ref = create_transaction(db, txn, actor_id=1)

            saved = get_transaction(db, ref)
            self.assertEqual(saved["status"], "pending")
            expected = pending_exposure(db)
            self.assertEqual(sum(1 for row in expected if row["currency"] == "THB"), 1)
            self.assertTrue(any(row["currency"] == "MMK" for row in expected))

    def test_settle_confirms_movements_and_updates_balances(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
            ref = create_transaction(db, txn, actor_id=1)

            transition(db, ref, "settled", actor_id=1)

            saved = get_transaction(db, ref)
            balances = account_balances(db)
            self.assertEqual(saved["status"], "settled")
            self.assertEqual(pending_exposure(db), [])
            self.assertTrue(any(row["amount"] == Decimal("1000") and row["currency"] == "THB" for row in balances))
            self.assertTrue(any(row["amount"] == Decimal("-125660") and row["currency"] == "MMK" for row in balances))


if __name__ == "__main__":
    unittest.main()
