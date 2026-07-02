from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.db import Database
from src.ledger import next_ref


class MigrationTest(unittest.TestCase):
    def test_legacy_database_migrates_to_v7_preserving_rows_and_sequences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            create_legacy_database(path)

            db = Database(path)

            self.assertEqual(db.conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()["value"], "7")
            migrated_versions = {row["version"] for row in db.conn.execute("SELECT version FROM schema_migrations").fetchall()}
            self.assertTrue({5, 6, 7}.issubset(migrated_versions))
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 1)
            self.assertEqual(db.conn.execute("SELECT COUNT(*) FROM movements").fetchone()[0], 2)
            self.assertEqual(db.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            legacy_sequence = db.conn.execute(
                "SELECT last_num FROM txn_ref_sequences WHERE day = ?",
                ("20260624",),
            ).fetchone()
            self.assertEqual(legacy_sequence["last_num"], 5)

            ref = next_ref(db)
            self.assertRegex(ref, r"^TXN-\d{8}-\d{3}$")
            expected_suffix = "006" if ref.startswith("TXN-20260624-") else "001"
            self.assertTrue(ref.endswith(f"-{expected_suffix}"))


def create_legacy_database(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO schema_meta (key, value) VALUES ('schema_version', '4');
            CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE rates (
                key TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                buy_mmk_per_thb TEXT,
                sell_mmk_per_thb TEXT,
                source TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE rate_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rate_key TEXT NOT NULL,
                buy_mmk_per_thb TEXT,
                sell_mmk_per_thb TEXT,
                source TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_id TEXT NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                before_json TEXT,
                after_json TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                type TEXT NOT NULL,
                currency TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE partners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                telegram_id TEXT,
                account_id INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE partner_accounts (
                partner_id INTEGER NOT NULL,
                currency TEXT NOT NULL,
                account_id INTEGER NOT NULL,
                PRIMARY KEY(partner_id, currency)
            );
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref TEXT NOT NULL UNIQUE,
                customer_label TEXT NOT NULL,
                send_currency TEXT NOT NULL,
                send_amount TEXT NOT NULL,
                receive_currency TEXT NOT NULL,
                receive_amount TEXT NOT NULL,
                rate_key TEXT NOT NULL,
                rate_value TEXT NOT NULL,
                status TEXT NOT NULL,
                partner_id INTEGER,
                staff_id TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                screenshot_hash TEXT,
                status_token TEXT,
                cost_rate_value TEXT,
                profit_amount_mmk TEXT,
                created_at TEXT NOT NULL,
                settled_at TEXT
            );
            CREATE TABLE movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                txn_id INTEGER,
                account_id INTEGER NOT NULL,
                currency TEXT NOT NULL,
                amount TEXT NOT NULL,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                confirmed_at TEXT
            );
            INSERT INTO rates VALUES ('market', 'Market', '126', '128', 'test', '2026-06-24T00:00:00+00:00', '');
            INSERT INTO accounts VALUES (1, 'Customer clearing THB', 'cash', 'THB', '2026-06-24T00:00:00+00:00');
            INSERT INTO accounts VALUES (2, 'Payout clearing MMK', 'cash', 'MMK', '2026-06-24T00:00:00+00:00');
            INSERT INTO transactions VALUES (1, 'TXN-20260624-005', 'Customer A', 'THB', '1000', 'MMK', '128000', 'market', '128', 'paid', NULL, '1', '', NULL, 'token', '127', '-1000', '2026-06-24T00:00:00+00:00', NULL);
            INSERT INTO movements VALUES (1, 1, 1, 'THB', '1000', 'inflow', 'expected', NULL);
            INSERT INTO movements VALUES (2, 1, 2, 'MMK', '-128000', 'outflow', 'expected', NULL);
            """
        )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    unittest.main()
