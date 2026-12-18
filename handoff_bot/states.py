"""SQLite state machine of every chat: bot -> waiting -> human -> bot, legal moves only.

`bot` = the model answers; `waiting` = a case is open and nobody took it; `human` = an operator
took it. A case is closed back to `bot` (an open case may be closed by any operator, a taken case
only by the one who took it). While a chat is not in `bot`, no model call is made (bot.py asks
`state()` first). Every write is one `BEGIN IMMEDIATE` transaction on its own connection, so two
operators pressing Take at once cannot both win: the loser gets `TakeResult(won=False)`.
No message text is stored, only ids, states, reasons, times and the bot's own close notes.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

BOT, WAITING, HUMAN = "bot", "waiting", "human"
STATES = (BOT, WAITING, HUMAN)
LEGAL = frozenset({(BOT, WAITING), (WAITING, HUMAN), (HUMAN, BOT), (WAITING, BOT)})
OPEN, TAKEN, CLOSED = "open", "taken", "closed"
SYSTEM = 0  # the operator id of a close made by the bot itself (no Telegram user has id 0)

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
  chat_id INTEGER PRIMARY KEY,
  state TEXT NOT NULL CHECK (state IN ('bot', 'waiting', 'human')),
  case_id INTEGER,
  updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open', 'taken', 'closed')),
  reason TEXT NOT NULL,
  operator_id INTEGER,
  card_message_id INTEGER,
  opened TEXT NOT NULL,
  taken TEXT,
  closed TEXT,
  note TEXT
);
CREATE TABLE IF NOT EXISTS thread (
  message_id INTEGER PRIMARY KEY,
  case_id INTEGER NOT NULL
);
"""


class IllegalTransition(Exception):
    """A move the state machine does not allow (for example bot -> human)."""


def check_transition(old: str, new: str) -> None:
    if (old, new) not in LEGAL:
        raise IllegalTransition(f"{old} -> {new}")


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Case:
    id: int
    chat_id: int
    status: str
    reason: str
    operator_id: int | None
    card_message_id: int | None
    note: str | None = None  # why the bot itself closed the case (SYSTEM), else None


@dataclass(frozen=True)
class TakeResult:
    won: bool
    case: Case | None
    why: str  # "taken" when won, else "already_taken" | "closed" | "missing"


@dataclass(frozen=True)
class CloseResult:
    ok: bool
    case: Case | None
    why: str  # "closed" when ok, else "not_yours" | "already_closed" | "missing"


def _case(row) -> Case | None:
    return None if row is None else Case(*row)


CASE_COLUMNS = "id, chat_id, status, reason, operator_id, card_message_id, note"


