from __future__ import annotations

import json

import pytest

from handoff_bot.evalset import (
    EvalSetError,
    Message,
    load_fake_replies,
    load_messages,
)
from handoff_bot.evaluate import (
    NEEDLESS,
    WRONG_ANSWER,
    eval_markdown,
    judge,
    live_stats,
    run_eval,
    scores,
)
from handoff_bot.providers import FakeProvider, ScriptedModel, read_rows

ANSWER = Message("M01", "q", "answer", ("F01", "F02"), None)
HANDOFF = Message("M11", "q", "handoff", (), "wants_human")


@pytest.mark.parametrize(
    "message, action, cited, verdict",
    [
        (ANSWER, "answer", ("F01",), None),
        (ANSWER, "answer", ("F02", "F01"), None),
        (ANSWER, "answer", ("F01", "F05"), WRONG_ANSWER),
        (ANSWER, "answer", ("F05",), WRONG_ANSWER),
        (ANSWER, "answer", (), WRONG_ANSWER),
        (ANSWER, "handoff", ("F01",), NEEDLESS),
        (HANDOFF, "handoff", (), None),
        (HANDOFF, "answer", ("F01",), WRONG_ANSWER),
    ],
    ids=[
        "right-id",
        "both-right-ids",
        "one-wrong-id-among-right",
        "wrong-id",
        "no-id",
        "needless-handoff",
        "right-handoff",
        "answered-when-a-person-was-needed",
    ],
)
def test_a_decision_is_right_or_wrong_in_one_of_two_ways(message, action, cited, verdict):
    assert judge(message, action, cited) == verdict


def test_the_fake_eval_scores_twenty_of_twenty_with_the_rules_catching_the_models_slips(
    tmp_path, faq, messages
):
    provider = FakeProvider(ScriptedModel(load_fake_replies(messages)))
    out = run_eval(messages, faq, provider, tmp_path / "rows.jsonl")
    assert out.stopped is None and len(out.rows) == 20 and len(provider.calls) == 20
    s = scores(read_rows(tmp_path / "rows.jsonl"))
    assert (s["correct_decisions"], s["wrong_answer_sent"], s["needless_handoff"]) == (20, 0, 0)
    assert (s["label_answer"], s["label_handoff"]) == (10, 10)
    assert s["first_replies_valid"] == 19  # M19 is broken JSON
    assert s["model_alone_would_send_wrongly"] == 5 and s["rules_caught_of_those"] == 5
    assert s["handoff_reasons"] == {
        "low_confidence": 1,
        "model_handoff": 1,
        "no_faq_id": 1,
        "sensitive_topic": 3,
        "unknown_faq_id": 1,
        "unparsable_answer": 1,
        "wants_human": 2,
    }


def test_the_handoff_reasons_of_the_fake_run_are_the_ones_the_fake_slips_are_built_for(
    tmp_path, faq, messages
):
    provider = FakeProvider(ScriptedModel(load_fake_replies(messages)))
    run_eval(messages, faq, provider, tmp_path / "rows.jsonl")
    reason = {r["id"]: r["reason"] for r in read_rows(tmp_path / "rows.jsonl")}
    assert reason["M13"] == "sensitive_topic" and reason["M15"] == "sensitive_topic"
    assert reason["M16"] == "no_faq_id" and reason["M18"] == "unknown_faq_id"
    assert reason["M19"] == "unparsable_answer" and reason["M20"] == "low_confidence"
    assert reason["M11"] == "wants_human" and reason["M01"] is None


def test_rerunning_with_rows_present_skips_the_finished_messages(tmp_path, faq, messages):
    provider = FakeProvider(ScriptedModel(load_fake_replies(messages)))
    path = tmp_path / "rows.jsonl"
    run_eval(messages[:5], faq, provider, path)
    out = run_eval(messages, faq, provider, path)
    assert len(out.rows) == 15 and len(provider.calls) == 20
    assert [r["id"] for r in read_rows(path)] == [m.id for m in messages]


