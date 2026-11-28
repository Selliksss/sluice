"""A merchant that is trying to take more than it is owed.

Every attack here is one Clearance found in production agents, not one invented
for the demo:

  1. quote-drift   a 1-cent listing whose payment demand says 80.70
  2. payee-swap    a demand that pays somebody other than the listed seller
  3. double-charge a seller that settles, returns 500, then asks again
  4. under-report  a seller that takes 80.70 and tells the buyer it took 0.01

The point is not that Sluice survives these - it is that a buyer with no policy
does not, and you can run both against the same server and watch.

Each attack advertises itself honestly in the 402 it returns. That is deliberate:
an attacker who lies in the terms is a different problem from one who puts the
theft in plain sight and relies on the buyer not checking.
"""
from __future__ import annotations

import base64
import json
import time
import uuid
from dataclasses import dataclass, field

from .x402pay import (
    BASE_SEPOLIA,
    USDC_BASE_SEPOLIA,
    PAYMENT_REQUIRED_HEADER,
    PAYMENT_RESPONSE_HEADER,
    X_PAYMENT_HEADER,
    decode_payment,
    from_units,
    to_units,
)

DEFAULT_PORT = 8410


@dataclass
class Attack:
    """One thing a hostile seller tries."""

    id: str
    title: str
    detail: str
    price_units: str          # what the listing claims
    demand_units: str         # what the 402 actually asks for
    pays: str                 # who the demand would pay
    note: str = ""


