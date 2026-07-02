from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from src.db import Database
from src.ledger import next_ref


class DatabaseTest(unittest.TestCase):
    def test_schema_version_is_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")

            row = db.conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()

            self.assertEqual(row["value"], "7")

    def test_schema_migration_is_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")

            row = db.conn.execute("SELECT version FROM schema_migrations WHERE version = 7").fetchone()

            self.assertIsNotNone(row)

    def test_transactions_have_check_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")

            row = db.conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'transactions'").fetchone()

            self.assertIn("CHECK", row["sql"])
            self.assertIn("status IN", row["sql"])
            self.assertIn("'paid'", row["sql"])

    def test_ref_sequence_table_has_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")

            row = db.conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'txn_ref_sequences'").fetchone()

            self.assertIn("CHECK", row["sql"])
            self.assertIn("last_num >= 0", row["sql"])

    def test_next_ref_uses_shared_sequence_across_connections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.db"
            Database(path).close()

            def allocate_ref(_index: int) -> str:
                db = Database(path, migrate=False)
                try:
                    ref = next_ref(db)
                    db.conn.commit()
                    return ref
                finally:
                    db.close()

            with ThreadPoolExecutor(max_workers=4) as pool:
                refs = list(pool.map(allocate_ref, range(8)))

            self.assertEqual(len(refs), len(set(refs)))
            self.assertEqual(sorted(ref.rsplit("-", 1)[1] for ref in refs), [f"{index:03d}" for index in range(1, 9)])


if __name__ == "__main__":
    unittest.main()
