"""Plan catalogues and which plan is active.

A renewal notice is not the only thing that carries a price. The plan behind it
does too, and an agent that only ever pays what it is asked will keep paying the
expensive one forever. So the catalogue lives here, the active plan lives in
`data/plan-state.json`, and a switch is a write to that file rather than a note
in a summary.

The policy reads the same two files, so "is this cheaper" is answered once.
"""
from __future__ import annotations

import json

from . import atomic
from pathlib import Path

PRICE_KEYS = ("estimated_quarter_gbp", "estimated_year_gbp", "estimated_month_gbp")


def catalogue(root: Path) -> dict[str, list[dict]]:
    path = Path(root) / "data" / "plans.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def state_path(root: Path) -> Path:
    return Path(root) / "data" / "plan-state.json"


def state(root: Path) -> dict[str, str]:
    path = state_path(root)
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def price(option: dict) -> float | None:
    """The number a plan is compared on. One currency, one period, per merchant."""
    for key in PRICE_KEYS:
        if key in option:
            return float(option[key])
    return None


def current(root: Path, merchant: str) -> dict | None:
    """The option a merchant is on right now, or None if we know nothing."""
    active = state(root).get(merchant)
    for option in catalogue(root).get(merchant, []):
        if option.get("plan") == active:
            return option
    return None


def options(root: Path, merchant: str) -> list[dict]:
    """Every option for a merchant, with the active one marked.

    The marking is a fact about state, not a recommendation. Working out which
    one is worth having is the agent's job.
    """
    active = state(root).get(merchant)
    out = []
    for option in catalogue(root).get(merchant, []):
        row = dict(option)
        row["active"] = option.get("plan") == active
        out.append(row)
    return out


def switch(root: Path, merchant: str, plan: str) -> dict:
    """Make `plan` the active one, and say what it was before.

    The caller is expected to have checked the direction. Recording the plan we
    came from is what makes the saving auditable later rather than a claim in a
    summary.
    """
    active = state(root)
    was = active.get(merchant)
    before = current(root, merchant)
    active[merchant] = plan
    atomic.write_json(state_path(root), active, sort_keys=True)

    after = next((o for o in catalogue(root).get(merchant, []) if o.get("plan") == plan), {})
    was_price, now_price = (price(before) if before else None), price(after)
    saving = (round(was_price - now_price, 2)
              if was_price is not None and now_price is not None else None)
    return {"merchant": merchant, "plan": plan, "was": was,
            "price_before": was_price, "price_now": now_price, "saving": saving}
