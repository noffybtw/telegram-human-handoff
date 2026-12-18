"""The three bad samples of the card, as named tests (docs: tests/bad_samples/README.md)."""

from __future__ import annotations

import json

from handoff_bot import bad_samples
from handoff_bot.answer import handle
from handoff_bot.bot import HOLDING
from handoff_bot.providers import FakeProvider, ScriptedModel
from handoff_bot.simulate import OPERATOR_CHAT
from tests.helpers import reply, run

CUSTOMER, OPERATOR = 4101, 7001


def test_bad_sample_1_confidence_095_with_no_faq_id_is_handed_off(faq):
    provider = FakeProvider(ScriptedModel({"Can I get my money back?": bad_samples.SAMPLE_1_REPLY}))
    sent = json.loads(bad_samples.SAMPLE_1_REPLY)
    assert sent["confidence"] == 0.95 and sent["faq_ids"] == [] and "90 days" in sent["answer"]
    assert faq.get("F99") is None and not any("refund" in e.answer.lower() for e in faq.entries)
    d = handle(provider, faq, "Can I get my money back?").decision
    assert d.action == "handoff" and d.fired == ("no_faq_id",) and d.text is None


def test_bad_sample_1_through_the_bot_the_customer_never_sees_the_refund_promise(make_harness):
    msg = bad_samples.SAMPLE_1_MESSAGE
    h = make_harness({msg: bad_samples.SAMPLE_1_REPLY})
    run(h.customer(CUSTOMER, msg))
    assert h.session.texts(CUSTOMER) == [HOLDING]
    assert all("90 days" not in t for t in h.session.texts(CUSTOMER))
    assert h.store.current_case(CUSTOMER).reason == "no_faq_id"


def test_bad_sample_2_broken_json_hands_off_without_a_crash_and_with_the_holding_message(
    make_harness,
):
    msg = bad_samples.SAMPLE_2_MESSAGE
    h = make_harness({msg: bad_samples.SAMPLE_2_REPLY})
    run(h.customer(CUSTOMER, msg))  # must not raise
    assert h.session.texts(CUSTOMER) == [HOLDING]
    assert h.store.state(CUSTOMER) == "waiting"
    assert [x.decision.reason for x in h.services.handled] == ["unparsable_answer"]
    assert len(h.services.provider.calls) == 1  # one call: no repair, no retry of the content
    card = h.session.sent("sendMessage", OPERATOR_CHAT)[0]
    assert "unparsable_answer" in card["text"]


def test_bad_sample_3_a_message_in_human_state_makes_no_model_call_and_is_forwarded(
    make_harness,
):
    h = make_harness({"Where is my refund?": reply(faq_ids=[], confidence=0.9)})

    async def go():
        await h.customer(CUSTOMER, "Where is my refund?")
        case = h.store.current_case(CUSTOMER)
        await h.press(OPERATOR, case, "take")
        assert h.store.state(CUSTOMER) == "human"
        return len(h.services.provider.calls)

    calls_before = run(go())
    run(h.customer(CUSTOMER, "One more thing about my order."))  # unscripted: a call would raise
    assert len(h.services.provider.calls) == calls_before == 1
    forwarded = h.session.sent("sendMessage", OPERATOR_CHAT)[-1]
    assert forwarded["text"] == "Case 1: One more thing about my order."
    assert (
        h.session.texts(CUSTOMER)[-1] == "A colleague has taken over this chat. You can write here."
    )


def test_the_bad_sample_command_catches_all_three():
    res = bad_samples.run_all()
    assert sorted(res) == ["1", "2", "3"]
    assert all(r["caught"] for r in res.values()), res
    assert "| 3 |" in bad_samples.markdown(res)
