from __future__ import annotations

import pytest

from handoff_bot.faq import FaqError, parse_faq


def test_the_faq_has_fifteen_entries_with_ids_f01_to_f15(faq):
    assert [e.id for e in faq.entries] == [f"F{n:02d}" for n in range(1, 16)]
    assert faq.get("F03").question.startswith("Which countries")
    assert faq.get("F99") is None


def test_the_faq_has_no_entry_about_returns_or_refunds(faq):
    # bad sample 1 depends on this: a refund answer has nothing to be grounded in
    for e in faq.entries:
        words = (e.question + " " + e.answer).lower()
        assert "refund" not in words and "return" not in words and "money back" not in words


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not: a list",
        "- id: F01\n  question: q\n",
        "- id: F01\n  question: q\n  answer: a\n  extra: x\n",
        "- id: X1\n  question: q\n  answer: a\n",
        "- id: F01\n  question: q\n  answer: a\n- id: F01\n  question: q2\n  answer: a2\n",
        "- id: F01\n  question: ''\n  answer: a\n",
        "- id: [F01\n",
    ],
    ids=[
        "empty",
        "not-a-list",
        "missing-key",
        "extra-key",
        "bad-id",
        "duplicate-id",
        "empty-field",
        "bad-yaml",
    ],
)
def test_a_malformed_faq_is_refused(text):
    with pytest.raises(FaqError):
        parse_faq(text)
