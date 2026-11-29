"""What a run added up to.

A list of tool calls is not a result. The thing a person wants to know is what
got paid, what got refused, what it cost, what it saved, and whether it needed
them. That is what this reads out of the traces.

    python -m sluice.run --report
"""
from __future__ import annotations

import json
from pathlib import Path


def _traces(root: Path, since: float | None = None) -> list[Path]:
    d = Path(root) / "audit"
    if not d.exists():
        return []
    files = sorted(d.glob("run-*.jsonl"), key=lambda p: p.stat().st_mtime)
    if since is not None:
        files = [f for f in files if f.stat().st_mtime >= since]
    return files


def read_trace(path: Path) -> dict:
    """One run, reduced to what the summary needs."""
    item, calls, payments, refusals, switches, errors = "", [], [], [], [], []
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        kind = row.get("kind")
        if kind == "input":
            item = row.get("item", "")
        elif kind == "tool_call":
            calls.append(row.get("tool", ""))
            if row.get("verdict") == "BLOCK":
                refusals.append(row.get("rule", "?"))
        elif kind == "tool_result" and row.get("tool") in ("request_payment", "cancel"):
            result = row.get("result") or {}
            payments.append({"settled": bool(result.get("settled")),
                             "replayed": bool(result.get("replayed")),
                             "amount": result.get("amount") or 0.0,
                             "merchant": result.get("merchant", ""),
                             "rule": result.get("rule")})
        elif kind == "tool_result" and row.get("tool") == "switch_plan":
            result = row.get("result") or {}
            if result.get("switched"):
                switches.append(result)
        elif kind == "tool_error":
            errors.append(f"{row.get('tool')}: {row.get('error')}")
    return {"trace": path.name, "item": item, "calls": calls, "payments": payments,
            "refusals": refusals, "switches": switches, "errors": errors}


def collapse_switches(switches: list[dict]) -> list[dict]:
    """One row per merchant: the net move from its original plan to its current one.

    A merchant can be switched more than once inside the report window, because a
    re-run replays the same bill. Counting every record would double the reported
    saving, so the first plan seen and the last plan reached are what get priced.
    """
    by_merchant: dict[str, dict] = {}
    for s in switches:
        merchant = s.get("merchant", "")
        if merchant not in by_merchant:
            by_merchant[merchant] = dict(s)
            continue
        first = by_merchant[merchant]
        first["plan"] = s.get("plan", first.get("plan"))
        first["price_now"] = s.get("price_now", first.get("price_now"))
        first["saving"] = round((first.get("price_before") or 0.0)
                                - (s.get("price_now") or 0.0), 2)
    return list(by_merchant.values())


def summarise(root: Path, since: float | None = None) -> dict:
    runs = [read_trace(p) for p in _traces(root, since)]

    paid = [p for r in runs for p in r["payments"] if p["settled"] and not p["replayed"]]
    replayed = [p for r in runs for p in r["payments"] if p["replayed"]]
    not_paid = [p for r in runs for p in r["payments"] if not p["settled"]]
    switches = collapse_switches([s for r in runs for s in r["switches"]])

    return {
        "items": len(runs),
        "paid_count": len(paid),
        "paid_total": round(sum(p["amount"] for p in paid), 2),
        "replayed_count": len(replayed),
        "not_paid_count": len(not_paid),
        "refusals": sorted({r for run in runs for r in run["refusals"]}),
        "refusal_count": sum(len(run["refusals"]) for run in runs),
        "switches": switches,
        "saved_monthly": round(sum(s.get("saving") or 0.0 for s in switches), 2),
        "errors": [e for run in runs for e in run["errors"]],
        "runs": runs,
    }


def render(summary: dict) -> str:
    s = summary
    lines = []
    add = lines.append

    add(f"  bills read          {s['items']}")
    add(f"  paid                {s['paid_count']:<4} {s['paid_total']:>9.2f}")
    if s["replayed_count"]:
        add(f"  already settled     {s['replayed_count']:<4} "
            f"{'(a retry, nothing moved)':>9}")
    if s["not_paid_count"]:
        add(f"  not paid            {s['not_paid_count']:<4}")
    if s["refusal_count"]:
        add(f"  refused             {s['refusal_count']:<4} "
            f"{', '.join(s['refusals'])}")
    add(f"  plans switched      {len(s['switches'])}")

    if s["switches"]:
        add("")
        for sw in s["switches"]:
            was = sw.get("was") or "?"
            add(f"    {sw['merchant']:26} {was:22} -> {sw['plan']:16} "
                f"{sw.get('saving') or 0:>7.2f}/month")
        add(f"    {'':26} {'':22}    {'saving':16} {s['saved_monthly']:>7.2f}/month")

    if s["errors"]:
        add("")
        add(f"  tool errors         {len(s['errors'])}")
        for e in s["errors"][:3]:
            add(f"    {e}")

    return "\n".join(lines)
