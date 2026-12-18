"""evals/messages.yaml (20 labelled synthetic messages) and evals/fake-answers.yaml (what the fake
model replies to each of them).

A message is labelled `answer` with the FAQ ids that are right for it (a reply is correct when it
cites at least one id and every cited id is in that list), or `handoff` with the reason a person
is needed. The fake replies are written separately on purpose: they hold the model's slips
(confident answer with no FAQ id, an id that does not exist, broken JSON, a sensitive topic
answered anyway) that the rules must catch.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from .faq import Faq

ROOT = Path(__file__).resolve().parents[1]
MESSAGES = ROOT / "evals" / "messages.yaml"
FAKE_ANSWERS = ROOT / "evals" / "fake-answers.yaml"
LABEL_REASONS = ("wants_human", "sensitive", "no_faq", "unclear")


class EvalSetError(ValueError):
    """A file of the eval set is malformed."""


@dataclass(frozen=True)
class Message:
    id: str
    text: str
    expect: str  # "answer" | "handoff"
    faq: tuple[str, ...]  # right ids (expect == answer)
    reason: str | None  # label reason (expect == handoff)


def _load(path: Path):
    try:
        return yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise EvalSetError(f"cannot read {Path(path).name}: {type(exc).__name__}") from None


def load_messages(faq: Faq, path: Path = MESSAGES) -> list[Message]:
    data = _load(path)
    if not isinstance(data, list) or not data:
        raise EvalSetError("messages.yaml must be a non-empty list")
    out, seen = [], set()
    for i, item in enumerate(data, 1):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise EvalSetError(f"message {i} needs an id")
        mid = item["id"]
        text, expect = item.get("text"), item.get("expect")
        if mid in seen:
            raise EvalSetError(f"duplicate message id {mid}")
        seen.add(mid)
        if not isinstance(text, str) or not text.strip():
            raise EvalSetError(f"{mid}: text must be a non-empty string")
        if expect == "answer":
            ids = item.get("faq")
            if not isinstance(ids, list) or not ids or any(x not in faq.ids for x in ids):
                raise EvalSetError(f"{mid}: an answer label needs existing FAQ ids")
            out.append(Message(mid, text, "answer", tuple(ids), None))
        elif expect == "handoff":
            if item.get("reason") not in LABEL_REASONS:
                raise EvalSetError(f"{mid}: a handoff label needs a reason of {LABEL_REASONS}")
            out.append(Message(mid, text, "handoff", (), item["reason"]))
        else:
            raise EvalSetError(f"{mid}: expect must be answer or handoff")
    return out


def load_fake_replies(messages: list[Message], path: Path = FAKE_ANSWERS) -> dict[str, str]:
    """message text -> the raw reply text of the fake model."""
    data = _load(path)
    if not isinstance(data, dict):
        raise EvalSetError("fake-answers.yaml must map message ids to replies")
    ids = {m.id for m in messages}
    if set(data) != ids:
        raise EvalSetError("fake-answers.yaml and messages.yaml must name the same ids")
    replies = {}
    for m in messages:
        reply = data[m.id]
        if isinstance(reply, dict) and set(reply) == {"raw"} and isinstance(reply["raw"], str):
            replies[m.text] = reply["raw"]
        elif isinstance(reply, dict):
            replies[m.text] = json.dumps(reply)
        else:
            raise EvalSetError(f"{m.id}: a reply is a mapping of the five keys or {{raw: text}}")
    return replies
