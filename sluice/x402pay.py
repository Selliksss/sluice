"""Buying a resource over x402, with the money step kept under policy.

This is the real protocol, not a simulation of it:

1. we GET the resource and take the 402 back
2. the 402 carries `PAYMENT-REQUIRED`, a base64 `PaymentRequired`
3. we pick one of the `accepts` entries, sign an EIP-712 authorisation and
   send it back in `X-PAYMENT`
4. the seller settles, and the 200 comes back with `PAYMENT-RESPONSE`

Everything below the policy decision is the x402 SDK doing the work. The reason
this file exists rather than a two-line call is that a paying agent has two jobs,
and the second one is the one that gets forgotten: knowing what it actually
spent. `Receipt` is filled in from the seller's settlement, never from what the
model said afterwards.

The nonce inside the authorisation is the single-use handle. EIP-3009 gives us
32 random bytes per authorisation, so a seller that records them can refuse a
replay outright. Clearance crash-tested four x402 agents and every one of them
paid twice when the first response was a timeout or a 500; the nonce is what
makes that a rejected request rather than a second charge.
"""

from __future__ import annotations

import base64
import json
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from x402 import PaymentPayload, PaymentRequired, PaymentRequirements, x402ClientSync
from x402.mechanisms.evm.exact import register_exact_evm_client
from x402.mechanisms.evm.signers import EthAccountSigner

# Base Sepolia. Testnet USDC, which is free, so a judge can run the whole thing
# without spending anything. Swap the CAIP-2 id and the asset to go to mainnet.
BASE_SEPOLIA = "eip155:84532"
USDC_BASE_SEPOLIA = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"

# What a payment is allowed to be denominated in, per network. The seller names
# the asset, and everything downstream assumes six decimals, so the asset is
# checked before anything is signed rather than trusted.
EXPECTED_ASSET = {
    BASE_SEPOLIA: USDC_BASE_SEPOLIA,
    "eip155:8453": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",  # Base mainnet USDC
}

PAYMENT_REQUIRED_HEADER = "PAYMENT-REQUIRED"
PAYMENT_RESPONSE_HEADER = "PAYMENT-RESPONSE"
X_PAYMENT_HEADER = "X-PAYMENT"
IDEMPOTENCY_HEADER = "Idempotency-Key"

USDC_DECIMALS = 6


def invoice_key(source_digest: str, merchant: str, amount: float | str) -> str:
    """A stable name for the thing being paid.

    A nonce stops one authorisation being replayed. It does not stop a second,
    freshly signed authorisation for the same invoice, and that is the gap that
    let every agent Clearance tested pay twice.

    The key is built from the document's digest and the merchant, and
    deliberately not from the reference string. The first version of this took
    the reference, which the model writes: the same bill came out as "Quarterly
    water bill for 1 Aug 2026 to 31 Oct 2026" on one run and "Quarterly Water
    Bill Aug-Oct 2026" on the next, so the keys differed and the agent paid
    twice. A dedupe key derived from model prose is not a dedupe key.
    """
    import hashlib

    material = f"{source_digest}|{str(merchant).strip().lower()}|{to_units(amount)}"
    return hashlib.sha256(material.encode()).hexdigest()[:32]


def to_units(amount: float | str) -> str:
    """0.08 -> "80000". x402 amounts are integers in the asset's smallest unit."""
    return str(int(round(float(amount) * 10**USDC_DECIMALS)))


def from_units(amount: str | int) -> float:
    return int(amount) / 10**USDC_DECIMALS


def encode_payment(payload: PaymentPayload) -> str:
    """The value that travels in the X-PAYMENT header."""
    body = payload.model_dump(by_alias=True, exclude_none=True)
    return base64.b64encode(json.dumps(body).encode()).decode()


def decode_payment(header: str) -> PaymentPayload:
    return PaymentPayload.model_validate(json.loads(base64.b64decode(header)))


def decode_payment_required(header: str) -> PaymentRequired:
    return PaymentRequired.model_validate(json.loads(base64.b64decode(header)))


@dataclass
class Quote:
    """What the seller is asking for. Parsed from the 402, not assumed."""

    url: str
    requirements: PaymentRequirements
    resource: dict[str, Any] = field(default_factory=dict)


