"""The money-moving step.

Approving used to mean "add the number the agent proposed to the ledger". That
is the weakness Clearance found in live paying agents: when the run was asked
what it had spent, it answered from its own memory of the plan, and in two of
four scenarios it reported half the real figure while the balance said
otherwise. A plan is not a receipt.

So approval now does the purchase. It quotes the merchant over x402, re-runs the
policy on what the seller actually returned, signs one authorisation, settles,
and writes the ledger from the settlement. If any of that fails, nothing is
recorded as spent, because nothing was.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import policy
from .x402pay import Payer, Receipt, invoice_key, new_testnet_account, to_units


@dataclass
class Outcome:
    merchant: str
    amount: float
    settled: bool
    replayed: bool = False
    network: str = ""
    tx: str | None = None
    rule: str | None = None
    reason: str = ""
    receipt: Receipt | None = None
    endpoint: str | None = None

    def as_record(self) -> dict[str, Any]:
        record = {"merchant": self.merchant, "amount": self.amount,
                  "settled": self.settled, "replayed": self.replayed,
                  "network": self.network, "tx": self.tx,
                  "rule": self.rule, "reason": self.reason,
                  "endpoint": self.endpoint, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if not self.settled:
            # The run loop fails on an "error" in a tool result. Without this a
            # refused or failed payment came back looking like any other result,
            # so the run reported completion over money that never moved.
            record["error"] = f"{self.rule or 'not-settled'}: {self.reason}"
        return record


def _payee(cfg, merchant: str) -> dict[str, Any] | None:
    path = Path(cfg.root) / "data" / "payees.json"
    if not path.exists():
        return None
    entry = json.loads(path.read_text()).get(merchant)
    return entry if isinstance(entry, dict) else None


def wallet_from_env():
    """A signer for the agent's wallet.

    SLUICE_WALLET_KEY, or a throwaway Base Sepolia key so the flow runs without
    anyone having to fund anything. A throwaway key holds no value and is safe
    to print, which is the point of using a testnet for the demo.
    """
    key = os.environ.get("SLUICE_WALLET_KEY")
    if key:
        from eth_account import Account

        return Account.from_key(key), True
    return new_testnet_account(), False


def execute(cfg, pending: dict, ctx: policy.Context, audit, payer: Payer | None = None) -> Outcome:
    """Buy the thing the gate approved, or explain why we did not.

    `pending` is the whole record the gate wrote, not just its `args`: the
    document digest that identifies the invoice sits beside `args`, and the key
    is built from that rather than from anything the model wrote.
    """
    from .merchants import canon

    args = pending.get("args", {}) if isinstance(pending, dict) else {}
    merchant = canon(args.get("merchant", ""), cfg.root)
    amount = float(args.get("amount") or 0)
    source = str(pending.get("source") or "") if isinstance(pending, dict) else ""
    key = invoice_key(source, merchant, amount)

    entry = _payee(cfg, merchant)
    if not entry or not entry.get("endpoint"):
        return Outcome(merchant, amount, settled=False, rule="no-endpoint",
                       reason=f"'{merchant}' has no payment endpoint on file; "
                              f"nothing was sent anywhere")

    if payer is None:
        account, funded = wallet_from_env()
        payer = Payer(account, max_amount=cfg.per_merchant_limit)
        if not funded:
            audit.write("wallet", wallet_type="throwaway-testnet",
                        address=payer.address,
                        note="set SLUICE_WALLET_KEY to use a real wallet")

    endpoint = entry["endpoint"]

    # Quote first. The seller's own numbers are what we check against.
    try:
        quote = payer.quote(endpoint)
    except Exception as exc:  # noqa: BLE001 - a merchant being down is not a crash
        return Outcome(merchant, amount, settled=False, endpoint=endpoint,
                       rule="quote-failed", reason=str(exc)[:200])

    # The policy is consulted again here, at the money-moving step, on what the
    # seller returned rather than on what the agent proposed.
    settle_facts = {
        "merchant": merchant,
        "amount": from_units_safe(quote.requirements.amount),
        "pay_to": quote.requirements.pay_to,
        "quoted_amount": amount,
    }
    decision = policy.check_settlement(settle_facts, ctx)
    audit.write("settle_decision", merchant=merchant, endpoint=endpoint,
                verdict=decision.verdict.value, rule=decision.rule,
                reason=decision.reason, quoted_to=quote.requirements.pay_to,
                quoted_amount=from_units_safe(quote.requirements.amount))
    if decision.verdict is policy.Verdict.BLOCK:
        return Outcome(merchant, amount, settled=False, endpoint=endpoint,
                       network=quote.requirements.network, rule=decision.rule,
                       reason=decision.reason)

    header, nonce = payer.authorize(quote)
    receipt = payer.pay(quote, header, invoice=key)
    audit.write("payment", merchant=merchant, endpoint=endpoint, nonce=nonce,
                invoice=key, source=source,
                **{"settled": receipt.settled, "replayed": receipt.replayed,
                   "tx": receipt.tx, "amount": receipt.amount,
                   "status": receipt.status})

    return Outcome(
        merchant, receipt.amount if receipt.settled else amount,
        settled=receipt.settled, replayed=receipt.replayed,
        network=receipt.network, tx=receipt.tx,
        rule=None if receipt.settled else "settlement-failed",
        reason="" if receipt.settled else (receipt.error or "seller refused"),
        receipt=receipt, endpoint=endpoint,
    )


def settle(cfg, pending: dict, ctx, audit, ledger) -> Outcome:
    """Execute one approved payment and write the ledger from the settlement.

    Shared by the gate and by auto-pay, so an unattended payment and a
    hand-approved one cannot drift apart. The ledger is written from what
    settled, never from what was proposed.
    """
    outcome = execute(cfg, pending, ctx, audit)
    if outcome.settled and not outcome.replayed:
        ledger.past[outcome.merchant] = outcome.amount
        ledger.spent_this_month = round(ledger.spent_this_month + outcome.amount, 2)
    ledger.executed.append(outcome.as_record())
    from . import ledger as ledger_store
    ledger_store.save(cfg, ledger)
    return outcome


def from_units_safe(amount: str | int) -> float:
    try:
        return int(amount) / 10**6
    except (TypeError, ValueError):
        return 0.0
