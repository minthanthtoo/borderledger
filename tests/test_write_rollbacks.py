from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from src.db import Database
from src.ledger import manual_adjust
from src.partners import create_account, create_partner
from src.rates import RateStore


class WriteRollbackTest(unittest.TestCase):
    def test_create_account_rolls_back_when_audit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            db.conn.execute("DROP TABLE audit_log")

            with self.assertRaises(Exception):
                create_account(db, "THB Cash", "cash", "THB", actor_id=1)

            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 0)

    def test_create_partner_rolls_back_when_audit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            db.conn.execute("DROP TABLE audit_log")

            with self.assertRaises(Exception):
                create_partner(db, "Desk A", actor_id=1)

            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 0)
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM partners").fetchone()[0], 0)
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM partner_accounts").fetchone()[0], 0)

    def test_rate_update_rolls_back_when_audit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            store = RateStore(db)
            before = store.load()["market"]
            db.conn.execute("DROP TABLE audit_log")

            with self.assertRaises(Exception):
                store.update("market", Decimal("126"), Decimal("128"), "test", actor_id=1)

            after = store.load()["market"]
            self.assertEqual(after.sell_mmk_per_thb, before.sell_mmk_per_thb)
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM rate_history").fetchone()[0], 0)

    def test_manual_adjust_rolls_back_when_audit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            account_id = create_account(db, "THB Cash", "cash", "THB", actor_id=1)
            db.conn.execute("DROP TABLE audit_log")

            with self.assertRaises(Exception):
                manual_adjust(db, account_id, "THB", Decimal("1000"), "Opening", actor_id=1)

            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM movements").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
