from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import json
import tempfile
import unittest

from src.audit import recent
from src.db import Database
from src.parsing import parse_key_values
from src.rates import RateStore, convert, parse_decimal, seed_quotes


class RateStoreTest(unittest.TestCase):
    def test_seed_quotes_are_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            quotes = RateStore(db).load()

            self.assertIn("market", quotes)
            self.assertEqual(quotes["bank"].buy_mmk_per_thb, Decimal("125.30"))

    def test_update_requires_supported_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = RateStore(Database(Path(tmp) / "ledger.db"))

            with self.assertRaises(ValueError):
                store.update("street", Decimal("1"), Decimal("1"), "test")

    def test_update_persists_quote_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "ledger.db")
            store = RateStore(db)
            store.update("market", Decimal("126"), Decimal("128"), "admin", "test quote", actor_id=123)

            reloaded = RateStore(db).load()
            self.assertEqual(reloaded["market"].sell_mmk_per_thb, Decimal("128"))
            self.assertEqual(reloaded["market"].note, "test quote")
            self.assertEqual(recent(db, 1)[0]["action"], "rate.update")

    def test_imports_legacy_json_when_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "rates.json"
            legacy.write_text(json.dumps({"market": quote_to_legacy_json(seed_quotes()["market"])}), encoding="utf-8")

            quotes = RateStore(Database(Path(tmp) / "ledger.db"), legacy).load()

            self.assertEqual(quotes["market"].sell_mmk_per_thb, Decimal("125.66"))


class ConversionTest(unittest.TestCase):
    def test_thb_to_mmk_uses_sell_rate(self) -> None:
        quote = seed_quotes()["bank"]

        converted, currency = convert(Decimal("1000"), "thb", quote)

        self.assertEqual(converted, Decimal("125660"))
        self.assertEqual(currency, "MMK")

    def test_mmk_to_thb_uses_buy_rate(self) -> None:
        quote = seed_quotes()["bank"]

        converted, currency = convert(Decimal("125300"), "mmk", quote)

        self.assertEqual(converted, Decimal("1000.00"))
        self.assertEqual(currency, "THB")

    def test_parse_decimal_accepts_commas(self) -> None:
        self.assertEqual(parse_decimal("1,250.50"), Decimal("1250.50"))


class BotParsingTest(unittest.TestCase):
    def test_parse_key_values_keeps_multi_word_note(self) -> None:
        values = parse_key_values(["buy=125", "sell=127", "note=Yangon", "desk", "quote"])

        self.assertEqual(values["buy"], "125")
        self.assertEqual(values["sell"], "127")
        self.assertEqual(values["note"], "Yangon desk quote")


def quote_to_legacy_json(quote):
    return {
        "key": quote.key,
        "label": quote.label,
        "buy_mmk_per_thb": str(quote.buy_mmk_per_thb),
        "sell_mmk_per_thb": str(quote.sell_mmk_per_thb),
        "source": quote.source,
        "updated_at": quote.updated_at,
        "note": quote.note,
    }


if __name__ == "__main__":
    unittest.main()
