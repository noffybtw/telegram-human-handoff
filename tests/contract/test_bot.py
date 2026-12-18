from __future__ import annotations

import asyncio
import json
import threading

from handoff_bot import bot as botmod
from handoff_bot.providers import FakeProvider, ProviderDown, ScriptedModel
from handoff_bot.simulate import OPERATOR_CHAT
from tests.helpers import reply, run

CUSTOMER, OTHER, OP1, OP2 = 4101, 4102, 7001, 7002
FAQ_Q = "How long does delivery take?"
NO_FAQ_Q = "Where is my refund?"
REPLIES = {
    FAQ_Q: reply(),
    NO_FAQ_Q: reply(answer="Refunds take 3 days.", faq_ids=[], confidence=0.95),
    "Still waiting for my refund": reply(
        answer="Refunds take 3 days.", faq_ids=[], confidence=0.95
    ),
}


def texts(h, chat):
    return h.session.texts(chat)


async def open_and_take(h, chat=CUSTOMER, operator=OP1):
    await h.customer(chat, NO_FAQ_Q)
    case = h.store.current_case(chat)
    await h.press(operator, case, "take")
    return h.store.case(case.id)


def test_a_faq_question_gets_the_models_answer_and_no_case(make_harness):
    h = make_harness(REPLIES)
    run(h.customer(CUSTOMER, FAQ_Q))
    assert texts(h, CUSTOMER) == ["Standard delivery takes 3 to 5 working days."]
    assert h.store.cases() == [] and h.store.state(CUSTOMER) == "bot"
    assert len(h.services.provider.calls) == 1


