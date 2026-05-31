from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.db import Database


class DatabaseTest(unittest.TestCase):
    def test_schema_version_is_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")

            row = db.conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()

            self.assertEqual(row["value"], "1")


if __name__ == "__main__":
    unittest.main()
