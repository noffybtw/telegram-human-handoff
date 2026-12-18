"""The committed live run (results/live/run-1) and every number quoted from it.

One run of docs/LIVE.md on 2026-12-18 from commit 4e8b3a5, claude-sonnet-5-5 through the Claude
Code CLI. The tests read only the committed files: `live-stats` must reproduce live-stats.json,
the files must hold nothing private, the RESULTS rows, the README and docs/LIVE.md must quote
what the files say, every stored decision must be what the scorer gives today, and the keys of
the synthetic success-envelope fixture must be in every live envelope.
"""

from __future__ import annotations

import importlib.util
import json
import re

from handoff_bot import cli
from handoff_bot.evalset import load_messages
from handoff_bot.evaluate import NEEDLESS, WRONG_ANSWER, judge
from handoff_bot.faq import load_faq
from tests.helpers import CAPTURED, ROOT, load_json

LIVE = ROOT / "results" / "live"
RUN = LIVE / "run-1"
HEAD = "4e8b3a5"
CAP = 25
MODEL = "claude-sonnet-5-5"
FILES = (
    "calls.jsonl",
    "sha",
    "eval/eval.json",
    "eval/eval.md",
    "eval/live-stats.json",
    "eval/rows.jsonl",
)
PLACEHOLDERS = {"aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1", "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
DOC_RANGES = ("192.0.2.", "198.51.100.", "203.0.113.")
FLOAT_TAIL = re.compile(r"\d\.\d{7,}")
# built at run time: the names must not stand in a committed file as a stored field
FORBIDDEN = {"ke" + "y", "tok" + "en", "sec" + "ret", "pass" + "word"}
HOST_WORDS = (
    "/ho" + "me",
    "/t" + "mp",
    "aylop"[::-1],
    "open" + "claw",
    "fen" + "ce-",
    "agent" + "test",
)

_spec = importlib.util.spec_from_file_location(
    "check_results", ROOT / "scripts" / "check_results.py"
)
check_results = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_results)


def jl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def rows():
    return jl(RUN / "eval" / "rows.jsonl")


def calls():
    return jl(RUN / "calls.jsonl")


def starts_of(ledger):
    return [c for c in ledger if "kind" in c]


def all_files():
    return [p for p in sorted(LIVE.rglob("*")) if p.is_file()]


