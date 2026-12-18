from __future__ import annotations

import json
import threading

import pytest

from handoff_bot.providers import HARD_CAP, BudgetExceeded, CallBudget, RetryLimitReached


def test_the_hard_cap_is_twenty_five_and_a_larger_cap_is_refused(tmp_path):
    assert HARD_CAP == 25
    with pytest.raises(ValueError):
        CallBudget(tmp_path / "c.jsonl", 26)


def test_the_counter_refuses_call_n_plus_one_and_writes_one_line_per_start(tmp_path):
    b = CallBudget(tmp_path / "c.jsonl", 2, now=lambda: "2026-12-18T00:00:00+00:00")
    assert b.spend("answer", "m", "M01") == 1
    assert b.spend("retry:answer", "m", "M01") == 2
    with pytest.raises(BudgetExceeded):
        b.spend("answer", "m", "M02")
    lines = [json.loads(x) for x in (tmp_path / "c.jsonl").read_text().splitlines()]
    assert [x["kind"] for x in lines] == ["answer", "retry:answer"]
    assert set(lines[0]) == {"n", "kind", "model", "item", "ts"}


def test_the_retry_limit_counts_retries_of_any_kind_under_the_lock(tmp_path):
    b = CallBudget(tmp_path / "c.jsonl", 25, max_retries=2)
    b.spend("answer", "m", "M01")
    b.spend("retry:answer", "m", "M01")
    b.spend("answer", "m", "M02")
    b.spend("retry:answer", "m", "M02")
    with pytest.raises(RetryLimitReached):
        b.spend("retry:answer", "m", "M03")
    b.spend("answer", "m", "M03")  # first calls go on
    assert b.used() == 5


def test_two_writers_never_take_the_same_last_slot(tmp_path):
    path = tmp_path / "c.jsonl"
    CallBudget(path, 2).spend("answer", "m", "M01")
    wait = threading.Event()
    results = []

    def take():
        b = CallBudget(path, 2, pause=lambda: wait.wait(0.05))  # widen the race window
        try:
            results.append(b.spend("answer", "m", "M02"))
        except BudgetExceeded:
            results.append("refused")

    threads = [threading.Thread(target=take) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(map(str, results)) == ["2", "refused", "refused", "refused"]
    assert len(path.read_text().splitlines()) == 2


def test_two_writers_never_take_the_last_retry_slot(tmp_path):
    path = tmp_path / "c.jsonl"
    wait = threading.Event()
    results = []

    def take():
        b = CallBudget(path, 25, max_retries=1, pause=lambda: wait.wait(0.05))
        try:
            results.append(b.spend("retry:answer", "m", "M02"))
        except RetryLimitReached:
            results.append("refused")

    threads = [threading.Thread(target=take) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(map(str, results)) == ["1", "refused", "refused", "refused"]


def test_a_retry_over_the_limit_is_a_retry_refusal_even_when_the_cap_is_reached_too(tmp_path):
    # 20 calls + 5 retries = 25: the retry of the last message meets the limit and the cap at once;
    # it must hand that message to a person, not stop the batch
    b = CallBudget(tmp_path / "c.jsonl", 2, max_retries=0)
    b.spend("answer", "m", "M01")
    b.spend("answer", "m", "M02")
    with pytest.raises(RetryLimitReached):
        b.spend("retry:answer", "m", "M02")
    with pytest.raises(BudgetExceeded):
        b.spend("answer", "m", "M03")
