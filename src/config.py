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
