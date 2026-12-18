"""Shared test helpers (imported as tests.helpers)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURED = Path(__file__).parent / "fixtures" / "captured"
TELEGRAM = Path(__file__).parent / "fixtures" / "telegram"
BAD = Path(__file__).parent / "bad_samples"
# the raw files of the fix round; results/20261218-offline holds those of the first code commit
RAW = ROOT / "results" / "20261218-offline-fix"


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_captured(name: str) -> dict:
    return load_json(CAPTURED / name)


def run(coro):
    return asyncio.run(coro)


def reply(
    answer="Standard delivery takes 3 to 5 working days.",
    confidence=0.9,
    faq_ids=("F01",),
    handoff=False,
    handoff_reason=None,
) -> str:
    """A model reply text in the strict shape; override a field to make it bad."""
    return json.dumps(
        {
            "answer": answer,
            "confidence": confidence,
            "faq_ids": list(faq_ids),
            "handoff": handoff,
            "handoff_reason": handoff_reason,
        }
    )
