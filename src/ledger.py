from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import secrets

from . import audit
from .db import Database
from .partners import ensure_partner_account, get_account
from .rates import RateQuote, convert, rate_for_direction


STATUSES = {"pending", "paid", "settled", "disputed", "cancelled"}
STATUS_TOKEN_BYTES = 12
ECONOMIC_STATUSES = {"paid", "settled"}
ALLOWED_STATUS_TRANSITIONS = {
    "pending": {"paid", "settled", "disputed", "cancelled"},
    "paid": {"settled", "disputed", "cancelled"},
    "settled": set(),
    "disputed": set(),
    "cancelled": set(),
}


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
    cost_rate_value: Decimal | None = None
    profit_amount_mmk: Decimal | None = None
    note: str = ""
    screenshot_hash: str | None = None


def quote_transaction(
    customer_label: str,
    amount: Decimal,
    currency: str,
    quote: RateQuote,
    staff_id: str,
    partner_id: int | None = None,
    cost_rate_value: Decimal | None = None,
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
        cost_rate_value=cost_rate_value,
        profit_amount_mmk=calculate_profit_mmk(amount, currency, receive_amount, receive_currency, cost_rate_value),
        note=note,
    )


def create_transaction(db: Database, txn: NewTransaction, actor_id: str | int, commit: bool = True) -> str:
    try:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ref = next_ref(db)
        cursor = db.conn.execute(
            """
            INSERT INTO transactions
                (ref, customer_label, send_currency, send_amount, receive_currency, receive_amount,
                 rate_key, rate_value, status, partner_id, staff_id, note, screenshot_hash, status_token,
                 cost_rate_value, profit_amount_mmk,
                 created_at, settled_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, NULL)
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
                generate_status_token(db),
                str(txn.cost_rate_value) if txn.cost_rate_value is not None else None,
                str(txn.profit_amount_mmk) if txn.profit_amount_mmk is not None else None,
                now,
            ),
        )
        txn_id = int(cursor.lastrowid)
        create_expected_movements(db, txn_id, txn)
        audit.log(db, actor_id, "txn.create", "transaction", ref, None, get_transaction(db, ref))
        if commit:
            db.conn.commit()
        return ref
    except Exception:
        if commit:
            db.conn.rollback()
        raise


def correct_transaction(db: Database, original_ref: str, replacement: NewTransaction, actor_id: str | int) -> str:
    try:
        original = get_transaction(db, original_ref)
        if original["status"] in {"settled", "cancelled", "disputed"}:
            raise ValueError("Closed transactions cannot be corrected; create an audited adjustment instead")
        transition(db, original_ref, "cancelled", actor_id, commit=False)
        corrected_note = replacement.note
        if corrected_note:
            corrected_note = f"{corrected_note}; correction_of={original_ref}"
        else:
            corrected_note = f"correction_of={original_ref}"
        replacement = NewTransaction(
            customer_label=replacement.customer_label,
            send_currency=replacement.send_currency,
            send_amount=replacement.send_amount,
            receive_currency=replacement.receive_currency,
            receive_amount=replacement.receive_amount,
            rate_key=replacement.rate_key,
            rate_value=replacement.rate_value,
            staff_id=replacement.staff_id,
            partner_id=replacement.partner_id,
            cost_rate_value=replacement.cost_rate_value,
            profit_amount_mmk=replacement.profit_amount_mmk,
            note=corrected_note,
            screenshot_hash=replacement.screenshot_hash,
        )
        new_ref = create_transaction(db, replacement, actor_id, commit=False)
        audit.log(
            db,
            actor_id,
            "txn.correct",
            "transaction",
            original_ref,
            original,
            {"replacement_ref": new_ref},
        )
        db.conn.commit()
        return new_ref
    except Exception:
        db.conn.rollback()
        raise


def create_expected_movements(db: Database, txn_id: int, txn: NewTransaction) -> None:
    customer_account_id = ensure_account(db, f"Customer clearing {txn.send_currency}", "cash", txn.send_currency)
    insert_movement(db, txn_id, customer_account_id, txn.send_currency, txn.send_amount, "inflow", "expected")

    if txn.partner_id is not None:
        partner_account_id = ensure_partner_account(db, txn.partner_id, txn.receive_currency)
        insert_movement(db, txn_id, partner_account_id, txn.receive_currency, -txn.receive_amount, "outflow", "expected")
    else:
        payout_account_id = ensure_account(db, f"Payout clearing {txn.receive_currency}", "cash", txn.receive_currency)
        insert_movement(db, txn_id, payout_account_id, txn.receive_currency, -txn.receive_amount, "outflow", "expected")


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


def transition(db: Database, ref: str, status: str, actor_id: str | int, commit: bool = True) -> None:
    try:
        if status not in STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(sorted(STATUSES))}")
        before = get_transaction(db, ref)
        current_status = str(before["status"])
        if current_status == status:
            return
        allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, set())
        if status not in allowed:
            raise ValueError(f"Cannot change transaction {ref} from {current_status} to {status}")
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
        elif status in {"cancelled", "disputed"}:
            db.conn.execute(
                """
                UPDATE movements
                SET status = 'ignored'
                WHERE txn_id = ? AND status = 'expected'
                """,
                (before["id"],),
            )
        db.conn.execute(
            "UPDATE transactions SET status = ?, settled_at = COALESCE(?, settled_at) WHERE ref = ?",
            (status, settled_at, ref),
        )
        audit.log(db, actor_id, f"txn.{status}", "transaction", ref, before, get_transaction(db, ref))
        if commit:
            db.conn.commit()
    except Exception:
        if commit:
            db.conn.rollback()
        raise


def manual_adjust(
    db: Database,
    account_id: int,
    currency: str,
    amount: Decimal,
    note: str,
    actor_id: str | int,
) -> None:
    try:
        account = get_account(db, account_id)
        currency = currency.upper()
        if currency != account["currency"]:
            raise ValueError(f"Adjustment currency {currency} does not match account #{account_id} currency {account['currency']}")
        insert_movement(db, None, account_id, currency, amount, "adjustment", "confirmed")
        audit.log(
            db,
            actor_id,
            "balance.adjust",
            "account",
            account_id,
            None,
            {"account_id": account_id, "currency": currency, "amount": str(amount), "note": note},
        )
        db.conn.commit()
    except Exception:
        db.conn.rollback()
        raise


def calculate_profit_mmk(
    send_amount: Decimal,
    send_currency: str,
    receive_amount: Decimal,
    receive_currency: str,
    cost_rate_value: Decimal | None,
) -> Decimal | None:
    if cost_rate_value is None:
        return None
    send_currency = send_currency.upper()
    receive_currency = receive_currency.upper()
    if send_currency == "THB" and receive_currency == "MMK":
        return send_amount * cost_rate_value - receive_amount
    if send_currency == "MMK" and receive_currency == "THB":
        return send_amount - receive_amount * cost_rate_value
    return None


def daily_report(db: Database, day: str | None = None) -> dict[str, object]:
    if day is None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows = db.conn.execute(
        """
        SELECT *
        FROM transactions
        WHERE substr(created_at, 1, 10) = ?
        ORDER BY id
        """,
        (day,),
    ).fetchall()
    txns = [dict(row) for row in rows]
    total_profit_mmk = Decimal("0")
    counted_profit = 0
    volume_by_currency: dict[str, Decimal] = {}
    status_counts: dict[str, int] = {}
    for txn in txns:
        status_counts[str(txn["status"])] = status_counts.get(str(txn["status"]), 0) + 1
        if str(txn["status"]) not in ECONOMIC_STATUSES:
            continue
        currency = str(txn["send_currency"])
        volume_by_currency[currency] = volume_by_currency.get(currency, Decimal("0")) + Decimal(str(txn["send_amount"]))
        if txn.get("profit_amount_mmk") is not None:
            total_profit_mmk += Decimal(str(txn["profit_amount_mmk"]))
            counted_profit += 1
    return {
        "date": day,
        "transactions": txns,
        "deal_count": len(txns),
        "status_counts": status_counts,
        "volume_by_currency": volume_by_currency,
        "total_profit_mmk": total_profit_mmk,
        "counted_profit": counted_profit,
    }


def get_transaction(db: Database, ref: str) -> dict[str, object]:
    row = db.conn.execute("SELECT * FROM transactions WHERE ref = ?", (ref,)).fetchone()
    if row is None:
        raise ValueError(f"Transaction not found: {ref}")
    return dict(row)


def get_transaction_by_status_token(db: Database, token: str) -> dict[str, object]:
    row = db.conn.execute("SELECT * FROM transactions WHERE status_token = ?", (token,)).fetchone()
    if row is None:
        raise ValueError("Status token not found")
    return dict(row)


def generate_status_token(db: Database) -> str:
    for _ in range(10):
        token = secrets.token_urlsafe(STATUS_TOKEN_BYTES)
        exists = db.conn.execute("SELECT 1 FROM transactions WHERE status_token = ?", (token,)).fetchone()
        if not exists:
            return token
    raise RuntimeError("Could not generate unique status token")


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
    row = db.conn.execute(
        """
        INSERT INTO txn_ref_sequences (day, last_num)
        VALUES (?, 1)
        ON CONFLICT(day) DO UPDATE SET last_num = last_num + 1
        RETURNING last_num
        """,
        (today,),
    ).fetchone()
    next_num = int(row["last_num"])
    return f"TXN-{today}-{next_num:03d}"
