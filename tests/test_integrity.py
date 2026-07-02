from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.db import Database
from src.integrity import validate_database
from src.ledger import create_transaction, manual_adjust, quote_transaction
from src.partners import create_partner
from src.rates import RateStore


class IntegrityTest(unittest.TestCase):
    def test_valid_database_has_no_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)

            self.assertEqual(validate_database(db), [])

    def test_manual_adjust_rejects_account_currency_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            account_id = db.conn.execute("SELECT id FROM accounts WHERE currency = 'THB' LIMIT 1").fetchone()
            if account_id is None:
                from src.partners import create_account

                thb_account_id = create_account(db, "THB Cash", "cash", "THB", actor_id=1)
            else:
                thb_account_id = int(account_id["id"])

            with self.assertRaises(ValueError):
                manual_adjust(db, thb_account_id, "MMK", Decimal("1000"), "bad", actor_id=1)

    def test_invalid_transaction_status_is_rejected_by_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)

            with self.assertRaises(sqlite3.IntegrityError):
                db.conn.execute("UPDATE transactions SET status = 'mystery' WHERE ref = ?", (ref,))

            db.conn.rollback()
            self.assertEqual(validate_database(db), [])

    def test_partner_subaccounts_have_matching_currency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            partner_id = create_partner(db, "Desk A", actor_id=1)
            create_transaction(
                db,
                quote_transaction("Customer A", Decimal("125300"), "mmk", quote, "1", partner_id=partner_id),
                actor_id=1,
            )

            rows = db.conn.execute(
                """
                SELECT pa.currency, a.name, a.currency AS account_currency
                FROM partner_accounts pa
                JOIN accounts a ON a.id = pa.account_id
                WHERE pa.partner_id = ?
                """,
                (partner_id,),
            ).fetchall()
            mapped = {row["currency"]: row["account_currency"] for row in rows}

            self.assertEqual(mapped["THB"], "THB")
            self.assertEqual(validate_database(db), [])


if __name__ == "__main__":
    unittest.main()
