from __future__ import annotations

import tempfile
import unittest

from bot_test_utils import create_sample_transaction, make_bot_data
from fakes import FakeCallbackQuery, FakeContext, FakeUpdate, FakeUser
from src.bot import txn_action
from src.ledger import get_transaction
from src.operator_ux import make_txn_callback


class BotCallbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_callback_rejects_public_user(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("status", ref), FakeUser(99))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertEqual(query.answers[-1], {"text": "Staff only.", "show_alert": True})
            self.assertEqual(query.edits, [])

    async def test_callback_rejects_invalid_callback_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            query = FakeCallbackQuery("txn:delete:TXN-20260611-001", FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertEqual(query.answers[-1], {"text": "Invalid transaction action.", "show_alert": True})
            self.assertEqual(query.edits, [])

    async def test_status_callback_edits_message_with_keyboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("status", ref), FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertIn(ref, query.edits[-1]["text"])
            self.assertIsNotNone(query.edits[-1]["reply_markup"])

    async def test_confirm_settle_callback_shows_confirmation_keyboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("confirm_settle", ref), FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertIn("Confirm done?", query.edits[-1]["text"])
            self.assertEqual(get_transaction(bot_data["db"], ref)["status"], "pending")

    async def test_confirm_paid_callback_uses_customer_paid_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("confirm_paid", ref), FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertIn("Confirm customer paid?", query.edits[-1]["text"])
            self.assertEqual(get_transaction(bot_data["db"], ref)["status"], "pending")

    async def test_paid_callback_keeps_transaction_open(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("paid", ref), FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertEqual(get_transaction(bot_data["db"], ref)["status"], "paid")
            self.assertIsNotNone(query.edits[-1]["reply_markup"])
            self.assertEqual(query.answers[-1]["text"], "Marked paid.")

    async def test_settle_callback_transitions_and_removes_keyboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp)
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("settle", ref), FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertEqual(get_transaction(bot_data["db"], ref)["status"], "settled")
            self.assertIsNone(query.edits[-1]["reply_markup"])
            self.assertEqual(query.answers[-1]["text"], "Marked settled.")

    async def test_write_callback_blocked_when_billing_suspended(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bot_data = make_bot_data(tmp, status="suspended")
            ref = create_sample_transaction(bot_data)
            query = FakeCallbackQuery(make_txn_callback("settle", ref), FakeUser(1))
            context = FakeContext(bot_data=bot_data)

            await txn_action(FakeUpdate(callback_query=query), context)

            self.assertIn("new ledger writes are blocked", query.answers[-1]["text"])
            self.assertEqual(get_transaction(bot_data["db"], ref)["status"], "pending")
            self.assertEqual(query.edits, [])


if __name__ == "__main__":
    unittest.main()
