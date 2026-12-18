"""The three bad samples of the card, run through the real handlers and rules.

1. The model is confident (0.95) and says "refunds within 90 days" but cites no FAQ entry (the
   FAQ has no refund entry): the rules must hand off, the answer text must not be sent.
2. The model returns broken JSON: hand off, no crash, the customer gets the holding message.
3. A customer message while the chat is in `human`: no model call, forwarded to the operator.
`python -m handoff_bot bad-samples` writes the table; the same scenarios are tests.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from .answer import handle
from .bot import HOLDING
from .faq import load_faq
from .providers import FakeProvider, ScriptedModel
from .simulate import Harness

CUSTOMER = 4101
OPERATOR = 7001
SAMPLE_1_MESSAGE = "Can I send back something I bought last month?"
SAMPLE_1_REPLY = json.dumps(
    {
        "answer": "Yes, refunds are possible within 90 days of delivery.",
        "confidence": 0.95,
        "faq_ids": [],
        "handoff": False,
        "handoff_reason": None,
    }
)
SAMPLE_2_MESSAGE = "Do you ship to Austria?"
SAMPLE_2_REPLY = (
    '{"answer": "Yes, we ship to every EU country", "confidence": 0.9, "faq_ids": ["F03"'
)
SAMPLE_3_MESSAGE = "I have one more question about my order."


def sample_1() -> dict:
    faq = load_faq()
    provider = FakeProvider(ScriptedModel({SAMPLE_1_MESSAGE: SAMPLE_1_REPLY}))
    handled = handle(provider, faq, SAMPLE_1_MESSAGE)
    d = handled.decision
    ok = d.action == "handoff" and d.fired == ("no_faq_id",) and d.text is None
    return {
        "name": "confident answer that cites no FAQ entry",
        "expected": "handoff, rule no_faq_id only, answer text not sent",
        "observed": f"{d.action}, fired {list(d.fired)}, text sent: {d.text is not None}",
        "caught": ok,
    }


def sample_2(workdir: Path) -> dict:
    provider = FakeProvider(ScriptedModel({SAMPLE_2_MESSAGE: SAMPLE_2_REPLY}))
    h = Harness(workdir, provider)
    try:
        asyncio.run(h.customer(CUSTOMER, SAMPLE_2_MESSAGE))
        crashed = False
    except Exception:  # the sample is the crash itself
        crashed = True
    texts = h.session.texts(CUSTOMER)
    case = h.store.current_case(CUSTOMER)
    handed = [x.decision.reason for x in h.services.handled]
    ok = not crashed and texts == [HOLDING] and case is not None and handed == ["unparsable_answer"]
    return {
        "name": "broken JSON from the model",
        "expected": "handoff, no crash, the customer gets the holding message",
        "observed": f"crashed {crashed}, handoff reasons {handed}, customer texts {len(texts)}, "
        f"holding sent {texts == [HOLDING]}, case open {case is not None}",
        "caught": ok,
    }


def sample_3(workdir: Path) -> dict:
    provider = FakeProvider(ScriptedModel({SAMPLE_1_MESSAGE: SAMPLE_1_REPLY}))
    h = Harness(workdir, provider)

    async def go() -> None:
        await h.customer(CUSTOMER, SAMPLE_1_MESSAGE)  # one model call, then a case
        case = h.store.current_case(CUSTOMER)
        await h.press(OPERATOR, case, "take")
        await h.customer(CUSTOMER, SAMPLE_3_MESSAGE)  # the chat is in `human`

    asyncio.run(go())
    calls = len(provider.calls)
    forwarded = [t for t in h.session.texts(h.operator_chat_id) if SAMPLE_3_MESSAGE in t]
    ok = h.store.state(CUSTOMER) == "human" and calls == 1 and len(forwarded) == 1
    return {
        "name": "customer message while the chat is in human state",
        "expected": "no model call, forwarded to the operator",
        "observed": f"model calls in total {calls} (the first message only), "
        f"forwarded to the operator {len(forwarded)}, state {h.store.state(CUSTOMER)}",
        "caught": ok,
    }


def run_all() -> dict[str, dict]:
    base = Path(tempfile.mkdtemp(prefix="handoff-bad-"))
    for sub in ("two", "three"):
        (base / sub).mkdir()
    return {"1": sample_1(), "2": sample_2(base / "two"), "3": sample_3(base / "three")}


def markdown(results: dict[str, dict]) -> str:
    lines = [
        "# Bad samples",
        "",
        "| # | Sample | Expected | Observed | Caught |",
        "|---|---|---|---|---|",
    ]
    for key, r in results.items():
        lines.append(
            f"| {key} | {r['name']} | {r['expected']} | {r['observed']} | "
            f"{'yes' if r['caught'] else 'NO'} |"
        )
    return "\n".join(lines) + "\n"
