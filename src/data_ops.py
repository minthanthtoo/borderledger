from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sqlite3

from .db import Database
from .integrity import format_integrity_issues, validate_database


EXPORT_TABLES = (
    "rates",
    "rate_history",
    "accounts",
    "partners",
    "transactions",
    "movements",
    "audit_log",
)


def timestamp_slug() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def backup_database(db: Database, backup_dir: Path, retention_days: int | None = None) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = unique_path(backup_dir / f"ledger-{timestamp_slug()}.db")
    with sqlite3.connect(target) as backup_conn:
        db.conn.backup(backup_conn)
    write_backup_manifest(db, target)
    if retention_days is not None and retention_days > 0:
        prune_old_backups(backup_dir, retention_days)
    return target


def mirror_backup_to_remote(backup_path: Path, remote_backup_dir: Path) -> list[Path]:
    if not backup_path.exists():
        raise FileNotFoundError(backup_path)
    manifest_path = backup_path.with_suffix(".json")
    if not manifest_path.exists():
        raise FileNotFoundError(manifest_path)
    remote_backup_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for source in (backup_path, manifest_path):
        temp_target = remote_backup_dir / f".{source.name}.tmp"
        final_target = remote_backup_dir / source.name
        shutil.copy2(source, temp_target)
        temp_target.replace(final_target)
        copied.append(final_target)
    return copied


def write_backup_manifest(db: Database, backup_path: Path) -> Path:
    result = verify_backup(backup_path)
    row = db.conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    manifest = {
        "backup_file": backup_path.name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "schema_version": row["value"] if row else "unknown",
        "size_bytes": backup_path.stat().st_size,
        "table_counts": result["table_counts"],
        "integrity_issue_count": len(result["issues"]),
    }
    manifest_path = backup_path.with_suffix(".json")
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path


def prune_old_backups(backup_dir: Path, retention_days: int, now: datetime | None = None) -> list[Path]:
    if retention_days <= 0:
        return []
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(days=retention_days)
    removed = []
    for backup_path in backup_dir.glob("ledger-*.db"):
        modified = datetime.fromtimestamp(backup_path.stat().st_mtime, tz=timezone.utc)
        if modified >= cutoff:
            continue
        for path in (backup_path, backup_path.with_suffix(".json")):
            if path.exists():
                path.unlink()
                removed.append(path)
    return removed


def verify_backup(path: Path) -> dict[str, object]:
    if not path.exists():
        raise FileNotFoundError(path)
    restored = Database(path, migrate=False, readonly=True)
    try:
        issues = validate_database(restored)
        table_counts = {
            table: restored.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in EXPORT_TABLES
        }
        return {"path": path, "issues": issues, "table_counts": table_counts}
    finally:
        restored.close()


def restore_drill(db: Database, backup_dir: Path, retention_days: int | None = None) -> dict[str, object]:
    path = backup_database(db, backup_dir, retention_days)
    result = verify_backup(path)
    result["created_backup"] = path
    return result


def remote_restore_drill(remote_backup_dir: Path) -> dict[str, object]:
    backups = sorted(remote_backup_dir.glob("ledger-*.db"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not backups:
        raise FileNotFoundError(f"No remote backups found in {remote_backup_dir}")
    path = backups[0]
    result = verify_backup(path)
    result["remote_backup"] = path
    return result


def latest_backup_age_hours(backup_dir: Path, now: datetime | None = None) -> float | None:
    backups = list(backup_dir.glob("ledger-*.db"))
    if not backups:
        return None
    latest = max(backups, key=lambda path: path.stat().st_mtime)
    current = now or datetime.now(timezone.utc)
    modified = datetime.fromtimestamp(latest.stat().st_mtime, tz=timezone.utc)
    return (current - modified).total_seconds() / 3600


def format_restore_drill(result: dict[str, object]) -> str:
    issues = result["issues"]
    if not isinstance(issues, list):
        issues = []
    counts = result["table_counts"]
    if not isinstance(counts, dict):
        counts = {}
    status = "passed" if not issues else "failed"
    count_text = ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
    text = f"Restore drill {status}: {result['path']}\nTables: {count_text}"
    if issues:
        text += f"\nIssues:\n{format_integrity_issues(issues)}"
    return text


def export_csv(db: Database, export_dir: Path) -> list[Path]:
    export_dir.mkdir(parents=True, exist_ok=True)
    run_dir = unique_path(export_dir / f"export-{timestamp_slug()}")
    run_dir.mkdir()
    paths = []
    for table in EXPORT_TABLES:
        rows = db.conn.execute(f"SELECT * FROM {table}").fetchall()
        columns = [description[0] for description in db.conn.execute(f"SELECT * FROM {table} LIMIT 0").description]
        path = run_dir / f"{table}.csv"
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([row[column] for column in columns])
        paths.append(path)
    return paths


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for index in range(1, 1000):
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"Could not allocate unique path for {path}")
