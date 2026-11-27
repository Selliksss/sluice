"""Guardrails, enforced in code.

Every proposed tool call passes through `check()` before it runs. The caller
reads the verdict, never the model's reasoning, so a persuasive instruction
inside an email cannot talk its way past this module. It is data in, verdict
out.

Two outcomes matter:

  BLOCK  the action is refused. Hard rules: unknown merchant, over the
         per-merchant limit, over the remaining monthly budget.
  DEFER  the action is irreversible and otherwise allowed, so it goes to the
         gate and waits for one human approval. It is not executed here.

Anything reversible (reads, lookups, searches, preparing an action) is ALLOW.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Verdict(str, Enum):
    ALLOW = "ALLOW"
    BLOCK = "BLOCK"
    DEFER = "DEFER"


# Tools that move money or destroy something. Irreversible, always gated.
IRREVERSIBLE = {"pay", "cancel", "switch_plan", "delete"}


@dataclass
class Ledger:
    """What Sluice already knows: past charges and this month's spend."""
    past: dict = field(default_factory=dict)  # merchant -> last amount
    spent_this_month: float = 0.0

    def remaining(self, budget: float) -> float:
        return round(budget - self.spent_this_month, 2)


def is_irreversible(tool: str) -> bool:
    return tool in IRREVERSIBLE


def check(tool: str, args: dict, ledger: Ledger, cfg) -> tuple[Verdict, str]:
    """The policy engine. No model output is read as an instruction."""
    if not is_irreversible(tool):
        return Verdict.ALLOW, "reversible action"

    from .merchants import canon

    merchant = canon(args.get("merchant", ""), cfg.root)
    amount = float(args.get("amount") or 0)

    if cfg.allowlist and merchant not in cfg.allowlist:
        return Verdict.BLOCK, f"merchant '{merchant}' is not on the allowlist"

    if amount > cfg.per_merchant_limit:
        return Verdict.BLOCK, (
            f"amount {amount:.2f} is over the per-merchant limit "
            f"{cfg.per_merchant_limit:.2f}"
        )

    remaining = ledger.remaining(cfg.budget_monthly)
    if amount > remaining:
        return Verdict.BLOCK, (
            f"amount {amount:.2f} is over the remaining monthly budget "
            f"{remaining:.2f}"
        )

    return Verdict.DEFER, (
        f"irreversible action within limits, waiting for one approval "
        f"(threshold {cfg.approval_threshold:.2f})"
    )
