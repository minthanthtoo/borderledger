from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def admin_user_ids() -> set[int]:
    return parse_user_ids(os.getenv("ADMIN_USER_IDS", ""))


def staff_user_ids() -> set[int]:
    return parse_user_ids(os.getenv("STAFF_USER_IDS", "")) | admin_user_ids()


def parse_user_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for value in raw.split(","):
        value = value.strip()
        if value:
            ids.add(int(value))
    return ids


def db_file() -> Path:
    return Path(os.getenv("DB_FILE", "data/ledger.db"))


def rates_file() -> Path:
    return Path(os.getenv("RATES_FILE", "data/rates.json"))


def rate_stale_hours() -> int:
    return int(os.getenv("RATE_STALE_HOURS", "24"))


def alert_pending_hours() -> int:
    return int(os.getenv("ALERT_PENDING_HOURS", "24"))


def ops_chat_id() -> int | None:
    return optional_int("OPS_CHAT_ID")


def daily_report_time() -> str:
    return os.getenv("DAILY_REPORT_TIME", "").strip()


def alert_push_interval_minutes() -> int:
    return int(os.getenv("ALERT_PUSH_INTERVAL_MINUTES", "0"))


def backup_push_interval_hours() -> int:
    return int(os.getenv("BACKUP_PUSH_INTERVAL_HOURS", "0"))


def backup_retention_days() -> int:
    return int(os.getenv("BACKUP_RETENTION_DAYS", "30"))


def backup_max_age_hours() -> int:
    return int(os.getenv("BACKUP_MAX_AGE_HOURS", "0"))


def backup_dir() -> Path:
    return Path(os.getenv("BACKUP_DIR", "data/backups"))


def remote_backup_dir() -> Path | None:
    raw = os.getenv("REMOTE_BACKUP_DIR", "").strip()
    return Path(raw) if raw else None


def export_dir() -> Path:
    return Path(os.getenv("EXPORT_DIR", "data/exports"))


def billing_status() -> str:
    return os.getenv("BILLING_STATUS", "trial")


def billing_plan() -> str:
    return os.getenv("BILLING_PLAN", "operator")


def billing_period_end() -> str:
    return os.getenv("BILLING_PERIOD_END", "").strip()


def optional_int(name: str) -> int | None:
    raw = os.getenv(name, "").strip()
    return int(raw) if raw else None
