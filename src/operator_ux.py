from __future__ import annotations

from datetime import time
from decimal import Decimal

from .formatting import format_decimal


SKIP_MARKERS = {"-", "skip", "Skip"}


TXN_ACTION_PREFIX = "txn"
TXN_ACTIONS = {
    "status",
    "confirm_settle",
    "settle",
    "confirm_paid",
    "paid",
    "confirm_cancel",
    "cancel",
    "confirm_dispute",
    "dispute",
}

GUIDED_NEWTXN_FIELDS = ("customer", "amount", "currency", "rate", "partner", "cost_rate", "note")


def make_txn_callback(action: str, ref: str) -> str:
    if action not in TXN_ACTIONS:
        raise ValueError("Invalid transaction action")
    if not ref or ":" in ref:
        raise ValueError("Invalid transaction ref")
    return f"{TXN_ACTION_PREFIX}:{action}:{ref}"


def parse_txn_callback(data: str) -> tuple[str, str]:
    parts = data.split(":", 2)
    if len(parts) != 3 or parts[0] != TXN_ACTION_PREFIX:
        raise ValueError("Invalid transaction action")
    action, ref = parts[1], parts[2]
    if action not in TXN_ACTIONS or not ref:
        raise ValueError("Invalid transaction action")
    return action, ref


def role_names(user_id: int, admin_ids: set[int], staff_ids: set[int]) -> list[str]:
    roles = []
    if user_id in admin_ids:
        roles.append("admin")
    if user_id in staff_ids:
        roles.append("staff")
    return roles or ["public"]


def format_whoami(user_id: int, username: str | None, admin_ids: set[int], staff_ids: set[int]) -> str:
    username_text = f"@{username}" if username else "none"
    return (
        f"Telegram ID: {user_id}\n"
        f"Username: {username_text}\n"
        f"Role: {', '.join(role_names(user_id, admin_ids, staff_ids))}\n\n"
        "Use ADMIN_USER_IDS for admins and STAFF_USER_IDS for operators."
    )


def format_role_denied(required: str, user_id: int | None, username: str | None) -> str:
    user_text = str(user_id) if user_id is not None else "unknown"
    username_text = f"@{username}" if username else "no username"
    env_var = "ADMIN_USER_IDS" if required == "admin" else "STAFF_USER_IDS"
    return (
        f"{required.title()} access required.\n"
        f"Your Telegram ID: {user_text} ({username_text})\n"
        f"Ask an admin to add this ID to {env_var} and restart the bot, or run /whoami to copy it again."
    )


def format_menu_text(roles: list[str], billing_status: str) -> str:
    lines = [
        "BorderLedger",
        f"Role: {', '.join(roles)}",
        f"Billing: {billing_status}",
        "",
        "Common:",
        "/rate - rates",
        "/calc 1000 thb - quote",
        "/track TOKEN - customer status",
    ]
    if "staff" in roles:
        lines.extend(
            [
                "",
                "Staff:",
                "/newtxn - transaction template",
                "/pending - open deals",
                "/report - daily close",
                "/alerts - risk alerts",
                "/balance - balances",
            ]
        )
    if "admin" in roles:
        lines.extend(
            [
                "",
                "Admin:",
                "/setrate - rate template",
                "/backup - backup",
                "/doctor - integrity check",
                "/export - CSV export",
            ]
        )
    return "\n".join(lines)


def format_newtxn_template() -> str:
    return (
        "New transaction\n"
        "Send /newtxn without details for guided entry, or paste a full command:\n"
        "/newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 cost_rate=127 note=...\n\n"
        "Minimum:\n"
        "/newtxn customer=A amount=1000 currency=thb\n\n"
        "Attach a screenshot to the same command message to hash it for duplicate detection."
    )


def format_guided_newtxn_prompt(field: str) -> str:
    prompts = {
        "customer": "Customer label?",
        "amount": "Send amount?",
        "currency": "Customer gives currency? Reply THB or MMK.",
        "rate": "Rate key? Reply market, bank, cbm, or reference. Send Skip to use market.",
        "partner": "Partner desk? Send Skip to skip.",
        "cost_rate": "Cost rate for P&L? Send Skip to skip.",
        "note": "Note? Send Skip to skip.",
    }
    return prompts[field]


def format_guided_newtxn_summary(values: dict[str, str]) -> str:
    lines = [
        "Review new transaction",
        f"Customer: {values['customer']}",
        f"Amount: {values['amount']} {values['currency'].upper()}",
        f"Rate: {values.get('rate') or 'market'}",
    ]
    if values.get("partner"):
        lines.append(f"Partner: {values['partner']}")
    if values.get("cost_rate"):
        lines.append(f"Cost rate: {values['cost_rate']}")
    if values.get("note"):
        lines.append(f"Note: {values['note']}")
    lines.extend(["", "Reply yes to create, or no to discard."])
    return "\n".join(lines)


def is_skip_marker(value: str) -> bool:
    return value.strip() in SKIP_MARKERS


def format_pending_summary(txns: list[dict[str, object]]) -> str:
    if not txns:
        return "No open transactions."
    pending_count = sum(1 for txn in txns if txn["status"] == "pending")
    paid_count = sum(1 for txn in txns if txn["status"] == "paid")
    lines = [f"Open transactions: {len(txns)} (pending={pending_count}, customer_paid={paid_count})"]
    for txn in txns[:10]:
        lines.append(
            f"{txn['ref']} {txn['status']} | {txn['customer_label']} | "
            f"{txn['send_amount']} {txn['send_currency']} -> {txn['receive_amount']} {txn['receive_currency']}"
        )
    if len(txns) > 10:
        lines.append(f"...and {len(txns) - 10} more")
    return "\n".join(lines)


def format_setrate_template() -> str:
    return (
        "Rate update template\n"
        "/setrate market buy=125 sell=127 note=Desk quote\n\n"
        "Rate keys: market, bank, cbm, reference"
    )


def format_newtxn_confirmation(txn: dict[str, object]) -> str:
    ref = str(txn["ref"])
    token = txn.get("status_token") or ""
    lines = [
        f"Created {ref}",
        f"Status: {txn['status']}",
        f"Send: {txn['send_amount']} {txn['send_currency']}",
        f"Receive: {txn['receive_amount']} {txn['receive_currency']}",
        f"Rate: {txn['rate_key']} at {txn['rate_value']}",
    ]
    if txn.get("profit_amount_mmk") is not None:
        lines.append(f"P&L: {format_decimal(Decimal(str(txn['profit_amount_mmk'])))} MMK")
    if token:
        lines.extend(
            [
                "",
                "Customer status:",
                f"/track {token}",
                "",
                "Customer copy:",
                f"Status: Waiting",
                f"Send: {txn['send_amount']} {txn['send_currency']}",
                f"Receive: {txn['receive_amount']} {txn['receive_currency']}",
                f"Track: /track {token}",
            ]
        )
    lines.extend(
        [
            "",
            "Next actions are on the buttons below.",
            "Fallback commands:",
            f"/settle {ref} | /cancel {ref} | /dispute {ref}",
            f"/correct {ref} customer={txn['customer_label']} amount=... currency={str(txn['send_currency']).lower()} rate={txn['rate_key']}",
        ]
    )
    return "\n".join(lines)


def parse_daily_time(value: str) -> time | None:
    if not value:
        return None
    try:
        hour_text, minute_text = value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except ValueError:
        raise ValueError("DAILY_REPORT_TIME must use HH:MM, for example 17:30")
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("DAILY_REPORT_TIME must be a valid 24-hour HH:MM time")
    return time(hour=hour, minute=minute)
