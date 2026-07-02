from __future__ import annotations

import hashlib
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from telegram import Message


MAX_HASH_BYTES = 10 * 1024 * 1024


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def screenshot_hash_from_message(message: "Message | None") -> str | None:
    if message is None:
        return None
    attachment: Any = None
    if message.photo:
        attachment = message.photo[-1]
    elif message.document and (message.document.mime_type or "").startswith("image/"):
        attachment = message.document
    if attachment is None:
        return None
    file_size = getattr(attachment, "file_size", None)
    if file_size is not None and file_size > MAX_HASH_BYTES:
        raise ValueError("Screenshot is too large to hash")
    telegram_file = await attachment.get_file()
    data = bytes(await telegram_file.download_as_bytearray())
    if len(data) > MAX_HASH_BYTES:
        raise ValueError("Screenshot is too large to hash")
    return hash_bytes(data)
