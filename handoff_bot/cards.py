"""The operator card and its Take / Close buttons, and the strict parser of the button data.

The card names the case number, the reason code and the customer's first message (cut at
CARD_TEXT_CHARS). It never shows the customer's chat id or name: the bot keeps the link from the
card to the chat in SQLite. Button data is `h:<action>:<case id>`; anything else is ignored.
"""

from __future__ import annotations

import re

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CARD_TEXT_CHARS = 500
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
    return f"Case {case_id}: {text[:CARD_TEXT_CHARS]}"
