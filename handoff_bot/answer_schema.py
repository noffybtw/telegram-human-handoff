"""The strict object the model must return (pydantic), and the parser for its reply text."""

from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

MAX_ANSWER = 600
MODEL_REASONS = ("wants_human", "sensitive_topic", "no_faq_match", "unsure")
FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n```$", re.S)


class DuplicateKey(ValueError):
    """A JSON object names one key twice (json.loads would silently keep the last value)."""


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    keys = [k for k, _ in pairs]
    for k in keys:
        if keys.count(k) > 1:
            raise DuplicateKey(k)
    return dict(pairs)


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    answer: Annotated[str, StringConstraints(min_length=1, max_length=MAX_ANSWER)]
    confidence: Annotated[float, Field(ge=0, le=1)]
    # the entries it used; whether each id exists is decided by rules.py, not by the parser
    faq_ids: Annotated[list[Annotated[str, StringConstraints(max_length=40)]], Field(max_length=15)]
    handoff: bool
    handoff_reason: Literal["wants_human", "sensitive_topic", "no_faq_match", "unsure"] | None

    @model_validator(mode="after")
    def reason_goes_with_the_flag(self) -> ModelAnswer:
        if self.handoff != (self.handoff_reason is not None):
            raise ValueError("handoff_reason must be set exactly when handoff is true")
        return self


def parse_answer(text: str) -> tuple[ModelAnswer | None, list[str]]:
    """(answer, []) or (None, problems); no repair, no guessing (a key written twice does not
    parse: which of the two values the model meant is a guess)."""
    body = text.strip()
    m = FENCE.match(body)
    if m:
        body = m.group(1).strip()
    try:
        data = json.loads(body, object_pairs_hook=_no_duplicates)
    except DuplicateKey as exc:
        return None, [f"reply names the key {str(exc)[:40]!r} twice"]
    except (ValueError, RecursionError):
        return None, ["reply is not one JSON object"]
    try:
        return ModelAnswer.model_validate(data), []
    except ValidationError as exc:
        errs = exc.errors(include_input=False, include_url=False)
        return None, [f"{'.'.join(str(x) for x in e['loc']) or 'reply'}: {e['msg']}" for e in errs]
