"""A fake Telegram Bot API session: a subclass of aiogram's own `BaseSession` that records every
outgoing method call and answers it locally, so a `Bot` with an obviously fake token can run the
real handlers with no network and no bot token.

Pattern copied from the docs-agent demo of this portfolio (not imported). Answers are built in the
Bot API response shape and parsed by aiogram's own `check_response`, so a handler gets the same
`Message` objects a real call would return. The shapes follow the aiogram 3.34.0 types
(docs-based); they were not captured from Telegram. Only the methods this bot uses are answered:
sendMessage and editMessageReplyMarkup (a Message), answerCallbackQuery (True).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import TelegramMethod
from aiogram.methods.base import TelegramType
from pydantic import BaseModel

BOT_NAME = "Thistledown support"
MESSAGE_METHODS = frozenset({"sendMessage", "editMessageReplyMarkup"})
BOOL_METHODS = frozenset({"answerCallbackQuery"})


def fake_token() -> str:
    """A token that passes aiogram's format check and is obviously not a real one."""
    return ":".join(["42", "fake-token-not-a-real-bot"])


def plain(value: Any) -> Any:
    """Telegram objects as plain JSON values (None fields and aiogram's Default markers dropped)."""
    if isinstance(value, BaseModel):
        return plain(value.model_dump(mode="python", exclude_none=True))
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items() if v is not None and not _default(v)}
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    return value


def _default(value: Any) -> bool:
    return type(value).__name__ == "Default"


class FakeSession(BaseSession):
    def __init__(self, chat_types: dict[int, str] | None = None) -> None:
        """`chat_types`: chat id -> the Telegram chat type the fake answers with (default
        private)."""
        super().__init__()
        self.chat_types = dict(chat_types or {})
        self.calls: list[dict[str, Any]] = []
        self._message_id = 0
        self.last_id = 0  # id of the newest message the fake created
        self.closed = False

    async def close(self) -> None:
        self.closed = True

    def _record(self, method: TelegramMethod[Any]) -> dict[str, Any]:
        entry: dict[str, Any] = {"method": method.__api_method__}
        for name in type(method).model_fields:
            value = getattr(method, name)
            if value is None or _default(value):
                continue
            entry[name] = plain(value)
        self.calls.append(entry)
        return entry

    def _message(self, bot: Bot, entry: dict[str, Any]) -> dict[str, Any]:
        if entry["method"] == "editMessageReplyMarkup":
            message_id = entry["message_id"]
        else:
            self._message_id += 1
            message_id = self.last_id = self._message_id
        chat_id = entry.get("chat_id")
        chat: dict[str, Any] = {"id": chat_id, "type": self.chat_types.get(chat_id, "private")}
        if chat["type"] != "private":
            chat["title"] = "Operators"
        msg: dict[str, Any] = {
            "message_id": message_id,
            "date": 0,
            "chat": chat,
            "from": {"id": bot.id, "is_bot": True, "first_name": BOT_NAME},
        }
        if "text" in entry:
            msg["text"] = entry["text"]
        return msg

    async def make_request(
        self, bot: Bot, method: TelegramMethod[TelegramType], timeout: int | None = None
    ) -> TelegramType:
        await asyncio.sleep(0)  # a real call suspends the handler; so does the fake
        entry = self._record(method)
        name = method.__api_method__
        if name in MESSAGE_METHODS:
            result: Any = self._message(bot, entry)
        elif name in BOOL_METHODS:
            result = True
        else:
            raise NotImplementedError(f"fake session does not answer {name}")
        content = json.dumps({"ok": True, "result": result})
        return self.check_response(bot, method, 200, content).result

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        raise NotImplementedError("fake session does not download files")
        yield b""  # pragma: no cover

    def sent(self, method: str | None = None, chat_id: int | None = None) -> list[dict[str, Any]]:
        return [
            c
            for c in self.calls
            if (method is None or c["method"] == method)
            and (chat_id is None or c.get("chat_id") == chat_id)
        ]

    def texts(self, chat_id: int | None = None) -> list[str]:
        return [c["text"] for c in self.sent("sendMessage", chat_id)]