class Store:
    def __init__(self, path: Path, now: Callable[[], str] = utc_now, timeout_s: float = 10.0):
        self.path = Path(path)
        self.now = now
        self.timeout_s = timeout_s
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._tx() as con:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    con.execute(statement)

    @contextlib.contextmanager
    def _tx(self):
        con = sqlite3.connect(self.path, timeout=self.timeout_s, isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
            except BaseException:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")
        finally:
            con.close()

    # --- reads ---------------------------------------------------------------------------
    def state(self, chat_id: int) -> str:
        with self._tx() as con:
            return self._state(con, chat_id)

    def current_case(self, chat_id: int) -> Case | None:
        with self._tx() as con:
            row = con.execute(
                f"SELECT {CASE_COLUMNS} FROM cases WHERE id = "
                "(SELECT case_id FROM chats WHERE chat_id = ?)",
                (chat_id,),
            ).fetchone()
        return _case(row)

    def case(self, case_id: int) -> Case | None:
        with self._tx() as con:
            return self._get(con, case_id)

    def case_for_message(self, message_id: int) -> Case | None:
        """The case a message of the operator thread belongs to (the card or a forwarded line)."""
        with self._tx() as con:
            row = con.execute(
                "SELECT case_id FROM thread WHERE message_id = ?", (message_id,)
            ).fetchone()
            return None if row is None else self._get(con, row[0])

    def cases(self) -> list[Case]:
        with self._tx() as con:
            rows = con.execute(f"SELECT {CASE_COLUMNS} FROM cases ORDER BY id").fetchall()
        return [Case(*r) for r in rows]

    # --- writes --------------------------------------------------------------------------
    def open_case(self, chat_id: int, reason: str) -> Case:
        """bot -> waiting with a new case; IllegalTransition when the chat is not in `bot`."""
        with self._tx() as con:
            old = self._state(con, chat_id)
            check_transition(old, WAITING)
            cur = con.execute(
                "INSERT INTO cases (chat_id, status, reason, opened) VALUES (?, ?, ?, ?)",
                (chat_id, OPEN, reason, self.now()),
            )
            self._move(con, chat_id, WAITING, cur.lastrowid)
            return self._get(con, cur.lastrowid)

    def set_card(self, case_id: int, message_id: int) -> None:
        with self._tx() as con:
            con.execute("UPDATE cases SET card_message_id = ? WHERE id = ?", (message_id, case_id))
            con.execute("INSERT OR REPLACE INTO thread VALUES (?, ?)", (message_id, case_id))

    def add_thread(self, case_id: int, message_id: int) -> None:
        with self._tx() as con:
            con.execute("INSERT OR REPLACE INTO thread VALUES (?, ?)", (message_id, case_id))

    def take(self, case_id: int, operator_id: int) -> TakeResult:
        """waiting -> human for the first operator; every other caller loses."""
        with self._tx() as con:
            case = self._get(con, case_id)
            if case is None:
                return TakeResult(False, None, "missing")
            won = con.execute(
                "UPDATE cases SET status = ?, operator_id = ?, taken = ? "
                "WHERE id = ? AND status = ?",
                (TAKEN, operator_id, self.now(), case_id, OPEN),
            )
            if won.rowcount != 1:
                why = "closed" if case.status == CLOSED else "already_taken"
                return TakeResult(False, case, why)
            self._move(con, case.chat_id, HUMAN, case_id)
            return TakeResult(True, self._get(con, case_id), "taken")

    def close_case(self, case_id: int, operator_id: int, note: str | None = None) -> CloseResult:
        """human -> bot (or waiting -> bot) for the case; a taken case only by its operator.
        `note` (stored with the case) says why the bot itself closed it."""
        with self._tx() as con:
            case = self._get(con, case_id)
            if case is None:
                return CloseResult(False, None, "missing")
            if case.status == CLOSED:
                return CloseResult(False, case, "already_closed")
            if case.status == TAKEN and case.operator_id != operator_id:
                return CloseResult(False, case, "not_yours")
            con.execute(
                "UPDATE cases SET status = ?, closed = ?, note = ? WHERE id = ?",
                (CLOSED, self.now(), note, case_id),
            )
            self._move(con, case.chat_id, BOT, None)
            return CloseResult(True, self._get(con, case_id), "closed")

    # --- inside a transaction ------------------------------------------------------------
    def _get(self, con, case_id: int) -> Case | None:
        row = con.execute(f"SELECT {CASE_COLUMNS} FROM cases WHERE id = ?", (case_id,)).fetchone()
        return _case(row)

    def _state(self, con, chat_id: int) -> str:
        row = con.execute("SELECT state FROM chats WHERE chat_id = ?", (chat_id,)).fetchone()
        return BOT if row is None else row[0]

    def _move(self, con, chat_id: int, new: str, case_id: int | None) -> None:
        check_transition(self._state(con, chat_id), new)
        con.execute(
            "INSERT INTO chats (chat_id, state, case_id, updated) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET state = excluded.state, "
            "case_id = excluded.case_id, updated = excluded.updated",
            (chat_id, new, case_id, self.now()),
        )
