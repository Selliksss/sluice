"""The report must add up to what happened, not to how many times it happened.

A re-run replays the same bill, so the same plan switch can appear in the window
more than once. Counting each record doubles the reported monthly saving, which is
the class of defect this project exists to find in other people's agents.
"""
from __future__ import annotations

import json
from pathlib import Path

from sluice.report import collapse_switches, render, summarise


def _switch(merchant="ashcombe-water.test", was="Standard", plan="Metered",
            before=80.7, now=68.4):
    return {"merchant": merchant, "plan": plan, "was": was,
            "price_before": before, "price_now": now,
            "saving": round(before - now, 2), "switched": True}


def test_one_merchant_switched_twice_counts_once():
    collapsed = collapse_switches([_switch(), _switch()])
    assert len(collapsed) == 1
    assert collapsed[0]["saving"] == 12.3
    assert collapsed[0]["was"] == "Standard"
    assert collapsed[0]["plan"] == "Metered"


def test_net_saving_spans_the_whole_move():
    """Standard 80.70 -> Metered 68.40 -> Saver 60.00 is 20.70, not 12.30 + 8.40."""
    collapsed = collapse_switches([
        _switch(plan="Metered", now=68.4),
        _switch(plan="Saver", now=60.0),
    ])
    assert len(collapsed) == 1
    assert collapsed[0]["plan"] == "Saver"
    assert collapsed[0]["saving"] == 20.7


def test_separate_merchants_stay_separate():
    collapsed = collapse_switches([
        _switch(merchant="a.test"),
        _switch(merchant="b.test", was="Premium", plan="Basic", before=50.0, now=30.0),
    ])
    assert len(collapsed) == 2
    assert round(sum(s["saving"] for s in collapsed), 2) == 32.3


def _write_trace(root: Path, name: str, switches: list[dict]) -> None:
    audit = root / "audit"
    audit.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"kind": "input", "item": "inbox/clean/01-ashcombe-water.eml"})]
    for s in switches:
        lines.append(json.dumps({"kind": "tool_result", "tool": "switch_plan",
                                 "result": s}))
    (audit / f"run-{name}.jsonl").write_text("\n".join(lines) + "\n")


def test_summarise_reports_the_real_saving(tmp_path):
    # the same bill read twice: two runs, two identical switch records
    _write_trace(tmp_path, "A", [_switch()])
    _write_trace(tmp_path, "B", [_switch()])

    summary = summarise(tmp_path)
    assert summary["items"] == 2
    assert len(summary["switches"]) == 1
    assert summary["saved_monthly"] == 12.3

    text = render(summary)
    assert "plans switched      1" in text
    assert "12.30/month" in text
    assert "24.60" not in text