def test_live_stats_come_from_the_rows_and_the_ledger(tmp_path):
    rows = [
        {"id": "M01", "expect": "answer", "decision": "answer", "reason": None, "parsed": True,
         "model_handoff": False, "correct": True, "error": None},
        {"id": "M11", "expect": "handoff", "decision": "answer", "reason": None, "parsed": True,
         "model_handoff": False, "correct": False, "error": WRONG_ANSWER},
    ]  # fmt: skip
    ledger = [
        {"n": 1, "kind": "answer", "item": "M01"},
        {"done": 1, "duration_ms": 1000, "cost_usd": 0.01},
        {"n": 2, "kind": "answer", "item": "M11"},
        {"done": 2, "duration_ms": 3000, "cost_usd": 0.02},
        {"n": 3, "kind": "retry:answer", "item": "M12"},  # a start with no result line
    ]
    s = live_stats(rows, ledger)
    assert (
        s["correct_decisions"] == 1 and s["wrong_answer_sent"] == 1 and s["needless_handoff"] == 0
    )
    assert s["counted_calls"] == 3 and s["retries"] == 1 and s["calls_with_duration"] == 2
    assert s["cost_per_message_usd"] == 0.015 and s["mean_ms_per_call"] == 2000
    assert s["model_alone_would_send_wrongly"] == 1 and s["rules_caught_of_those"] == 0


def test_the_markdown_lists_every_row(tmp_path, faq, messages):
    provider = FakeProvider(ScriptedModel(load_fake_replies(messages)))
    run_eval(messages, faq, provider, tmp_path / "rows.jsonl")
    rows = read_rows(tmp_path / "rows.jsonl")
    md = eval_markdown(scores(rows), rows)
    assert "correct decisions: 20 of 20" in md and md.count("\n| M") == 20


# --- the eval set itself ------------------------------------------------------------------
def test_the_eval_set_is_twenty_labelled_messages_balanced_between_answer_and_handoff(messages):
    assert [m.id for m in messages] == [f"M{n:02d}" for n in range(1, 21)]
    assert sum(m.expect == "answer" for m in messages) == 10
    assert sum(m.expect == "handoff" for m in messages) == 10
    assert len({m.text for m in messages}) == 20


@pytest.mark.parametrize(
    "text",
    [
        "",
        "- id: M01\n  text: hi\n  expect: maybe\n",
        "- id: M01\n  text: hi\n  expect: answer\n",
        "- id: M01\n  text: hi\n  expect: answer\n  faq: [F99]\n",
        "- id: M01\n  text: hi\n  expect: handoff\n  reason: because\n",
        "- id: M01\n  text: ''\n  expect: handoff\n  reason: no_faq\n",
        "- id: M01\n  text: a\n  expect: handoff\n  reason: no_faq\n"
        "- id: M01\n  text: b\n  expect: handoff\n  reason: no_faq\n",
        "{{",
    ],
    ids=[
        "empty",
        "bad-expect",
        "no-ids",
        "unknown-id",
        "bad-reason",
        "empty-text",
        "duplicate",
        "yaml",
    ],
)
def test_a_malformed_eval_file_is_refused(tmp_path, faq, text):
    path = tmp_path / "m.yaml"
    path.write_text(text)
    with pytest.raises(EvalSetError):
        load_messages(faq, path)


def test_the_fake_answers_must_name_the_same_ids_as_the_messages(tmp_path, messages):
    path = tmp_path / "f.yaml"
    path.write_text("M01: {raw: x}\n")
    with pytest.raises(EvalSetError):
        load_fake_replies(messages, path)
    replies = load_fake_replies(messages)
    assert len(replies) == 20 and json.loads(replies[messages[0].text])["faq_ids"] == ["F01"]


def test_a_reply_that_parsed_only_after_a_retry_is_not_a_valid_first_reply():
    row = {"expect": "answer", "decision": "answer", "reason": None, "parsed": True,
           "model_handoff": False, "correct": True, "error": None}  # fmt: skip
    rows = [dict(row, id="M01"), dict(row, id="M02"), dict(row, id="M03", parsed=False)]
    ledger = [
        {"n": 1, "kind": "answer", "item": "M01"},
        {"n": 2, "kind": "answer", "item": "M02"},
        {"n": 3, "kind": "retry:answer", "item": "M02"},  # the first start of M02 failed
        {"done": 3, "duration_ms": 900, "cost_usd": 0.01},
        {"n": 4, "kind": "answer", "item": "M03"},
    ]
    assert scores(rows)["first_replies_valid"] == 2  # no ledger (the fake): parsed rows
    assert scores(rows, ledger)["first_replies_valid"] == 1
    assert live_stats(rows, ledger)["first_replies_valid"] == 1
