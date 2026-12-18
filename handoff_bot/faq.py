"""The FAQ the model may answer from: id, question, answer text (faq.yaml)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

FAQ_PATH = Path(__file__).with_name("faq.yaml")
ID = re.compile(r"F\d{2}")


class FaqError(ValueError):
    """The FAQ file is not a list of entries with unique ids."""


@dataclass(frozen=True)
class Entry:
    id: str
    question: str
    answer: str


@dataclass(frozen=True)
class Faq:
    entries: tuple[Entry, ...]

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(e.id for e in self.entries)

    def get(self, entry_id: str) -> Entry | None:
        return next((e for e in self.entries if e.id == entry_id), None)


def parse_faq(text: str) -> Faq:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise FaqError(f"the FAQ is not valid YAML: {type(exc).__name__}") from None
    if not isinstance(data, list) or not data:
        raise FaqError("the FAQ must be a non-empty list of entries")
    entries = []
    for i, item in enumerate(data, 1):
        if not isinstance(item, dict) or set(item) != {"id", "question", "answer"}:
            raise FaqError(f"entry {i} must have exactly id, question and answer")
        if not all(isinstance(v, str) and v.strip() for v in item.values()):
            raise FaqError(f"entry {i} holds an empty or non-text field")
        if not ID.fullmatch(item["id"]):
            raise FaqError(f"entry {i} has a bad id (expected F and two digits)")
        entries.append(Entry(item["id"], item["question"].strip(), item["answer"].strip()))
    ids = [e.id for e in entries]
    if len(set(ids)) != len(ids):
        raise FaqError("the FAQ has a duplicate id")
    return Faq(tuple(entries))


def load_faq(path: Path = FAQ_PATH) -> Faq:
    try:
        return parse_faq(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise FaqError(f"cannot read {path.name}: {type(exc).__name__}") from None
