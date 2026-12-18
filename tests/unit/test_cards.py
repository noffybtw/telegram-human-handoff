from __future__ import annotations

import pytest

from handoff_bot import cards


@pytest.mark.parametrize(
    "data, expected",
    [
        ("h:take:12", ("take", 12)),
        ("h:close:1", ("close", 1)),
        ("h:take:0", None),
        ("h:take:012", None),
        ("h:take:-3", None),
        ("h:take:" + "7" * 10, None),
        ("h:open:3", None),
        ("h:take:3 ", None),
        ("take:3", None),
        ("", None),
        (None, None),
    ],
)
def test_button_data_is_parsed_strictly(data, expected):
    assert cards.parse_callback(data) == expected


def test_data_built_for_a_button_parses_back():
    assert cards.parse_callback(cards.callback_data("take", 7)) == ("take", 7)
    assert len(cards.callback_data("close", 99999999).encode()) <= 64


def test_an_open_card_has_take_and_close_a_taken_one_only_close():
    open_kb = cards.keyboard(5).model_dump(exclude_none=True)["inline_keyboard"]
    assert [(b["text"], b["callback_data"]) for b in open_kb[0]] == [
        ("Take", "h:take:5"),
        ("Close", "h:close:5"),
    ]
    taken = cards.keyboard(5, taken=True).model_dump(exclude_none=True)["inline_keyboard"]
    assert [b["text"] for b in taken[0]] == ["Close"]
    assert cards.empty_keyboard().inline_keyboard == []


def test_the_card_names_the_case_the_reason_and_the_first_message_only():
    text = cards.card_text(3, "no_faq_id", "Where is my refund?")
    assert text.startswith("Case 3: needs a person")
    assert "no_faq_id" in text and "Where is my refund?" in text
    assert "chat" not in text.lower().replace("this case", "")


def test_a_long_first_message_is_cut_on_the_card():
    text = cards.card_text(1, "low_confidence", "x" * 800)
    assert "x" * cards.CARD_TEXT_CHARS in text and "x" * (cards.CARD_TEXT_CHARS + 1) not in text
    assert "[cut]" in text


def test_every_reason_the_rules_can_give_has_a_card_text():
    from handoff_bot.rules import ORDER

    assert set(ORDER) <= set(cards.REASON_TEXT)


def test_a_thread_line_is_never_cut_and_each_part_fits_one_telegram_message():
    assert cards.thread_lines(3, "short") == ["Case 3: short"]
    text = "x" * (cards.TELEGRAM_LIMIT - len("Case 3: "))
    assert cards.thread_lines(3, text) == ["Case 3: " + text]  # exactly the limit: one line
    lines = cards.thread_lines(3, text + "y")
    assert [line[: len("Case 3 (1/2): ")] for line in lines] == ["Case 3 (1/2): ", "Case 3 (2/2): "]
    assert "".join(line[len("Case 3 (1/2): ") :] for line in lines) == text + "y"


def test_the_split_counts_utf16_units_as_telegram_does():
    text = "\U0001f600" * 3000  # two UTF-16 code units each: 6000 units
    lines = cards.thread_lines(12, text)
    assert len(lines) == 2
    for line in lines:
        assert len(line.encode("utf-16-le")) // 2 <= cards.TELEGRAM_LIMIT
    assert "".join(line.split(": ", 1)[1] for line in lines) == text
