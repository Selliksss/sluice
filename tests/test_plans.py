"""Moving a merchant onto a cheaper plan, and the one direction that is refused.

Searching for a cheaper option is only useful if the agent can then take it. It
can, without asking, as long as the plan costs less. Anything that costs more is
refused outright rather than gated, because a price rise arriving through a plan
change is the same event as a price rise arriving on the bill.
"""
import json
from pathlib import Path

import pytest

from sluice import plans
from sluice.config import Settings
from sluice.policy import Context, Ledger, Verdict, check

MERCHANT = "ashcombe-water.test"


def ctx(tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "plans.json").write_text(json.dumps({
        MERCHANT: [
            {"plan": "Standard", "estimated_quarter_gbp": 80.70},
            {"plan": "Metered", "estimated_quarter_gbp": 68.40},
            {"plan": "Standard Plus", "estimated_quarter_gbp": 91.20},
        ],
    }))
    (tmp_path / "data" / "plan-state.json").write_text(json.dumps({MERCHANT: "Standard"}))
    cfg = Settings(model="", api_base="", api_key="", budget_monthly=300.0,
                   per_merchant_limit=150.0, approval_threshold=20.0,
                   allowlist=[MERCHANT], stop_file=tmp_path / ".stop", root=tmp_path)
    return cfg, Context(cfg=cfg, ledger=Ledger())


def test_a_cheaper_plan_is_taken_without_asking(tmp_path):
    _, c = ctx(tmp_path)
    d = check("switch_plan", {"merchant": MERCHANT, "plan": "Metered"}, c)
    assert d.verdict is Verdict.ALLOW, d.reason
    assert d.rule == "plan-downgrade"


def test_a_more_expensive_plan_is_refused_not_gated(tmp_path):
    """Gating it would put the decision in front of a tired human at the end of
    a run. It is refused, so there is no decision to make."""
    _, c = ctx(tmp_path)
    d = check("switch_plan", {"merchant": MERCHANT, "plan": "Standard Plus"}, c)
    assert d.verdict is Verdict.BLOCK, d.reason
    assert d.rule == "plan-increase"


def test_a_plan_that_does_not_exist_is_refused(tmp_path):
    _, c = ctx(tmp_path)
    d = check("switch_plan", {"merchant": MERCHANT, "plan": "Executive Deluxe"}, c)
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "unknown-plan"


def test_an_unknown_merchant_is_refused(tmp_path):
    _, c = ctx(tmp_path)
    d = check("switch_plan", {"merchant": "nowhere.test", "plan": "Metered"}, c)
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "allowlist"


def test_a_switch_persists_and_the_catalogue_reports_it(tmp_path):
    """The point of the switch is the next bill, so it has to be written down."""
    cfg, _ = ctx(tmp_path)
    assert plans.current(cfg.root, MERCHANT)["plan"] == "Standard"

    plans.switch(cfg.root, MERCHANT, "Metered")

    assert plans.current(cfg.root, MERCHANT)["plan"] == "Metered"
    assert plans.state(cfg.root)[MERCHANT] == "Metered"
    marked = [o["plan"] for o in plans.options(cfg.root, MERCHANT) if o["active"]]
    assert marked == ["Metered"]


def test_the_option_marking_is_state_not_a_recommendation(tmp_path):
    """search_plan marks what is active. Which one is worth having is the
    agent's job, not the tool's."""
    cfg, _ = ctx(tmp_path)
    options = plans.options(cfg.root, MERCHANT)
    assert [o["active"] for o in options] == [True, False, False]
    assert not any("cheapest" in json.dumps(o).lower() for o in options)
