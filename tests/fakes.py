from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace


@dataclass
class FakeUser:
    id: int
    username: str | None = None


@dataclass
class FakeMessage:
    text: str | None = None
    photo: list[object] = field(default_factory=list)
    document: object | None = None
    replies: list[dict[str, object]] = field(default_factory=list)

    async def reply_text(self, text: str, **kwargs: object) -> None:
        self.replies.append({"text": text, **kwargs})


@dataclass
class FakeCallbackQuery:
    data: str
    from_user: FakeUser | None
    edit_exception: Exception | None = None
    answers: list[dict[str, object]] = field(default_factory=list)
    edits: list[dict[str, object]] = field(default_factory=list)

    async def answer(self, text: str | None = None, **kwargs: object) -> None:
        self.answers.append({"text": text, **kwargs})

    async def edit_message_text(self, text: str, **kwargs: object) -> None:
        if self.edit_exception is not None:
            raise self.edit_exception
        self.edits.append({"text": text, **kwargs})


@dataclass
class FakeUpdate:
    effective_user: FakeUser | None = None
    effective_message: FakeMessage | None = None
    callback_query: FakeCallbackQuery | None = None


@dataclass
class FakeContext:
    args: list[str] = field(default_factory=list)
    user_data: dict[str, object] = field(default_factory=dict)
    bot_data: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.application = SimpleNamespace(bot_data=self.bot_data)


@dataclass
class FakeBot:
    sent_messages: list[dict[str, object]] = field(default_factory=list)

    async def send_message(self, chat_id: int, text: str, **kwargs: object) -> None:
        self.sent_messages.append({"chat_id": chat_id, "text": text, **kwargs})


@dataclass
class FakeJob:
    data: dict[str, object] = field(default_factory=dict)
