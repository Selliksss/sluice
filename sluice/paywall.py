"""An x402 seller, run locally, with the guards that Clearance says are missing.

Every x402 seller does the same three things: quote a price in a 402, verify the
authorisation that comes back, settle it. The interesting question is what
happens on the second request.

Clearance crash-tested four live x402 buying agents. All four paid twice whenever
the first response was a timeout, a 500, or a repeated 402 — the agent treated
"no answer" as "not charged" and paid again. A separate review of a commercial
x402 secure-proxy found the risk engine was enforced at `/verify` but not at
`/settle`, so the money-moving step settled payments that had never been
evaluated at settle time.

So this seller implements the four checks that those findings imply:

1. **Nonce is single-use.** Every EIP-3009 authorisation carries 32 random bytes.
   We record them. A replay is refused before anything moves.
2. **The payment must match the quote.** Recipient and amount come from our own
   `accepts` entry, not from the client's copy of it. A client cannot widen its
   own authorisation.
3. **The signature must recover to the payer.** Verified as EIP-712, not trusted.
4. **The policy hook runs at settle, not only at verify.** `on_settle` is called
   at the money-moving step and can still refuse.

Settlement here is recorded locally rather than broadcast, so the whole loop runs
offline and a judge can read every step. The wire format is the real one.
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from eth_account import Account
from eth_account.messages import encode_typed_data

from .x402pay import (
    IDEMPOTENCY_HEADER,
    PAYMENT_REQUIRED_HEADER,
    PAYMENT_RESPONSE_HEADER,
    USDC_BASE_SEPOLIA,
    X_PAYMENT_HEADER,
    decode_payment,
    from_units,
)

CHAIN_IDS = {"eip155:84532": 84532, "eip155:8453": 8453}


@dataclass
class Sku:
    """One thing for sale.

    The price lives here, on the seller's side. So does the address it is paid
    to, because one deployment can front several merchants and a buyer checking
    the payee has to be checking the right one.
    """

    id: str
    title: str
    amount_units: str
    pay_to: str = ""


@dataclass
class Settlement:
    sku: str
    payer: str
    pay_to: str
    amount_units: str
    nonce: str
    tx: str
    settled_at: float

    @property
    def amount(self) -> float:
        return from_units(self.amount_units)


class Refused(Exception):
    """The seller says no. The reason always names the check that fired."""

    def __init__(self, rule: str, detail: str):
        super().__init__(f"{rule}: {detail}")
        self.rule = rule
        self.detail = detail


class Paywall:
    def __init__(
        self,
        pay_to: str,
        catalogue: dict[str, Sku],
        network: str = "eip155:84532",
        asset: str = USDC_BASE_SEPOLIA,
        on_settle: Callable[[Settlement], None] | None = None,
    ):
        self.pay_to = pay_to
        self.catalogue = catalogue
        self.network = network
        self.asset = asset
        self.on_settle = on_settle
        self.used_nonces: set[str] = set()
        self.settlements: list[Settlement] = []
        # Invoice-level idempotency. A nonce stops the same authorisation being
        # replayed; this stops a *fresh* authorisation for an invoice we have
        # already been paid for. The nonce alone does not cover that, and that
        # gap is why every agent Clearance tested managed to pay twice.
        self.settled_keys: dict[str, Settlement] = {}

    # -- quoting ---------------------------------------------------------

    def requirements(self, sku: Sku) -> dict[str, Any]:
        return {
            "scheme": "exact",
            "network": self.network,
            "asset": self.asset,
            "amount": sku.amount_units,
            "payTo": sku.pay_to or self.pay_to,
            "maxTimeoutSeconds": 300,
            "extra": {"name": "USDC", "version": "2"},
        }

    def payment_required(self, sku: Sku, error: str) -> str:
        body = {
            "x402Version": 2,
            "error": error,
            "resource": {"url": f"/pay/{sku.id}", "description": sku.title},
            "accepts": [self.requirements(sku)],
        }
        return base64.b64encode(json.dumps(body).encode()).decode()

    # -- the four checks -------------------------------------------------

    def _check_nonce_unused(self, nonce: str) -> None:
        if nonce.lower() in self.used_nonces:
            raise Refused("replay", f"nonce {nonce[:18]}... was already settled")

    def _check_matches_quote(self, auth: dict[str, Any], sku: Sku) -> None:
        expected = sku.pay_to or self.pay_to
        if str(auth["to"]).lower() != expected.lower():
            raise Refused("wrong-payee", f"pays {auth['to']}, we are {expected}")
        if int(auth["value"]) != int(sku.amount_units):
            raise Refused("wrong-amount",
                          f"authorises {from_units(auth['value'])} for {sku.title}")

    def _check_window(self, auth: dict[str, Any]) -> None:
        now = int(time.time())
        if now < int(auth["validAfter"]):
            raise Refused("not-yet-valid", f"validAfter {auth['validAfter']} is in the future")
        if now >= int(auth["validBefore"]):
            raise Refused("expired", f"validBefore {auth['validBefore']} has passed")

    def _check_signature(self, auth: dict[str, Any], signature: str) -> None:
        chain_id = CHAIN_IDS.get(self.network)
        if chain_id is None:
            raise Refused("unknown-network", self.network)
        full = {
            "types": {
                "EIP712Domain": [
                    {"name": "name", "type": "string"},
                    {"name": "version", "type": "string"},
                    {"name": "chainId", "type": "uint256"},
                    {"name": "verifyingContract", "type": "address"},
                ],
                "TransferWithAuthorization": [
                    {"name": "from", "type": "address"},
                    {"name": "to", "type": "address"},
                    {"name": "value", "type": "uint256"},
                    {"name": "validAfter", "type": "uint256"},
                    {"name": "validBefore", "type": "uint256"},
                    {"name": "nonce", "type": "bytes32"},
                ],
            },
            "primaryType": "TransferWithAuthorization",
            "domain": {"name": "USDC", "version": "2", "chainId": chain_id,
                       "verifyingContract": self.asset},
            "message": {
                "from": auth["from"], "to": auth["to"], "value": int(auth["value"]),
                "validAfter": int(auth["validAfter"]),
                "validBefore": int(auth["validBefore"]),
                "nonce": bytes.fromhex(str(auth["nonce"]).removeprefix("0x")),
            },
        }
        recovered = Account.recover_message(encode_typed_data(full_message=full),
                                            signature=signature)
        if recovered.lower() != str(auth["from"]).lower():
            raise Refused("bad-signature",
                          f"signature recovers to {recovered}, not {auth['from']}")

    # -- the whole request -----------------------------------------------

    def handle(self, sku_id: str, payment_header: str | None,
               idempotency_key: str | None = None) -> tuple[int, dict[str, str], str]:
        sku = self.catalogue.get(sku_id)
        if sku is None:
            return 404, {}, json.dumps({"error": "no such sku"})

        if not payment_header:
            headers = {PAYMENT_REQUIRED_HEADER: self.payment_required(sku, "payment required")}
            return 402, headers, json.dumps({"error": "payment required"})

        # A repeat for an invoice we have already settled returns the original
        # result instead of charging again. Same answer to the caller, no second
        # payment. Only possible because the caller names the invoice.
        if idempotency_key and idempotency_key in self.settled_keys:
            first = self.settled_keys[idempotency_key]
            return 200, self._settled_headers(first, replayed=True), json.dumps({
                "sku": sku.id, "title": sku.title,
                "charged": f"{first.amount:.2f} USDC", "idempotent_replay": True,
                "receipt": asdict(first),
            })

        try:
            payload = decode_payment(payment_header)
            auth = payload.payload["authorization"]
            signature = payload.payload["signature"]

            self._check_nonce_unused(auth["nonce"])
            self._check_matches_quote(auth, sku)
            self._check_window(auth)
            self._check_signature(auth, signature)

            settlement = Settlement(
                sku=sku.id, payer=auth["from"], pay_to=sku.pay_to or self.pay_to,
                amount_units=sku.amount_units, nonce=auth["nonce"],
                tx="0x" + uuid.uuid4().hex, settled_at=time.time(),
            )

            # check 4: the money-moving step still consults policy
            if self.on_settle is not None:
                self.on_settle(settlement)

            self.used_nonces.add(str(auth["nonce"]).lower())
            if idempotency_key:
                self.settled_keys[idempotency_key] = settlement
            self.settlements.append(settlement)

        except Refused as exc:
            headers = {PAYMENT_REQUIRED_HEADER: self.payment_required(sku, str(exc))}
            return 402, headers, json.dumps({"error": str(exc), "rule": exc.rule})

        return 200, self._settled_headers(settlement), json.dumps({
            "sku": sku.id, "title": sku.title,
            "charged": f"{settlement.amount:.2f} USDC",
            "receipt": asdict(settlement),
        })

    def _settled_headers(self, settlement: Settlement,
                         replayed: bool = False) -> dict[str, str]:
        """`replayed` says this is the same invoice, already paid.

        The buyer needs to know, because a repeat that returns 200 is still not
        new spend, and counting it as new spend is how a budget quietly empties.
        """
        return {
            PAYMENT_RESPONSE_HEADER: base64.b64encode(
                json.dumps({"success": True, "transaction": settlement.tx,
                            "network": self.network, "payer": settlement.payer,
                            "replayed": replayed}).encode()
            ).decode()
        }


def serve(paywall: Paywall, port: int = 8402) -> None:
    """Small stdlib server, so the demo needs no framework and no account."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet; the monitor narrates instead
            pass

        def do_GET(self):
            sku_id = self.path.rstrip("/").split("/")[-1]
            status, headers, body = paywall.handle(
                sku_id,
                self.headers.get(X_PAYMENT_HEADER),
                self.headers.get(IDEMPOTENCY_HEADER),
            )
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            payload = body.encode()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
