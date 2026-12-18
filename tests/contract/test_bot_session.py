from __future__ import annotations

import json
import re

import pytest
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, Message, ReplyParameters, Update
from aiogram.utils.token import validate_token

from handoff_bot.fake_session import FakeSession, fake_token
from handoff_bot.updates import bot_message, callback_update, text_update
from tests.helpers import TELEGRAM, load_json, run

DOCS_ORIGIN = "shape from aiogram 3.34.0 types (docs-based), not captured from Telegram"


def test_the_fake_token_passes_aiogram_but_is_obviously_fake():
    token = fake_token()
    assert validate_token(token) and token.startswith("42:") and "fake" in token


def test_the_fake_session_records_calls_and_answers_in_the_bot_api_shape():
    session = FakeSession()
    bot = Bot(fake_token(), session=session)

    async def go():
        sent = await bot.send_message(
            4101,
            "hello",
            reply_parameters=ReplyParameters(message_id=3),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[]),
        )
        edited = await bot.edit_message_reply_markup(chat_id=-9001, message_id=sent.message_id)
        ok = await bot.answer_callback_query("cb1", text="done", show_alert=True)
        return sent, edited, ok

    sent, edited, ok = run(go())
    assert isinstance(sent, Message) and sent.text == "hello" and sent.chat.id == 4101
    assert sent.message_id == 1 and edited.message_id == 1 and ok is True
    assert [c["method"] for c in session.calls] == [
        "sendMessage",
        "editMessageReplyMarkup",
        "answerCallbackQuery",
    ]
    assert session.calls[0]["reply_parameters"] == {"message_id": 3}
    assert session.calls[2] == {
        "method": "answerCallbackQuery",
        "callback_query_id": "cb1",
        "text": "done",
        "show_alert": True,
    }
    json.dumps(session.calls)  # every recorded call is plain JSON
    assert session.texts(4101) == ["hello"] and session.last_id == 1


def test_the_fake_answers_with_the_chat_type_it_was_given():
    session = FakeSession({-9001: "supergroup"})
    bot = Bot(fake_token(), session=session)

    async def go():
        return await bot.send_message(-9001, "card"), await bot.send_message(4101, "hi")

    group, private = run(go())
    assert (group.chat.id, group.chat.type, group.chat.title) == (-9001, "supergroup", "Operators")
    assert (private.chat.id, private.chat.type) == (4101, "private")


def test_the_operator_chat_of_the_harness_is_a_supergroup_with_a_negative_id(tmp_path):
    from handoff_bot.providers import FakeProvider
    from handoff_bot.simulate import OPERATOR_CHAT, Harness

    h = Harness(tmp_path, FakeProvider(lambda s, u, k: ""))
    assert OPERATOR_CHAT == -9001 and h.session.chat_types == {-9001: "supergroup"}


def test_a_method_the_fake_cannot_answer_fails_loudly():
    bot = Bot(fake_token(), session=FakeSession())
    with pytest.raises(NotImplementedError, match="getMe"):
        run(bot.get_me())


CARD = bot_message(11, -9001, "card text")


@pytest.mark.parametrize(
    "name, build",
    [
        (
            "message-text",
            lambda: text_update(11, 4101, 4101, "How long does delivery take?", 86400),
        ),
        ("command-start", lambda: text_update(10, 4101, 4101, "/start", 86400)),
        (
            "operator-reply",
            lambda: text_update(
                12,
                -9001,
                7001,
                "Hello, I will check.",
                86400,
                first_name="Operator",
                chat_type="supergroup",
                reply_to=CARD,
            ),
        ),
        ("callback-take", lambda: callback_update(13, -9001, 7001, CARD, "h:take:1")),
    ],
)
def test_update_builders_give_the_fixture_shape_and_aiogram_parses_it(name, build):
    fixture = load_json(TELEGRAM / f"{name}.json")
    built = build()
    assert json.dumps(built, sort_keys=True) == json.dumps(fixture, sort_keys=True)
    update = Update.model_validate(built, context={"bot": Bot(fake_token(), session=FakeSession())})
    assert update.update_id == fixture["update_id"]


def test_the_callback_fixture_parses_into_a_callback_query_with_its_card():
    raw = load_json(TELEGRAM / "callback-take.json")
    update = Update.model_validate(raw, context={"bot": Bot(fake_token(), session=FakeSession())})
    q = update.callback_query
    assert q.data == "h:take:1" and q.from_user.id == 7001 and q.message.chat.id == -9001
    assert q.message.message_id == 11


def test_every_telegram_fixture_names_its_source_and_says_it_is_docs_based():
    metas = sorted(TELEGRAM.glob("*.meta.json"))
    assert len(metas) == 4
    for meta in metas:
        data = load_json(meta)
        assert data["origin"] == DOCS_ORIGIN
        assert "aiogram/types/update.py" in data["source"] and "wheel" in data["source"]
        assert meta.with_name(meta.name.replace(".meta", "")).exists()


def test_fixture_ids_are_short_invented_numbers():
    for path in sorted(TELEGRAM.glob("*.json")):
        if path.name.endswith(".meta.json"):
            continue
        digits = re.findall(r"\d+", path.read_text())
        assert max(len(n) for n in digits) <= 5, path.name


def test_private_chat_fixtures_use_one_id_for_the_chat_and_the_user():
    for name in ("message-text", "command-start"):
        msg = load_json(TELEGRAM / f"{name}.json")["message"]
        assert msg["chat"]["type"] == "private" and msg["chat"]["id"] == msg["from"]["id"], name
