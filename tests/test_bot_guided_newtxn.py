from __future__ import annotations

import tempfile
import unittest

from telegram.ext import ConversationHandler

from bot_test_utils import make_bot_data
from fakes import FakeContext, FakeMessage, FakeUpdate, FakeUser
from src.bot import GUIDED_NEWTXN_COLLECT, GUIDED_NEWTXN_CONFIRM, GUIDED_NEWTXN_SESSION_KEY, guided_newtxn_abort, guided_newtxn_collect, guided_newtxn_confirm, newtxn


class GuidedNewTransactionTest(unittest.IsolatedAsyncioTestCase):
    async def test_newtxn_without_args_starts_guided_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(args=[], bot_data=make_bot_data(tmp))
            message = FakeMessage()

            state = await newtxn(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, GUIDED_NEWTXN_COLLECT)
            self.assertEqual(context.user_data[GUIDED_NEWTXN_SESSION_KEY], {"field_index": 0, "values": {}})
            self.assertIn("Guided new transaction", message.replies[-1]["text"])

    async def test_guided_collect_requires_required_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(
                user_data={GUIDED_NEWTXN_SESSION_KEY: {"field_index": 0, "values": {}}},
                bot_data=make_bot_data(tmp),
            )
            message = FakeMessage("-")

            state = await guided_newtxn_collect(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, GUIDED_NEWTXN_COLLECT)
            self.assertIn("customer= is required", message.replies[-1]["text"])

    async def test_guided_collect_accepts_defaults_and_advances_to_confirm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(
                user_data={GUIDED_NEWTXN_SESSION_KEY: {"field_index": 0, "values": {}}},
                bot_data=make_bot_data(tmp),
            )

            state = GUIDED_NEWTXN_COLLECT
            for value in ["Alice", "1000", "thb", "-", "-", "-", "-"]:
                message = FakeMessage(value)
                state = await guided_newtxn_collect(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, GUIDED_NEWTXN_CONFIRM)
            self.assertEqual(context.user_data[GUIDED_NEWTXN_SESSION_KEY]["values"]["rate"], "market")
            self.assertIn("Review new transaction", message.replies[-1]["text"])

    async def test_guided_confirm_no_discards_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(
                user_data={GUIDED_NEWTXN_SESSION_KEY: {"values": {"customer": "A", "amount": "1000", "currency": "thb", "rate": "market"}}},
                bot_data=make_bot_data(tmp),
            )
            message = FakeMessage("no")

            state = await guided_newtxn_confirm(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, ConversationHandler.END)
            self.assertNotIn(GUIDED_NEWTXN_SESSION_KEY, context.user_data)
            self.assertEqual(message.replies[-1]["text"], "Discarded.")
            self.assertEqual(context.bot_data["db"].conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 0)

    async def test_guided_confirm_yes_creates_transaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(
                user_data={GUIDED_NEWTXN_SESSION_KEY: {"values": {"customer": "A", "amount": "1000", "currency": "thb", "rate": "market"}}},
                bot_data=make_bot_data(tmp),
            )
            message = FakeMessage("yes")

            state = await guided_newtxn_confirm(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, ConversationHandler.END)
            self.assertNotIn(GUIDED_NEWTXN_SESSION_KEY, context.user_data)
            self.assertIn("Created TXN-", message.replies[-1]["text"])
            self.assertIsNotNone(message.replies[-1]["reply_markup"])
            self.assertEqual(context.bot_data["db"].conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 1)

    async def test_guided_confirm_yes_blocks_when_suspended(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(
                user_data={GUIDED_NEWTXN_SESSION_KEY: {"values": {"customer": "A", "amount": "1000", "currency": "thb", "rate": "market"}}},
                bot_data=make_bot_data(tmp, status="suspended"),
            )
            message = FakeMessage("yes")

            state = await guided_newtxn_confirm(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, ConversationHandler.END)
            self.assertIn("new ledger writes are blocked", message.replies[-1]["text"])
            self.assertEqual(context.bot_data["db"].conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 0)

    async def test_guided_abort_discards_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = FakeContext(user_data={GUIDED_NEWTXN_SESSION_KEY: {"field_index": 1, "values": {}}}, bot_data=make_bot_data(tmp))
            message = FakeMessage()

            state = await guided_newtxn_abort(FakeUpdate(FakeUser(1), message), context)

            self.assertEqual(state, ConversationHandler.END)
            self.assertNotIn(GUIDED_NEWTXN_SESSION_KEY, context.user_data)
            self.assertEqual(message.replies[-1]["text"], "Discarded.")


if __name__ == "__main__":
    unittest.main()
