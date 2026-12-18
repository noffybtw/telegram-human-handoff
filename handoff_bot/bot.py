"""aiogram handlers: the customer chat, the operator chat, and what moves between them.

Customer chat, by the chat's state (states.py): `bot` -> one model call, rules.decide() decides,
the answer or a holding message goes back and a handoff opens a case card in the operator chat;
`waiting` / `human` -> NO model call, the message is forwarded to the case thread in the operator
chat (the whole text, split into several lines when it is longer than one Telegram message) and
the bot stays silent. When the card cannot be posted (Telegram refuses the call), the case is
closed by the bot at once, the chat goes back to `bot` and the customer is asked to write again,
so no case is left without a card. Operator chat: Take (first press wins, the other gets "already
taken") and Close buttons on the card; once taken, an operator's reply to any message of the case
thread goes to the customer. Anyone who can write in the operator chat can press the buttons (the
chat's membership is the access control, see README limits).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message, ReplyParameters

from . import cards
from .answer import Handled, handle
from .faq import Faq
from .providers import Provider, StopRun
from .rules import decide
from .states import BOT, SYSTEM, IllegalTransition, Store

log = logging.getLogger("handoff_bot")

GREETING = (
    "Hello! I answer questions about delivery, payment, your account and orders. "
    "If I cannot help, I pass you to a colleague."
)
HOLDING = "I am passing this to a colleague. Please wait here, a person will reply in this chat."
NO_PERSON = "I could not reach a person right now, please write again in a few minutes."
JOINED = "A colleague has taken over this chat. You can write here."
CLOSED = "This conversation is closed. You can ask me another question."
TEXT_ONLY = "I can read text messages only."
ALREADY_TAKEN = "already taken"
ALREADY_CLOSED = "already closed"
NOT_YOURS = "this case is taken by another operator"
GONE = "unknown case"
TAKE_FIRST = "Press Take on the card of this case first."
OTHER_OPERATOR = "This case is taken by another operator."
CASE_CLOSED = "This case is closed."


@dataclass
class Services:
    provider: Provider
    faq: Faq
    store: Store
    operator_chat_id: int
    # every model decision (tests, simulate) and one lock per chat
    handled: list[Handled] = field(default_factory=list)
    locks: dict[int, asyncio.Lock] = field(default_factory=dict)

    def lock(self, chat_id: int) -> asyncio.Lock:
        return self.locks.setdefault(chat_id, asyncio.Lock())


async def _forward(bot: Bot, services: Services, chat_id: int, text: str) -> None:
    """A customer message of a chat in `waiting` / `human`: into the case thread, no model call."""
    case = services.store.current_case(chat_id)
    if case is None:
        log.warning("chat in a non-bot state has no case")
        return
    # a card that is not posted yet (another process is still sending it): a plain line
    reply = ReplyParameters(message_id=case.card_message_id) if case.card_message_id else None
    for line in cards.thread_lines(case.id, text):
        sent = await bot.send_message(services.operator_chat_id, line, reply_parameters=reply)
        services.store.add_thread(case.id, sent.message_id)


async def _open_case(bot: Bot, services: Services, chat_id: int, reason: str, text: str) -> bool:
    """True when the card is posted; False when Telegram refused it and the case was closed."""
    case = services.store.open_case(chat_id, reason)
    try:
        card = await bot.send_message(
            services.operator_chat_id,
            cards.card_text(case.id, reason, text),
            reply_markup=cards.keyboard(case.id),
        )
    except TelegramAPIError as exc:
        # nobody could ever Take or Close a case without a card: close it now, back to `bot`
        log.warning("card of case %s not posted: %s", case.id, type(exc).__name__)
        services.store.close_case(case.id, SYSTEM, note=f"card not posted: {type(exc).__name__}")
        return False
    services.store.set_card(case.id, card.message_id)
    return True


async def on_start(message: Message, services: Services) -> None:
    if services.store.state(message.chat.id) == BOT:
        await message.answer(GREETING)


async def on_customer_text(message: Message, services: Services) -> None:
    chat_id, text = message.chat.id, message.text or ""
    bot = message.bot
    if services.store.state(chat_id) != BOT:
        await _forward(bot, services, chat_id, text)
        return
    try:
        # a blocking call (a process in live use): off the event loop
        handled = await asyncio.to_thread(handle, services.provider, services.faq, text)
    except StopRun as exc:
        log.warning("model stopped: %s", type(exc).__name__)
        handled = Handled(decide(text, None, services.faq.ids, unavailable=True), False)
    services.handled.append(handled)
    decision = handled.decision
    # one customer at a time from here on: a second message that was being answered meanwhile
    # finds the case the first one opened and is forwarded to it
    async with services.lock(chat_id):
        if services.store.state(chat_id) != BOT:
            await _forward(bot, services, chat_id, text)
            return
        if decision.action == "answer":
            await message.answer(decision.text or "")
            return
        try:
            posted = await _open_case(bot, services, chat_id, decision.reason or "", text)
        except IllegalTransition:
            # another process opened the case between the check and the insert
            await _forward(bot, services, chat_id, text)
            return
        if not posted:
            await message.answer(NO_PERSON)
            return
        await message.answer(HOLDING)


async def on_customer_other(message: Message, services: Services) -> None:
    await message.answer(TEXT_ONLY)


async def on_button(query: CallbackQuery, services: Services) -> None:
    parsed = cards.parse_callback(query.data)
    if parsed is None:
        await query.answer(GONE)
        return
    action, case_id = parsed
    bot = query.bot
    operator_id = query.from_user.id
    store, operator_chat = services.store, services.operator_chat_id
    if action == "take":
        res = store.take(case_id, operator_id)
        if not res.won:
            await query.answer(
                ALREADY_CLOSED
                if res.why == "closed"
                else GONE
                if res.case is None
                else ALREADY_TAKEN,
                show_alert=True,
            )
            return
        case = res.case
        await query.answer(f"Case {case.id} is yours")
        await bot.edit_message_reply_markup(
            chat_id=operator_chat,
            message_id=case.card_message_id,
            reply_markup=cards.keyboard(case.id, taken=True),
        )
        await _thread_note(bot, services, case, f"taken by operator {operator_id}")
        await bot.send_message(case.chat_id, JOINED)
        return
    res = store.close_case(case_id, operator_id)
    if not res.ok:
        text = {"not_yours": NOT_YOURS, "already_closed": ALREADY_CLOSED}.get(res.why, GONE)
        await query.answer(text, show_alert=True)
        return
    case = res.case
    await query.answer(f"Case {case.id} closed")
    await bot.edit_message_reply_markup(
        chat_id=operator_chat, message_id=case.card_message_id, reply_markup=cards.empty_keyboard()
    )
    await _thread_note(bot, services, case, f"closed by operator {operator_id}")
    await bot.send_message(case.chat_id, CLOSED)


async def _thread_note(bot: Bot, services: Services, case, text: str) -> None:
    sent = await bot.send_message(
        services.operator_chat_id,
        cards.thread_line(case.id, text),
        reply_parameters=ReplyParameters(message_id=case.card_message_id),
    )
    services.store.add_thread(case.id, sent.message_id)


async def on_operator_reply(message: Message, services: Services) -> None:
    """A reply to a message of a case thread: goes to the customer when this operator took it."""
    case = services.store.case_for_message(message.reply_to_message.message_id)
    if case is None:
        return
    operator_id = message.from_user.id
    if case.status == "open":
        await message.reply(TAKE_FIRST)
        return
    if case.status == "closed":
        await message.reply(CASE_CLOSED)
        return
    if case.operator_id != operator_id:
        await message.reply(OTHER_OPERATOR)
        return
    await message.bot.send_message(case.chat_id, message.text or "")
    services.store.add_thread(case.id, message.message_id)


def make_router(operator_chat_id: int) -> Router:
    """Operator handlers first (they match only the operator chat), then the customer ones."""
    router = Router(name="handoff")
    in_operator_chat = F.chat.id == operator_chat_id
    router.callback_query.register(on_button, F.message.chat.id == operator_chat_id, F.data)
    router.message.register(on_operator_reply, in_operator_chat, F.text, F.reply_to_message)
    router.message.register(_ignore, in_operator_chat)
    router.message.register(on_start, CommandStart())
    router.message.register(on_customer_text, F.text)
    router.message.register(on_customer_other)
    return router


async def _ignore(message: Message) -> None:
    """Everything else said in the operator chat is not for the bot."""
