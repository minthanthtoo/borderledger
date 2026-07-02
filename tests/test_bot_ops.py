from __future__ import annotations

import unittest

from telegram.error import BadRequest

from fakes import FakeCallbackQuery, FakeContext, FakeJob
from src.bot import edit_callback_message, scheduled_chat_id


class BotOpsTest(unittest.IsolatedAsyncioTestCase):
    async def test_edit_callback_message_ignores_message_not_modified(self) -> None:
        query = FakeCallbackQuery("txn:status:ref", None, edit_exception=BadRequest("Message is not modified"))

        await edit_callback_message(query, "same")

        self.assertEqual(query.edits, [])

    async def test_edit_callback_message_reraises_other_bad_request(self) -> None:
        query = FakeCallbackQuery("txn:status:ref", None, edit_exception=BadRequest("Other bad request"))

        with self.assertRaises(BadRequest):
            await edit_callback_message(query, "same")

    def test_scheduled_chat_id_prefers_job_data(self) -> None:
        context = FakeContext(bot_data={"ops_chat_id": 1})
        context.job = FakeJob({"chat_id": 2})

        self.assertEqual(scheduled_chat_id(context), 2)

    def test_scheduled_chat_id_falls_back_to_ops_chat_id(self) -> None:
        context = FakeContext(bot_data={"ops_chat_id": 1})

        self.assertEqual(scheduled_chat_id(context), 1)


if __name__ == "__main__":
    unittest.main()
