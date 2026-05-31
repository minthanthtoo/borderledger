from __future__ import annotations

from datetime import datetime, timezone

from . import audit
from .db import Database


ACCOUNT_TYPES = {"cash", "bank", "usdt", "partner", "income"}
CURRENCIES = {"THB", "MMK", "USDT", "SGD"}


def create_account(db: Database, name: str, account_type: str, currency: str, actor_id: str | int = "system") -> int:
    account_type = account_type.lower()
    currency = currency.upper()
    if account_type not in ACCOUNT_TYPES:
        raise ValueError(f"Account type must be one of: {', '.join(sorted(ACCOUNT_TYPES))}")
    if currency not in CURRENCIES:
        raise ValueError(f"Currency must be one of: {', '.join(sorted(CURRENCIES))}")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cursor = db.conn.execute(
        "INSERT INTO accounts (name, type, currency, created_at) VALUES (?, ?, ?, ?)",
        (name, account_type, currency, now),
    )
    db.conn.commit()
    account_id = int(cursor.lastrowid)
    audit.log(db, actor_id, "account.create", "account", account_id, None, get_account(db, account_id))
    return account_id


def get_account(db: Database, account_id: int) -> dict[str, object]:
    row = db.conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise ValueError(f"Account not found: {account_id}")
    return dict(row)


def list_accounts(db: Database) -> list[dict[str, object]]:
    rows = db.conn.execute("SELECT * FROM accounts ORDER BY currency, name").fetchall()
    return [dict(row) for row in rows]


def find_account(db: Database, name: str) -> dict[str, object] | None:
    row = db.conn.execute("SELECT * FROM accounts WHERE lower(name) = lower(?)", (name,)).fetchone()
    return dict(row) if row else None


def create_partner(
    db: Database,
    name: str,
    telegram_id: str | None = None,
    note: str = "",
    actor_id: str | int = "system",
) -> int:
    account_id = create_account(db, f"Partner: {name}", "partner", "MMK", actor_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cursor = db.conn.execute(
        """
        INSERT INTO partners (name, telegram_id, account_id, note, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (name, telegram_id, account_id, note, now),
    )
    db.conn.commit()
    partner_id = int(cursor.lastrowid)
    audit.log(db, actor_id, "partner.create", "partner", partner_id, None, get_partner(db, partner_id))
    return partner_id


def get_partner(db: Database, partner_id: int) -> dict[str, object]:
    row = db.conn.execute("SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()
    if row is None:
        raise ValueError(f"Partner not found: {partner_id}")
    return dict(row)


def find_partner(db: Database, name: str) -> dict[str, object] | None:
    row = db.conn.execute("SELECT * FROM partners WHERE lower(name) = lower(?)", (name,)).fetchone()
    return dict(row) if row else None


def list_partners(db: Database) -> list[dict[str, object]]:
    rows = db.conn.execute("SELECT * FROM partners ORDER BY name").fetchall()
    return [dict(row) for row in rows]
