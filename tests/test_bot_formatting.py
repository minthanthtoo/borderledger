from __future__ import annotations

import unittest

from src.operator_ux import (
    format_guided_newtxn_prompt,
    format_guided_newtxn_summary,
    format_menu_text,
    format_newtxn_confirmation,
    format_newtxn_template,
    format_pending_summary,
    format_setrate_template,
    format_whoami,
    make_txn_callback,
    parse_daily_time,
    parse_txn_callback,
)
from src.transaction_formatting import format_public_txn
from src.bot import PUBLIC_TRACK_LIMIT, public_track_allowed
from fakes import FakeContext, FakeUpdate, FakeUser


class BotFormattingTest(unittest.TestCase):
    def test_public_transaction_status_is_sanitized(self) -> None:
        text = format_public_txn(
            {
                "ref": "TXN-20260611-001",
                "customer_label": "Customer A",
                "status": "pending",
                "send_amount": "1000",
                "send_currency": "THB",
                "receive_amount": "125000",
                "receive_currency": "MMK",
                "rate_key": "market",
                "rate_value": "125",
                "profit_amount_mmk": "1000",
                "created_at": "2026-06-11T00:00:00+00:00",
                "settled_at": None,
            }
        )

        self.assertIn("Status: Waiting", text)
        self.assertNotIn("TXN-20260611-001", text)
        self.assertNotIn("Customer A", text)
        self.assertNotIn("market", text)
        self.assertNotIn("pending", text)
        self.assertNotIn("2026-06-11T00:00:00+00:00", text)
        self.assertIn("MMT", text)
        self.assertNotIn("P&L", text)

    def test_new_transaction_confirmation_includes_next_actions(self) -> None:
        text = format_newtxn_confirmation(
            {
                "ref": "TXN-20260611-001",
                "customer_label": "Customer A",
                "status": "pending",
                "send_amount": "1000",
                "send_currency": "THB",
                "receive_amount": "125000",
                "receive_currency": "MMK",
                "rate_key": "market",
                "rate_value": "125",
                "profit_amount_mmk": "1000",
                "status_token": "public-token",
            }
        )

        self.assertIn("Created TXN-20260611-001", text)
        self.assertIn("/track public-token", text)
        self.assertIn("Customer copy:", text)
        self.assertIn("Track: /track public-token", text)
        self.assertIn("Next actions are on the buttons below.", text)
        self.assertIn("/settle TXN-20260611-001", text)
        self.assertIn("/cancel TXN-20260611-001", text)
        self.assertIn("/correct TXN-20260611-001", text)

    def test_whoami_shows_role_from_context(self) -> None:
        admin_text = format_whoami(1, "owner", {1}, {1, 2})
        public_text = format_whoami(99, None, {1}, {1, 2})

        self.assertIn("Telegram ID: 1", admin_text)
        self.assertIn("Role: admin, staff", admin_text)
        self.assertIn("Role: public", public_text)

    def test_role_menu_text_is_compact_and_role_aware(self) -> None:
        public_text = format_menu_text(["public"], "trial")
        staff_text = format_menu_text(["admin", "staff"], "active")

        self.assertIn("/track TOKEN", public_text)
        self.assertNotIn("/newtxn", public_text)
        self.assertIn("/newtxn", staff_text)
        self.assertIn("/setrate", staff_text)

    def test_command_templates_show_copyable_examples(self) -> None:
        template = format_newtxn_template()

        self.assertIn("guided entry", template)
        self.assertIn("/newtxn customer=A", template)
        self.assertIn("/setrate market", format_setrate_template())

    def test_guided_new_transaction_prompts_and_summary(self) -> None:
        self.assertIn("Customer", format_guided_newtxn_prompt("customer"))
        self.assertIn("THB or MMK", format_guided_newtxn_prompt("currency"))

        text = format_guided_newtxn_summary(
            {
                "customer": "A",
                "amount": "1000",
                "currency": "thb",
                "rate": "market",
                "partner": "Desk1",
                "cost_rate": "126",
                "note": "VIP",
            }
        )

        self.assertIn("Review new transaction", text)
        self.assertIn("Amount: 1000 THB", text)
        self.assertIn("Reply yes", text)

    def test_pending_summary_is_compact_and_grouped(self) -> None:
        text = format_pending_summary(
            [
                {
                    "ref": "TXN-20260611-001",
                    "status": "pending",
                    "customer_label": "A",
                    "send_amount": "1000",
                    "send_currency": "THB",
                    "receive_amount": "128000",
                    "receive_currency": "MMK",
                },
                {
                    "ref": "TXN-20260611-002",
                    "status": "paid",
                    "customer_label": "B",
                    "send_amount": "2000",
                    "send_currency": "THB",
                    "receive_amount": "256000",
                    "receive_currency": "MMK",
                },
            ]
        )

        self.assertIn("pending=1", text)
        self.assertIn("customer_paid=1", text)
        self.assertIn("TXN-20260611-001", text)

    def test_parse_daily_time(self) -> None:
        parsed = parse_daily_time("17:30")

        self.assertEqual(parsed.hour, 17)
        self.assertEqual(parsed.minute, 30)
        with self.assertRaises(ValueError):
            parse_daily_time("25:00")

    def test_transaction_callback_encoding_is_strict(self) -> None:
        data = make_txn_callback("settle", "TXN-20260611-001")

        self.assertEqual(data, "txn:settle:TXN-20260611-001")
        self.assertEqual(parse_txn_callback(data), ("settle", "TXN-20260611-001"))
        self.assertEqual(parse_txn_callback(make_txn_callback("confirm_settle", "TXN-20260611-001")), ("confirm_settle", "TXN-20260611-001"))
        with self.assertRaises(ValueError):
            make_txn_callback("delete", "TXN-20260611-001")
        with self.assertRaises(ValueError):
            make_txn_callback("settle", "bad:ref")
        with self.assertRaises(ValueError):
            parse_txn_callback("txn:delete:TXN-20260611-001")

    def test_public_track_rate_limit_blocks_after_window_capacity(self) -> None:
        context = FakeContext(bot_data={})
        update = FakeUpdate(effective_user=FakeUser(99))

        for _ in range(PUBLIC_TRACK_LIMIT):
            self.assertTrue(public_track_allowed(update, context))

        self.assertFalse(public_track_allowed(update, context))


if __name__ == "__main__":
    unittest.main()