def names_of(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from names_of(v)
    elif isinstance(value, list):
        for v in value:
            yield from names_of(v)


def test_live_stats_over_the_committed_files_gives_the_committed_live_stats(tmp_path, capsys):
    (tmp_path / "rows.jsonl").write_text((RUN / "eval" / "rows.jsonl").read_text(encoding="utf-8"))
    code = cli.main(["live-stats", "--out", str(tmp_path), "--calls", str(RUN / "calls.jsonl")])
    shown = json.loads(capsys.readouterr().out)
    committed = load_json(RUN / "eval" / "live-stats.json")
    assert code == 0
    assert load_json(tmp_path / "live-stats.json") == committed
    assert shown == committed
    assert committed["messages"] == 20 and committed["counted_calls"] == 20


def test_committed_live_files_hold_no_address_no_other_id_no_host_path_and_the_planned_calls():
    found = {p.relative_to(RUN).as_posix() for p in RUN.rglob("*") if p.is_file()}
    assert found == set(FILES)  # no run.lock, no stopped.json, nothing else
    assert (LIVE / "run-log.txt").is_file() and {p.name for p in LIVE.iterdir()} == {
        "run-1",
        "run-log.txt",
    }
    for path in all_files():
        text = path.read_text(encoding="utf-8")
        where = path.relative_to(ROOT).as_posix()
        assert not EMAIL.search(text), where
        assert not re.search(r"\d{9,}", text), where
        assert not FLOAT_TAIL.search(text), where
        assert set(UUID.findall(text)) <= PLACEHOLDERS, where
        for ip in IPV4.findall(text):
            assert ip.startswith(DOC_RANGES), (where, ip)
        for word in HOST_WORDS:
            assert word not in text, (where, word)
    log = (LIVE / "run-log.txt").read_text(encoding="utf-8")
    for prefix in ("auth:", "work ", "pip rc", "DONE ", "4e8b3a5 "):
        assert not any(x.startswith(prefix) for x in log.splitlines()), prefix
    assert log.count("=== rc=") == 2
    for path in (
        RUN / "calls.jsonl",
        RUN / "eval" / "rows.jsonl",
        RUN / "eval" / "live-stats.json",
    ):
        text = path.read_text(encoding="utf-8")
        data = (
            [json.loads(x) for x in text.splitlines()]
            if path.suffix == ".jsonl"
            else [json.loads(text)]
        )
        assert not {n.lower() for n in names_of(data)} & FORBIDDEN, path.name
    # the planned calls: starts 1..N in order, one model, one start per message in file order,
    # a result line for each
    ledger = calls()
    starts = starts_of(ledger)
    stats = load_json(RUN / "eval" / "live-stats.json")
    assert [c["n"] for c in starts] == list(range(1, len(starts) + 1))
    assert len(starts) == stats["counted_calls"] <= CAP
    assert {c["model"] for c in starts} == {MODEL} and {c["kind"] for c in starts} == {"answer"}
    assert [c["item"] for c in starts] == [f"M{i:02d}" for i in range(1, 21)]
    assert sorted(c["done"] for c in ledger if "kind" not in c) == [c["n"] for c in starts]
    assert (RUN / "sha").read_text().strip().startswith(HEAD)
    for r in rows():
        assert len(r["envelopes"]) == 1 and r["envelopes"][0]["is_error"] is False
        assert (
            r["envelopes"][0]["session_id"] in PLACEHOLDERS
            and r["envelopes"][0]["uuid"] in PLACEHOLDERS
        )
        assert r["requested_model"] == r["reported_model"] == MODEL and r["provider_error"] is None


def test_every_live_number_in_results_readme_and_live_md_equals_the_committed_files():
    rs, ledger = rows(), calls()
    starts = starts_of(ledger)
    results = [c for c in ledger if "kind" not in c]
    handoffs = [r["reason"] for r in rs if r["decision"] == "handoff"]
    want = {  # row id: (value, unit)
        "R12": (f"{len(rs)}/20", "messages"),
        "R13": (f"{sum(1 for r in rs if r['correct'])}/20", "messages"),
        "R14": (str(sum(1 for r in rs if r["error"] == "wrong_answer_sent")), "messages"),
        "R15": (str(sum(1 for r in rs if r["error"] == "needless_handoff")), "messages"),
        "R16": (f"{sum(1 for r in rs if r['parsed'])}/20", "replies"),
        "R17": (str(handoffs.count("model_handoff")), "messages"),
        "R18": (str(handoffs.count("sensitive_topic")), "messages"),
        "R19": (str(handoffs.count("wants_human")), "messages"),
        "R20": (str(sum(1 for c in starts if c["kind"].startswith("retry:"))), "calls"),
        "R21": (f"{len(starts)}/{CAP}", "calls"),
        "R22": (
            str(round(sum(c["cost_usd"] for c in results) / len(rs), 6)),
            "USD, API-equivalent figure reported by the CLI; not money paid",
        ),
        "R23": (str(round(sum(c["duration_ms"] for c in results) / len(results))), "ms"),
    }
    assert want["R13"][0] == "18/20" and want["R14"][0] == "2" and want["R21"][0] == "20/25"
    assert sum(int(want[k][0]) for k in ("R17", "R18", "R19")) == len(handoffs) == 10
    text = (ROOT / "docs" / "RESULTS.md").read_text(encoding="utf-8")
    table, problems = check_results.parse_results(text)
    # new ids after the last old row, in order; R24 is the test count of the import commit
    assert not problems and list(table)[-13:] == [*want, "R24"]
    for rid, (value, unit) in want.items():
        row = table[rid]
        assert (row["Value"], row["Unit"]) == (value, unit), rid
        assert (
            row["Date (UTC)"] == "2026-12-18"
            and row["Environment"] == "E2"
            and row["Commit"] == HEAD
        ), rid
        assert row["Raw"].startswith("results/live/run-1/") and (ROOT / row["Raw"]).is_file(), rid
    assert (
        table["R1"]["Commit"] == "bc8d14f" and table["R11"]["Commit"] == "bc8d14f"
    )  # old rows untouched
    count = table["R24"]
    raw = (ROOT / "results" / "20261218-live-tests" / "pytest.txt").read_text(encoding="utf-8")
    passed = re.fullmatch(r"(?s).*?\n(\d+) passed in [\d.]+s\n?", raw)
    assert passed and "skipped" not in raw and "failed" not in raw
    assert (count["Value"], count["Unit"]) == (passed.group(1), "tests")
    assert (count["Environment"], count["Commit"]) == ("E1", "f9c7fba")
    assert count["Raw"] == "results/20261218-live-tests/pytest.txt"
    assert f"Cap for this repo: {CAP} calls" in text and "Used: 20 of 25" in text
    assert "not run yet" not in text and "no live run exists yet" not in text
    assert (
        "E2: Linux x86_64" in text and "Claude Code CLI 2.1.318" in text and "subscription" in text
    )
    # README: every marker next to its value, the live bullets name exactly these rows
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    one = " ".join(readme.split())
    for rid, (value, _) in want.items():
        assert f"{value} [{rid}]" in one, rid
    for shown, rid in re.findall(r"(\S+) \[(R\d+)\]", readme):  # every mention, not just one
        if 12 <= int(rid[1:]) < 24:
            assert shown == want[rid][0], (shown, rid)
    live_markers = {f"R{n}" for n in range(12, 24)}
    marked = {m for m in re.findall(r"\[(R\d+)\]", readme) if int(m[1:]) >= 12}
    assert marked == live_markers | {"R24"}
    assert (
        f"{passed.group(1)} [R24] on a fresh clone of the commit that imported the live run" in one
    )
    assert "271 [R1] tests passed on a fresh clone of the code commit" in one
    assert "not run yet" not in readme and "No live model run exists yet" not in readme
    assert "API-equivalent cost reported by the Claude Code CLI" in one and "not money paid" in one
    # docs/LIVE.md: the table of "What happened" names each value next to its row
    live = (ROOT / "docs" / "LIVE.md").read_text(encoding="utf-8")
    section = live.split("## What happened", 1)[1]
    for rid, (value, _) in want.items():
        assert re.search(rf"\| {re.escape(value)} \| {rid} \|", section), rid
    assert "not run yet" not in live and "run on 2026-12-18" in live
    live_text = " ".join(section.split())
    for phrase in (
        "M01 (label F01, delivery time) cited F01 and F02",
        "M03 (label F03, countries) cited F03, F01 and F02",
        "one run, one model, no repeat, no spread",
        "The scorer stays strict",
        "A looser rule (at least one label entry cited) would count both misses as right",
        "does not switch rules after seeing a run",
        "real customers, an operator in the loop",
        "the Telegram side was the fake session",
        "API-equivalent figure",
    ):
        assert phrase in live_text, phrase
    for phrase in (
        "one run, one model, no repeat, so no spread",
        "M01 (delivery time) cited the delivery time and the delivery cost entries",
        "M03 (countries) cited the countries, the delivery time and the delivery cost entries",
        "an answer must stand on the label's entries only",
        "A looser rule (at least one label entry cited) would count both as right",
        "does not switch rules after seeing a run",
        "real customers, an operator in the loop, or Telegram itself",
    ):
        assert phrase in one, phrase
    decisions = " ".join((ROOT / "docs" / "DECISIONS.md").read_text(encoding="utf-8").split())
    assert "## Why an extra citation counts as a wrong answer" in decisions
    assert (
        "a rule chosen after seeing which messages it saves is no longer a test of anything"
        in decisions
    )


def test_every_stored_decision_and_verdict_is_what_the_scorer_gives_today():
    faq = load_faq()
    by_id = {m.id: m for m in load_messages(faq)}
    rs = rows()
    assert [r["id"] for r in rs] == list(by_id)
    for r in rs:
        m = by_id[r["id"]]
        assert (r["expect"], r["label_faq"], r["label_reason"]) == (
            m.expect,
            list(m.faq),
            m.reason,
        ), r["id"]
        today = judge(m, r["decision"], tuple(r["cited"]))
        assert r["error"] == today, r["id"]
        assert r["correct"] == (today is None), r["id"]
        assert today in (None, WRONG_ANSWER, NEEDLESS)
    # the two misses are the scorer's own count of extra citations, recomputed from the cited ids
    missed = {r["id"]: r for r in rs if not r["correct"]}
    assert set(missed) == {"M01", "M03"}
    assert missed["M01"]["cited"] == ["F01", "F02"] and missed["M01"]["label_faq"] == ["F01"]
    assert missed["M03"]["cited"] == ["F03", "F01", "F02"] and missed["M03"]["label_faq"] == ["F03"]
    for r in missed.values():
        assert r["decision"] == "answer" and r["error"] == WRONG_ANSWER and r["expect"] == "answer"
        assert set(r["label_faq"]) < set(
            r["cited"]
        )  # the label's entries are in it, plus extra ones
    # the looser rule the README names would count both as right (what the scorer is not)
    assert all(set(r["label_faq"]) & set(r["cited"]) for r in missed.values())
    # a message labelled handoff was never answered, and every handoff has a reason
    for r in rs:
        if r["expect"] == "handoff":
            assert r["decision"] == "handoff" and r["reason"], r["id"]
    assert all(r["reason"] for r in rs if r["decision"] == "handoff")
    # the FAQ ids the live replies cite exist
    assert {c for r in rs for c in r["cited"]} <= {e.id for e in faq.entries}


def _paths(value, prefix=""):
    out = set()
    if isinstance(value, dict):
        for k, v in value.items():
            out.add(f"{prefix}/{k}")
            out |= _paths(v, f"{prefix}/{k}")
    elif isinstance(value, list):
        for v in value:
            out |= _paths(v, f"{prefix}[]")
    return out


def test_the_keys_of_the_synthetic_success_envelope_are_in_every_live_envelope():
    fixture = load_json(CAPTURED / "claude-cli-success.synthetic.json")
    envelopes = [e for r in rows() for e in r["envelopes"]]
    assert len(envelopes) == 20
    for env in envelopes:
        assert set(fixture) <= set(env)  # every top-level key of the fixture is in the live capture
        assert env["type"] == "result" and env["subtype"] == "success"
    # nested: the fixture's paths that no live envelope has are exactly these two cache counters
    extra = {
        "/modelUsage/claude-sonnet-5-5/cacheCreationEphemeral1hInputTokens",
        "/modelUsage/claude-sonnet-5-5/cacheCreationEphemeral5mInputTokens",
    }
    for env in envelopes:
        assert _paths(fixture) - _paths(env) == extra
    # and the README says so
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "its top-level keys are all present in every one of the twenty envelopes" in readme
    assert "two nested keys under `modelUsage`" in readme
    meta = load_json(CAPTURED / "claude-cli-success.synthetic.meta.json")
    assert meta["origin"].startswith("synthetic")
