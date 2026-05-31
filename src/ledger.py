from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from . import audit
from .db import Database
from .rates import RateQuote, convert, rate_for_direction


STATUSES = {"pending", "paid", "settled", "disputed", "cancelled"}


@dataclass(frozen=True)
class NewTransaction:
    customer_label: str
    send_currency: str
    send_amount: Decimal
    receive_currency: str
    receive_amount: Decimal
    rate_key: str
    rate_value: Decimal
    staff_id: str
    partner_id: int | None = None
    note: str = ""
    screenshot_hash: str | None = None


def quote_transaction(
    customer_label: str,
    amount: Decimal,
    currency: str,
    quote: RateQuote,
    staff_id: str,
    partner_id: int | None = None,
    note: str = "",
) -> NewTransaction:
    receive_amount, receive_currency = convert(amount, currency, quote)
    rate_value = rate_for_direction(currency, quote)
    if rate_value is None:
        raise ValueError(f"{quote.key} has no usable rate for {currency}")
    return NewTransaction(
        customer_label=customer_label,
        send_currency=currency.upper(),
        send_amount=amount,
        receive_currency=receive_currency,
        receive_amount=receive_amount,
        rate_key=quote.key,
        rate_value=rate_value,
        staff_id=staff_id,
        partner_id=partner_id,
        note=note,
    )


def create_transaction(db: Database, txn: NewTransaction, actor_id: str | int) -> str:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ref = next_ref(db)
    cursor = db.conn.execute(
        """
        INSERT INTO transactions
            (ref, customer_label, send_currency, send_amount, receive_currency, receive_amount,
             rate_key, rate_value, status, partner_id, staff_id, note, screenshot_hash,
             created_at, settled_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, NULL)
        """,
        (
            ref,
            txn.customer_label,
            txn.send_currency,
            str(txn.send_amount),
            txn.receive_currency,
            str(txn.receive_amount),
            txn.rate_key,
            str(txn.rate_value),
            txn.partner_id,
            txn.staff_id,
            txn.note,
            txn.screenshot_hash,
            now,
        ),
    )
    txn_id = int(cursor.lastrowid)
    create_expected_movements(db, txn_id, txn)
    db.conn.commit()
    audit.log(db, actor_id, "txn.create", "transaction", ref, None, get_transaction(db, ref))
    return ref


def create_expected_movements(db: Database, txn_id: int, txn: NewTransaction) -> None:
    customer_account_id = ensure_account(db, f"Customer clearing {txn.send_currency}", "cash", txn.send_currency)
    payout_account_id = ensure_account(db, f"Payout clearing {txn.receive_currency}", "cash", txn.receive_currency)
    insert_movement(db, txn_id, customer_account_id, txn.send_currency, txn.send_amount, "inflow", "expected")
    insert_movement(db, txn_id, payout_account_id, txn.receive_currency, -txn.receive_amount, "outflow", "expected")

    if txn.partner_id is not None:
        partner = db.conn.execute("SELECT account_id FROM partners WHERE id = ?", (txn.partner_id,)).fetchone()
        if partner is None:
            raise ValueError(f"Partner not found: {txn.partner_id}")
        insert_movement(db, txn_id, int(partner["account_id"]), txn.receive_currency, txn.receive_amount, "inflow", "expected")


def insert_movement(
    db: Database,
    txn_id: int | None,
    account_id: int,
    currency: str,
    amount: Decimal,
    kind: str,
    status: str,
) -> None:
    db.conn.execute(
        """
        INSERT INTO movements (txn_id, account_id, currency, amount, kind, status, confirmed_at)
        VALUES (?, ?, ?, ?, ?, ?, NULL)
        """,
        (txn_id, account_id, currency.upper(), str(amount), kind, status),
    )


def ensure_account(db: Database, name: str, account_type: str, currency: str) -> int:
    row = db.conn.execute("SELECT id FROM accounts WHERE name = ?", (name,)).fetchone()
    if row:
        return int(row["id"])
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cursor = db.conn.execute(
        "INSERT INTO accounts (name, type, currency, created_at) VALUES (?, ?, ?, ?)",
        (name, account_type, currency.upper(), now),
    )
    return int(cursor.lastrowid)


def transition(db: Database, ref: str, status: str, actor_id: str | int) -> None:
    if status not in STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(sorted(STATUSES))}")
    before = get_transaction(db, ref)
    settled_at = datetime.now(timezone.utc).isoformat(timespec="seconds") if status == "settled" else None
    if status == "settled":
        db.conn.execute(
            """
            UPDATE movements
            SET status = 'confirmed', confirmed_at = ?
            WHERE txn_id = ? AND status = 'expected'
            """,
            (settled_at, before["id"]),
        )
    db.conn.execute(
        "UPDATE transactions SET status = ?, settled_at = COALESCE(?, settled_at) WHERE ref = ?",
        (status, settled_at, ref),
    )
    db.conn.commit()
    audit.log(db, actor_id, f"txn.{status}", "transaction", ref, before, get_transaction(db, ref))


def manual_adjust(
    db: Database,
    account_id: int,
    currency: str,
    amount: Decimal,
    note: str,
    actor_id: str | int,
) -> None:
    insert_movement(db, None, account_id, currency, amount, "adjustment", "confirmed")
    db.conn.commit()
    audit.log(
        db,
        actor_id,
        "balance.adjust",
        "account",
        account_id,
        None,
        {"account_id": account_id, "currency": currency.upper(), "amount": str(amount), "note": note},
    )


def get_transaction(db: Database, ref: str) -> dict[str, object]:
    row = db.conn.execute("SELECT * FROM transactions WHERE ref = ?", (ref,)).fetchone()
    if row is None:
        raise ValueError(f"Transaction not found: {ref}")
    return dict(row)


def list_transactions(db: Database, status: str | None = None, limit: int = 20) -> list[dict[str, object]]:
    if status:
        rows = db.conn.execute(
            "SELECT * FROM transactions WHERE status = ? ORDER BY id DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    else:
        rows = db.conn.execute("SELECT * FROM transactions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def next_ref(db: Database) -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    prefix = f"TXN-{today}-"
    row = db.conn.execute(
        "SELECT ref FROM transactions WHERE ref LIKE ? ORDER BY ref DESC LIMIT 1",
        (f"{prefix}%",),
    ).fetchone()
    next_num = 1 if row is None else int(str(row["ref"]).rsplit("-", 1)[1]) + 1
    return f"{prefix}{next_num:03d}"
