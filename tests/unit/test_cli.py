from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from handoff_bot import cli
from handoff_bot.providers import read_rows
from tests.helpers import RAW, ROOT


def run_cli(args, capsys):
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_simulate_exits_0_prints_the_day_and_writes_two_files(tmp_path, capsys):
    code, out, _ = run_cli(["simulate", "--out", str(tmp_path / "s")], capsys)
    assert code == 0 and "model calls in total: 5" in out and "already taken" in out
    assert (tmp_path / "s" / "transcript.md").read_text().startswith("# Simulated day")
    steps = [json.loads(x) for x in (tmp_path / "s" / "simulate.jsonl").read_text().splitlines()]
    assert len(steps) == 14 and sum(s["model_calls"] for s in steps) == 5


def test_the_waiting_and_human_steps_of_the_simulation_make_no_model_call(tmp_path, capsys):
    run_cli(["simulate", "--out", str(tmp_path)], capsys)
    steps = [json.loads(x) for x in (tmp_path / "simulate.jsonl").read_text().splitlines()]
    quiet = [s for s in steps if s["what"] in ("Any news?", "Thank you!")]
    assert len(quiet) == 2 and all(s["model_calls"] == 0 for s in quiet)
    assert all(s["model_calls"] == 0 for s in steps if s["who"].startswith("operator"))


def test_eval_with_the_fake_provider_exits_0_and_writes_rows_scores_and_a_table(tmp_path, capsys):
    code, out, _ = run_cli(["eval", "--out", str(tmp_path)], capsys)
    assert code == 0 and "correct decisions 20" in out
    scores = json.loads((tmp_path / "eval.json").read_text())
    assert scores["messages"] == 20 and scores["correct_decisions"] == 20
    assert len(read_rows(tmp_path / "rows.jsonl")) == 20 and (tmp_path / "eval.md").is_file()


def test_eval_refuses_an_existing_batch_without_resume_and_continues_with_it(tmp_path, capsys):
    assert run_cli(["eval", "--out", str(tmp_path)], capsys)[0] == 0
    code, _, err = run_cli(["eval", "--out", str(tmp_path)], capsys)
    assert code == 2 and "--resume" in err and "Traceback" not in err
    assert run_cli(["eval", "--out", str(tmp_path), "--resume"], capsys)[0] == 0
    assert len(read_rows(tmp_path / "rows.jsonl")) == 20


def test_bad_samples_command_exits_0_and_writes_the_table(tmp_path, capsys):
    code, out, _ = run_cli(["bad-samples", "--out", str(tmp_path)], capsys)
    assert code == 0 and "| 1 |" in out
    data = json.loads((tmp_path / "bad-samples.json").read_text())
    assert all(r["caught"] for r in data.values())


@pytest.mark.parametrize(
    "args, needle",
    [
        (["eval", "--provider", "claude-cli"], "--calls"),
        (["eval", "--provider", "claude-cli", "--calls", "c.jsonl", "--cap", "26"], "cap"),
        (["eval", "--messages", "no-such-file.yaml"], "cannot read"),
        (["live-stats", "--out", "no-such-dir", "--calls", "c.jsonl"], "no rows"),
    ],
    ids=["no-ledger", "cap-over-the-hard-cap", "missing-messages-file", "no-rows"],
)
def test_bad_input_is_one_error_line_and_exit_2(tmp_path, capsys, monkeypatch, args, needle):
    monkeypatch.chdir(tmp_path)
    code, _, err = run_cli(args, capsys)
    assert code == 2 and needle in err and "Traceback" not in err and err.count("\n") == 1


def test_serve_without_a_token_says_which_variable_and_exits_2(capsys, monkeypatch):
    monkeypatch.delenv(cli.TOKEN_ENV, raising=False)
    code, _, err = run_cli(
        ["serve", "--operator-chat", "-9001", "--provider", "claude-cli"], capsys
    )
    assert code == 2 and cli.TOKEN_ENV in err


def test_serve_with_a_malformed_token_never_echoes_it(capsys, monkeypatch):
    marker = "not-a-token-" + "x" * 8
    monkeypatch.setenv(cli.TOKEN_ENV, marker)
    code, out, err = run_cli(
        ["serve", "--operator-chat", "-9001", "--provider", "claude-cli"], capsys
    )
    assert code == 2 and marker not in out + err and "not a Telegram bot token" in err


def test_serve_needs_an_operator_chat_before_it_starts(capsys, monkeypatch):
    monkeypatch.setenv(cli.TOKEN_ENV, ":".join(["42", "fake-token-not-a-real-bot"]))
    monkeypatch.delenv(cli.OPERATOR_ENV, raising=False)
    code, _, err = run_cli(["serve", "--provider", "claude-cli"], capsys)
    assert code == 2 and "operator chat" in err


@pytest.mark.parametrize(
    "args", [["serve"], ["serve", "--provider", "fake"]], ids=["default", "explicit"]
)
def test_serve_refuses_the_fake_provider_with_one_line_and_exit_2(capsys, monkeypatch, args):
    monkeypatch.setenv(cli.TOKEN_ENV, ":".join(["42", "fake-token-not-a-real-bot"]))
    code, out, err = run_cli([*args, "--operator-chat", "-9001"], capsys)
    assert code == 2 and "--provider claude-cli" in err and err.count("\n") == 1
    assert "Traceback" not in err and "serving" not in out


def _simulate_in_new_interpreter(out, hashseed):
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT),
        "PYTHONHASHSEED": str(hashseed),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    subprocess.run(
        [sys.executable, "-B", "-m", "handoff_bot", "simulate", "--out", str(out)],
        env=env,
        check=True,
        capture_output=True,
        cwd=str(ROOT),
    )
    return (out / "transcript.md").read_bytes(), (out / "simulate.jsonl").read_bytes()


def test_the_simulation_is_the_same_bytes_under_two_hash_seeds(tmp_path):
    a = _simulate_in_new_interpreter(tmp_path / "a", 1)
    b = _simulate_in_new_interpreter(tmp_path / "b", 2)
    assert a == b


@pytest.mark.skipif(not (RAW / "code-commit.txt").exists(), reason="raw results not committed yet")
def test_the_committed_raw_results_are_what_the_commands_write_now(tmp_path, capsys):
    run_cli(["simulate", "--out", str(tmp_path / "sim")], capsys)
    run_cli(["eval", "--out", str(tmp_path / "eval")], capsys)
    run_cli(["bad-samples", "--out", str(tmp_path / "bad")], capsys)
    pairs = [
        (tmp_path / "sim" / "transcript.md", RAW / "transcript.md"),
        (tmp_path / "sim" / "simulate.jsonl", RAW / "simulate.jsonl"),
        (tmp_path / "eval" / "eval.json", RAW / "eval.json"),
        (tmp_path / "eval" / "eval.md", RAW / "eval.md"),
        (tmp_path / "bad" / "bad-samples.json", RAW / "bad-samples.json"),
        (tmp_path / "bad" / "bad-samples.md", RAW / "bad-samples.md"),
    ]
    for fresh, committed in pairs:
        assert fresh.read_bytes() == committed.read_bytes(), committed.name
