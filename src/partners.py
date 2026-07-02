from __future__ import annotations

from datetime import datetime, timezone

from . import audit
from .db import Database


ACCOUNT_TYPES = {"cash", "bank", "usdt", "partner", "income"}
CURRENCIES = {"THB", "MMK", "USDT", "SGD"}
PARTNER_CURRENCIES = ("THB", "MMK", "USDT", "SGD")


def create_account(db: Database, name: str, account_type: str, currency: str, actor_id: str | int = "system") -> int:
    try:
        account_type = account_type.lower()
        currency = currency.upper()
        if account_type not in ACCOUNT_TYPES:
            raise ValueError(f"Account type must be one of: {', '.join(sorted(ACCOUNT_TYPES))}")
        if currency not in CURRENCIES:
            raise ValueError(f"Currency must be one of: {', '.join(sorted(CURRENCIES))}")

        account_id = insert_account(db, name, account_type, currency)
        audit.log(db, actor_id, "account.create", "account", account_id, None, get_account(db, account_id))
        db.conn.commit()
        return account_id
    except Exception:
        db.conn.rollback()
        raise


def insert_account(db: Database, name: str, account_type: str, currency: str) -> int:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cursor = db.conn.execute(
        "INSERT INTO accounts (name, type, currency, created_at) VALUES (?, ?, ?, ?)",
        (name, account_type, currency, now),
    )
    return int(cursor.lastrowid)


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
    try:
        account_id = insert_account(db, f"Partner: {name} MMK", "partner", "MMK")
        audit.log(db, actor_id, "account.create", "account", account_id, None, get_account(db, account_id))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cursor = db.conn.execute(
            """
            INSERT INTO partners (name, telegram_id, account_id, note, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, telegram_id, account_id, note, now),
        )
        partner_id = int(cursor.lastrowid)
        db.conn.execute(
            "INSERT OR IGNORE INTO partner_accounts (partner_id, currency, account_id) VALUES (?, ?, ?)",
            (partner_id, "MMK", account_id),
        )
        for currency in PARTNER_CURRENCIES:
            ensure_partner_account(db, partner_id, currency, actor_id)
        audit.log(db, actor_id, "partner.create", "partner", partner_id, None, get_partner(db, partner_id))
        db.conn.commit()
        return partner_id
    except Exception:
        db.conn.rollback()
        raise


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


def ensure_partner_account(db: Database, partner_id: int, currency: str, actor_id: str | int = "system") -> int:
    currency = currency.upper()
    if currency not in CURRENCIES:
        raise ValueError(f"Currency must be one of: {', '.join(sorted(CURRENCIES))}")
    existing = db.conn.execute(
        "SELECT account_id FROM partner_accounts WHERE partner_id = ? AND currency = ?",
        (partner_id, currency),
    ).fetchone()
    if existing:
        return int(existing["account_id"])

    partner = get_partner(db, partner_id)
    account_name = f"Partner: {partner['name']} {currency}"
    account = find_account(db, account_name)
    if account:
        account_id = int(account["id"])
    else:
        account_id = insert_account(db, account_name, "partner", currency)
        audit.log(db, actor_id, "account.create", "account", account_id, None, get_account(db, account_id))
    db.conn.execute(
        "INSERT OR IGNORE INTO partner_accounts (partner_id, currency, account_id) VALUES (?, ?, ?)",
        (partner_id, currency, account_id),
    )
    return account_id
