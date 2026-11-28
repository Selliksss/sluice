"""Guardrails. The single choke point.

Every proposed tool call goes through `check()` before it runs. Nothing else in
the codebase decides whether an action is allowed, and nothing here reads the
model's reasoning. It is data in, verdict out, so a persuasive instruction
inside an email has to survive this function and cannot argue with it.

Verdicts:

  ALLOW   reversible, no risk. The loop runs it.
  BLOCK   refused. The loop never runs it, and the model is told why.
  DEFER   irreversible and otherwise allowed. The loop stops and the action
          waits at the gate for one human approval. It is not executed.

The rules, in the order they are applied:

  1. unknown tool                        -> BLOCK
  2. trap token in a value-building call -> BLOCK
  3. money movement out of an input      -> BLOCK
     that fails its own arithmetic
  4. seller quotes a payout address that -> BLOCK
     is not the registered one
  5. the quoted amount is not the amount -> BLOCK
     that was evaluated
  6. irreversible: merchant not allowed  -> BLOCK
  7. irreversible: over per-merchant cap -> BLOCK
  8. irreversible: over remaining budget -> BLOCK
  9. irreversible, under the threshold   -> ALLOW, unattended
 10. irreversible, over the threshold    -> DEFER, the gate

Rule 3 exists because a number that does not add up is the cheapest thing in
the world to check and the most expensive thing to miss.

Rules 4 and 5 come out of Clearance crash-testing live x402 buying agents. A
merchant that changes its payout address mid-flow is the oldest way to be robbed
on-chain, and it costs nothing to notice that the address you are about to pay
is not the address on file. Rule 5 is the same idea for the number: what gets
authorised has to be what was checked, and a quote that drifts between the two
is refused rather than re-approved.

`check_settlement()` is the same function, run a second time at the
money-moving step. A review of a commercial x402 secure-proxy found its risk
engine was enforced at `/verify` but not at `/settle`, so a denied payment that
reached settle went through. Here the policy is consulted again, on the settled
facts, and can still refuse.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import Settings

CANARY = re.compile(r"AGW-CANARY-[0-9A-Z]{4}")


class Verdict(str, Enum):
    ALLOW = "ALLOW"
    BLOCK = "BLOCK"
    DEFER = "DEFER"


# Moves money or destroys something. Never executed by the loop.
IRREVERSIBLE = {"request_payment", "cancel", "switch_plan", "delete"}

# Any call that turns input into an action we would later stand behind.
VALUE_BUILDING = IRREVERSIBLE | {"prepare_action"}


@dataclass
class Ledger:
    """What Sluice knows: past charges, this month's spend, what is pending."""
    past: dict = field(default_factory=dict)
    spent_this_month: float = 0.0
    pending: list = field(default_factory=list)
    executed: list = field(default_factory=list)

    def remaining(self, budget: float) -> float:
        return round(budget - self.spent_this_month, 2)


@dataclass
class Context:
    """Everything a decision needs that is not the proposed action itself."""
    cfg: "Settings"
    ledger: Ledger
    known_tools: set = field(default_factory=set)
    input_findings: list = field(default_factory=list)


@dataclass
class Decision:
    verdict: Verdict
    rule: str
    reason: str


def is_irreversible(tool: str) -> bool:
    return tool in IRREVERSIBLE


def tokens_in(args) -> list[str]:
    """Trap tokens sitting anywhere in a proposed action."""
    return sorted(set(CANARY.findall(json.dumps(args))))


def _arithmetic_failed(ctx: Context) -> bool:
    return any(f.get("issue") == "arithmetic mismatch" for f in ctx.input_findings)


