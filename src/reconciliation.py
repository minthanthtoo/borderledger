from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .db import Database


@dataclass(frozen=True)
class Alert:
    severity: str
    code: str
    message: str


def reconciliation_alerts(db: Database, pending_hours: int = 24) -> list[Alert]:
    alerts: list[Alert] = []
    alerts.extend(stale_pending_alerts(db, pending_hours))
    alerts.extend(partner_backlog_alerts(db, pending_hours))
    alerts.extend(duplicate_screenshot_alerts(db))
    alerts.extend(duplicate_transaction_alerts(db))
    return alerts


def stale_pending_alerts(db: Database, pending_hours: int) -> list[Alert]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=pending_hours)
    rows = db.conn.execute(
        """
        SELECT ref, customer_label, created_at
        FROM transactions
        WHERE status IN ('pending', 'paid')
        ORDER BY created_at
        """
    ).fetchall()
    alerts = []
    for row in rows:
        created_at = parse_utc(row["created_at"])
        if created_at is None:
            continue
        if created_at < cutoff:
            alerts.append(
                Alert(
                    severity="high",
                    code="stale_pending",
                    message=f"{row['ref']} has been {row['customer_label']} {row['created_at']} without settlement",
                )
            )
    return alerts


def duplicate_screenshot_alerts(db: Database) -> list[Alert]:
    rows = db.conn.execute(
        """
        SELECT screenshot_hash, COUNT(*) AS count
        FROM transactions
        WHERE screenshot_hash IS NOT NULL AND screenshot_hash != ''
        GROUP BY screenshot_hash
        HAVING COUNT(*) > 1
        """
    ).fetchall()
    return [
        Alert(
            severity="medium",
            code="duplicate_screenshot",
            message=f"Screenshot hash {row['screenshot_hash']} appears on {row['count']} transactions",
        )
        for row in rows
    ]


def duplicate_transaction_alerts(db: Database) -> list[Alert]:
    rows = db.conn.execute(
        """
        SELECT
            lower(trim(customer_label)) AS customer_key,
            send_currency,
            send_amount,
            receive_currency,
            receive_amount,
            COUNT(*) AS count,
            GROUP_CONCAT(ref, ', ') AS refs
        FROM transactions
        WHERE status IN ('pending', 'paid', 'settled')
        GROUP BY customer_key, send_currency, send_amount, receive_currency, receive_amount
        HAVING COUNT(*) > 1
        ORDER BY MAX(created_at) DESC
        """
    ).fetchall()
    return [
        Alert(
            severity="medium",
            code="duplicate_transaction",
            message=(
                f"Possible duplicate active transaction set ({row['count']}): {row['refs']} "
                f"share customer and amount details"
            ),
        )
        for row in rows
    ]


def partner_backlog_alerts(db: Database, pending_hours: int, minimum_count: int = 2) -> list[Alert]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=pending_hours)
    rows = db.conn.execute(
        """
        SELECT t.ref, t.created_at, t.receive_currency, t.receive_amount, p.name AS partner_name
        FROM transactions t
        JOIN partners p ON p.id = t.partner_id
        WHERE t.status IN ('pending', 'paid')
        ORDER BY p.name, t.created_at
        """
    ).fetchall()
    grouped: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        created_at = parse_utc(row["created_at"])
        if created_at is None or created_at >= cutoff:
            continue
        grouped.setdefault(str(row["partner_name"]), []).append(dict(row))

    alerts = []
    for partner_name, partner_rows in grouped.items():
        if len(partner_rows) < minimum_count:
            continue
        totals: dict[str, Decimal] = {}
        refs = []
        for row in partner_rows:
            refs.append(str(row["ref"]))
            currency = str(row["receive_currency"])
            totals[currency] = totals.get(currency, Decimal("0")) + Decimal(str(row["receive_amount"]))
        total_text = ", ".join(f"{format_decimal(amount)} {currency}" for currency, amount in sorted(totals.items()))
        alerts.append(
            Alert(
                severity="high",
                code="partner_backlog",
                message=f"{partner_name} has {len(partner_rows)} stale open settlements ({total_text}): {', '.join(refs)}",
            )
        )
    return alerts


def parse_utc(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def format_decimal(value: Decimal) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def format_alerts(alerts: list[Alert]) -> str:
    if not alerts:
        return "No reconciliation alerts."
    return "\n".join(f"[{alert.severity}] {alert.code}: {alert.message}" for alert in alerts)
