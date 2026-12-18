"""Incoming Updates in the Bot API shape (as the aiogram 3.34.0 types define it; docs-based, not
captured from Telegram). The tests compare these builders with tests/fixtures/telegram/."""

from __future__ import annotations

from typing import Any


def _user(user_id: int, first_name: str) -> dict[str, Any]:
    return {"id": user_id, "is_bot": False, "first_name": first_name, "language_code": "en"}


def _message(
    message_id: int, chat_id: int, user_id: int, first_name: str, date: int, chat_type: str
) -> dict[str, Any]:
    chat: dict[str, Any] = {"id": chat_id, "type": chat_type}
    if chat_type == "private":
        chat["first_name"] = first_name
    else:
        chat["title"] = "Operators"
    return {
        "message_id": message_id,
        "from": _user(user_id, first_name),
        "chat": chat,
        "date": date,
    }


def text_update(
    update_id: int,
    chat_id: int,
    user_id: int,
    text: str,
    date: int = 0,
    first_name: str = "Customer",
    chat_type: str = "private",
    reply_to: dict[str, Any] | None = None,
    message_id: int | None = None,
) -> dict[str, Any]:
    """A text message; `reply_to` = the Message object it replies to (operator chat)."""
    message = _message(
        update_id if message_id is None else message_id,
        chat_id,
        user_id,
        first_name,
        date,
        chat_type,
    )
    message["text"] = text
    if reply_to is not None:
        message["reply_to_message"] = reply_to
    if text.startswith("/"):
        command = text.split()[0]
        message["entities"] = [{"offset": 0, "length": len(command), "type": "bot_command"}]
    return {"update_id": update_id, "message": message}


def bot_message(message_id: int, chat_id: int, text: str, bot_id: int = 42, date: int = 0) -> dict:
    """A message the bot sent (what a callback query or a reply points at)."""
    return {
        "message_id": message_id,
        "from": {"id": bot_id, "is_bot": True, "first_name": "Thistledown support"},
        "chat": {"id": chat_id, "title": "Operators", "type": "supergroup"},
        "date": date,
        "text": text,
    }


def callback_update(
    update_id: int,
    operator_chat_id: int,
    operator_id: int,
    card: dict[str, Any],
    data: str,
    first_name: str = "Operator",
) -> dict[str, Any]:
    """A press on an inline button of `card` (a bot_message)."""
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb{update_id}",
            "from": _user(operator_id, first_name),
            "message": card,
            "chat_instance": f"ci{operator_chat_id}",
            "data": data,
        },
    }