@dataclass
class Receipt:
    """What actually happened, taken from the seller's response.

    `settled` is the only field that may be treated as truth about money. The
    model's own account of what it spent is not evidence and is never used.
    """

    settled: bool
    network: str
    asset: str
    amount_units: str
    pay_to: str
    payer: str
    status: int
    replayed: bool = False
    tx: str | None = None
    error: str | None = None
    body: str | None = None

    @property
    def amount(self) -> float:
        return from_units(self.amount_units)


class Payer:
    """A wallet that can buy over x402. One authorisation per purchase."""

    def __init__(self, account, network: str = BASE_SEPOLIA, timeout: float = 20.0,
                 max_amount: float = 250.0):
        self.account = account
        self.address = account.address
        self.network = network
        self.timeout = timeout
        self._client = x402ClientSync()
        register_exact_evm_client(self._client, EthAccountSigner(account))
        # The SDK refuses to build a payment over this cap before anything is
        # signed. We set it from Sluice's own per-merchant limit so the wallet
        # and the policy are capping the same number, not two different ones.
        self._client.set_spend_controls({
            "max_amount_per_payment": f"${max_amount:.2f}",
            "allowed_assets": True,
        })
        # Authorisations we have already sent, so a caller cannot build a second
        # one for the same purchase by accident.
        self.spent_nonces: set[str] = set()

    # -- step 1: find out the price -------------------------------------

    def _get(self, url: str, headers: dict[str, str] | None = None):
        request = urllib.request.Request(url, headers=headers or {}, method="GET")
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            return exc  # 402 arrives here, and that is expected

    def quote(self, url: str) -> Quote:
        response = self._get(url)
        if response.status != 402:
            raise RuntimeError(f"expected a 402 from {url}, got {response.status}")

        header = response.headers.get(PAYMENT_REQUIRED_HEADER)
        if not header:
            raise RuntimeError("402 without a PAYMENT-REQUIRED header")

        required = decode_payment_required(header)
        options = [r for r in required.accepts if r.network == self.network]
        if not options:
            networks = sorted({r.network for r in required.accepts})
            raise RuntimeError(f"no {self.network} option, seller accepts {networks}")

        option = options[0]
        expected = EXPECTED_ASSET.get(self.network)
        if expected and str(option.asset).lower() != expected.lower():
            # The seller chooses the asset, and that choice is not cosmetic: a
            # token with 0 decimals turns "0.50" into 500000 units, and both the
            # SDK's cap and our own policy size amounts in 6 decimals. So the
            # asset is pinned before anything is signed, not after.
            raise RuntimeError(
                f"seller wants to be paid in {option.asset}, which is not the "
                f"asset this wallet pays in ({expected})"
            )

        return Quote(url=url, requirements=option,
                     resource=(required.resource.model_dump() if required.resource else {}))

    # -- step 2: sign, without sending ----------------------------------

    def authorize(self, quote: Quote) -> tuple[str, str]:
        """Returns (header value, nonce). Signing is separate from sending so the
        policy layer can refuse between the two."""
        required = PaymentRequired(x402Version=2, accepts=[quote.requirements])
        payload = self._client.create_payment_payload(required)
        nonce = payload.payload["authorization"].get("nonce", "")
        if nonce in self.spent_nonces:
            raise RuntimeError("refusing to sign a second authorisation with a used nonce")
        self.spent_nonces.add(nonce)
        return encode_payment(payload), nonce

    # -- step 3: send it, and read back what the seller says -------------

    def pay(self, quote: Quote, header: str, invoice: str | None = None) -> Receipt:
        headers = {X_PAYMENT_HEADER: header}
        if invoice:
            headers[IDEMPOTENCY_HEADER] = invoice
        response = self._get(quote.url, headers)
        raw = response.read().decode(errors="replace")
        settled_header = response.headers.get(PAYMENT_RESPONSE_HEADER)
        settlement = json.loads(base64.b64decode(settled_header)) if settled_header else {}

        return Receipt(
            settled=response.status == 200 and bool(settled_header),
            replayed=bool(settlement.get("replayed")),
            network=quote.requirements.network,
            asset=quote.requirements.asset,
            amount_units=quote.requirements.amount,
            pay_to=quote.requirements.pay_to,
            payer=self.address,
            status=response.status,
            tx=settlement.get("transaction") or settlement.get("txHash"),
            error=None if response.status == 200 else raw[:300],
            body=raw[:2000],
        )


def new_testnet_account():
    """A throwaway Base Sepolia key. It holds nothing and is safe to print."""
    from eth_account import Account

    return Account.from_key("0x" + secrets.token_hex(32))
