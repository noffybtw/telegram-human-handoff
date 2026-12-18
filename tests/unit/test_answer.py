from __future__ import annotations

import json

import pytest

from handoff_bot.answer import MAX_MESSAGE_CHARS, handle, system_prompt, user_text
from handoff_bot.answer_schema import MAX_ANSWER, parse_answer
from handoff_bot.providers import (
    FakeProvider,
    ProviderDown,
    ProviderError,
    ScriptedModel,
)
from tests.helpers import reply

GOOD = json.loads(reply())


def test_a_valid_reply_parses():
    answer, problems = parse_answer(reply())
    assert problems == [] and answer.faq_ids == ["F01"] and answer.confidence == 0.9


def test_a_reply_in_a_json_fence_is_one_object_and_parses():
    answer, _ = parse_answer("```json\n" + reply() + "\n```")
    assert answer is not None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Sure! " + reply(),
        reply() + " Hope that helps.",
        '{"answer": "x", "confidence": 0.9, "faq_ids": ["F01"',
        "[]",
        "null",
        json.dumps({**GOOD, "extra": 1}),
        json.dumps({k: v for k, v in GOOD.items() if k != "faq_ids"}),
        json.dumps({**GOOD, "confidence": 1.01}),
        json.dumps({**GOOD, "confidence": -0.1}),
        json.dumps({**GOOD, "confidence": "0.9"}),
        json.dumps({**GOOD, "confidence": True}),
        json.dumps({**GOOD, "answer": ""}),
        json.dumps({**GOOD, "answer": "x" * 601}),
        json.dumps({**GOOD, "faq_ids": "F01"}),
        json.dumps({**GOOD, "faq_ids": [1]}),
        json.dumps({**GOOD, "handoff": "no"}),
        json.dumps({**GOOD, "handoff": True}),
        json.dumps({**GOOD, "handoff_reason": "unsure"}),
        json.dumps({**GOOD, "handoff": True, "handoff_reason": "because"}),
    ],
    ids=[
        "empty",
        "text-before",
        "text-after",
        "truncated",
        "a-list",
        "null",
        "extra-key",
        "missing-key",
        "confidence-over-one",
        "confidence-negative",
        "confidence-text",
        "confidence-bool",
        "empty-answer",
        "answer-too-long",
        "ids-not-a-list",
        "id-not-text",
        "flag-not-bool",
        "flag-without-reason",
        "reason-without-flag",
        "reason-not-in-the-list",
    ],
)
def test_the_reply_schema_is_strict(text):
    answer, problems = parse_answer(text)
    assert answer is None and problems


def test_the_longest_allowed_answer_and_whole_number_confidence_parse():
    answer, _ = parse_answer(reply(answer="x" * 600, confidence=1))
    assert answer is not None and answer.confidence == 1.0


def test_the_prompt_lists_every_faq_entry_with_its_id_and_the_five_keys(faq):
    text = system_prompt(faq)
    for e in faq.entries:
        assert f"{e.id} | {e.question} | {e.answer}" in text
    for key in ("answer", "confidence", "faq_ids", "handoff", "handoff_reason"):
        assert f'"{key}"' in text
    assert "Nothing comes before or after that object" in text
    assert "Only ids are written there, never question or answer text" in text
    assert "F01, F02" in text and "F15" in text
    assert f"at most {MAX_ANSWER} characters" in text


def test_the_model_gets_the_message_text_and_nothing_else(faq):
    assert json.loads(user_text("Hi there")) == {"customer_message": "Hi there"}
    long = json.loads(user_text("x" * (MAX_MESSAGE_CHARS + 50)))
    assert len(long["customer_message"]) == MAX_MESSAGE_CHARS


def test_a_broken_reply_is_handed_off_with_exactly_one_model_call(faq):
    provider = FakeProvider(ScriptedModel({"Where is it?": '{"answer": "Yes'}))
    h = handle(provider, faq, "Where is it?")
    assert h.decision.action == "handoff" and h.decision.reason == "unparsable_answer"
    assert not h.parsed and h.problems and len(provider.calls) == 1


def test_a_provider_failure_that_is_not_a_stop_is_handed_off(faq):
    def fail(system, user, kind):
        raise ProviderError("no valid reply")

    h = handle(FakeProvider(fail), faq, "Where is it?")
    assert h.decision.reason == "llm_unavailable" and h.error == "no valid reply"


def test_a_provider_stop_propagates(faq):
    def down(system, user, kind):
        raise ProviderDown("login expired")

    with pytest.raises(ProviderDown):
        handle(FakeProvider(down), faq, "Where is it?")


def test_the_call_carries_the_kind_and_the_item_and_no_ids_of_ours(faq):
    provider = FakeProvider(ScriptedModel({"Where is it?": reply()}))
    handle(provider, faq, "Where is it?", item="M42")
    kind, item, system, user = provider.calls[0]
    assert (kind, item) == ("answer", "M42")
    assert json.loads(user) == {"customer_message": "Where is it?"}


def test_a_key_written_twice_does_not_parse_and_is_handed_off():
    from handoff_bot.faq import load_faq
    from handoff_bot.rules import decide

    text = reply(confidence=0.1)[:-1] + ', "confidence": 0.99}'
    assert json.loads(text)["confidence"] == 0.99  # plain json.loads would keep the last value
    answer, problems = parse_answer(text)
    assert answer is None and problems == ["reply names the key 'confidence' twice"]
    d = decide("How long does delivery take?", answer, load_faq().ids)
    assert d.action == "handoff" and d.reason == "unparsable_answer"


@pytest.mark.parametrize(
    "error",
    [RuntimeError("provider bug"), KeyError("x"), ValueError("bad")],
    ids=["runtime", "key", "value"],
)
def test_any_other_exception_of_the_provider_is_a_handoff_not_a_dropped_message(faq, error):
    def broken(system, user, kind):
        raise error

    handled = handle(FakeProvider(broken), faq, "How long does delivery take?")
    assert handled.decision.action == "handoff" and handled.decision.reason == "llm_unavailable"
    assert handled.problems == [f"call failed: {type(error).__name__}"] and not handled.parsed
