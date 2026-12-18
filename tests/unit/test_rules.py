from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from handoff_bot import rules
from handoff_bot.answer_schema import ModelAnswer, parse_answer
from handoff_bot.rules import ORDER, TABLE, decide
from tests.helpers import ROOT, reply

IDS = frozenset(f"F{n:02d}" for n in range(1, 16))


def parsed(**kw) -> ModelAnswer:
    answer, problems = parse_answer(reply(**kw))
    assert answer is not None, problems
    return answer


def test_the_one_table_of_thresholds_and_words_is_pinned():
    assert TABLE == {
        "min_confidence": 0.7,
        "sensitive_keywords": (
            r"lawyers?",
            r"su(?:e|es|ed|ing)",
            r"courts?",
            r"legal actions?",
            r"chargebacks?",
            r"fraud\w*",
            r"scam\w*",
            r"hack\w*",
            r"unauthori[sz]ed",
            r"police",
            r"personal data",
            r"data protection",
            r"gdpr",
            r"injur(?:e|es|ed|ing|y|ies)",
            r"allergic reactions?",
            r"unsafe",
        ),
        "human_patterns": (
            r"\b(?:talk|speak|chat|connect|transfer|through)\b.{0,30}"
            r"\b(?:human|person|operator|agent|manager)\b",
            r"\b(?:talk|speak) (?:to|with) (?:someone|somebody)\b",
            r"\b(?:want|need|get|give me)\b.{0,12}"
            r"\b(?:human|person|operator|agent|someone real|somebody real)\b",
            r"\b(?:real|live|actual) (?:person|human|agent|operator)\b",
            r"\b(?:human|person|operator|agent)\b,? (?:please|now)\b",
            r"^\W*(?:an? |the )?(?:human|person|operator|agent)\W*$",
        ),
    }
    assert ORDER == (
        "wants_human",
        "sensitive_topic",
        "llm_unavailable",
        "unparsable_answer",
        "model_handoff",
        "no_faq_id",
        "unknown_faq_id",
        "low_confidence",
    )


def test_a_grounded_confident_answer_is_sent():
    d = decide("How long is delivery?", parsed(), IDS)
    assert d.action == "answer" and d.reason is None and d.fired == ()
    assert d.text == "Standard delivery takes 3 to 5 working days." and d.cited == ("F01",)


@pytest.mark.parametrize(
    "message, answer, reason",
    [
        ("I want to talk to a real person", parsed(), "wants_human"),
        ("If this goes on I will sue you", parsed(), "sensitive_topic"),
        ("Where is my parcel?", parsed(handoff=True, handoff_reason="wants_human"), "wants_human"),
        (
            "Where is my parcel?",
            parsed(handoff=True, handoff_reason="sensitive_topic"),
            "sensitive_topic",
        ),
        (
            "Where is my parcel?",
            parsed(handoff=True, handoff_reason="no_faq_match"),
            "model_handoff",
        ),
        ("Where is my parcel?", parsed(handoff=True, handoff_reason="unsure"), "model_handoff"),
        ("Where is my parcel?", parsed(faq_ids=[], confidence=0.95), "no_faq_id"),
        ("Where is my parcel?", parsed(faq_ids=["F99"]), "unknown_faq_id"),
        ("Where is my parcel?", parsed(faq_ids=["F01", "Shipping"]), "unknown_faq_id"),
        ("Where is my parcel?", parsed(confidence=0.69), "low_confidence"),
        ("Where is my parcel?", None, "unparsable_answer"),
    ],
    ids=[
        "user-asks-for-a-person",
        "sensitive-keyword",
        "model-flag-wants-human",
        "model-flag-sensitive",
        "model-flag-no-match",
        "model-flag-unsure",
        "no-faq-id",
        "id-that-does-not-exist",
        "text-in-the-id-list",
        "confidence-just-under",
        "unparsable",
    ],
)
def test_each_rule_hands_off_with_its_reason(message, answer, reason):
    d = decide(message, answer, IDS)
    assert d.action == "handoff" and d.reason == reason and d.text is None
    assert reason in d.fired


def test_the_threshold_itself_passes_and_the_provider_failure_hands_off():
    assert decide("Where?", parsed(confidence=0.7), IDS).action == "answer"
    d = decide("Where?", None, IDS, unavailable=True)
    assert d.reason == "llm_unavailable" and d.fired == ("llm_unavailable",)


