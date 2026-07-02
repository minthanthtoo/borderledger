from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from src.billing import billing_state
from src.db import Database
from src.ledger import create_transaction, quote_transaction
from src.rates import RateStore


def make_bot_data(tmp_path: str | Path, *, status: str = "active") -> dict[str, object]:
    db = Database(Path(tmp_path) / "ledger.db")
    rate_store = RateStore(db)
    rate_store.update("market", Decimal("126"), Decimal("128"), "test", actor_id=1)
    return {
        "db": db,
        "rate_store": rate_store,
        "billing_state": billing_state(status),
        "admin_user_ids": {1},
        "staff_user_ids": {1, 2},
        "rate_stale_hours": 24,
    }


def create_sample_transaction(bot_data: dict[str, object]) -> str:
    db = bot_data["db"]
    rate_store = bot_data["rate_store"]
    quote = rate_store.load()["market"]
    txn = quote_transaction("Customer A", Decimal("1000"), "thb", quote, "1")
    return create_transaction(db, txn, actor_id=1)
