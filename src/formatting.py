from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from .rates import RateQuote


DISCLAIMER = "Indicative only. Rates may not be executable and can change quickly."


def format_quote(quote: RateQuote, stale_hours: int = 24) -> str:
    age = quote_age(quote)
    lines = [
        f"{quote.label} ({quote.key})",
        f"Buy: {format_decimal(quote.buy_mmk_per_thb)} MMK / THB",
        f"Sell: {format_decimal(quote.sell_mmk_per_thb)} MMK / THB",
        f"Source: {quote.source}",
        f"Updated: {quote.updated_at} ({format_age(age)})",
    ]
    if age is not None and age > stale_hours * 3600:
        lines.append("Warning: this rate is stale.")
    if quote.note:
        lines.append(f"Note: {quote.note}")
    return "\n".join(lines)


def format_rate_list(quotes: dict[str, RateQuote], stale_hours: int = 24) -> str:
    blocks = [format_quote(quotes[key], stale_hours) for key in ("market", "bank", "cbm", "reference") if key in quotes]
    return "\n\n".join(blocks) + f"\n\n{DISCLAIMER}"


def format_decimal(value: Decimal | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def quote_age(quote: RateQuote) -> float | None:
    try:
        updated = datetime.fromisoformat(quote.updated_at)
    except ValueError:
        return None
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - updated).total_seconds()


def format_age(seconds: float | None) -> str:
    if seconds is None:
        return "age unknown"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"
