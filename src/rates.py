from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
from typing import Any

from . import audit
from .db import Database


RATE_KEYS = ("reference", "cbm", "bank", "market")
DEFAULT_RATE_KEY = "market"


@dataclass(frozen=True)
class RateQuote:
    key: str
    label: str
    buy_mmk_per_thb: Decimal | None
    sell_mmk_per_thb: Decimal | None
    source: str
    updated_at: str
    note: str = ""

    @property
    def display_rate(self) -> Decimal | None:
        if self.sell_mmk_per_thb is not None:
            return self.sell_mmk_per_thb
        return self.buy_mmk_per_thb


class RateStore:
    def __init__(self, db: Database, legacy_json_path: Path | None = None) -> None:
        self.db = db
        self.legacy_json_path = legacy_json_path
        self.ensure_seeded()

    def ensure_seeded(self) -> None:
        count = self.db.conn.execute("SELECT COUNT(*) FROM rates").fetchone()[0]
        if count:
            return
        try:
            if self.legacy_json_path and self.legacy_json_path.exists():
                quotes = {
                    key: quote_from_json(value)
                    for key, value in json.loads(self.legacy_json_path.read_text(encoding="utf-8")).items()
                }
            else:
                quotes = seed_quotes()
            for quote in quotes.values():
                self._upsert(quote, history=False)
            self.db.conn.commit()
        except Exception:
            self.db.conn.rollback()
            raise

    def load(self) -> dict[str, RateQuote]:
        rows = self.db.conn.execute(
            """
            SELECT key, label, buy_mmk_per_thb, sell_mmk_per_thb, source, updated_at, note
            FROM rates
            """
        ).fetchall()
        return {row["key"]: quote_from_row(row) for row in rows}

    def update(
        self,
        key: str,
        buy: Decimal | None,
        sell: Decimal | None,
        source: str,
        note: str = "",
        actor_id: str | int = "system",
    ) -> RateQuote:
        if key not in RATE_KEYS:
            raise ValueError(f"Unsupported rate key: {key}")
        if buy is None and sell is None:
            raise ValueError("At least one of buy or sell is required")

        current = self.load().get(key)
        quote = RateQuote(
            key=key,
            label=current.label if current else key.title(),
            buy_mmk_per_thb=buy,
            sell_mmk_per_thb=sell,
            source=source,
            updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            note=note,
        )
        try:
            self._upsert(quote, history=True)
            audit.log(
                self.db,
                actor_id=actor_id,
                action="rate.update",
                entity_type="rate",
                entity_id=key,
                before=quote_to_json(current) if current else None,
                after=quote_to_json(quote),
            )
            self.db.conn.commit()
            return quote
        except Exception:
            self.db.conn.rollback()
            raise

    def _upsert(self, quote: RateQuote, history: bool) -> None:
        self.db.conn.execute(
            """
            INSERT INTO rates
                (key, label, buy_mmk_per_thb, sell_mmk_per_thb, source, updated_at, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                label=excluded.label,
                buy_mmk_per_thb=excluded.buy_mmk_per_thb,
                sell_mmk_per_thb=excluded.sell_mmk_per_thb,
                source=excluded.source,
                updated_at=excluded.updated_at,
                note=excluded.note
            """,
            (
                quote.key,
                quote.label,
                decimal_to_json(quote.buy_mmk_per_thb),
                decimal_to_json(quote.sell_mmk_per_thb),
                quote.source,
                quote.updated_at,
                quote.note,
            ),
        )
        if history:
            self.db.conn.execute(
                """
                INSERT INTO rate_history
                    (rate_key, buy_mmk_per_thb, sell_mmk_per_thb, source, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    quote.key,
                    decimal_to_json(quote.buy_mmk_per_thb),
                    decimal_to_json(quote.sell_mmk_per_thb),
                    quote.source,
                    quote.note,
                    quote.updated_at,
                ),
            )


def seed_quotes() -> dict[str, RateQuote]:
    updated_at = "2026-05-29T00:00:00+00:00"
    return {
        "reference": RateQuote(
            key="reference",
            label="Reference / converter",
            buy_mmk_per_thb=Decimal("64.49"),
            sell_mmk_per_thb=Decimal("64.49"),
            source="CBM reference cross rate, observed 2026-05-31",
            updated_at=updated_at,
            note="Reference style rate; often not practical for cash exchange.",
        ),
        "cbm": RateQuote(
            key="cbm",
            label="CBM market trading",
            buy_mmk_per_thb=Decimal("112.33"),
            sell_mmk_per_thb=Decimal("112.33"),
            source="CBM market trading rate, observed 2026-05-31",
            updated_at=updated_at,
        ),
        "bank": RateQuote(
            key="bank",
            label="Bank cash / counter",
            buy_mmk_per_thb=Decimal("125.30"),
            sell_mmk_per_thb=Decimal("125.66"),
            source="MAB Bank FX page, observed 2026-05-31",
            updated_at=updated_at,
        ),
        "market": RateQuote(
            key="market",
            label="Manual market quote",
            buy_mmk_per_thb=Decimal("125.30"),
            sell_mmk_per_thb=Decimal("125.66"),
            source="Seeded from bank quote; replace with admin /setrate",
            updated_at=updated_at,
            note="Admin should update this before sharing with users.",
        ),
    }


def parse_decimal(value: str) -> Decimal:
    try:
        amount = Decimal(value.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid number: {value}") from exc
    if amount <= 0:
        raise ValueError("Amount must be greater than zero")
    return amount


def parse_signed_decimal(value: str) -> Decimal:
    try:
        return Decimal(value.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid number: {value}") from exc


def convert(amount: Decimal, currency: str, quote: RateQuote) -> tuple[Decimal, str]:
    normalized = currency.lower()
    if normalized == "thb":
        if quote.sell_mmk_per_thb is None:
            raise ValueError(f"{quote.key} has no sell rate")
        return money(amount * quote.sell_mmk_per_thb, "mmk"), "MMK"
    if normalized == "mmk":
        if quote.buy_mmk_per_thb is None:
            raise ValueError(f"{quote.key} has no buy rate")
        return money(amount / quote.buy_mmk_per_thb, "thb"), "THB"
    raise ValueError("Currency must be THB or MMK")


def rate_for_direction(currency: str, quote: RateQuote) -> Decimal | None:
    if currency.lower() == "thb":
        return quote.sell_mmk_per_thb
    if currency.lower() == "mmk":
        return quote.buy_mmk_per_thb
    return quote.display_rate


def money(value: Decimal, currency: str) -> Decimal:
    places = Decimal("1") if currency.lower() == "mmk" else Decimal("0.01")
    return value.quantize(places, rounding=ROUND_HALF_UP)


def quote_to_json(quote: RateQuote) -> dict[str, Any]:
    payload = asdict(quote)
    payload["buy_mmk_per_thb"] = decimal_to_json(quote.buy_mmk_per_thb)
    payload["sell_mmk_per_thb"] = decimal_to_json(quote.sell_mmk_per_thb)
    return payload


def quote_from_json(data: dict[str, Any]) -> RateQuote:
    return RateQuote(
        key=data["key"],
        label=data["label"],
        buy_mmk_per_thb=json_to_decimal(data.get("buy_mmk_per_thb")),
        sell_mmk_per_thb=json_to_decimal(data.get("sell_mmk_per_thb")),
        source=data["source"],
        updated_at=data["updated_at"],
        note=data.get("note", ""),
    )


def quote_from_row(row: Any) -> RateQuote:
    return RateQuote(
        key=row["key"],
        label=row["label"],
        buy_mmk_per_thb=json_to_decimal(row["buy_mmk_per_thb"]),
        sell_mmk_per_thb=json_to_decimal(row["sell_mmk_per_thb"]),
        source=row["source"],
        updated_at=row["updated_at"],
        note=row["note"],
    )


def decimal_to_json(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def json_to_decimal(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)
