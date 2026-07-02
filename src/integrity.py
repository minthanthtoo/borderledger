from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .db import Database
from .ledger import STATUSES
from .partners import ACCOUNT_TYPES, CURRENCIES
from .rates import RATE_KEYS


MOVEMENT_KINDS = {"inflow", "outflow", "adjustment"}
MOVEMENT_STATUSES = {"expected", "confirmed", "ignored"}


@dataclass(frozen=True)
class IntegrityIssue:
    severity: str
    code: str
    message: str


def validate_database(db: Database) -> list[IntegrityIssue]:
    issues: list[IntegrityIssue] = []
    issues.extend(sqlite_integrity_issues(db))
    issues.extend(enum_issues(db))
    issues.extend(decimal_issues(db))
    issues.extend(state_issues(db))
    return issues


def sqlite_integrity_issues(db: Database) -> list[IntegrityIssue]:
    issues = []
    integrity = db.conn.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        issues.append(IntegrityIssue("critical", "sqlite_integrity", str(integrity)))
    for row in db.conn.execute("PRAGMA foreign_key_check").fetchall():
        issues.append(IntegrityIssue("critical", "foreign_key", f"{dict(row)}"))
    return issues


def enum_issues(db: Database) -> list[IntegrityIssue]:
    issues = []
    for row in db.conn.execute("SELECT id, type, currency FROM accounts").fetchall():
        if row["type"] not in ACCOUNT_TYPES:
            issues.append(IntegrityIssue("high", "invalid_account_type", f"account #{row['id']} type={row['type']}"))
        if row["currency"] not in CURRENCIES:
            issues.append(IntegrityIssue("high", "invalid_account_currency", f"account #{row['id']} currency={row['currency']}"))

    for row in db.conn.execute("SELECT ref, status, send_currency, receive_currency, rate_key FROM transactions").fetchall():
        if row["status"] not in STATUSES:
            issues.append(IntegrityIssue("high", "invalid_txn_status", f"{row['ref']} status={row['status']}"))
        if row["send_currency"] not in CURRENCIES:
            issues.append(IntegrityIssue("high", "invalid_txn_send_currency", f"{row['ref']} currency={row['send_currency']}"))
        if row["receive_currency"] not in CURRENCIES:
            issues.append(IntegrityIssue("high", "invalid_txn_receive_currency", f"{row['ref']} currency={row['receive_currency']}"))
        if row["rate_key"] not in RATE_KEYS:
            issues.append(IntegrityIssue("medium", "invalid_rate_key", f"{row['ref']} rate_key={row['rate_key']}"))

    for row in db.conn.execute("SELECT id, kind, status, currency FROM movements").fetchall():
        if row["kind"] not in MOVEMENT_KINDS:
            issues.append(IntegrityIssue("high", "invalid_movement_kind", f"movement #{row['id']} kind={row['kind']}"))
        if row["status"] not in MOVEMENT_STATUSES:
            issues.append(IntegrityIssue("high", "invalid_movement_status", f"movement #{row['id']} status={row['status']}"))
        if row["currency"] not in CURRENCIES:
            issues.append(IntegrityIssue("high", "invalid_movement_currency", f"movement #{row['id']} currency={row['currency']}"))

    for row in db.conn.execute(
        """
        SELECT m.id, m.currency, a.currency AS account_currency
        FROM movements m
        JOIN accounts a ON a.id = m.account_id
        """
    ).fetchall():
        if row["currency"] != row["account_currency"]:
            issues.append(
                IntegrityIssue(
                    "high",
                    "movement_account_currency_mismatch",
                    f"movement #{row['id']} currency={row['currency']} account={row['account_currency']}",
                )
            )

    for row in db.conn.execute(
        """
        SELECT pa.partner_id, pa.currency, a.currency AS account_currency
        FROM partner_accounts pa
        JOIN accounts a ON a.id = pa.account_id
        """
    ).fetchall():
        if row["currency"] not in CURRENCIES:
            issues.append(IntegrityIssue("high", "invalid_partner_account_currency", f"partner #{row['partner_id']} currency={row['currency']}"))
        if row["currency"] != row["account_currency"]:
            issues.append(
                IntegrityIssue(
                    "high",
                    "partner_account_currency_mismatch",
                    f"partner #{row['partner_id']} map={row['currency']} account={row['account_currency']}",
                )
            )
    return issues


def decimal_issues(db: Database) -> list[IntegrityIssue]:
    issues = []
    for row in db.conn.execute("SELECT key, buy_mmk_per_thb, sell_mmk_per_thb FROM rates").fetchall():
        if row["buy_mmk_per_thb"] is None and row["sell_mmk_per_thb"] is None:
            issues.append(IntegrityIssue("high", "rate_missing_sides", f"rate {row['key']} has no buy or sell side"))
        for column in ("buy_mmk_per_thb", "sell_mmk_per_thb"):
            if row[column] is not None and not valid_decimal(row[column], positive=True):
                issues.append(IntegrityIssue("high", "invalid_rate_decimal", f"rate {row['key']} {column}={row[column]}"))

    for row in db.conn.execute(
        "SELECT ref, send_amount, receive_amount, rate_value, cost_rate_value, profit_amount_mmk FROM transactions"
    ).fetchall():
        for column in ("send_amount", "receive_amount", "rate_value"):
            if not valid_decimal(row[column], positive=True):
                issues.append(IntegrityIssue("high", "invalid_txn_decimal", f"{row['ref']} {column}={row[column]}"))
        for column in ("cost_rate_value", "profit_amount_mmk"):
            if row[column] is not None and not valid_decimal(row[column], positive=False):
                issues.append(IntegrityIssue("medium", "invalid_optional_txn_decimal", f"{row['ref']} {column}={row[column]}"))

    for row in db.conn.execute("SELECT id, amount FROM movements").fetchall():
        if not valid_decimal(row["amount"], positive=False):
            issues.append(IntegrityIssue("high", "invalid_movement_amount", f"movement #{row['id']} amount={row['amount']}"))
    return issues


def state_issues(db: Database) -> list[IntegrityIssue]:
    issues = []
    rows = db.conn.execute(
        """
        SELECT t.ref, COUNT(m.id) AS expected_count
        FROM transactions t
        JOIN movements m ON m.txn_id = t.id AND m.status = 'expected'
        WHERE t.status IN ('settled', 'cancelled', 'disputed')
        GROUP BY t.ref
        """
    ).fetchall()
    for row in rows:
        issues.append(
            IntegrityIssue(
                "high",
                "closed_txn_has_expected_movements",
                f"{row['ref']} has {row['expected_count']} expected movements",
            )
        )
    return issues


def valid_decimal(value: object, positive: bool) -> bool:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return False
    if positive and parsed <= 0:
        return False
    return True


def format_integrity_issues(issues: list[IntegrityIssue]) -> str:
    if not issues:
        return "Integrity check passed."
    return "\n".join(f"[{issue.severity}] {issue.code}: {issue.message}" for issue in issues)