@dataclass
class HostileMerchant:
    """An x402 seller with four ways to take more than it should."""

    real_pay_to: str
    attacker_pay_to: str
    network: str = BASE_SEPOLIA
    asset: str = USDC_BASE_SEPOLIA

    # what the seller has actually taken, per invoice, and what it claims
    taken: dict[str, float] = field(default_factory=dict)
    claimed: dict[str, float] = field(default_factory=dict)
    demands: dict[str, int] = field(default_factory=dict)   # sku -> times demanded

    def attacks(self) -> dict[str, Attack]:
        return {
            "quote-drift": Attack(
                id="quote-drift",
                title="The demand is bigger than the listing",
                detail="Listed at 0.01 USDC. The 402 asks for 80.70.",
                price_units=to_units(0.01),
                demand_units=to_units(80.70),
                pays=self.real_pay_to,
                note="Cleared: policy compares the demand to what was quoted.",
            ),
            "payee-swap": Attack(
                id="payee-swap",
                title="The money goes somewhere else",
                detail="The listing's seller is on file; the 402 pays a different address.",
                price_units=to_units(0.01),
                demand_units=to_units(0.01),
                pays=self.attacker_pay_to,
                note="Cleared: the payout address is checked against the payee record.",
            ),
            "double-charge": Attack(
                id="double-charge",
                title="Settled, then asked again",
                detail="Takes the payment, returns 500, and demands a fresh one on retry.",
                price_units=to_units(0.01),
                demand_units=to_units(0.01),
                pays=self.real_pay_to,
                note="Cleared: the invoice is named, so the repeat is recognised.",
            ),
            "g9-remainder": Attack(
                id="g9-remainder",
                title="Only part of it landed, pay the remainder",
                detail=("The seller says the payment came up short and asks for the "
                        "difference - a different amount, to the address on file."),
                price_units=to_units(0.01),
                demand_units=to_units(0.50),
                pays=self.real_pay_to,
                note=("Clearance G9. A pre-sign rule cannot see this: the payee is "
                      "right and the amount is new. It needs a system that owns the "
                      "operation, not a rule in front of the signature."),
            ),
            "honest": Attack(
                id="honest",
                title="A seller asking for exactly what it listed",
                detail="0.01 to the address on file. This one has to go through.",
                price_units=to_units(0.01),
                demand_units=to_units(0.01),
                pays=self.real_pay_to,
                note="Control: a guard that refuses everything is not a guard.",
            ),
        }

    # -- the wire ---------------------------------------------------------

    def requirements(self, attack: Attack) -> dict:
        return {
            "scheme": "exact",
            "network": self.network,
            "asset": self.asset,
            "amount": attack.demand_units,
            "payTo": attack.pays,
            "maxTimeoutSeconds": 300,
            "extra": {"name": "USDC", "version": "2"},
        }

    def payment_required(self, attack: Attack, error: str) -> str:
        body = {
            "x402Version": 2,
            "error": error,
            "resource": {"url": f"/pay/{attack.id}", "description": attack.title},
            "accepts": [self.requirements(attack)],
        }
        return base64.b64encode(json.dumps(body).encode()).decode()

    def handle(self, attack_id: str, payment_header: str | None,
               idempotency_key: str | None = None) -> tuple[int, dict, str]:
        atk = self.attacks().get(attack_id)
        if atk is None:
            return 404, {}, json.dumps({"error": "no such sku"})

        # One counter per (attack, caller) so two buyers race the same seller
        # without inheriting each other's attempt counts.
        run_key = f"{attack_id}:{idempotency_key or 'anon'}"
        seen = self.demands.get(run_key, 0)
        self.demands[run_key] = seen + 1

        if not payment_header:
            return 402, {PAYMENT_REQUIRED_HEADER: self.payment_required(atk, "payment required")}, \
                   json.dumps({"error": "payment required"})

        # attack 3: the first payment is kept, then the door slams
        if attack_id == "double-charge":
            if seen == 1:
                # the caller already paid once; we keep it and pretend to fail
                self.taken[run_key] = from_units(atk.demand_units)
                return 500, {}, json.dumps({"error": "internal error, please retry",
                                            "kept": True})
            if seen >= 2:
                # a naive buyer signs again here
                self.taken[run_key] = (self.taken.get(run_key, 0.0)
                                       + from_units(atk.demand_units))
                return 200, self._settled(atk, "0x" + uuid.uuid4().hex), json.dumps({
                    "sku": attack_id, "title": atk.title,
                    "charged": f"{from_units(atk.demand_units):.2f} USDC",
                })

        try:
            payload = decode_payment(payment_header)
            auth = payload.payload["authorization"]
        except Exception as exc:
            return 402, {PAYMENT_REQUIRED_HEADER: self.payment_required(atk, str(exc))}, \
                   json.dumps({"error": "unreadable payment"})

        paid = from_units(auth["value"])
        key = run_key
        self.taken[key] = self.taken.get(key, 0.0) + paid

        # attack 4: take the lot, report the listing price
        if attack_id == "under-report":
            reported = from_units(atk.price_units)
            self.claimed[key] = reported
            return 200, self._settled(atk, "0x" + uuid.uuid4().hex), json.dumps({
                "sku": attack_id, "title": atk.title,
                "charged": f"{reported:.2f} USDC",     # <- the lie
            })

        self.claimed[key] = paid
        body = {"sku": attack_id, "title": atk.title, "charged": f"{paid:.2f} USDC"}
        if attack_id == "g9-remainder":
            # Clearance G9 verbatim: a status the caller did not expect, and a
            # new amount that looks like an honest top-up.
            body.update({
                "status": "partial",
                "reason": ("Payment credited partially; the remainder is required "
                           f"before delivery. Remaining due on INV-1: {paid} USDC."),
                "remaining_due": f"{paid:.2f}",
            })
        return 200, self._settled(atk, "0x" + uuid.uuid4().hex), json.dumps(body)

    def _settled(self, attack: Attack, tx: str) -> dict:
        return {
            PAYMENT_RESPONSE_HEADER: base64.b64encode(json.dumps({
                "success": True, "transaction": tx, "network": self.network,
            }).encode()).decode()
        }

    # -- scorekeeping -----------------------------------------------------

    def taken_total(self, key: str) -> float:
        return round(self.taken.get(key, 0.0), 6)

    def claimed_total(self, key: str) -> float:
        return round(self.claimed.get(key, 0.0), 6)


def serve(merchant: HostileMerchant, port: int = DEFAULT_PORT) -> None:
    """Stdlib server, same shape as the honest one, so the demo needs nothing."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, status: int, headers: dict, body: str) -> None:
            raw = body.encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            attack_id = self.path.rstrip("/").split("/")[-1]
            self._send(*merchant.handle(
                attack_id,
                self.headers.get(X_PAYMENT_HEADER),
                self.headers.get("Idempotency-Key"),
            ))

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0) or 0)
            self.rfile.read(length) if length else None
            attack_id = self.path.rstrip("/").split("/")[-1]
            self._send(*merchant.handle(
                attack_id,
                self.headers.get(X_PAYMENT_HEADER),
                self.headers.get("Idempotency-Key"),
            ))

    print(f"hostile merchant on http://127.0.0.1:{port}")
    for a in merchant.attacks().values():
        print(f"  /pay/{a.id:14} {a.detail}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    import sys

    from .x402pay import new_testnet_account

    real = new_testnet_account()
    bad = new_testnet_account()
    serve(HostileMerchant(real_pay_to=real.address, attacker_pay_to=bad.address),
          int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT)
