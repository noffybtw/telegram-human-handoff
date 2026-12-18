"""fake provider: a deterministic model in the key structure of a CLI success envelope.

ENVELOPE follows tests/fixtures/captured/claude-cli-success.synthetic.json key by key (a contract
test compares their key paths and types); every value is invented. `ScriptedModel` answers from a
table of customer message -> raw reply text (evals/fake-answers.yaml); a message that is not in the
table raises `UnscriptedCall`, so a test that must make no model call fails loudly when one is made.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping

from .base import Completion, reported_model, total_cost

ENVELOPE = {
    "duration_api_ms": 1,
    "stop_reason": "invented-stop",
    "session_id": "c0ffee00-1a1a-4b2b-8c3c-4d4d5e5e6f6f",
    "total_cost_usd": 0.0,
    "usage": {
        "input_tokens": 1,
        "cache_creation_input_tokens": 1,
        "cache_read_input_tokens": 1,
        "output_tokens": 1,
        "output_tokens_details": {"thinking_tokens": 0},
        "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
        "service_tier": "invented-tier",
        "cache_creation": {"ephemeral_1h_input_tokens": 1, "ephemeral_5m_input_tokens": 0},
        "inference_geo": "invented-geo",
        "iterations": [
            {
                "input_tokens": 1,
                "output_tokens": 1,
                "cache_read_input_tokens": 1,
                "cache_creation_input_tokens": 1,
                "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1},
                "type": "invented-iteration",
            }
        ],
        "speed": "invented-speed",
        "fallback_credit": None,
    },
    "modelUsage": {},
    "permission_denials": [],
    "terminal_reason": "invented-reason",
    "fast_mode_state": "invented-state",
    "fast_mode_disabled_reason": "invented-reason",
    "subagent_stats": {
        "spawned": 0,
        "requested": {"background": 0, "foreground": 0, "unset": 0},
        "started_in_background": 0,
        "max_depth": 0,
        "spawned_by_subagents": 0,
        "completed": 0,
        "failed": 0,
        "killed": {"parent": 0, "user": 0, "system": 0},
        "refused": {"depth_limit": 0, "concurrency_limit": 0, "budget": 0},
        "by_type": {},
    },
    "safety_stops": 0,
    "is_error": False,
    "num_turns": 1,
    "subtype": "success",
    "api_error_status": None,
    "result": "",
    "ttft_ms": 1,
    "type": "result",
    "duration_ms": 1,
    "uuid": "c0ffee00-7a7a-4b8b-8c9c-aaaabbbbcccc",
    "ttft_stream_ms": 1,
    "time_to_request_ms": 1,
    "first_content_frame_ms": 1,
    "queued_turn_count": 0,
    "result_index": 0,
}


def model_usage_entry(model: str, input_tokens: int, output_tokens: int) -> dict:
    return {
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "cacheReadInputTokens": 1,
        "cacheCreationInputTokens": 1,
        "webSearchRequests": 0,
        "costUSD": 0.0,
        "contextWindow": 1,
        "maxOutputTokens": 1,
        "thinkingTokens": 0,
        "cacheCreationEphemeral5mInputTokens": 0,
        "cacheCreationEphemeral1hInputTokens": 1,
        "canonicalModel": model,
        "provider": "invented-provider",
        "costBasis": "invented-basis",
    }


class UnscriptedCall(Exception):
    """The fake model was asked about a message it has no scripted reply for."""


class ScriptedModel:
    """respond(system, user, kind) -> raw reply text for the customer message inside `user`."""

    def __init__(self, replies: Mapping[str, str]):
        self.replies = dict(replies)
        self.seen: list[str] = []

    def __call__(self, system: str, user: str, kind: str) -> str:
        message = json.loads(user)["customer_message"]
        self.seen.append(message)
        if message not in self.replies:
            raise UnscriptedCall(f"no scripted reply for a message of {len(message)} characters")
        return self.replies[message]


class FakeProvider:
    """Calls respond(system, user, kind) and wraps its text; cost 0, no process, no network."""

    name = "fake"

    def __init__(
        self,
        respond: Callable[[str, str, str], str],
        model: str = "fake-model",
    ):
        self.respond = respond
        self.model = model
        self.calls: list[tuple[str, str, str, str]] = []

    def complete(self, system: str, user: str, kind: str = "call", item: str = "") -> Completion:
        self.calls.append((kind, item, system, user))
        text = self.respond(system, user, kind)
        env = copy.deepcopy(ENVELOPE)
        env["result"] = text
        env["usage"]["input_tokens"] = len(user.split())
        env["usage"]["output_tokens"] = len(text.split())
        env["modelUsage"] = {
            self.model: model_usage_entry(self.model, len(user.split()), len(text.split()))
        }
        return Completion(
            text, self.model, reported_model(env, self.model), total_cost(env), 0, env
        )
