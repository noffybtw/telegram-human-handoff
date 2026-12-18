"""Offline run of the whole bot with no bot token and no network.

`Harness` wires the real pieces: the aiogram Dispatcher with the real handlers, a Bot on the
recording fake session, the SQLite state machine and a provider (the scripted fake by default).
`simulate` plays one scripted day through it: answers, handoffs, a Take race between two
operators, an operator reply, messages during `waiting` / `human` (no model call), Close. The
output holds no clock time and no temp path, so a rerun gives the same bytes.
"""

from __future__ import annotations

import datetime as dt
import json
import tempfile
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.types import Update

from .bot import Services, make_router
from .cards import callback_data
from .evalset import FAKE_ANSWERS, MESSAGES, load_fake_replies, load_messages
from .fake_session import FakeSession, fake_token
from .faq import Faq, load_faq
from .providers import FakeProvider, Provider, ScriptedModel
from .states import Case, Store
from .updates import bot_message, callback_update, text_update

OPERATOR_CHAT = -9001  # a supergroup: Telegram gives groups negative ids
OPERATOR_MESSAGE_BASE = (
    5000  # operator chat message ids that are not the bot's own (fake ids are small)
)
SIM_START = dt.datetime(2027, 1, 4, 9, 0, tzinfo=dt.UTC)
DATE_BASE = 86400


class SimClock:
    """Fixed time for the store; each step moves it on."""

    def __init__(self, start: dt.datetime = SIM_START):
        self.now = start

    def iso(self) -> str:
        return self.now.isoformat(timespec="seconds")

    def advance(self, seconds: int = 30) -> None:
        self.now += dt.timedelta(seconds=seconds)


def scripted_provider() -> FakeProvider:
    faq = load_faq()
    return FakeProvider(ScriptedModel(load_fake_replies(load_messages(faq))))


class Harness:
    def __init__(
        self,
        workdir: Path,
        provider: Provider,
        faq: Faq | None = None,
        operator_chat_id: int = OPERATOR_CHAT,
    ):
        self.workdir = Path(workdir)
        self.clock = SimClock()
        self.store = Store(self.workdir / "handoff.db", now=self.clock.iso)
        self.session = FakeSession({operator_chat_id: "supergroup"})
        self.bot = Bot(fake_token(), session=self.session)
        self.operator_chat_id = operator_chat_id
        self.services = Services(provider, faq or load_faq(), self.store, operator_chat_id)
        self.dp = Dispatcher()
        self.dp.include_router(make_router(operator_chat_id))
        self.dp["services"] = self.services
        self.update_id = 0

    async def feed(self, raw: dict[str, Any]) -> None:
        update = Update.model_validate(raw, context={"bot": self.bot})
        await self.dp.feed_update(self.bot, update)

    def _next(self) -> tuple[int, int]:
        self.update_id += 1
        self.clock.advance()
        return self.update_id, DATE_BASE + 10 * self.update_id

    async def customer(self, chat_id: int, text: str) -> None:
        """A private chat: the chat id and the user id are the same number."""
        uid, date = self._next()
        await self.feed(text_update(uid, chat_id, chat_id, text, date=date))

    async def press(self, operator_id: int, case: Case, action: str) -> None:
        """A press on a button of the case's card."""
        uid, date = self._next()
        card = bot_message(case.card_message_id, self.operator_chat_id, "card", date=date)
        data = callback_data(action, case.id)
        await self.feed(callback_update(uid, self.operator_chat_id, operator_id, card, data))

    async def operator_says(self, operator_id: int, reply_to_id: int, text: str) -> None:
        uid, date = self._next()
        target = bot_message(reply_to_id, self.operator_chat_id, "thread", date=date)
        raw = text_update(
            uid,
            self.operator_chat_id,
            operator_id,
            text,
            date=date,
            chat_type="supergroup",
            reply_to=target,
            message_id=OPERATOR_MESSAGE_BASE + uid,
        )
        await self.feed(raw)

    def model_calls(self) -> int:
        return len(getattr(self.services.provider, "calls", []))


def describe(call: dict[str, Any], names: dict[int, str]) -> str:
    """One line for one recorded Bot API call."""
    m = call["method"]
    if m == "sendMessage":
        to = names.get(call["chat_id"], str(call["chat_id"]))
        reply = " (in the case thread)" if "reply_parameters" in call else ""
        keys = call.get("reply_markup", {}).get("inline_keyboard")
        buttons = f" [{' | '.join(b['text'] for b in keys[0])}]" if keys else ""
        text = call["text"].replace("\n", " / ")
        return f"bot -> {to}{reply}: {text}{buttons}"
    if m == "editMessageReplyMarkup":
        keys = call["reply_markup"]["inline_keyboard"]
        shown = " | ".join(b["text"] for b in keys[0]) if keys else "no buttons"
        return f"bot edits the card buttons: {shown}"
    if m == "answerCallbackQuery":
        return f"bot answers the button press: {call.get('text', '')}"
    return f"bot calls {m}"


