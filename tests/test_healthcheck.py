from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.healthcheck import main
from src.data_ops import backup_database
from src.db import Database
from src.rates import RateStore


class HealthcheckTest(unittest.TestCase):
    def test_healthcheck_creates_and_validates_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = StringIO()
            env = {
                "DB_FILE": str(Path(tmp) / "ledger.db"),
            }

            with patch.dict(os.environ, env, clear=False), redirect_stdout(output):
                main()

            self.assertIn("ok schema_version=", output.getvalue())

    def test_healthcheck_fails_when_backup_is_required_but_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "DB_FILE": str(Path(tmp) / "ledger.db"),
                "BACKUP_DIR": str(Path(tmp) / "backups"),
                "BACKUP_MAX_AGE_HOURS": "26",
            }

            with patch.dict(os.environ, env, clear=False):
                with self.assertRaises(SystemExit):
                    main()

    def test_healthcheck_passes_with_fresh_required_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)
            backup_database(db, Path(tmp) / "backups")
            db.close()
            output = StringIO()
            env = {
                "DB_FILE": str(Path(tmp) / "ledger.db"),
                "BACKUP_DIR": str(Path(tmp) / "backups"),
                "BACKUP_MAX_AGE_HOURS": "26",
            }

            with patch.dict(os.environ, env, clear=False), redirect_stdout(output):
                main()

            self.assertIn("ok schema_version=", output.getvalue())


if __name__ == "__main__":
    unittest.main()
