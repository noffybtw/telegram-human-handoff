"""Command line: simulate, eval, live-stats, bad-samples, serve.

Exit codes: 0 done; 1 a check failed or the provider stopped the batch (rows written so far
stay); 2 bad input or usage (one error line, no traceback); 4 another auth route is set for the
claude-cli provider.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from .evalset import FAKE_ANSWERS, MESSAGES, EvalSetError, load_fake_replies, load_messages
from .evaluate import eval_markdown, live_stats, run_eval, scores
from .faq import FaqError, load_faq
from .providers import (
    DEFAULT_MODEL,
    HARD_CAP,
    OTHER_AUTH,
    CallBudget,
    ClaudeCliProvider,
    FakeProvider,
    ScriptedModel,
    read_rows,
    write_json,
)
from .providers.base import mask_text

ROOT = Path(__file__).resolve().parents[1]
TOKEN_ENV = "HANDOFF_BOT_TOKEN"  # the real Telegram token of `serve`; read from here only
OPERATOR_ENV = "HANDOFF_OPERATOR_CHAT"
DEFAULT_RETRIES = 5  # HARD_CAP 25 = 20 answer calls + 5 retries


class UsageError(Exception):
    """One line for the user, exit 2."""


class OtherAuth(Exception):
    """Another auth route is set: exit 4."""


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_provider(args, messages):
    if args.provider == "fake":
        return FakeProvider(ScriptedModel(load_fake_replies(messages, args.fake_answers)))
    found = [v for v in OTHER_AUTH if os.environ.get(v)]
    if found:
        raise OtherAuth(f"{found[0]} is set: the claude-cli provider runs on the subscription only")
    if args.calls is None:
        raise UsageError("--calls <counter file> is required with --provider claude-cli")
    budget = CallBudget(args.calls, args.cap, max_retries=args.max_retries)
    return ClaudeCliProvider(budget, model=args.model, timeout_s=args.cli_timeout)


# --- commands -----------------------------------------------------------------------------
def cmd_simulate(args) -> int:
    from .simulate import run_simulation, write_outputs

    steps, text, _ = run_simulation()
    write_outputs(args.out, steps, text)
    print(text)
    print(f"wrote transcript.md and simulate.jsonl to {args.out}")
    return 0


def do_eval(messages, faq, provider, out: Path, resume: bool, calls: Path | None = None) -> int:
    rows_path = out / "rows.jsonl"
    if rows_path.exists() and not resume:
        raise UsageError(f"{rows_path} exists: pass --resume to continue that batch")
    outcome = run_eval(messages, faq, provider, rows_path, out / "stopped.json")
    rows = read_rows(rows_path)
    s = scores(rows, read_rows(calls) if calls is not None else [])
    write_json(out / "eval.json", s)
    write_text(out / "eval.md", eval_markdown(s, rows))
    print(
        f"messages: {s['messages']} of {len(messages)} done, correct decisions "
        f"{s['correct_decisions']}, wrong answer sent {s['wrong_answer_sent']}, needless "
        f"handoff {s['needless_handoff']}, first replies valid {s['first_replies_valid']} -> {out}"
    )
    if outcome.stopped:
        print(
            f"STOPPED at {outcome.stopped['id']}: {outcome.stopped['reason']} "
            f"({mask_text(outcome.stopped['detail'])[:200]}); finished rows stay, fix the cause "
            "and resume"
        )
        return 1
    return 0


def cmd_eval(args) -> int:
    faq = load_faq()
    messages = load_messages(faq, args.messages)
    provider = make_provider(args, messages)
    calls = args.calls if args.provider == "claude-cli" else None
    return do_eval(messages, faq, provider, args.out, args.resume, calls)


def cmd_live_stats(args) -> int:
    rows = read_rows(args.out / "rows.jsonl")
    if not rows:
        raise UsageError(f"no rows in {args.out / 'rows.jsonl'}")
    stats = live_stats(rows, read_rows(args.calls))
    write_json(args.out / "live-stats.json", stats)
    print(json.dumps(stats, indent=2, sort_keys=True))
    return 0


def cmd_bad_samples(args) -> int:
    from . import bad_samples

    res = bad_samples.run_all()
    write_json(args.out / "bad-samples.json", res)
    md = bad_samples.markdown(res)
    write_text(args.out / "bad-samples.md", md)
    print(md)
    print(f"wrote bad-samples.json, bad-samples.md to {args.out}")
    return 0 if all(r["caught"] for r in res.values()) else 1


def cmd_serve(args) -> int:
    from aiogram import Bot, Dispatcher
    from aiogram.utils.token import TokenValidationError

    from .bot import Services, make_router
    from .states import Store

    if args.provider == "fake":
        raise UsageError(
            "serve needs --provider claude-cli: the fake provider answers only the scripted "
            "eval messages"
        )
    value = os.environ.get(TOKEN_ENV)
    if not value:
        raise UsageError(
            f"{TOKEN_ENV} is not set: put the bot's token in that variable (see README)"
        )
    operator = args.operator_chat or os.environ.get(OPERATOR_ENV)
    if not operator or not str(operator).lstrip("-").isdigit():
        raise UsageError(f"give the operator chat id with --operator-chat or {OPERATOR_ENV}")
    try:
        bot = Bot(value)
    except TokenValidationError:
        raise UsageError(f"{TOKEN_ENV} is not a Telegram bot token (value not shown)") from None
    faq = load_faq()
    messages = load_messages(faq)
    provider = make_provider(args, messages)
    services = Services(provider, faq, Store(args.db), int(operator))
    dp = Dispatcher()
    dp.include_router(make_router(int(operator)))
    dp["services"] = services
    print("serving: polling Telegram (stop with Ctrl-C)")
    asyncio.run(dp.start_polling(bot))
    return 0


def add_provider_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--provider", choices=("fake", "claude-cli"), default="fake")
    p.add_argument("--calls", type=Path, help="counter file of counted CLI starts (claude-cli)")
    p.add_argument("--cap", type=int, default=HARD_CAP)
    p.add_argument("--max-retries", type=int, default=DEFAULT_RETRIES)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--cli-timeout", type=float, default=120)
    p.add_argument("--fake-answers", type=Path, default=FAKE_ANSWERS)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m handoff_bot", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("simulate", help="one scripted day through the bot, fake model, no network")
    s.add_argument("--out", type=Path, default=ROOT / "results" / "tmp" / "simulate")
    s.set_defaults(func=cmd_simulate)

    e = sub.add_parser("eval", help="score the pipeline on the 20 labelled messages")
    e.add_argument("--messages", type=Path, default=MESSAGES)
    e.add_argument("--out", type=Path, default=ROOT / "results" / "tmp" / "eval")
    e.add_argument("--resume", action="store_true", help="continue a batch: skip done messages")
    add_provider_args(e)
    e.set_defaults(func=cmd_eval)

    ls = sub.add_parser("live-stats", help="numbers of an eval run, from its stored rows")
    ls.add_argument("--out", type=Path, required=True, help="output dir of `eval`")
    ls.add_argument("--calls", type=Path, required=True)
    ls.set_defaults(func=cmd_live_stats)

    b = sub.add_parser("bad-samples", help="run the three bad samples")
    b.add_argument("--out", type=Path, default=ROOT / "results" / "tmp" / "bad-samples")
    b.set_defaults(func=cmd_bad_samples)

    sv = sub.add_parser("serve", help=f"run the bot against Telegram (needs {TOKEN_ENV})")
    sv.add_argument("--operator-chat", help=f"id of the operator chat (or {OPERATOR_ENV})")
    sv.add_argument("--db", type=Path, default=Path("handoff.db"))
    add_provider_args(sv)
    sv.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OtherAuth as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except (FaqError, EvalSetError, ValueError) as exc:  # e.g. a cap outside 0..HARD_CAP
        print(f"error: {exc}", file=sys.stderr)
        return 2