async def play(h: Harness) -> list[dict[str, Any]]:
    """The scripted day. Returns one record per step."""
    msgs = {m.id: m.text for m in load_messages(h.services.faq)}
    names = {4101: "customer A", 4102: "customer B", 4103: "customer C", OPERATOR_CHAT: "operators"}
    steps: list[dict[str, Any]] = []

    async def step(who: str, what: str, action) -> None:
        calls_before, model_before = len(h.session.calls), h.model_calls()
        handled_before = len(h.services.handled)
        await action
        new = h.session.calls[calls_before:]
        decisions = [
            f"{x.decision.action}" + (f" ({x.decision.reason})" if x.decision.reason else "")
            for x in h.services.handled[handled_before:]
        ]
        steps.append(
            {
                "step": len(steps) + 1,
                "who": who,
                "what": what,
                "model_calls": h.model_calls() - model_before,
                "decision": decisions[0] if decisions else None,
                "bot": [describe(c, names) for c in new],
                "api_calls": new,
            }
        )

    A, B, C, OP1, OP2 = 4101, 4102, 4103, 7001, 7002
    await step("customer A", "/start", h.customer(A, "/start"))
    await step("customer A", msgs["M01"], h.customer(A, msgs["M01"]))
    await step("customer B", msgs["M16"], h.customer(B, msgs["M16"]))
    case_b = h.store.current_case(B)
    await step("customer B", "Any news?", h.customer(B, "Any news?"))
    forwarded_b = h.session.last_id  # B's line in the case thread
    await step("customer C", msgs["M11"], h.customer(C, msgs["M11"]))
    case_c = h.store.current_case(C)
    await step("operator 7001", "presses Take on B's card", h.press(OP1, case_b, "take"))
    await step("operator 7002", "presses Take on B's card", h.press(OP2, case_b, "take"))
    await step(
        "operator 7001",
        "replies in B's case thread",
        h.operator_says(
            OP1, forwarded_b, "Hello, I found your parcel and started the refund today."
        ),
    )
    await step("customer B", "Thank you!", h.customer(B, "Thank you!"))
    await step("operator 7002", "presses Close on B's card", h.press(OP2, case_b, "close"))
    await step("operator 7001", "presses Close on B's card", h.press(OP1, case_b, "close"))
    await step("customer B", msgs["M02"], h.customer(B, msgs["M02"]))
    await step(
        "operator 7002", "presses Close on C's card, nobody took it", h.press(OP2, case_c, "close")
    )
    await step("customer C", msgs["M19"], h.customer(C, msgs["M19"]))
    return steps


def transcript(steps: list[dict[str, Any]], states: dict[str, str]) -> str:
    lines = ["# Simulated day (fake model, fake Telegram session)", ""]
    for s in steps:
        lines.append(f"{s['step']}. {s['who']}: {s['what']}")
        lines.append(
            f"   model calls: {s['model_calls']}"
            + (f", decision: {s['decision']}" if s["decision"] else "")
        )
        lines += [f"   {b}" for b in s["bot"]]
    lines += ["", f"model calls in total: {sum(s['model_calls'] for s in steps)}"]
    lines.append("final chat states: " + ", ".join(f"{k} {v}" for k, v in sorted(states.items())))
    return "\n".join(lines) + "\n"


def write_outputs(out: Path, steps: list[dict[str, Any]], text: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "transcript.md").write_text(text, encoding="utf-8")
    body = "".join(json.dumps(s, sort_keys=True) + "\n" for s in steps)
    (out / "simulate.jsonl").write_text(body, encoding="utf-8")


def run_simulation(workdir: Path | None = None, provider: Provider | None = None):
    """(steps, transcript text, harness). The database lives in a new temp dir (left in place)."""
    import asyncio

    work = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="handoff-sim-"))
    h = Harness(work, provider or scripted_provider())
    steps = asyncio.run(play(h))
    states = {f"chat {c}": h.store.state(c) for c in (4101, 4102, 4103)}
    return steps, transcript(steps, states), h


__all__ = ["FAKE_ANSWERS", "MESSAGES", "Harness", "run_simulation"]