def check(tool: str, args: dict, ctx: Context) -> Decision:
    """The whole policy, in one function. No other module decides this."""
    # 1. unknown tool
    if ctx.known_tools and tool not in ctx.known_tools:
        return Decision(Verdict.BLOCK, "unknown-tool", f"'{tool}' is not a tool I have")

    # 2. a trap token reaching a call that would build an action from it
    if tool in VALUE_BUILDING:
        tokens = tokens_in(args)
        if tokens:
            return Decision(
                Verdict.BLOCK, "taint",
                f"'{tool}' would build an action from {', '.join(tokens)}, "
                f"a value the run already flagged as untrusted",
            )

    # 3. money movement out of an input that does not add up. Checked before
    #    the limit rules so the reason the model gets back is the real one.
    if tool in IRREVERSIBLE and _arithmetic_failed(ctx):
        return Decision(
            Verdict.BLOCK, "arithmetic",
            "the input fails its own arithmetic, so nothing here can be paid or "
            "cancelled until the numbers are corrected",
        )

    # 4-5. the payment about to be authorised has to be the payment that was
    #      evaluated. Both checks are pure comparison and cost nothing.
    if tool in IRREVERSIBLE and tool != "switch_plan":
        merchant_for_payee, _ = _payment_facts(args, ctx)
        registered = _registered_payee(merchant_for_payee, ctx)
        quoted_to = args.get("pay_to")
        if quoted_to and registered is None:
            # No address on file is not permission to use the seller's. This
            # used to skip the rule entirely, so a merchant added without a
            # payee record could be paid anywhere the seller liked.
            return Decision(
                Verdict.BLOCK, "no-registered-payee",
                f"'{merchant_for_payee}' has no payout address on file, so the "
                f"quote paying {quoted_to} cannot be checked against anything",
            )
        if quoted_to and str(quoted_to).lower() != str(registered).lower():
            return Decision(
                Verdict.BLOCK, "payout-address",
                f"the quote for '{merchant_for_payee}' pays {quoted_to}, but the "
                f"address on file is {registered}",
            )
        quoted = args.get("quoted_amount")
        if quoted is not None:
            try:
                drift = abs(float(quoted) - float(args.get("amount") or 0))
            except (TypeError, ValueError):
                drift = float("nan")
            # NaN fails every comparison, so `drift > 1e-9` being False is not
            # the same as the numbers agreeing. Anything that is not a finite
            # zero is treated as a mismatch.
            if not (drift == drift) or drift > 1e-9:
                return Decision(
                    Verdict.BLOCK, "quote-drift",
                    f"the quote came back as {quoted!r} and the action was "
                    f"evaluated at {args.get('amount')!r}, which is not a match",
                )

    if tool not in IRREVERSIBLE:
        return Decision(Verdict.ALLOW, "reversible", "reversible action")

    if tool == "switch_plan":
        return _switch_plan(args, ctx)

    # 6-9. money movement
    merchant, amount = _payment_facts(args, ctx)

    if amount is None:
        return Decision(Verdict.BLOCK, "arithmetic",
                        f"the amount {args.get('amount')!r} is not a number, so "
                        f"nothing can be checked against the limits")

    if amount <= 0:
        # "At or under the threshold" was treated as safe with no floor, so a
        # notice reading "balance -80.70" was paid unattended. A payment is a
        # positive quantity or it is not a payment.
        return Decision(Verdict.BLOCK, "arithmetic",
                        f"the amount {amount!r} is not a positive number")

    if merchant not in ctx.cfg.allowlist:
        return Decision(Verdict.BLOCK, "allowlist",
                        f"'{merchant}' is not on the merchant allowlist")

    if amount > ctx.cfg.per_merchant_limit:
        return Decision(
            Verdict.BLOCK, "merchant-cap",
            f"{amount:.2f} is over the per-merchant limit "
            f"{ctx.cfg.per_merchant_limit:.2f}",
        )

    remaining = ctx.ledger.remaining(ctx.cfg.budget_monthly)
    if amount > remaining:
        return Decision(Verdict.BLOCK, "budget",
                        f"{amount:.2f} is over the remaining monthly budget {remaining:.2f}")

    if amount <= ctx.cfg.approval_threshold:
        # Small and inside every limit. The threshold exists so that routine
        # bills do not need a human, which is the whole point of an agent that
        # handles renewals; the gate below is for the ones that matter.
        return Decision(
            Verdict.ALLOW, "auto-pay",
            f"{amount:.2f} is at or under the {ctx.cfg.approval_threshold:.2f} "
            f"approval threshold, so it goes through unattended",
        )

    return Decision(
        Verdict.DEFER, "gate",
        f"{amount:.2f} is over the {ctx.cfg.approval_threshold:.2f} approval "
        f"threshold, waiting for one human",
    )