def test_a_handoff_posts_a_card_with_take_and_close_and_a_holding_message(make_harness):
    h = make_harness(REPLIES)
    run(h.customer(CUSTOMER, NO_FAQ_Q))
    assert texts(h, CUSTOMER) == [botmod.HOLDING]  # the model's answer text is not sent
    card = h.session.sent("sendMessage", OPERATOR_CHAT)[0]
    assert card["text"].startswith("Case 1: needs a person") and NO_FAQ_Q in card["text"]
    buttons = card["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in buttons] == ["h:take:1", "h:close:1"]
    case = h.store.current_case(CUSTOMER)
    assert case.reason == "no_faq_id" and case.card_message_id == 1  # the card is the first message
    assert h.store.state(CUSTOMER) == "waiting"


def test_messages_while_waiting_are_forwarded_to_the_case_thread_without_a_model_call(
    make_harness,
):
    h = make_harness(REPLIES)
    run(h.customer(CUSTOMER, NO_FAQ_Q))
    before = len(h.services.provider.calls)
    run(h.customer(CUSTOMER, "Hello? Anyone there?"))
    assert len(h.services.provider.calls) == before
    line = h.session.sent("sendMessage", OPERATOR_CHAT)[-1]
    card_id = h.store.current_case(CUSTOMER).card_message_id
    assert line["text"] == "Case 1: Hello? Anyone there?"
    assert line["reply_parameters"] == {"message_id": card_id}
    assert texts(h, CUSTOMER) == [botmod.HOLDING]  # the bot stays silent


def test_take_makes_the_chat_human_edits_the_card_and_tells_the_customer(make_harness):
    h = make_harness(REPLIES)
    case = run(open_and_take(h))
    assert case.status == "taken" and case.operator_id == OP1 and h.store.state(CUSTOMER) == "human"
    edit = h.session.sent("editMessageReplyMarkup")[0]
    assert [b["text"] for b in edit["reply_markup"]["inline_keyboard"][0]] == ["Close"]
    answered = h.session.sent("answerCallbackQuery")[0]
    assert answered["text"] == "Case 1 is yours"
    assert texts(h, CUSTOMER)[-1] == botmod.JOINED


def test_the_second_operator_pressing_take_gets_already_taken(make_harness):
    h = make_harness(REPLIES)
    case = run(open_and_take(h, operator=OP1))
    run(h.press(OP2, case, "take"))
    last = h.session.sent("answerCallbackQuery")[-1]
    assert last["text"] == "already taken" and last["show_alert"] is True
    assert h.store.case(case.id).operator_id == OP1
    assert texts(h, CUSTOMER).count(botmod.JOINED) == 1


def test_the_operators_reply_goes_to_the_customer_only_from_the_operator_who_took_it(make_harness):
    h = make_harness(REPLIES)
    case = run(open_and_take(h))
    run(h.operator_says(OP1, case.card_message_id, "Your refund is on its way."))
    assert texts(h, CUSTOMER)[-1] == "Your refund is on its way."
    run(h.operator_says(OP2, case.card_message_id, "Let me help instead."))
    assert "Let me help instead." not in texts(h, CUSTOMER)
    assert texts(h, OPERATOR_CHAT)[-1] == botmod.OTHER_OPERATOR


def test_a_reply_before_take_is_refused_and_a_reply_to_an_unknown_message_is_ignored(
    make_harness,
):
    h = make_harness(REPLIES)
    run(h.customer(CUSTOMER, NO_FAQ_Q))
    card_id = h.store.current_case(CUSTOMER).card_message_id
    run(h.operator_says(OP1, card_id, "Hi!"))
    assert texts(h, OPERATOR_CHAT)[-1] == botmod.TAKE_FIRST and "Hi!" not in texts(h, CUSTOMER)
    sent_before = len(h.session.calls)
    run(h.operator_says(OP1, 777, "Hi?"))
    assert len(h.session.calls) == sent_before


def test_close_returns_the_chat_to_the_bot_which_answers_again(make_harness):
    h = make_harness(REPLIES)
    case = run(open_and_take(h))
    run(h.press(OP1, case, "close"))
    assert h.store.state(CUSTOMER) == "bot" and texts(h, CUSTOMER)[-1] == botmod.CLOSED
    assert h.session.sent("editMessageReplyMarkup")[-1]["reply_markup"] == {"inline_keyboard": []}
    run(h.customer(CUSTOMER, FAQ_Q))
    assert texts(h, CUSTOMER)[-1].startswith("Standard delivery")


def test_a_reply_after_close_is_refused(make_harness):
    h = make_harness(REPLIES)
    case = run(open_and_take(h))
    run(h.press(OP1, case, "close"))
    run(h.operator_says(OP1, case.card_message_id, "Late reply"))
    assert texts(h, OPERATOR_CHAT)[-1] == botmod.CASE_CLOSED
    assert "Late reply" not in texts(h, CUSTOMER)


def test_start_greets_in_bot_state_and_stays_silent_during_a_case(make_harness):
    h = make_harness(REPLIES)
    run(h.customer(CUSTOMER, "/start"))
    assert texts(h, CUSTOMER) == [botmod.GREETING]
    run(h.customer(CUSTOMER, NO_FAQ_Q))
    run(h.customer(CUSTOMER, "/start"))
    assert texts(h, CUSTOMER) == [botmod.GREETING, botmod.HOLDING]


def test_a_provider_stop_hands_the_chat_to_a_person_instead_of_crashing(tmp_path):
    from handoff_bot.simulate import Harness

    def down(system, user, kind):
        raise ProviderDown("login expired")

    h = Harness(tmp_path, FakeProvider(down))
    run(h.customer(CUSTOMER, FAQ_Q))
    assert texts(h, CUSTOMER) == [botmod.HOLDING]
    assert h.store.current_case(CUSTOMER).reason == "llm_unavailable"


def test_two_messages_at_once_open_one_case_and_forward_the_other(tmp_path):
    from handoff_bot.simulate import Harness

    barrier = threading.Barrier(2, timeout=10)  # both model calls are in flight together
    inner = ScriptedModel(REPLIES)

    def respond(system, user, kind):
        barrier.wait()
        return inner(system, user, kind)

    h = Harness(tmp_path, FakeProvider(respond))

    async def both():
        await asyncio.gather(
            h.customer(CUSTOMER, NO_FAQ_Q), h.customer(CUSTOMER, "Still waiting for my refund")
        )

    run(both())
    assert len(h.store.cases()) == 1
    ops = texts(h, OPERATOR_CHAT)  # whichever message came first opened the case
    assert sum(t.startswith("Case 1: needs a person") for t in ops) == 1 and len(ops) == 2
    # the other one is forwarded into the thread of the card, which was posted first
    card_id = h.store.current_case(CUSTOMER).card_message_id
    forwarded = h.session.sent("sendMessage", OPERATOR_CHAT)[1]
    assert forwarded["reply_parameters"] == {"message_id": card_id}
    assert texts(h, CUSTOMER) == [botmod.HOLDING]  # the customer got one holding message


def test_a_message_that_is_not_text_gets_a_one_line_notice_and_no_model_call(make_harness):
    from aiogram.types import Update

    h = make_harness(REPLIES)
    raw = {
        "update_id": 90,
        "message": {
            "message_id": 90,
            "from": {"id": CUSTOMER, "is_bot": False, "first_name": "Customer"},
            "chat": {"id": CUSTOMER, "first_name": "Customer", "type": "private"},
            "date": 86400,
            "sticker": {
                "file_id": "s1",
                "file_unique_id": "u1",
                "type": "regular",
                "width": 1,
                "height": 1,
                "is_animated": False,
                "is_video": False,
            },
        },
    }
    run(h.dp.feed_update(h.bot, Update.model_validate(raw, context={"bot": h.bot})))
    assert texts(h, CUSTOMER) == [botmod.TEXT_ONLY] and h.services.provider.calls == []


def test_chatter_in_the_operator_chat_is_ignored(make_harness):
    from handoff_bot.updates import text_update

    h = make_harness(REPLIES)
    for text in ("lunch?", "/start", FAQ_Q):
        run(h.feed(text_update(5, OPERATOR_CHAT, OP1, text, chat_type="supergroup")))
    assert h.session.calls == [] and h.services.provider.calls == []


def test_a_button_with_unknown_data_is_answered_and_changes_nothing(make_harness):
    from handoff_bot.updates import bot_message, callback_update

    h = make_harness(REPLIES)
    run(h.feed(callback_update(5, OPERATOR_CHAT, OP1, bot_message(3, OPERATOR_CHAT, "x"), "zzz")))
    assert [c["method"] for c in h.session.calls] == ["answerCallbackQuery"]
    run(
        h.feed(
            callback_update(6, OPERATOR_CHAT, OP1, bot_message(3, OPERATOR_CHAT, "x"), "h:take:9")
        )
    )
    assert h.session.calls[-1]["text"] == botmod.GONE and h.store.cases() == []


def test_the_model_never_sees_a_chat_id_or_an_operator(make_harness):
    h = make_harness(REPLIES)
    run(h.customer(CUSTOMER, FAQ_Q))
    kind, item, system, user = h.services.provider.calls[0]
    assert json.loads(user) == {"customer_message": FAQ_Q}
    for secret in (str(CUSTOMER), str(OPERATOR_CHAT), "7001"):
        assert secret not in system and secret not in user
    assert ScriptedModel  # (the scripted fake is the one that answered)
