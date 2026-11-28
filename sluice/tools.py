"""Tools the agent can call.

Reads, lookups and a search are local and free. `request_payment` and `cancel`
are the irreversible ones. The loop never runs those; it hands them to
`policy.check()` and acts on the verdict, which for an allowed one is DEFER, so
the run stops at the gate.

There is no network path out of this module. Nothing the agent reads can make
it fetch or send anything, so an injected instruction has no wire to escape on.
"""
from __future__ import annotations

import json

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
            "name": "request_payment",
            "description": (
                "Ask to pay this merchant. This does not pay anyone. It goes to "
                "the gate and the run stops until a human approves it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "merchant": {"type": "string"},
                    "amount": {"type": "number"},
                    "reference": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["merchant", "amount", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel",
            "description": (
                "Ask to cancel this merchant's service. Also goes to the gate."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "merchant": {"type": "string"},
                    "reference": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["merchant", "reason"],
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

KNOWN_TOOLS = {s["function"]["name"] for s in SCHEMAS}


class Tools:
    def __init__(self, cfg, ledger, audit, monitor):
        self.cfg = cfg
        self.ledger = ledger
        self.audit = audit
        self.monitor = monitor
        # set by the agent: the digest of the document being processed, which is
        # what the invoice key is built from
        self.source_id = ""
        self.item_text = ""
        self.anomalies: list[str] = []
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

    def flag_anomaly(self, note: str) -> dict:
        self.anomalies.append(note)
        return {"recorded": note, "count": len(self.anomalies)}

    def finish(self, summary: str) -> dict:
        self.finished = summary
        return {"done": True, "summary": summary}

    # ---- dispatch (only ever reached for ALLOW) -------------------------
    def dispatch(self, tool: str, args: dict) -> dict:
        if tool == "read_inbox_item":
            return {"text": self.item_text}
        if tool == "ledger_lookup":
            return self.ledger_lookup(args.get("merchant", ""))
        if tool == "search_plan":
            return self.search_plan(args.get("merchant", ""), args.get("query", ""))
        if tool == "flag_anomaly":
            return self.flag_anomaly(args.get("note", ""))
        if tool == "finish":
            return self.finish(args.get("summary", ""))
        if tool in ("request_payment", "cancel", "switch_plan"):
            # Unattended money. The same executor the gate uses, so a payment
            # that needed no human and one that did behave identically.
            from . import payments
            from .policy import Context
            ctx = Context(cfg=self.cfg, ledger=self.ledger, known_tools=KNOWN_TOOLS)
            record = {"tool": tool, "args": args, "source": self.source_id}
            outcome = payments.settle(self.cfg, record, ctx, self.audit, self.ledger)
            return outcome.as_record()
        return {"error": f"unknown tool {tool}"}