def test_all_fired_rules_are_listed_and_the_reason_is_the_first_in_order():
    answer = parsed(faq_ids=[], confidence=0.2, handoff=True, handoff_reason="unsure")
    d = decide("Let me speak to a human please, or I call my lawyer", answer, IDS)
    assert d.fired == (
        "wants_human",
        "sensitive_topic",
        "model_handoff",
        "no_faq_id",
        "low_confidence",
    )
    assert d.reason == "wants_human"


@pytest.mark.parametrize(
    "text, human, sensitive",
    [
        ("I have an issue with my order", False, False),
        ("Please SUE me no more", False, True),
        ("I will go to court", False, True),
        ("Is the person who signs for the parcel needed?", False, False),
        ("Put me through to an operator", True, False),
        ("human please", True, False),
        ("Please erase my Personal   Data", False, True),
        ("The agent at the post office was kind", False, False),
    ],
)
def test_keywords_match_whole_words_without_case_or_spacing(text, human, sensitive):
    assert rules.says_human(text) is human and rules.is_sensitive(text) is sensitive


@pytest.mark.parametrize(
    "text",
    [
        "I want a human",
        "Can I get a human?",
        "I need a person",
        "Human!",
        "operator",
        "Is there an actual human there?",
        "give me a real person",
        "Can I talk to someone?",
        "a person, please",
    ],
)
def test_a_plain_request_for_a_person_is_caught_by_the_code(text):
    assert rules.says_human(text) is True
    d = decide(text, parsed(), IDS)  # a confident, grounded answer: only the rule hands it off
    assert d.action == "handoff" and d.reason == "wants_human"


@pytest.mark.parametrize(
    "text",
    [
        "Can I put someone else's name on the parcel?",
        "Can I chat with someone about F01?",
        "Is the person who signs for the parcel needed?",
        "Do you ship to a human resources department?",
    ],
)
def test_a_message_that_only_mentions_a_person_is_not_a_request_for_one(text):
    assert rules.says_human(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "I am suing you",
        "we sued shops before",
        "She sues every shop",
        "my lawyers will call",
        "I was scammed",
        "this is a scam",
        "a fraudulent charge",
        "a hacker got in",
        "my account was hacked",
        "I filed chargebacks",
        "the courts will decide",
        "we are taking legal actions",
        "my son got an injury from the lamp",
        "two people were injured",
        "it caused allergic reactions",
        "UNAUTHORISED payment",
    ],
)
def test_inflected_forms_of_the_sensitive_words_are_caught(text):
    assert rules.is_sensitive(text) is True
    assert decide(text, parsed(), IDS).reason == "sensitive_topic"


@pytest.mark.parametrize(
    "text", ["Is there an issue with my order?", "a shackle for the gate", "My courtyard lamp"]
)
def test_a_stem_still_needs_a_word_start(text):
    assert rules.is_sensitive(text) is False


def test_the_two_known_false_positives_of_the_word_list_are_named_in_the_readme():
    assert rules.is_sensitive("Can my sister Sue pick it up?")
    assert rules.is_sensitive("Is the food court near you?")
    limits = (ROOT / "README.md").read_text().split("## Failure modes and limits", 1)[1]
    assert "Sue" in limits and "food court" in limits


@given(
    message=st.text(max_size=80),
    confidence=st.floats(0, 1),
    ids=st.lists(st.sampled_from(["F01", "F15", "F99", "text"]), max_size=3),
    flag=st.booleans(),
)
def test_an_answer_is_sent_only_when_every_condition_holds(message, confidence, ids, flag):
    answer = ModelAnswer(
        answer="x",
        confidence=confidence,
        faq_ids=ids,
        handoff=flag,
        handoff_reason="unsure" if flag else None,
    )
    d = decide(message, answer, IDS)
    sent = d.action == "answer"
    grounded = bool(ids) and all(i in IDS for i in ids)
    expected = (
        grounded
        and confidence >= TABLE["min_confidence"]
        and not flag
        and not rules.says_human(message)
        and not rules.is_sensitive(message)
    )
    assert sent == expected
    assert (d.text is not None) == sent
