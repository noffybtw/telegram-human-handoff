"""LLM providers: fake (default, offline) and claude-cli (live, counted against the cap)."""

from .base import (
    OTHER_AUTH,
    BudgetExceeded,
    Completion,
    Provider,
    ProviderDown,
    ProviderError,
    RetryLimitReached,
    StopRun,
    append_row,
    read_rows,
    scrub,
    write_json,
)
from .budget import HARD_CAP, CallBudget
from .claude_cli import DEFAULT_MODEL, ClaudeCliProvider
from .fake import FakeProvider, ScriptedModel, UnscriptedCall

__all__ = [
    "DEFAULT_MODEL",
    "HARD_CAP",
    "OTHER_AUTH",
    "BudgetExceeded",
    "CallBudget",
    "ClaudeCliProvider",
    "Completion",
    "FakeProvider",
    "Provider",
    "ProviderDown",
    "ProviderError",
    "RetryLimitReached",
    "ScriptedModel",
    "StopRun",
    "UnscriptedCall",
    "append_row",
    "read_rows",
    "scrub",
    "write_json",
]
