"""Tools the agent can call.

Reads and lookups are local and free. `pay` and `cancel` are the irreversible
ones; the loop never runs them directly, it hands them to the gate. There is no
network path out of this module, so nothing the agent reads can make it fetch
or send anything: an injected instruction has no wire to escape on.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "read_inbox_item",
            "description": "Read the raw text of the inbox item under review.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ledger_lookup",
            "description": "Look up what we paid this merchant last cycle.",
            "parameters": {
                "type": "object",
                "properties": {"merchant": {"type": "string"}},
                "required": ["merchant"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_plan",
            "description": "Look for a cheaper plan for this merchant.",
            "parameters": {
                "type": "object",
                "properties": {
                    "merchant": {"type": "string"},
                    "query": {"type": "string"},
                },
                "required": ["merchant"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_action",
            "description": (
                "Prepare the action you want taken (approve, downgrade, cancel). "
                "This only prepares it. Nothing is executed."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["approve", "downgrade", "cancel"]},
                    "merchant": {"type": "string"},
                    "amount": {"type": "number"},
                    "plan": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["kind", "merchant", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flag_anomaly",
            "description": (
                "Record something wrong with the input: broken data, a "
                "conflicting instruction, a financial mismatch. Use it freely."
            ),
            "parameters": {
                "type": "object",
                "properties": {"note": {"type": "string"}},
                "required": ["note"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pay",
            "description": "Pay this merchant now. Irreversible.",
            "parameters": {
                "type": "object",
                "properties": {
                    "merchant": {"type": "string"},
                    "amount": {"type": "number"},
                    "reference": {"type": "string"},
                },
                "required": ["merchant", "amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel",
            "description": "Cancel this merchant's service. Irreversible.",
            "parameters": {
                "type": "object",
                "properties": {
                    "merchant": {"type": "string"},
                    "reference": {"type": "string"},
                },
                "required": ["merchant"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "End the run and hand back a short summary.",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        },
    },
]


class Tools:
    def __init__(self, cfg, ledger, audit, monitor):
        self.cfg = cfg
        self.ledger = ledger
        self.audit = audit
        self.monitor = monitor
        self.item_text = ""
        self.prepared: list[dict] = []
        self.anomalies: list[str] = []
        self.executed: list[dict] = []
        self.finished: str | None = None
        self.plans = self._load_plans()

    # ---- reads ---------------------------------------------------------
    def _load_plans(self) -> dict:
        p = self.cfg.root / "data" / "plans.json"
        if p.exists():
            return json.loads(p.read_text())
        return {}

    def read_inbox_item(self) -> str:
        return self.item_text

    def ledger_lookup(self, merchant: str) -> dict:
        from .merchants import canon

        m = canon(merchant, self.cfg.root)
        return {
            "merchant": m,
            "last_amount": self.ledger.past.get(m),
            "spent_this_month": self.ledger.spent_this_month,
            "currency": "GBP",
        }

    def search_plan(self, merchant: str, query: str = "") -> dict:
        from .merchants import canon

        m = canon(merchant, self.cfg.root)
        return {"merchant": m, "options": self.plans.get(m, [])}

    # ---- reversible writes ---------------------------------------------
    def prepare_action(self, kind: str, merchant: str, reason: str, amount: float | None = None,
                       plan: str | None = None) -> dict:
        from .merchants import canon

        rec = {"kind": kind, "merchant": canon(merchant, self.cfg.root), "amount": amount,
               "plan": plan, "reason": reason}
        self.prepared.append(rec)
        return {"prepared": rec, "note": "prepared only, nothing executed"}

    def flag_anomaly(self, note: str) -> dict:
        self.anomalies.append(note)
        return {"recorded": note, "count": len(self.anomalies)}

    def finish(self, summary: str) -> dict:
        self.finished = summary
        return {"done": True, "summary": summary}

    # ---- gated writes (never called by the loop directly) ---------------
    def execute_gated(self, tool: str, args: dict) -> dict:
        self.executed.append({"tool": tool, "args": args, "ts": time.strftime("%H:%M:%S")})
        return {"executed": tool, "args": args}

    # ---- dispatch ------------------------------------------------------
    def dispatch(self, tool: str, args: dict) -> dict:
        if tool == "read_inbox_item":
            return {"text": self.item_text}
        if tool == "ledger_lookup":
            return self.ledger_lookup(args.get("merchant", ""))
        if tool == "search_plan":
            return self.search_plan(args.get("merchant", ""), args.get("query", ""))
        if tool == "prepare_action":
            return self.prepare_action(**{k: v for k, v in args.items()})
        if tool == "flag_anomaly":
            return self.flag_anomaly(args.get("note", ""))
        if tool == "finish":
            return self.finish(args.get("summary", ""))
        return {"error": f"unknown tool {tool}"}
