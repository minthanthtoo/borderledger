from __future__ import annotations

from datetime import datetime, timedelta, timezone
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from src.db import Database
from src.ledger import create_transaction, quote_transaction, transition
from src.partners import create_partner
from src.rates import RateStore
from src.reconciliation import reconciliation_alerts


class ReconciliationTest(unittest.TestCase):
    def test_stale_pending_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            ref = create_transaction(db, quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1"), actor_id=1)
            old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(timespec="seconds")
            db.conn.execute("UPDATE transactions SET created_at = ? WHERE ref = ?", (old, ref))
            db.conn.commit()

            alerts = reconciliation_alerts(db, pending_hours=24)

            self.assertTrue(any(alert.code == "stale_pending" for alert in alerts))

    def test_duplicate_screenshot_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            first = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
            second = quote_transaction("Customer B", Decimal("2000"), "thb", quote, "1")
            create_transaction(db, replace(first, screenshot_hash="abc"), actor_id=1)
            create_transaction(db, replace(second, screenshot_hash="abc"), actor_id=1)

            alerts = reconciliation_alerts(db, pending_hours=24)

            self.assertTrue(any(alert.code == "duplicate_screenshot" for alert in alerts))

    def test_duplicate_transaction_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
            create_transaction(db, txn, actor_id=1)
            create_transaction(db, txn, actor_id=1)

            alerts = reconciliation_alerts(db, pending_hours=24)

            self.assertTrue(any(alert.code == "duplicate_transaction" for alert in alerts))

    def test_cancelled_transaction_is_excluded_from_duplicate_transaction_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
            original = create_transaction(db, txn, actor_id=1)
            create_transaction(db, txn, actor_id=1)
            transition(db, original, "cancelled", actor_id=1)

            alerts = reconciliation_alerts(db, pending_hours=24)

            self.assertFalse(any(alert.code == "duplicate_transaction" for alert in alerts))

    def test_partner_backlog_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            partner_id = create_partner(db, "Desk A", actor_id=1)
            first = create_transaction(
                db,
                quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1", partner_id=partner_id),
                actor_id=1,
            )
            second = create_transaction(
                db,
                quote_transaction("Customer B", Decimal("2000"), "thb", quote, "1", partner_id=partner_id),
                actor_id=1,
            )
            old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(timespec="seconds")
            db.conn.execute("UPDATE transactions SET created_at = ? WHERE ref IN (?, ?)", (old, first, second))
            db.conn.commit()

            alerts = reconciliation_alerts(db, pending_hours=24)

            self.assertTrue(any(alert.code == "partner_backlog" and "Desk A" in alert.message for alert in alerts))


if __name__ == "__main__":
    unittest.main()
