from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


PUBLIC_STATUS_LABELS = {
    "pending": "Waiting",
    "paid": "Waiting",
    "settled": "Completed",
    "cancelled": "Cancelled",
    "disputed": "Under review",
}
PUBLIC_TIMEZONE = ZoneInfo("Asia/Yangon")


def format_public_txn(txn: dict[str, object]) -> str:
    status = PUBLIC_STATUS_LABELS.get(str(txn["status"]), "Waiting")
    updated_at = txn.get("settled_at") or txn.get("created_at")
    text = (
        f"Status: {status}\n"
        f"Send: {txn['send_amount']} {txn['send_currency']}\n"
        f"Receive: {txn['receive_amount']} {txn['receive_currency']}\n"
        f"Created: {format_public_time(txn['created_at'])}"
    )
    if updated_at:
        text += f"\nLast updated: {format_public_time(updated_at)}"
    return f"{text}\n\nRecords only. For payment details, contact your desk operator."


def format_public_time(value: object) -> str:
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=PUBLIC_TIMEZONE)
    local = parsed.astimezone(PUBLIC_TIMEZONE)
    return local.strftime("%d %b %H:%M MMT")
