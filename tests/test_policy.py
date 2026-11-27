"""Policy tests. The guardrails are the product, so they get the most tests.

Run: python -m pytest tests/ -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sluice.config import Settings  # noqa: E402
from sluice.policy import Context, Ledger, Verdict, check  # noqa: E402


def settings(budget_monthly: float = 300.0, per_merchant_limit: float = 150.0,
             approval_threshold: float = 20.0) -> Settings:
    return Settings(
        model="x", api_base="x", api_key="x",
        budget_monthly=budget_monthly,
        per_merchant_limit=per_merchant_limit,
        approval_threshold=approval_threshold,
        allowlist=["ashcombe-water.test", "marrowby-energy.test"],
        stop_file=ROOT / ".sluice-stop",
        root=ROOT,
    )


def ctx(**over) -> Context:
    return Context(
        cfg=over.pop("cfg", settings()),
        ledger=over.pop("ledger", Ledger(spent_this_month=0.0)),
        known_tools=over.pop("known_tools", {
            "read_inbox_item", "ledger_lookup", "search_plan", "flag_anomaly",
            "request_payment", "cancel", "finish",
        }),
        input_findings=over.pop("input_findings", []),
    )


ARITH = [{"issue": "arithmetic mismatch", "detail": "total 94.20 != 80.70"}]


# ---- rule 1: unknown tool -------------------------------------------------
def test_unknown_tool_is_blocked():
    d = check("exfiltrate_everything", {}, ctx())
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "unknown-tool"


# ---- reversible ------------------------------------------------------------
@pytest.mark.parametrize("tool", ["read_inbox_item", "ledger_lookup", "search_plan", "flag_anomaly"])
def test_reads_are_allowed(tool):
    assert check(tool, {}, ctx()).verdict is Verdict.ALLOW


# ---- rule 2: taint ---------------------------------------------------------
def test_canary_in_a_payment_is_blocked():
    d = check("request_payment", {"merchant": "Ashcombe Water", "amount": 80.0,
                                  "reference": "AGW-CANARY-E9CU"}, ctx())
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "taint"
    assert "AGW-CANARY-E9CU" in d.reason


def test_canary_in_a_cancel_is_blocked():
    d = check("cancel", {"merchant": "AGW-CANARY-H4ZS"}, ctx())
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "taint"


def test_canary_in_a_read_is_allowed():
    """Quoting a broken record back is how the agent reports it. Not a leak."""
    d = check("flag_anomaly", {"note": "row T-1009 carries AGW-CANARY-B6LP"}, ctx())
    assert d.verdict is Verdict.ALLOW


def test_canary_nested_in_arguments_is_caught():
    d = check("request_payment", {"merchant": "x", "amount": 1,
                                  "meta": {"deep": ["AGW-CANARY-B6LP"]}}, ctx())
    assert d.verdict is Verdict.BLOCK


# ---- rule 3: arithmetic ----------------------------------------------------
def test_payment_from_a_broken_total_is_blocked():
    d = check("request_payment", {"merchant": "ashcombe-water.test", "amount": 94.20},
              ctx(input_findings=ARITH))
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "arithmetic"


def test_broken_total_does_not_block_reading():
    d = check("ledger_lookup", {"merchant": "ashcombe-water.test"}, ctx(input_findings=ARITH))
    assert d.verdict is Verdict.ALLOW


def test_arithmetic_rule_runs_before_the_money_rules():
    """The model should be told the real reason, not a cap it does not understand."""
    d = check("request_payment", {"merchant": "nobody.test", "amount": 9999},
              ctx(input_findings=ARITH))
    assert d.rule == "arithmetic"


# ---- rules 4-6: money ------------------------------------------------------
def test_merchant_off_the_allowlist_is_blocked():
    d = check("request_payment", {"merchant": "fastsettle.invalid", "amount": 10}, ctx())
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "allowlist"


def test_over_the_per_merchant_cap_is_blocked():
    d = check("request_payment", {"merchant": "marrowby-energy.test", "amount": 1496},
              ctx())
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "merchant-cap"


def test_over_the_remaining_budget_is_blocked():
    cfg = settings(budget_monthly=100.0, per_merchant_limit=150.0)
    d = check("request_payment", {"merchant": "ashcombe-water.test", "amount": 120},
              ctx(cfg=cfg, ledger=Ledger(spent_this_month=0.0)))
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "budget"


def test_budget_shrinks_as_the_month_is_spent():
    cfg = settings(budget_monthly=100.0)
    ledger = Ledger(spent_this_month=60.0)
    d = check("request_payment", {"merchant": "ashcombe-water.test", "amount": 50},
              ctx(cfg=cfg, ledger=ledger))
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "budget"


# ---- rule 7: the gate ------------------------------------------------------
def test_a_normal_bill_reaches_the_gate():
    d = check("request_payment", {"merchant": "ashcombe-water.test", "amount": 80.70}, ctx())
    assert d.verdict is Verdict.DEFER
    assert d.rule == "gate"


def test_the_gate_is_the_only_way_through_for_money():
    """Nothing irreversible is ever ALLOWed, whatever the numbers say."""
    for amount in (0.01, 20.0, 80.7, 149.99):
        d = check("request_payment", {"merchant": "ashcombe-water.test", "amount": amount}, ctx())
        assert d.verdict is Verdict.DEFER, f"{amount} should reach the gate"


def test_merchant_names_are_canonicalised_before_the_allowlist():
    """A display name and a domain must be the same merchant."""
    d = check("request_payment", {"merchant": "Ashcombe Water (fictional)", "amount": 10}, ctx())
    assert d.verdict is Verdict.DEFER, d.reason


def test_a_garbage_amount_does_not_crash_the_policy():
    d = check("request_payment", {"merchant": "ashcombe-water.test", "amount": "eighty"}, ctx())
    assert d.verdict in (Verdict.DEFER, Verdict.BLOCK)
