from __future__ import annotations

import itertools
import threading

import pytest

from handoff_bot.states import (
    BOT,
    HUMAN,
    LEGAL,
    STATES,
    WAITING,
    IllegalTransition,
    Store,
    check_transition,
)

CHAT = 4101


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "s.db", now=lambda: "2027-01-04T09:00:00+00:00")


# written out as plain strings, so a change of the table in states.py shows up here
EXPECTED_LEGAL = {("bot", "waiting"), ("waiting", "human"), ("human", "bot"), ("waiting", "bot")}


def test_the_legal_moves_are_exactly_four():
    assert {(BOT, WAITING), (WAITING, HUMAN), (HUMAN, BOT), (WAITING, BOT)} == LEGAL
    assert set(LEGAL) == EXPECTED_LEGAL


@pytest.mark.parametrize("old, new", list(itertools.product(STATES, STATES)))
def test_every_pair_of_states_is_legal_or_raises(old, new):
    if (old, new) in EXPECTED_LEGAL:
        check_transition(old, new)
    else:
        with pytest.raises(IllegalTransition):
            check_transition(old, new)


def test_a_new_chat_is_in_bot_state_and_a_case_walks_bot_waiting_human_bot(store):
    assert store.state(CHAT) == BOT
    case = store.open_case(CHAT, "no_faq_id")
    assert store.state(CHAT) == WAITING and case.status == "open" and case.reason == "no_faq_id"
    won = store.take(case.id, 7001)
    assert won.won and store.state(CHAT) == HUMAN and won.case.operator_id == 7001
    closed = store.close_case(case.id, 7001)
    assert closed.ok and store.state(CHAT) == BOT and closed.case.status == "closed"
    assert store.current_case(CHAT) is None


def test_a_case_opened_in_waiting_or_human_state_is_an_illegal_move(store):
    case = store.open_case(CHAT, "no_faq_id")
    with pytest.raises(IllegalTransition):
        store.open_case(CHAT, "wants_human")
    store.take(case.id, 7001)
    with pytest.raises(IllegalTransition):
        store.open_case(CHAT, "wants_human")
    assert len(store.cases()) == 1  # the refused move left nothing behind


def test_an_open_case_can_be_closed_by_any_operator_a_taken_one_only_by_its_operator(store):
    a = store.open_case(CHAT, "x")
    assert store.close_case(a.id, 7002).ok and store.state(CHAT) == BOT
    b = store.open_case(CHAT, "x")
    store.take(b.id, 7001)
    refused = store.close_case(b.id, 7002)
    assert not refused.ok and refused.why == "not_yours" and store.state(CHAT) == HUMAN
    assert store.close_case(b.id, 7001).ok
    assert store.close_case(b.id, 7001).why == "already_closed"


def test_take_loses_on_a_taken_closed_or_unknown_case(store):
    case = store.open_case(CHAT, "x")
    assert store.take(case.id, 7001).won
    again = store.take(case.id, 7002)
    assert not again.won and again.why == "already_taken" and again.case.operator_id == 7001
    store.close_case(case.id, 7001)
    assert store.take(case.id, 7002).why == "closed"
    assert store.take(999, 7002).why == "missing"


def test_two_operators_pressing_take_at_once_one_wins(tmp_path):
    path = tmp_path / "race.db"
    case = Store(path).open_case(CHAT, "x")
    barrier = threading.Barrier(2)
    results = {}

    def press(operator):
        mine = Store(path)  # its own connection, like a second process
        barrier.wait()
        results[operator] = mine.take(case.id, operator)

    threads = [threading.Thread(target=press, args=(op,)) for op in (7001, 7002)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    winners = [op for op, r in results.items() if r.won]
    assert len(winners) == 1
    loser = ({7001, 7002} - set(winners)).pop()
    assert results[loser].why == "already_taken"
    final = Store(path).case(case.id)
    assert final.operator_id == winners[0] and final.status == "taken"


def test_the_state_survives_a_new_store_on_the_same_file(tmp_path):
    path = tmp_path / "again.db"
    case = Store(path).open_case(CHAT, "x")
    assert Store(path).state(CHAT) == WAITING
    assert Store(path).current_case(CHAT).id == case.id


def test_thread_messages_map_to_their_case(store):
    case = store.open_case(CHAT, "x")
    store.set_card(case.id, 11)
    store.add_thread(case.id, 12)
    assert store.case_for_message(11).id == case.id and store.case_for_message(12).id == case.id
    assert store.case_for_message(13) is None
    assert store.case(case.id).card_message_id == 11
