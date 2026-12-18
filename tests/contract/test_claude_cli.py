from __future__ import annotations

import json
import re
import subprocess
from types import SimpleNamespace

import pytest

from handoff_bot import cli
from handoff_bot.answer import handle
from handoff_bot.evalset import Message
from handoff_bot.evaluate import run_eval
from handoff_bot.providers import CallBudget, ClaudeCliProvider, ProviderDown, ProviderError
from handoff_bot.providers.claude_cli import BASE_ARGS, child_env
from handoff_bot.providers.fake import FakeProvider, ScriptedModel
from tests.helpers import BAD, load_captured, reply


class Runner:
    """Injected subprocess.run: answers from a list (stdout text, exit code, or an exception)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        nxt = self.answers.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        out, code = nxt if isinstance(nxt, tuple) else (nxt, 0)
        return SimpleNamespace(stdout=out, stderr="", returncode=code)


def provider(tmp_path, answers, **kw):
    runner = Runner(answers)
    budget = CallBudget(tmp_path / "calls.jsonl", 25, max_retries=5)
    p = ClaudeCliProvider(budget, runner=runner, workdir_factory=lambda: str(tmp_path), **kw)
    return p, runner, budget


def success(result, **extra):
    env = load_captured("claude-cli-success.synthetic.json")
    env.update(result=result, **extra)
    return json.dumps(env)


def error_envelope():
    return json.dumps(load_captured("claude-cli-error-auth.json"))


def test_the_command_line_has_the_flags_of_the_conventions(tmp_path):
    p, _, _ = provider(tmp_path, [])
    argv = p.argv("SYSTEM")
    assert argv[0] == "claude" and argv[-4:] == [
        "--model",
        "claude-sonnet-5-5",
        "--system-prompt",
        "SYSTEM",
    ]
    joined = " ".join(BASE_ARGS)
    for flag in (
        "-p",
        "--output-format json",
        "--strict-mcp-config",
        "--restricted",
        "--safe-mode",
        "--disable-slash-commands",
        "--no-session-persistence",
    ):
        assert flag in joined
    assert BASE_ARGS[BASE_ARGS.index("--tools") + 1] == ""
    assert "--bare" not in BASE_ARGS


def test_the_child_env_keeps_the_oauth_token_and_drops_other_routes():
    env = child_env(
        {
            "PATH": "/usr/bin",
            "CLAUDE_CODE_OAUTH_TOKEN": "sub",
            "ANTHROPIC_API_KEY": "k",
            "ANTHROPIC_BASE_URL": "u",
            "AWS_REGION": "r",
            "CLAUDE_CODE_USE_VERTEX": "1",
        }
    )
    assert env == {"PATH": "/usr/bin", "CLAUDE_CODE_OAUTH_TOKEN": "sub"}


def test_the_captured_error_envelope_stops_without_a_retry(tmp_path):
    p, runner, budget = provider(tmp_path, [error_envelope()])
    with pytest.raises(ProviderDown, match="OAuth session expired"):
        p.complete("s", "{}", kind="answer", item="M01")
    assert len(runner.calls) == 1 and budget.used() == 1


@pytest.mark.parametrize(
    "answer",
    [("", 1), FileNotFoundError("claude")],
    ids=["empty-non-zero-exit", "binary-missing"],
)
def test_a_dead_cli_stops_without_a_retry(tmp_path, answer):
    p, runner, budget = provider(tmp_path, [answer])
    with pytest.raises(ProviderDown):
        p.complete("s", "{}", kind="answer", item="M01")
    assert budget.used() == 1


def test_bad_sample_truncated_json_is_retried_once_then_fails(tmp_path):
    truncated = (BAD / "claude_cli_truncated.json").read_text()
    p, runner, budget = provider(tmp_path, [truncated, truncated])
    with pytest.raises(ProviderError) as exc:
        p.complete("s", "{}", kind="answer", item="M01")
    assert not isinstance(exc.value, ProviderDown)
    assert [x["kind"] for x in budget.lines()] == ["answer", "retry:answer"]


def test_a_timeout_is_retried_with_the_kind_it_retries(tmp_path):
    p, _, budget = provider(tmp_path, [subprocess.TimeoutExpired("claude", 1), success("{}")])
    assert p.complete("s", "{}", kind="answer", item="M01").text == "{}"
    assert [x["kind"] for x in budget.lines()] == ["answer", "retry:answer"]


def test_a_success_envelope_gives_text_cost_duration_and_the_model(tmp_path):
    p, runner, _ = provider(tmp_path, [success("hello")])
    done = p.complete("s", "user text", kind="answer", item="M01")
    assert done.text == "hello" and done.cost_usd is not None and done.duration_ms is not None
    assert done.requested_model == "claude-sonnet-5-5"
    assert runner.calls[0][1]["input"] == "user text" and runner.calls[0][1]["cwd"] == str(tmp_path)


def _paths(obj, prefix=""):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            out[f"{prefix}.{k}"] = type(v).__name__
            out.update(_paths(v, f"{prefix}.{k}"))
        return out
    if isinstance(obj, list) and obj:
        return _paths(obj[0], prefix + "[]")
    return {}


def test_the_fake_envelope_has_the_key_structure_of_the_synthetic_capture(faq):
    captured = load_captured("claude-cli-success.synthetic.json")
    env = FakeProvider(ScriptedModel({"x": "y"}), model="claude-sonnet-5-5")
    env = env.complete("s", json.dumps({"customer_message": "x"})).envelope
    fake, real = _paths(env), _paths(captured)
    assert set(fake) == set(real)
    numeric = {"int", "float"}
    for path, kind in real.items():
        assert fake[path] == kind or {fake[path], kind} <= numeric | {"NoneType"}, path


M1 = Message("M01", "How long does delivery take?", "answer", ("F01",), None)
M2 = Message("M02", "Is shipping free?", "answer", ("F02",), None)
M3 = Message("M03", "Do you ship to Austria?", "answer", ("F03",), None)


def test_raw_session_ids_and_float_tails_never_reach_disk(tmp_path, faq):
    leaky = success(
        reply(),
        session_id="deadbeef-1234-4abc-8def-cafebabecafe",
        uuid="feedface-5678-4abc-9def-beadbeadbead",
        total_cost_usd=0.1 / 7,  # a float with a long tail, built at run time
    )
    p, _, budget = provider(tmp_path, [leaky])
    rows_path = tmp_path / "out" / "rows.jsonl"
    out = run_eval([M1], faq, p, rows_path)
    assert out.stopped is None and out.rows[0]["decision"] == "answer"
    for text in (rows_path.read_text(), (tmp_path / "calls.jsonl").read_text()):
        assert "deadbeef-1234" not in text and "feedface-5678" not in text
        assert not re.search(r"\d{10,}", text)
    row = json.loads(rows_path.read_text())
    assert row["cost_usd"] == 0.014286 and row["envelopes"][0]["total_cost_usd"] == 0.014286


def test_the_ledger_counts_the_calls_of_a_message_that_stopped_midway(tmp_path, faq):
    answers = [success(reply(), duration_ms=1000, total_cost_usd=0.01), error_envelope()]
    p, _, budget = provider(tmp_path, answers)
    out = run_eval([M1, M2], faq, p, tmp_path / "out" / "rows.jsonl")
    assert out.stopped["id"] == "M02"
    assert [x["kind"] for x in budget.lines()] == ["answer", "answer"]
    assert [(x["done"], x["duration_ms"]) for x in budget.results()] == [(1, 1000), (2, 679)]


def test_a_stop_is_latched_the_batch_ends_with_exit_1_and_the_finished_rows_stay(
    tmp_path, faq, capsys
):
    p, runner, budget = provider(tmp_path, [success(reply()), error_envelope()])
    out_dir = tmp_path / "report"
    assert cli.do_eval([M1, M2, M3], faq, p, out_dir, resume=False) == 1
    assert budget.used() == 2 and len(runner.calls) == 2  # M03 was never started
    done = [json.loads(x)["id"] for x in (out_dir / "rows.jsonl").read_text().splitlines()]
    assert done == ["M01"]
    assert json.loads((out_dir / "stopped.json").read_text())["id"] == "M02"
    assert "STOPPED at M02" in capsys.readouterr().out
    # RESUME with the same counter: the CLI is back, M02 and M03 get rows, M01 is not called again
    p2, runner2, _ = provider(tmp_path, [success(reply()), success(reply())])
    assert cli.do_eval([M1, M2, M3], faq, p2, out_dir, resume=True) == 0
    assert len(runner2.calls) == 2 and budget.used() == 4
    assert [json.loads(x)["id"] for x in (out_dir / "rows.jsonl").read_text().splitlines()] == [
        "M01",
        "M02",
        "M03",
    ]


def test_the_cap_stops_the_batch_when_the_last_slot_is_used(tmp_path, faq):
    runner = Runner([success(reply()), success(reply())])
    budget = CallBudget(tmp_path / "calls.jsonl", 2)
    p = ClaudeCliProvider(budget, runner=runner, workdir_factory=lambda: str(tmp_path))
    out = run_eval([M1, M2, M3], faq, p, tmp_path / "rows.jsonl", tmp_path / "stopped.json")
    assert len(out.rows) == 2 and out.stopped["reason"] == "BudgetExceeded"
    assert budget.used() == 2 and len(runner.calls) == 2


def test_a_retry_that_hits_the_retry_limit_hands_the_message_off_and_the_batch_goes_on(
    tmp_path, faq
):
    garbage = "this is not a result envelope"
    runner = Runner([garbage, success(reply())])
    budget = CallBudget(tmp_path / "calls.jsonl", 25, max_retries=0)
    p = ClaudeCliProvider(budget, runner=runner, workdir_factory=lambda: str(tmp_path))
    out = run_eval([M1, M2], faq, p, tmp_path / "rows.jsonl")
    assert out.stopped is None
    assert [r["reason"] for r in out.rows] == ["llm_unavailable", None]
    assert [x["kind"] for x in budget.lines()] == ["answer", "answer"]


def test_the_eval_command_refuses_another_auth_route(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    code = cli.main(
        [
            "eval",
            "--out",
            str(tmp_path / "o"),
            "--provider",
            "claude-cli",
            "--calls",
            str(tmp_path / "c.jsonl"),
        ]
    )
    assert code == 4 and "ANTHROPIC_BASE_URL" in capsys.readouterr().err
    assert not (tmp_path / "c.jsonl").exists()


def test_a_real_call_path_through_handle_uses_the_answer_kind(tmp_path, faq):
    p, runner, budget = provider(tmp_path, [success(reply())])
    h = handle(p, faq, "How long does delivery take?", item="M01")
    assert h.decision.action == "answer" and h.completion.cost_usd is not None
    assert json.loads(runner.calls[0][1]["input"]) == {
        "customer_message": "How long does delivery take?"
    }
    assert budget.lines()[0]["kind"] == "answer" and budget.lines()[0]["item"] == "M01"


def test_stopped_json_is_scrubbed_like_every_other_stored_record(tmp_path, faq):
    mail = "@".join(["someone", "shop.example"])
    uid = "-".join(["deadbeef", "1234", "4abc", "8def", "cafe" * 3])
    digits = "7" * 12
    env = json.loads(error_envelope())
    env.update(result=f"Login expired for {mail} (request {uid}, ref {digits})", uuid=uid)
    env["total_cost_usd"] = 0.1 / 7  # a long float tail
    p, _, _ = provider(tmp_path, [json.dumps(env)])
    out = run_eval([M1], faq, p, tmp_path / "rows.jsonl", tmp_path / "stopped.json")
    assert out.stopped["reason"] == "ProviderDown"
    text = (tmp_path / "stopped.json").read_text()
    assert json.loads(text)["id"] == "M01" and "<email>" in text and "<uuid>" in text
    assert mail not in text and uid not in text and digits not in text
    assert not re.search(r"\d{10,}", text)


def test_the_stop_detail_is_masked_by_the_scrub_when_stopped_json_is_written(tmp_path, faq):
    mail = "@".join(["someone", "shop.example"])
    uid = "-".join(["deadbeef", "1234", "4abc", "8def", "cafe" * 3])
    digits = "7" * 12

    def down(system, user, kind):
        raise ProviderDown(f"error envelope for {mail}: request {uid}, ref {digits}")

    out = run_eval(
        [M1], faq, FakeProvider(down), tmp_path / "rows.jsonl", tmp_path / "stopped.json"
    )
    assert digits in out.stopped["detail"]  # in memory the stop keeps its text ...
    text = (tmp_path / "stopped.json").read_text()  # ... on disk it is scrubbed
    assert json.loads(text)["detail"] == "error envelope for <email>: request <uuid>, ref <digits>"


def test_eval_counts_a_reply_that_parsed_after_a_retry_as_not_a_valid_first_reply(tmp_path, faq):
    garbage = "this is not a result envelope"
    p, _, budget = provider(tmp_path, [garbage, success(reply()), success(reply())])
    out_dir = tmp_path / "report"
    assert cli.do_eval([M1, M2], faq, p, out_dir, False, budget.path) == 0
    scores = json.loads((out_dir / "eval.json").read_text())
    assert [x["kind"] for x in budget.lines()] == ["answer", "retry:answer", "answer"]
    assert scores["messages"] == 2 and scores["first_replies_valid"] == 1  # M01 needed a retry
