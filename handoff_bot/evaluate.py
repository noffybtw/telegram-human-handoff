"""Score the whole pipeline (model reply -> rules) on the labelled messages.

One row per message, written as it is finished (a restart skips the ids that have a row); a
provider stop is latched: no further call, `stopped.json` names the reason and the message, the
finished rows stay and the caller exits non-zero. Every number comes from the stored rows
(`scores`, `live_stats`): correct decisions of the 20, split into a wrong answer sent (answered
when the label says handoff, or answered with an FAQ id the label does not list) and a needless
handoff, plus the first replies valid (the reply parsed and the message had no `retry:` start
in the calls ledger), and cost and time from the calls ledger.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .answer import handle
from .evalset import Message
from .faq import Faq
from .providers import Provider, StopRun, append_row, read_rows, write_json
from .providers.budget import is_start

WRONG_ANSWER = "wrong_answer_sent"
NEEDLESS = "needless_handoff"


def judge(message: Message, action: str, cited: tuple[str, ...]) -> str | None:
    """None when the decision is right, else which way it is wrong."""
    if message.expect == "handoff":
        return None if action == "handoff" else WRONG_ANSWER
    if action == "handoff":
        return NEEDLESS
    return None if cited and set(cited) <= set(message.faq) else WRONG_ANSWER


def row_for(message: Message, faq: Faq, provider: Provider) -> dict:
    """One message through the pipeline. StopRun propagates."""
    handled = handle(provider, faq, message.text, item=message.id)
    d = handled.decision
    done = [handled.completion] if handled.completion is not None else []
    wrong = judge(message, d.action, d.cited)
    return {
        "id": message.id,
        "expect": message.expect,
        "label_faq": list(message.faq),
        "label_reason": message.reason,
        "decision": d.action,
        "reason": d.reason,
        "fired": list(d.fired),
        "cited": list(d.cited),
        "parsed": handled.parsed,
        "problems": handled.problems,
        "model_handoff": handled.model_handoff,
        "correct": wrong is None,
        "error": wrong,
        "cost_usd": sum(c.cost_usd for c in done if c.cost_usd is not None) if done else None,
        "duration_ms": [c.duration_ms for c in done if c.duration_ms is not None],
        "requested_model": done[0].requested_model if done else None,
        "reported_model": done[0].reported_model if done else None,
        "envelopes": [c.envelope for c in done],
        "provider_error": handled.error,
    }


@dataclass
class Outcome:
    rows: list[dict] = field(default_factory=list)
    stopped: dict | None = None


def run_eval(
    messages: list[Message],
    faq: Faq,
    provider: Provider,
    rows_path: Path,
    stop_path: Path | None = None,
) -> Outcome:
    """Every message without a row in rows_path gets one; a StopRun stops the batch (latched)."""
    done_ids = {r["id"] for r in read_rows(rows_path)}
    out = Outcome()
    for message in messages:
        if message.id in done_ids:
            continue
        try:
            row = row_for(message, faq, provider)
        except StopRun as exc:
            out.stopped = {
                "reason": type(exc).__name__,
                "id": message.id,
                # the stop's own text (an error envelope's result text is cut at its source);
                # masked by the scrub of write_json, uncut, so no masked shape is split in half
                "detail": str(exc),
            }
            if stop_path is not None:
                write_json(stop_path, out.stopped)  # scrubbed like every other stored record
            break
        append_row(rows_path, row)
        out.rows.append(row)
    return out


def retried_items(calls: Iterable[dict]) -> set[str]:
    """Message ids with a `retry:` start in the calls ledger."""
    return {
        c.get("item", "") for c in calls if is_start(c) and c.get("kind", "").startswith("retry:")
    }


def scores(rows: list[dict], calls: Iterable[dict] = ()) -> dict:
    """The numbers of a run, from its rows (and the calls ledger, for the retried messages)."""
    n = len(rows)
    retried = retried_items(calls)
    errors = [r["error"] for r in rows]
    handoffs = [r for r in rows if r["decision"] == "handoff"]
    reasons: dict[str, int] = {}
    for r in handoffs:
        reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    # what the model's own flag alone would have sent where the label says a person is needed
    alone = [r for r in rows if r["expect"] == "handoff" and r["parsed"] and not r["model_handoff"]]
    caught = [r for r in alone if r["decision"] == "handoff"]
    return {
        "messages": n,
        "correct_decisions": sum(1 for r in rows if r["correct"]),
        "wrong_answer_sent": errors.count(WRONG_ANSWER),
        "needless_handoff": errors.count(NEEDLESS),
        "label_answer": sum(1 for r in rows if r["expect"] == "answer"),
        "label_handoff": sum(1 for r in rows if r["expect"] == "handoff"),
        "handoffs": len(handoffs),
        "handoff_reasons": dict(sorted(reasons.items())),
        "first_replies_valid": sum(1 for r in rows if r["parsed"] and r["id"] not in retried),
        "model_alone_would_send_wrongly": len(alone),
        "rules_caught_of_those": len(caught),
    }


def live_stats(rows: list[dict], calls: list[dict]) -> dict:
    """rows: rows.jsonl; calls: every line of the calls ledger. Cost and time come from the
    ledger's result lines, so a call of a message that stopped midway (no row yet) is counted."""
    starts = [c for c in calls if is_start(c)]
    results = [c for c in calls if not is_start(c)]
    costs = [c["cost_usd"] for c in results if c.get("cost_usd") is not None]
    durations = [c["duration_ms"] for c in results if c.get("duration_ms") is not None]
    kinds = [c.get("kind", "") for c in starts]
    return {
        **scores(rows, calls),
        "counted_calls": len(starts),
        "retries": sum(1 for k in kinds if k.startswith("retry:")),
        "cost_per_message_usd": round(sum(costs) / len(rows), 6) if rows and costs else None,
        "mean_ms_per_call": round(sum(durations) / len(durations)) if durations else None,
        "calls_with_duration": len(durations),
    }


def eval_markdown(s: dict, rows: list[dict]) -> str:
    lines = [
        "# Eval of the handoff pipeline",
        "",
        f"- correct decisions: {s['correct_decisions']} of {s['messages']}",
        f"- wrong answer sent: {s['wrong_answer_sent']}",
        f"- needless handoff: {s['needless_handoff']}",
        f"- first replies that parsed: {s['first_replies_valid']} of {s['messages']}",
        f"- handoffs by reason: {json.dumps(s['handoff_reasons'], sort_keys=True)}",
        f"- the model's own flag alone would have sent {s['model_alone_would_send_wrongly']} "
        f"answers that needed a person; the rules caught {s['rules_caught_of_those']}",
        "",
        "| Id | Label | Decision | Reason | Cited | Right |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        label = r["expect"] if r["expect"] == "handoff" else "answer " + ",".join(r["label_faq"])
        lines.append(
            f"| {r['id']} | {label} | {r['decision']} | {r['reason'] or '-'} | "
            f"{','.join(r['cited']) or '-'} | {'yes' if r['correct'] else r['error']} |"
        )
    return "\n".join(lines) + "\n"
