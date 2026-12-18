"""Hard cap on live calls: one line per counted CLI start in a counter file, under a lock.

The same file (the calls ledger) also gets one result line per start that came back with a CLI
envelope: `done` = the start's `n`, its `duration_ms` and its `cost_usd` (rounded at write time).
Only start lines (the ones with a `kind`) count against the cap.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
from collections.abc import Callable
from pathlib import Path

from .base import BudgetExceeded, RetryLimitReached, scrub

HARD_CAP = 25  # docs/LIVE.md: 20 answer calls + up to 5 retries; there are no repair calls


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def of_kind(line_kind: str, kind: str) -> bool:
    """A start belongs to `kind` when it is that call or its retry (`retry:<kind>`)."""
    return line_kind in (kind, f"retry:{kind}")


def is_retry(line_kind: str) -> bool:
    return line_kind.startswith("retry:")


def is_start(line: dict) -> bool:
    """A start line of the ledger (result lines have `done` and no `kind`)."""
    return "kind" in line


class CallBudget:
    """Refuses start N+1 of a cap of N. Every kind counts: the answer calls and their retries.

    With `max_retries` set, a retry start (`retry:<kind>`, whatever the kind) past that many is
    refused too (RetryLimitReached: the message goes to a person, the batch goes on). Count and
    append happen under one exclusive `flock`, so two processes on one counter file cannot both
    take the last slot. `pause` is a test hook between the count and the append.
    """

    def __init__(
        self,
        path: Path,
        cap: int,
        now: Callable[[], str] = utc_now,
        max_retries: int | None = None,
        pause: Callable[[], None] = lambda: None,
    ):
        if not 0 <= cap <= HARD_CAP:
            raise ValueError(f"cap must be between 0 and {HARD_CAP}, got {cap}")
        self.path = Path(path)
        self.cap = cap
        self.now = now
        self.max_retries = max_retries
        self.pause = pause

    def all_lines(self) -> list[dict]:
        if not self.path.is_file():
            return []
        text = self.path.read_text(encoding="utf-8")
        return [json.loads(x) for x in text.splitlines() if x.strip()]

    def lines(self) -> list[dict]:
        """The start lines, one per counted start."""
        return [x for x in self.all_lines() if is_start(x)]

    def results(self) -> list[dict]:
        """The result lines: duration and cost of the starts that came back with an envelope."""
        return [x for x in self.all_lines() if not is_start(x)]

    def used(self) -> int:
        return len(self.lines())

    def used_of_kind(self, kind: str) -> int:
        """Starts of that kind, its retries included."""
        return sum(1 for line in self.lines() if of_kind(line.get("kind", ""), kind))

    @contextlib.contextmanager
    def _locked(self):
        """The ledger open for appending under an exclusive `flock`, with every line read."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                fh.seek(0)
                yield fh, [json.loads(line) for line in fh if line.strip()]
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def spend(self, kind: str, model: str, item: str = "") -> int:
        with self._locked() as (fh, everything):
            lines = [x for x in everything if is_start(x)]
            used = len(lines)
            retries = sum(1 for x in lines if is_retry(x.get("kind", "")))
            # the retry limit first: a refused retry hands one message to a person, while the cap
            # stops the whole batch, and the last call of a run can meet both at once
            if self.max_retries is not None and is_retry(kind) and retries >= self.max_retries:
                raise RetryLimitReached(f"retry limit {self.max_retries} reached")
            if used >= self.cap:
                raise BudgetExceeded(f"live-call cap {self.cap} reached ({used} counted calls)")
            self.pause()
            n = used + 1
            fh.seek(0, 2)
            entry = {"n": n, "kind": kind, "model": model, "item": item, "ts": self.now()}
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
            fh.flush()
        return n

    def settle(self, n: int, duration_ms: int | None, cost_usd: float | None) -> None:
        """The result line of start n (scrubbed: the cost is rounded at write time)."""
        entry = {"done": n, "duration_ms": duration_ms, "cost_usd": cost_usd, "ts": self.now()}
        with self._locked() as (fh, _):
            fh.seek(0, 2)
            fh.write(json.dumps(scrub(entry), sort_keys=True) + "\n")
            fh.flush()
