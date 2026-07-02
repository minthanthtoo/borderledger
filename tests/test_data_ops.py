from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
import unittest

from src.data_ops import backup_database, export_csv, latest_backup_age_hours, mirror_backup_to_remote, remote_restore_drill, prune_old_backups, restore_drill, verify_backup
from src.db import Database
from src.ledger import create_transaction, quote_transaction
from src.rates import RateStore


class DataOpsTest(unittest.TestCase):
    def test_backup_database_creates_restorable_sqlite_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quote = RateStore(db).load()["market"]
            txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
            create_transaction(db, txn, actor_id=1)

            backup_path = backup_database(db, Path(tmp) / "backups")
            restored = Database(backup_path)

            count = restored.conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
            self.assertEqual(count, 1)
            self.assertTrue(backup_path.with_suffix(".json").exists())

    def test_backup_manifest_contains_schema_and_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)

            backup_path = backup_database(db, Path(tmp) / "backups")
            manifest = json.loads(backup_path.with_suffix(".json").read_text(encoding="utf-8"))

            self.assertEqual(manifest["backup_file"], backup_path.name)
            self.assertEqual(manifest["schema_version"], "7")
            self.assertIn("transactions", manifest["table_counts"])
            self.assertEqual(manifest["integrity_issue_count"], 0)

    def test_prune_old_backups_removes_db_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backup_dir = Path(tmp) / "backups"
            backup_dir.mkdir()
            old_db = backup_dir / "ledger-old.db"
            old_manifest = backup_dir / "ledger-old.json"
            fresh_db = backup_dir / "ledger-fresh.db"
            old_db.write_text("old", encoding="utf-8")
            old_manifest.write_text("{}", encoding="utf-8")
            fresh_db.write_text("fresh", encoding="utf-8")
            now = datetime.now(timezone.utc)
            old_mtime = (now - timedelta(days=40)).timestamp()
            fresh_mtime = (now - timedelta(days=1)).timestamp()
            os.utime(old_db, (old_mtime, old_mtime))
            os.utime(old_manifest, (old_mtime, old_mtime))
            os.utime(fresh_db, (fresh_mtime, fresh_mtime))

            removed = prune_old_backups(backup_dir, retention_days=30, now=now)

            self.assertIn(old_db, removed)
            self.assertIn(old_manifest, removed)
            self.assertFalse(old_db.exists())
            self.assertFalse(old_manifest.exists())
            self.assertTrue(fresh_db.exists())

    def test_restore_drill_creates_and_verifies_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)

            result = restore_drill(db, Path(tmp) / "backups")

            self.assertTrue(result["created_backup"].exists())
            self.assertEqual(result["issues"], [])
            self.assertIn("transactions", result["table_counts"])

    def test_mirror_backup_to_remote_copies_db_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)
            backup_path = backup_database(db, Path(tmp) / "backups")

            copied = mirror_backup_to_remote(backup_path, Path(tmp) / "remote")

            self.assertEqual({path.name for path in copied}, {backup_path.name, backup_path.with_suffix(".json").name})
            self.assertTrue(all(path.exists() for path in copied))

    def test_remote_restore_drill_verifies_latest_mirrored_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)
            backup_path = backup_database(db, Path(tmp) / "backups")
            mirror_backup_to_remote(backup_path, Path(tmp) / "remote")

            result = remote_restore_drill(Path(tmp) / "remote")

            self.assertEqual(result["issues"], [])
            self.assertTrue(result["remote_backup"].exists())

    def test_latest_backup_age_hours_returns_none_without_backups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(latest_backup_age_hours(Path(tmp)))

    def test_verify_backup_does_not_require_writable_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)
            backup_path = backup_database(db, Path(tmp) / "backups")

            result = verify_backup(backup_path)

            self.assertEqual(result["issues"], [])

    def test_export_csv_writes_core_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)

            paths = export_csv(db, Path(tmp) / "exports")
            names = {path.name for path in paths}

            self.assertIn("transactions.csv", names)
            self.assertIn("audit_log.csv", names)
            self.assertTrue(all(path.exists() for path in paths))

    def test_export_csv_uses_unique_directory_on_timestamp_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            RateStore(db)
            export_dir = Path(tmp) / "exports"
            from unittest.mock import patch

            with patch("src.data_ops.timestamp_slug", return_value="fixed"):
                first = export_csv(db, export_dir)
                second = export_csv(db, export_dir)

            self.assertNotEqual(first[0].parent, second[0].parent)
            self.assertTrue(first[0].parent.name.startswith("export-fixed"))
            self.assertTrue(second[0].parent.name.startswith("export-fixed"))


if __name__ == "__main__":
    unittest.main()
