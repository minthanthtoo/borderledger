from __future__ import annotations

from .db import Database
from .partners import create_account, find_account, list_partners
from .rates import RATE_KEYS, RateStore


DEFAULT_ACCOUNTS = (
    ("THB Cash", "cash", "THB"),
    ("THB Bank", "bank", "THB"),
    ("MMK Cash", "cash", "MMK"),
    ("MMK Bank", "bank", "MMK"),
    ("USDT Wallet", "usdt", "USDT"),
    ("Fee Income", "income", "MMK"),
)


def missing_default_accounts(db: Database) -> list[tuple[str, str, str]]:
    missing = []
    for name, account_type, currency in DEFAULT_ACCOUNTS:
        if find_account(db, name) is None:
            missing.append((name, account_type, currency))
    return missing


def seed_default_accounts(db: Database, actor_id: str | int) -> list[int]:
    created = []
    for name, account_type, currency in missing_default_accounts(db):
        created.append(create_account(db, name, account_type, currency, actor_id))
    return created


def setup_status(db: Database, rate_store: RateStore) -> dict[str, object]:
    quotes = rate_store.load()
    missing_rates = [key for key in RATE_KEYS if key not in quotes]
    return {
        "missing_accounts": missing_default_accounts(db),
        "missing_rates": missing_rates,
        "partner_count": len(list_partners(db)),
    }


def format_setup_status(status: dict[str, object]) -> str:
    missing_accounts = status["missing_accounts"]
    missing_rates = status["missing_rates"]
    partner_count = status["partner_count"]
    account_line = "ok" if not missing_accounts else ", ".join(name for name, _type, _currency in missing_accounts)
    rate_line = "ok" if not missing_rates else ", ".join(missing_rates)
    partner_line = "ok" if partner_count else "add at least one with /partner Desk1"
    return (
        "Setup checklist\n"
        f"Accounts: {account_line}\n"
        f"Rates: {rate_line}\n"
        f"Partners: {partner_line}\n\n"
        "Next commands:\n"
        "/setup seed\n"
        "/setrate market buy=125 sell=127 note=Opening quote\n"
        "/partner Desk1\n"
        "/newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 cost_rate=127"
    )
