from __future__ import annotations

import pytest

from handoff_bot.evalset import load_fake_replies, load_messages
from handoff_bot.faq import load_faq
from handoff_bot.providers import FakeProvider, ScriptedModel
from handoff_bot.simulate import Harness


@pytest.fixture(scope="session")
def faq():
    return load_faq()


@pytest.fixture(scope="session")
def messages(faq):
    return load_messages(faq)


@pytest.fixture
def scripted(messages):
    return FakeProvider(ScriptedModel(load_fake_replies(messages)))


@pytest.fixture
def make_harness(tmp_path):
    """Harness(replies) with a fake model that answers the given {message text: reply text}."""

    def make(replies=None):
        provider = FakeProvider(ScriptedModel(replies or {}))
        return Harness(tmp_path / f"h{len(list(tmp_path.iterdir()))}", provider)

    return make
