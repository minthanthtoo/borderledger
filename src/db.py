from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Callable


SCHEMA_VERSION = 7


class Database:
    def __init__(self, path: Path, migrate: bool = True, readonly: bool = False) -> None:
        self.path = path
        if readonly:
            self.conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=30)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        if not readonly:
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        if migrate:
            self.migrate()

    def migrate(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS rates (
                key TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                buy_mmk_per_thb TEXT,
                sell_mmk_per_thb TEXT,
                source TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS rate_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rate_key TEXT NOT NULL,
                buy_mmk_per_thb TEXT,
                sell_mmk_per_thb TEXT,
                source TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_id TEXT NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                before_json TEXT,
                after_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                type TEXT NOT NULL,
                currency TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS partners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                telegram_id TEXT,
                account_id INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            );

            CREATE TABLE IF NOT EXISTS partner_accounts (
                partner_id INTEGER NOT NULL,
                currency TEXT NOT NULL,
                account_id INTEGER NOT NULL,
                PRIMARY KEY(partner_id, currency),
                FOREIGN KEY(partner_id) REFERENCES partners(id),
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            );

            CREATE TABLE IF NOT EXISTS txn_ref_sequences (
                day TEXT PRIMARY KEY CHECK (length(day) = 8),
                last_num INTEGER NOT NULL DEFAULT 0 CHECK (last_num >= 0)
            );

            CREATE TABLE IF NOT EXISTS transactions (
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
                settled_at TEXT,
                FOREIGN KEY(partner_id) REFERENCES partners(id)
            );

            CREATE TABLE IF NOT EXISTS movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                txn_id INTEGER,
                account_id INTEGER NOT NULL,
                currency TEXT NOT NULL,
                amount TEXT NOT NULL,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                confirmed_at TEXT,
                FOREIGN KEY(txn_id) REFERENCES transactions(id),
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            );
            """
        )
        self.conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self.add_column_if_missing("transactions", "cost_rate_value", "TEXT")
        self.add_column_if_missing("transactions", "profit_amount_mmk", "TEXT")
        self.add_column_if_missing("transactions", "status_token", "TEXT")
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_status_token ON transactions(status_token) WHERE status_token IS NOT NULL"
        )
        self.conn.execute(
            """
            INSERT OR IGNORE INTO partner_accounts (partner_id, currency, account_id)
            SELECT p.id, a.currency, p.account_id
            FROM partners p
            JOIN accounts a ON a.id = p.account_id
            """
        )
        self.run_migrations()
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def add_column_if_missing(self, table: str, column: str, definition: str) -> None:
        rows = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        if column not in {row["name"] for row in rows}:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def run_migrations(self) -> None:
        applied = {
            int(row["version"])
            for row in self.conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        if 5 not in applied:
            self.apply_migration(5, self.migrate_v5_constraints)
        if 6 not in applied:
            self.apply_migration(6, self.migrate_v6_ref_sequences)
        if 7 not in applied:
            self.apply_migration(7, self.migrate_v7_remove_paid_status)
        self.conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )

    def apply_migration(self, version: int, migration: Callable[[], None]) -> None:
        self.conn.commit()
        self.conn.execute("PRAGMA foreign_keys=OFF")
        try:
            self.conn.execute("BEGIN")
            migration()
            self.conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            self.conn.execute("PRAGMA foreign_keys=ON")
        self.ensure_foreign_keys_valid()

    def migrate_v5_constraints(self) -> None:
        self.rebuild_table(
            "rates",
            """
            CREATE TABLE rates (
                key TEXT PRIMARY KEY CHECK (key IN ('reference', 'cbm', 'bank', 'market')),
                label TEXT NOT NULL CHECK (length(trim(label)) > 0),
                buy_mmk_per_thb TEXT CHECK (buy_mmk_per_thb IS NULL OR CAST(buy_mmk_per_thb AS REAL) > 0),
                sell_mmk_per_thb TEXT CHECK (sell_mmk_per_thb IS NULL OR CAST(sell_mmk_per_thb AS REAL) > 0),
                source TEXT NOT NULL CHECK (length(trim(source)) > 0),
                updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
                note TEXT NOT NULL DEFAULT '',
                CHECK (buy_mmk_per_thb IS NOT NULL OR sell_mmk_per_thb IS NOT NULL)
            )
            """,
            ("key", "label", "buy_mmk_per_thb", "sell_mmk_per_thb", "source", "updated_at", "note"),
        )
        self.rebuild_table(
            "rate_history",
            """
            CREATE TABLE rate_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rate_key TEXT NOT NULL CHECK (rate_key IN ('reference', 'cbm', 'bank', 'market')),
                buy_mmk_per_thb TEXT CHECK (buy_mmk_per_thb IS NULL OR CAST(buy_mmk_per_thb AS REAL) > 0),
                sell_mmk_per_thb TEXT CHECK (sell_mmk_per_thb IS NULL OR CAST(sell_mmk_per_thb AS REAL) > 0),
                source TEXT NOT NULL CHECK (length(trim(source)) > 0),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
                CHECK (buy_mmk_per_thb IS NOT NULL OR sell_mmk_per_thb IS NOT NULL)
            )
            """,
            ("id", "rate_key", "buy_mmk_per_thb", "sell_mmk_per_thb", "source", "note", "created_at"),
        )
        self.rebuild_table(
            "accounts",
            """
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
                type TEXT NOT NULL CHECK (type IN ('cash', 'bank', 'usdt', 'partner', 'income')),
                currency TEXT NOT NULL CHECK (currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0)
            )
            """,
            ("id", "name", "type", "currency", "created_at"),
        )
        self.rebuild_table(
            "partners",
            """
            CREATE TABLE partners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
                telegram_id TEXT,
                account_id INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            )
            """,
            ("id", "name", "telegram_id", "account_id", "note", "created_at"),
        )
        self.rebuild_table(
            "partner_accounts",
            """
            CREATE TABLE partner_accounts (
                partner_id INTEGER NOT NULL,
                currency TEXT NOT NULL CHECK (currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                account_id INTEGER NOT NULL,
                PRIMARY KEY(partner_id, currency),
                FOREIGN KEY(partner_id) REFERENCES partners(id),
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            )
            """,
            ("partner_id", "currency", "account_id"),
        )
        self.rebuild_table(
            "transactions",
            """
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref TEXT NOT NULL UNIQUE CHECK (length(trim(ref)) > 0),
                customer_label TEXT NOT NULL CHECK (length(trim(customer_label)) > 0),
                send_currency TEXT NOT NULL CHECK (send_currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                send_amount TEXT NOT NULL CHECK (CAST(send_amount AS REAL) > 0),
                receive_currency TEXT NOT NULL CHECK (receive_currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                receive_amount TEXT NOT NULL CHECK (CAST(receive_amount AS REAL) > 0),
                rate_key TEXT NOT NULL CHECK (rate_key IN ('reference', 'cbm', 'bank', 'market')),
                rate_value TEXT NOT NULL CHECK (CAST(rate_value AS REAL) > 0),
                status TEXT NOT NULL CHECK (status IN ('pending', 'paid', 'settled', 'disputed', 'cancelled')),
                partner_id INTEGER,
                staff_id TEXT NOT NULL CHECK (length(trim(staff_id)) > 0),
                note TEXT NOT NULL DEFAULT '',
                screenshot_hash TEXT,
                status_token TEXT,
                cost_rate_value TEXT CHECK (cost_rate_value IS NULL OR CAST(cost_rate_value AS REAL) > 0),
                profit_amount_mmk TEXT,
                created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
                settled_at TEXT,
                FOREIGN KEY(partner_id) REFERENCES partners(id)
            )
            """,
            (
                "id",
                "ref",
                "customer_label",
                "send_currency",
                "send_amount",
                "receive_currency",
                "receive_amount",
                "rate_key",
                "rate_value",
                "status",
                "partner_id",
                "staff_id",
                "note",
                "screenshot_hash",
                "status_token",
                "cost_rate_value",
                "profit_amount_mmk",
                "created_at",
                "settled_at",
            ),
        )
        self.rebuild_table(
            "movements",
            """
            CREATE TABLE movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                txn_id INTEGER,
                account_id INTEGER NOT NULL,
                currency TEXT NOT NULL CHECK (currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                amount TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('inflow', 'outflow', 'adjustment')),
                status TEXT NOT NULL CHECK (status IN ('expected', 'confirmed', 'ignored')),
                confirmed_at TEXT,
                FOREIGN KEY(txn_id) REFERENCES transactions(id),
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            )
            """,
            ("id", "txn_id", "account_id", "currency", "amount", "kind", "status", "confirmed_at"),
        )
        self.ensure_indexes()

    def migrate_v6_ref_sequences(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS txn_ref_sequences (
                day TEXT PRIMARY KEY CHECK (length(day) = 8),
                last_num INTEGER NOT NULL DEFAULT 0 CHECK (last_num >= 0)
            )
            """
        )
        self.conn.execute(
            """
            INSERT INTO txn_ref_sequences (day, last_num)
            SELECT substr(ref, 5, 8), MAX(CAST(substr(ref, 14) AS INTEGER))
            FROM transactions
            WHERE ref GLOB 'TXN-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9]*'
            GROUP BY substr(ref, 5, 8)
            ON CONFLICT(day) DO UPDATE SET last_num = MAX(last_num, excluded.last_num)
            """
        )

    def migrate_v7_remove_paid_status(self) -> None:
        self.rebuild_table(
            "transactions",
            """
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref TEXT NOT NULL UNIQUE CHECK (length(trim(ref)) > 0),
                customer_label TEXT NOT NULL CHECK (length(trim(customer_label)) > 0),
                send_currency TEXT NOT NULL CHECK (send_currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                send_amount TEXT NOT NULL CHECK (CAST(send_amount AS REAL) > 0),
                receive_currency TEXT NOT NULL CHECK (receive_currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                receive_amount TEXT NOT NULL CHECK (CAST(receive_amount AS REAL) > 0),
                rate_key TEXT NOT NULL CHECK (rate_key IN ('reference', 'cbm', 'bank', 'market')),
                rate_value TEXT NOT NULL CHECK (CAST(rate_value AS REAL) > 0),
                status TEXT NOT NULL CHECK (status IN ('pending', 'paid', 'settled', 'disputed', 'cancelled')),
                partner_id INTEGER,
                staff_id TEXT NOT NULL CHECK (length(trim(staff_id)) > 0),
                note TEXT NOT NULL DEFAULT '',
                screenshot_hash TEXT,
                status_token TEXT,
                cost_rate_value TEXT CHECK (cost_rate_value IS NULL OR CAST(cost_rate_value AS REAL) > 0),
                profit_amount_mmk TEXT,
                created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
                settled_at TEXT,
                FOREIGN KEY(partner_id) REFERENCES partners(id)
            )
            """,
            (
                "id",
                "ref",
                "customer_label",
                "send_currency",
                "send_amount",
                "receive_currency",
                "receive_amount",
                "rate_key",
                "rate_value",
                "status",
                "partner_id",
                "staff_id",
                "note",
                "screenshot_hash",
                "status_token",
                "cost_rate_value",
                "profit_amount_mmk",
                "created_at",
                "settled_at",
            ),
        )
        self.rebuild_table(
            "movements",
            """
            CREATE TABLE movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                txn_id INTEGER,
                account_id INTEGER NOT NULL,
                currency TEXT NOT NULL CHECK (currency IN ('THB', 'MMK', 'USDT', 'SGD')),
                amount TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('inflow', 'outflow', 'adjustment')),
                status TEXT NOT NULL CHECK (status IN ('expected', 'confirmed', 'ignored')),
                confirmed_at TEXT,
                FOREIGN KEY(txn_id) REFERENCES transactions(id),
                FOREIGN KEY(account_id) REFERENCES accounts(id)
            )
            """,
            ("id", "txn_id", "account_id", "currency", "amount", "kind", "status", "confirmed_at"),
        )
        self.ensure_indexes()

    def rebuild_table(self, table: str, create_sql: str, columns: tuple[str, ...]) -> None:
        backup = f"{table}_before_v5"
        column_list = ", ".join(columns)
        self.conn.execute(f"ALTER TABLE {table} RENAME TO {backup}")
        self.conn.execute(create_sql)
        self.conn.execute(f"INSERT INTO {table} ({column_list}) SELECT {column_list} FROM {backup}")
        self.conn.execute(f"DROP TABLE {backup}")

    def ensure_indexes(self) -> None:
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_status_token ON transactions(status_token) WHERE status_token IS NOT NULL"
        )

    def ensure_foreign_keys_valid(self) -> None:
        rows = self.conn.execute("PRAGMA foreign_key_check").fetchall()
        if rows:
            raise sqlite3.IntegrityError(f"Foreign key check failed after migration: {[dict(row) for row in rows]}")
