"""The handoff decision, made by code: the model's text is sent only when no rule fires.

One table (`TABLE`) holds every threshold and word list. `decide` checks, in the order of
`ORDER`, every rule and returns all that fired (`fired`) with the first one as the reason. The
model's own handoff flag is only one input among them: a confident answer that cites no FAQ
entry, cites one that does not exist, or does not parse is handed off whatever the flag says.
Broken output is never repaired: it goes to a person.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .answer_schema import ModelAnswer

TABLE = {
    "min_confidence": 0.7,
    # regular expressions, each matched as a whole word (any case, any spacing): a stem with the
    # suffixes it takes, so that "suing", "lawyers", "scammed" or "hacker" are caught too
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
        # a verb of contact and a person ("put" is not one: "put someone else's name on it")
        r"\b(?:talk|speak|chat|connect|transfer|through)\b.{0,30}"
        r"\b(?:human|person|operator|agent|manager)\b",
        # talking to "someone" is a request; chatting with someone about a topic is not
        r"\b(?:talk|speak) (?:to|with) (?:someone|somebody)\b",
        r"\b(?:want|need|get|give me)\b.{0,12}"
        r"\b(?:human|person|operator|agent|someone real|somebody real)\b",
        r"\b(?:real|live|actual) (?:person|human|agent|operator)\b",
        r"\b(?:human|person|operator|agent)\b,? (?:please|now)\b",
        # the whole message is the request: "Human!", "operator", "a person?"
        r"^\W*(?:an? |the )?(?:human|person|operator|agent)\W*$",
    ),
}
# every reason a handoff can carry, in the order the rules are checked (the first fired wins)
ORDER = (
    "wants_human",
    "sensitive_topic",
    "llm_unavailable",
    "unparsable_answer",
    "model_handoff",
    "no_faq_id",
    "unknown_faq_id",
    "low_confidence",
)
# the model's own reasons that name a rule of their own; the others are `model_handoff`
MODEL_REASON_RULE = {"wants_human": "wants_human", "sensitive_topic": "sensitive_topic"}

_SENSITIVE = tuple(re.compile(rf"\b(?:{w})\b") for w in TABLE["sensitive_keywords"])
_HUMAN = tuple(re.compile(p) for p in TABLE["human_patterns"])


def says_human(message: str) -> bool:
    text = " ".join(message.casefold().split())
    return any(p.search(text) for p in _HUMAN)


def is_sensitive(message: str) -> bool:
    text = " ".join(message.casefold().split())
    return any(p.search(text) for p in _SENSITIVE)


@dataclass(frozen=True)
class Decision:
    action: str  # "answer" | "handoff"
    reason: str | None  # the first rule that fired; None when the answer is sent
    fired: tuple[str, ...]
    text: str | None  # the model's answer text, only when action == "answer"
    cited: tuple[str, ...]


def decide(
    message: str,
    answer: ModelAnswer | None,
    known_ids: frozenset[str],
    unavailable: bool = False,
) -> Decision:
    """`answer` None = the reply did not parse; `unavailable` = the provider gave no reply."""
    fired: set[str] = set()
    if says_human(message):
        fired.add("wants_human")
    if is_sensitive(message):
        fired.add("sensitive_topic")
    cited: tuple[str, ...] = ()
    if unavailable:
        fired.add("llm_unavailable")
    elif answer is None:
        fired.add("unparsable_answer")
    else:
        cited = tuple(answer.faq_ids)
        if answer.handoff:
            fired.add(MODEL_REASON_RULE.get(answer.handoff_reason or "", "model_handoff"))
        if not cited:
            fired.add("no_faq_id")
        elif any(i not in known_ids for i in cited):
            fired.add("unknown_faq_id")
        if answer.confidence < TABLE["min_confidence"]:
            fired.add("low_confidence")
    ordered = tuple(r for r in ORDER if r in fired)
    if ordered:
        return Decision("handoff", ordered[0], ordered, None, cited)
    assert answer is not None
    return Decision("answer", None, (), answer.answer, cited)