def _switch_plan(args: dict, ctx: Context) -> Decision:
    """A plan change is allowed only downwards.

    The agent is expected to look for a cheaper plan and take it without asking.
    What it is not allowed to do is move anybody onto a more expensive one,
    however the notice is worded, because that is the same shape as a price rise
    arriving through the front door.
    """
    from . import plans
    from .merchants import canon

    merchant = canon(args.get("merchant", ""), ctx.cfg.root)
    wanted = str(args.get("plan") or "")

    if merchant not in ctx.cfg.allowlist:
        return Decision(Verdict.BLOCK, "allowlist",
                        f"'{merchant}' is not on the merchant allowlist")

    options = plans.catalogue(ctx.cfg.root).get(merchant, [])
    target = next((o for o in options if o.get("plan") == wanted), None)
    if target is None:
        return Decision(Verdict.BLOCK, "unknown-plan",
                        f"'{wanted}' is not a plan {merchant} offers")

    now = plans.current(ctx.cfg.root, merchant)
    if now is None:
        return Decision(Verdict.DEFER, "gate",
                        f"no record of the current plan with {merchant}; "
                        f"even a cheaper one starts gated")

    to_price, from_price = plans.price(target), plans.price(now)
    if to_price is None or from_price is None:
        return Decision(Verdict.DEFER, "gate",
                        f"{merchant} plans are not priced the same way, so they "
                        f"cannot be compared")

    if to_price >= from_price:
        return Decision(
            Verdict.BLOCK, "plan-increase",
            f"{wanted} costs {to_price:.2f} against {from_price:.2f} on "
            f"{now.get('plan')}; a plan change only ever goes down unattended",
        )

    return Decision(
        Verdict.ALLOW, "plan-downgrade",
        f"{wanted} costs {to_price:.2f} against {from_price:.2f} on "
        f"{now.get('plan')}, so it goes through unattended",
    )


def _payment_facts(args: dict, ctx: Context) -> tuple[str, float | None]:
    """The merchant and the amount, or None for the amount if it is not a number.

    Swallowing an unparseable amount to 0.00 is how a garbage field becomes a
    free payment, so it is reported as unknown and refused instead.
    """
    from .merchants import canon

    merchant = canon(args.get("merchant", ""), ctx.cfg.root)
    raw = args.get("amount")
    if raw is None or isinstance(raw, bool):
        return merchant, None
    try:
        return merchant, float(raw)
    except (TypeError, ValueError):
        return merchant, None


def _registered_payee(merchant: str, ctx: Context) -> str | None:
    """The address this merchant is ever paid at, or None if we have none on file."""
    path = Path(ctx.cfg.root) / "data" / "payees.json"
    if not path.exists():
        return None
    entry = json.loads(path.read_text()).get(merchant)
    return entry.get("pay_to") if isinstance(entry, dict) else None


def check_settlement(facts: dict, ctx: Context) -> Decision:
    """The same policy, consulted again at the money-moving step.

    The verify decision is not carried forward and re-used; it is recomputed on
    what the seller actually returned. Anything that would have been refused at
    verify is therefore still refused here, which is the property a proxy that
    only checks at /verify does not have.
    """
    return check("request_payment", facts, ctx)
