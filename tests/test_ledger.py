from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from src.balances import account_balances, partner_position_labels, pending_exposure
from src.db import Database
from src.ledger import correct_transaction, create_transaction, daily_report, get_transaction, get_transaction_by_status_token, quote_transaction, transition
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
            mmk_rows = [row for row in expected if row["currency"] == "MMK"]
            self.assertEqual(len(mmk_rows), 1)
            self.assertEqual(mmk_rows[0]["amount"], Decimal("-125660"))
            self.assertTrue(saved["status_token"])
            self.assertEqual(get_transaction_by_status_token(db, saved["status_token"])["ref"], ref)

    def test_status_tokens_are_unique(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]

            first = get_transaction(
                db,
                create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1),
            )
            second = get_transaction(
                db,
                create_transaction(db, quote_transaction("Customer B", Decimal("1000"), "thb", quote, "1"), actor_id=1),
            )

            self.assertNotEqual(first["status_token"], second["status_token"])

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

    def test_cost_rate_records_profit_in_mmk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1", cost_rate_value=Decimal("127.00"))

            ref = create_transaction(db, txn, actor_id=1)
            transition(db, ref, "settled", actor_id=1)

            saved = get_transaction(db, ref)
            report = daily_report(db)
            self.assertEqual(saved["profit_amount_mmk"], "1340.00")
            self.assertEqual(report["total_profit_mmk"], Decimal("1340.00"))
            self.assertEqual(report["counted_profit"], 1)

    def test_cancelled_costed_transaction_is_excluded_from_economic_report_totals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1", cost_rate_value=Decimal("127.00"))
            ref = create_transaction(db, txn, actor_id=1)

            transition(db, ref, "cancelled", actor_id=1)

            report = daily_report(db)
            self.assertEqual(report["deal_count"], 1)
            self.assertEqual(report["total_profit_mmk"], Decimal("0"))
            self.assertEqual(report["counted_profit"], 0)
            self.assertEqual(report["volume_by_currency"], {})

    def test_partner_position_label_shows_who_owes_whom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            partner_id = create_partner(db, "Desk A", actor_id=1)
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1", partner_id)
            ref = create_transaction(db, txn, actor_id=1)

            transition(db, ref, "settled", actor_id=1)

            self.assertEqual(partner_position_labels(db), ["We owe Desk A: 125,660 MMK"])

    def test_partner_transaction_does_not_double_count_receive_currency_outflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            partner_id = create_partner(db, "Desk A", actor_id=1)
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1", partner_id)
            ref = create_transaction(db, txn, actor_id=1)

            transition(db, ref, "settled", actor_id=1)

            mmk_balances = [row for row in account_balances(db) if row["currency"] == "MMK"]
            self.assertEqual(sum(row["amount"] for row in mmk_balances), Decimal("-125660"))
            self.assertEqual(partner_position_labels(db), ["We owe Desk A: 125,660 MMK"])

    def test_create_transaction_rolls_back_when_audit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
            db.conn.execute("DROP TABLE audit_log")

            with self.assertRaises(Exception):
                create_transaction(db, txn, actor_id=1)

            count = db.conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
            self.assertEqual(count, 0)

    def test_cancelled_transaction_clears_pending_exposure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)

            transition(db, ref, "cancelled", actor_id=1)

            self.assertEqual(get_transaction(db, ref)["status"], "cancelled")
            self.assertEqual(pending_exposure(db), [])

    def test_paid_keeps_movements_expected_until_settled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)

            transition(db, ref, "paid", actor_id=1)

            self.assertEqual(get_transaction(db, ref)["status"], "paid")
            self.assertNotEqual(pending_exposure(db), [])
            self.assertEqual(account_balances(db), [])

            transition(db, ref, "settled", actor_id=1)

            self.assertEqual(get_transaction(db, ref)["status"], "settled")
            self.assertEqual(pending_exposure(db), [])
            self.assertTrue(account_balances(db))

    def test_paid_can_be_cancelled_without_confirming_movements(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)

            transition(db, ref, "paid", actor_id=1)
            transition(db, ref, "cancelled", actor_id=1)

            self.assertEqual(get_transaction(db, ref)["status"], "cancelled")
            self.assertEqual(pending_exposure(db), [])
            self.assertEqual(account_balances(db), [])

    def test_correct_transaction_cancels_original_and_creates_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            original_ref = create_transaction(
                db,
                quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"),
                actor_id=1,
            )
            replacement = quote_transaction("Customer A", Decimal("2000"), "thb", quote, "1", note="fixed amount")

            new_ref = correct_transaction(db, original_ref, replacement, actor_id=1)

            self.assertEqual(get_transaction(db, original_ref)["status"], "cancelled")
            self.assertEqual(get_transaction(db, new_ref)["status"], "pending")
            self.assertIn(f"correction_of={original_ref}", get_transaction(db, new_ref)["note"])
            self.assertEqual(sum(1 for row in pending_exposure(db) if row["currency"] == "THB"), 1)

    def test_settled_transaction_cannot_be_corrected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            original_ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)
            transition(db, original_ref, "settled", actor_id=1)

            with self.assertRaises(ValueError):
                correct_transaction(db, original_ref, quote_transaction("Customer A", Decimal("2000"), "thb", quote, "1"), actor_id=1)

    def test_closed_transaction_cannot_transition_to_another_closed_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)
            transition(db, ref, "settled", actor_id=1)

            with self.assertRaises(ValueError):
                transition(db, ref, "cancelled", actor_id=1)

            self.assertEqual(get_transaction(db, ref)["status"], "settled")
            self.assertEqual(pending_exposure(db), [])

    def test_repeating_same_transition_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)
            transition(db, ref, "settled", actor_id=1)

            transition(db, ref, "settled", actor_id=1)

            balances = account_balances(db)
            self.assertEqual(get_transaction(db, ref)["status"], "settled")
            self.assertEqual(sum(1 for row in balances if row["currency"] == "THB"), 1)

    def test_cancelled_transaction_cannot_be_corrected_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            original_ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)
            transition(db, original_ref, "cancelled", actor_id=1)

            with self.assertRaises(ValueError):
                correct_transaction(db, original_ref, quote_transaction("Customer A", Decimal("2000"), "thb", quote, "1"), actor_id=1)


if __name__ == "__main__":
    unittest.main()
