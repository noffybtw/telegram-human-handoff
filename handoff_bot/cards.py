"""The operator card and its Take / Close buttons, and the strict parser of the button data.

The card names the case number, the reason code and the customer's first message (cut at
CARD_TEXT_CHARS). It never shows the customer's chat id or name: the bot keeps the link from the
card to the chat in SQLite. Button data is `h:<action>:<case id>`; anything else is ignored.
A customer message forwarded into the case thread is never cut: it is split into as many lines
as the Telegram limit needs, each one marked with its part number.
"""

from __future__ import annotations

import re

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CARD_TEXT_CHARS = 500
TELEGRAM_LIMIT = 4096  # sendMessage text, counted in UTF-16 code units
REASON_TEXT = {
    "wants_human": "the customer asks for a person",
    "sensitive_topic": "a sensitive topic (legal, money, account security, personal data, safety)",
    "llm_unavailable": "the model gave no usable reply",
    "unparsable_answer": "the model's reply did not parse",
    "model_handoff": "the model asked for a person",
    "no_faq_id": "the model's answer cites no FAQ entry",
    "unknown_faq_id": "the model's answer cites an FAQ entry that does not exist",
    "low_confidence": "the model was not confident enough",
}
CALLBACK = re.compile(r"h:(take|close):([1-9]\d{0,8})")


def callback_data(action: str, case_id: int) -> str:
    return f"h:{action}:{case_id}"


def parse_callback(data: str | None) -> tuple[str, int] | None:
    m = CALLBACK.fullmatch(data or "")
    return (m.group(1), int(m.group(2))) if m else None


def keyboard(case_id: int, taken: bool = False) -> InlineKeyboardMarkup:
    """Take + Close for an open case; Close only once it is taken."""
    close = InlineKeyboardButton(text="Close", callback_data=callback_data("close", case_id))
    if taken:
        return InlineKeyboardMarkup(inline_keyboard=[[close]])
    take = InlineKeyboardButton(text="Take", callback_data=callback_data("take", case_id))
    return InlineKeyboardMarkup(inline_keyboard=[[take, close]])


def empty_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[])


def card_text(case_id: int, reason: str, first_message: str) -> str:
    shown = first_message[:CARD_TEXT_CHARS]
    if len(first_message) > CARD_TEXT_CHARS:
        shown += " [cut]"
    return (
        f"Case {case_id}: needs a person\n"
        f"Reason: {reason} ({REASON_TEXT.get(reason, reason)})\n"
        f"Customer wrote:\n{shown}\n"
        "Press Take to answer, then reply to a message of this case."
    )


def thread_line(case_id: int, text: str) -> str:
    """A short line of the case thread (a note of the bot, or a customer text that fits)."""
    return f"Case {case_id}: {text}"


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _split(text: str, size: int) -> list[str]:
    """Pieces of at most `size` UTF-16 code units, in order, nothing dropped."""
    parts, start, used = [], 0, 0
    for i, ch in enumerate(text):
        width = 2 if ord(ch) > 0xFFFF else 1
        if used + width > size:
            parts.append(text[start:i])
            start, used = i, 0
        used += width
    parts.append(text[start:])
    return parts


def thread_lines(case_id: int, text: str) -> list[str]:
    """The whole customer text as lines of the case thread, each within the Telegram limit."""
    line = thread_line(case_id, text)
    if _units(line) <= TELEGRAM_LIMIT:
        return [line]
    n = 2
    while True:
        prefix = f"Case {case_id} ({n}/{n}): "
        parts = _split(text, TELEGRAM_LIMIT - _units(prefix))
        if len(parts) <= n:
            n = len(parts)
            return [f"Case {case_id} ({i}/{n}): {part}" for i, part in enumerate(parts, 1)]
        n = len(parts)
