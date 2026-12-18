from __future__ import annotations

import re

from handoff_bot.providers import HARD_CAP
from handoff_bot.rules import TABLE
from tests.helpers import ROOT

README = (ROOT / "README.md").read_text()
HEADINGS = (
    "## What it does",
    "## Architecture",
    "## Key decisions",
    "## How quality is checked",
    "## Failure modes and limits",
    "## Run it",
    "## Stack",
    "## How this was built",
    "## License",
)


def test_the_readme_has_every_template_heading_the_diagram_and_the_live_status():
    for heading in HEADINGS:
        assert heading in README, heading
    assert "```mermaid" in README and "rules by code" in README
    # the live run happened: no file says it is still to do, the live bullets are there
    for name in ("README.md", "docs/LIVE.md", "docs/RESULTS.md"):
        text = (ROOT / name).read_text()
        assert "not run yet" not in text and "No live model run exists yet" not in text, name
    assert "Live run (docs/LIVE.md, files in results/live/run-1/, run on 2026-12-18)" in README
    assert "Reading of the live run" in README and "[R13]" in README


def test_the_stack_line_names_every_runtime_dependency():
    deps = re.search(r"dependencies = \[(.*?)\]", (ROOT / "pyproject.toml").read_text(), re.S)
    names = re.findall(r'"([A-Za-z][\w-]*)', deps.group(1))
    assert sorted(n.lower() for n in names) == ["aiogram", "pydantic", "pyyaml"]
    stack = README.split("## Stack", 1)[1].split("## How this was built", 1)[0].lower()
    for name in names:
        assert f"- {name.lower()} " in stack, name


def test_the_live_doc_names_the_cap_of_the_code_and_the_command_line():
    text = " ".join((ROOT / "docs" / "LIVE.md").read_text().split())
    assert f"hard cap of {HARD_CAP} counted CLI starts" in text
    assert "claude -p --output-format json" in text and "claude-sonnet-5-5" in text
    assert "--cap 25" in text and "no repair call" in text


def test_the_results_budget_block_names_the_cap_and_the_decisions_doc_answers_the_whys():
    results = (ROOT / "docs" / "RESULTS.md").read_text()
    assert f"Cap for this repo: {HARD_CAP} calls" in results
    text = (ROOT / "docs" / "DECISIONS.md").read_text()
    for heading in (
        "## Why rules by code decide the handoff, not the model alone",
        "## Why no repair call",
        "## Why SQLite",
    ):
        assert heading in text


def test_the_decisions_doc_does_not_misquote_the_rules_table():
    assert (
        TABLE["min_confidence"] == 0.7
    )  # the doc says "thresholds in one table", no number repeated
    text = (ROOT / "docs" / "DECISIONS.md").read_text()
    assert "0.7" not in text and "pins as a literal" in text


def test_the_bad_samples_readme_names_tests_that_exist():
    text = (ROOT / "tests" / "bad_samples" / "README.md").read_text()
    for path, name in re.findall(r"(tests/[\w/]+\.py)::(\w+)", text):
        assert f"def {name}(" in (ROOT / path).read_text(), name


def test_the_limits_say_what_the_rules_do_not_check_and_what_a_refused_card_does():
    limits = README.split("## Failure modes and limits", 1)[1].split("## Run it", 1)[0]
    limits = " ".join(limits.split()).lower()
    assert "the answer text is not checked against the cited faq entries" in limits
    assert "refuses the operator card" in limits and "closes that case at once" in limits
    assert "write again in a few minutes" in limits


def test_the_live_doc_defines_first_replies_valid_by_the_retry_starts_of_the_ledger():
    text = " ".join((ROOT / "docs" / "LIVE.md").read_text().split())
    assert "rows whose message had no `retry:` start in the ledger and whose reply parsed" in text
    assert "dropped by launch.py" in text and "refused by run_live.sh" in text
