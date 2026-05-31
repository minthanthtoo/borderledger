from __future__ import annotations

from decimal import Decimal

from .db import Database


def account_balances(db: Database, status: str = "confirmed") -> list[dict[str, object]]:
    accounts = db.conn.execute("SELECT id, name, type, currency FROM accounts ORDER BY currency, name").fetchall()
    rows = db.conn.execute(
        "SELECT account_id, currency, amount FROM movements WHERE status = ?",
        (status,),
    ).fetchall()
    totals: dict[tuple[int, str], Decimal] = {}
    for row in rows:
        key = (int(row["account_id"]), row["currency"])
        totals[key] = totals.get(key, Decimal("0")) + Decimal(row["amount"])

    result = []
    for account in accounts:
        for (account_id, currency), amount in totals.items():
            if account_id == int(account["id"]):
                result.append({**dict(account), "currency": currency, "amount": amount})
    return result


def pending_exposure(db: Database) -> list[dict[str, object]]:
    return account_balances(db, "expected")


def partner_net_positions(db: Database) -> list[dict[str, object]]:
    rows = db.conn.execute(
        """
        SELECT p.id, p.name, m.currency, m.amount
        FROM partners p
        JOIN accounts a ON a.id = p.account_id
        JOIN movements m ON m.account_id = a.id AND m.status = 'confirmed'
        ORDER BY p.name
        """
    ).fetchall()
    totals: dict[tuple[int, str], dict[str, object]] = {}
    for row in rows:
        key = (int(row["id"]), row["currency"])
        current = totals.setdefault(key, {"id": row["id"], "name": row["name"], "currency": row["currency"], "amount": Decimal("0")})
        current["amount"] = current["amount"] + Decimal(row["amount"])
    return list(totals.values())
