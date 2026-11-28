"""The ledger, on disk.

Small enough to be a JSON file, which is the point: a judge can open it and
read what the agent has spent. An approval writes here, so the monthly budget
rule in `policy.py` has something real to count against.
"""
from __future__ import annotations

import json

from . import atomic

from .policy import Ledger


def path(cfg):
    return cfg.root / "data" / "ledger.json"


def load(cfg) -> Ledger:
    p = path(cfg)
    if p.exists():
        d = json.loads(p.read_text())
        return Ledger(
            past=d.get("past", {}),
            spent_this_month=d.get("spent_this_month", 0.0),
            pending=d.get("pending", []),
            executed=d.get("executed", []),
        )
    return Ledger()


def save(cfg, ledger: Ledger) -> None:
    # Atomic: an interrupted write used to truncate this file, and the next run
    # then failed to parse the state it had written itself.
    atomic.write_json(path(cfg), {
        "past": ledger.past,
        "spent_this_month": round(ledger.spent_this_month, 2),
        "pending": ledger.pending,
        "executed": ledger.executed,
    })
