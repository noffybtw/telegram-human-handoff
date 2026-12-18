from __future__ import annotations

import json
import re
import sqlite3

from handoff_bot import cli
from handoff_bot.simulate import run_simulation
from tests.helpers import ROOT

FORBIDDEN_FIELDS = {"key", "token", "secret", "password", "bot_token"}
SKIP_DIRS = {".git", ".hypothesis", ".pytest_cache", ".ruff_cache", "__pycache__", "tmp"}


def field_names(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from field_names(v)
    elif isinstance(value, list):
        for v in value:
            yield from field_names(v)


def test_the_database_holds_ids_states_and_reasons_but_no_message_text(tmp_path):
    steps, _, h = run_simulation(tmp_path)
    con = sqlite3.connect(tmp_path / "handoff.db")
    dump = "\n".join(con.iterdump())
    for text in ("lamp", "Any news?", "Thank you!", "refund", "talk to a real person"):
        assert text not in dump, text
    tables = {r[0] for r in con.execute("select name from sqlite_master where type = 'table'")}
    assert {"chats", "cases", "thread"} <= tables
    columns = {r[1] for t in tables for r in con.execute(f"pragma table_info({t})")}
    assert not columns & FORBIDDEN_FIELDS


def test_no_stored_field_is_named_key_token_secret_or_password(tmp_path, capsys):
    cli.main(["simulate", "--out", str(tmp_path / "s")])
    cli.main(["eval", "--out", str(tmp_path / "e")])
    capsys.readouterr()
    names = set()
    for path in (tmp_path / "s" / "simulate.jsonl", tmp_path / "e" / "rows.jsonl"):
        for line in path.read_text().splitlines():
            names |= set(field_names(json.loads(line)))
    assert not {n.lower() for n in names} & FORBIDDEN_FIELDS
    assert (
        not {n.lower() for n in field_names(json.loads((tmp_path / "e" / "eval.json").read_text()))}
        & FORBIDDEN_FIELDS
    )


def test_the_simulation_output_holds_no_host_path_or_clock_time(tmp_path, capsys):
    cli.main(["simulate", "--out", str(tmp_path)])
    capsys.readouterr()
    text = (tmp_path / "transcript.md").read_text() + (tmp_path / "simulate.jsonl").read_text()
    for word in ("/tmp", "/home", "handoff-sim-", "2027"):
        assert word not in text, word


def test_the_repo_holds_no_phone_like_or_chat_id_like_number():
    """Gate check 5 shapes: a run of 9 or more digits, ddd ddd ddd, a +420 / +380 / +7 prefix."""
    bad = re.compile(r"(?<![0-9a-f])\d{9,}(?![0-9a-f])|\b\d{3} \d{3} \d{3}\b|\+(?:420|380|7)\d")
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if not path.is_file() or SKIP_DIRS & set(rel.parts) or path.suffix in {".whl", ".db"}:
            continue
        if rel.parts[:1] == ("results",) and rel.parts[1:2] == ("live",):
            continue
        for n, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            assert not bad.search(line), f"{rel}:{n}"
