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
    assert "live numbers: part two, not run yet" in README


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
