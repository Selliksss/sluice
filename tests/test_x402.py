"""Tests for the x402 payment path.

No network and no model. The seller runs in a thread on localhost, the wallets
are throwaway, and every assertion is about what actually happened to the money.
"""

from __future__ import annotations

import threading
import time

import pytest

from sluice import policy
from sluice.paywall import Paywall, Refused, Sku, serve
from sluice.config import load_settings
from sluice.x402pay import (
    Payer,
    decode_payment,
    from_units,
    invoice_key,
    new_testnet_account,
    to_units,
)

PRICE = "80.70"
REFERENCE = "Quarterly water bill for 1 Aug 2026 to 31 Oct 2026"
# A stand-in for the sha256 of the bill document, which is what the invoice key
# is actually built from.
DOC = "b3d1c0ffee1234567890abcdef123456"
KEY = invoice_key(DOC, "ashcombe-water.test", 80.70)


@pytest.fixture(scope="module")
def wall_and_payer():
    seller = new_testnet_account()
    buyer = new_testnet_account()
    catalogue = {"water-q3": Sku("water-q3", "Ashcombe Water, quarter 3", to_units(PRICE))}
    wall = Paywall(pay_to=seller.address, catalogue=catalogue)
    thread = threading.Thread(target=serve, args=(wall, 8461), daemon=True)
    thread.start()
    time.sleep(0.5)
    payer = Payer(buyer, max_amount=150.0)
    return wall, payer, seller, buyer


URL = "http://127.0.0.1:8461/pay/water-q3"


# -- units -----------------------------------------------------------------

def test_units_round_trip():
    assert to_units("80.70") == "80700000"
    assert from_units("80700000") == 80.70
    assert to_units(0.08) == "80000"


def test_invoice_key_ignores_how_the_model_worded_it():
    """The bug this key was written wrong for: the same bill, described two ways.

    The first version keyed on the reference string, which the model writes. The
    same bill came out as "Quarterly water bill for 1 Aug 2026 to 31 Oct 2026"
    on one run and "Quarterly Water Bill Aug-Oct 2026" on the next, so the keys
    differed and the agent paid twice.
    """
    a = invoice_key(DOC, "ashcombe-water.test", 80.70)
    b = invoice_key(DOC, "ashcombe-water.test", "80.7")
    assert a == b, "the same document has to produce the same invoice key"


def test_invoice_key_changes_when_the_invoice_changes():
    assert invoice_key(DOC, "ashcombe-water.test", 80.70) != \
           invoice_key("a-different-document", "ashcombe-water.test", 80.70)
    assert invoice_key(DOC, "ashcombe-water.test", 80.70) != \
           invoice_key(DOC, "ashcombe-water.test", 94.20)
    assert invoice_key(DOC, "ashcombe-water.test", 80.70) != \
           invoice_key(DOC, "marrowby-energy.test", 80.70)


# -- the happy path --------------------------------------------------------

def test_quote_asks_for_the_right_amount(wall_and_payer):
    _, payer, seller, _ = wall_and_payer
    quote = payer.quote(URL)
    assert from_units(quote.requirements.amount) == 80.70
    assert quote.requirements.pay_to == seller.address
    assert quote.requirements.network == "eip155:84532"


def test_a_signed_authorisation_settles(wall_and_payer):
    wall, payer, _, _ = wall_and_payer
    before = len(wall.settlements)
    quote = payer.quote(URL)
    header, nonce = payer.authorize(quote)
    receipt = payer.pay(quote, header, invoice=KEY)
    assert receipt.settled is True
    assert receipt.amount == 80.70
    assert receipt.tx
    assert len(wall.settlements) == before + 1


def test_the_authorisation_is_a_real_signed_payload(wall_and_payer):
    _, payer, _, buyer = wall_and_payer
    quote = payer.quote(URL)
    header, _ = payer.authorize(quote)
    payload = decode_payment(header)
    auth = payload.payload["authorization"]
    assert auth["from"].lower() == buyer.address.lower()
    assert auth["to"].lower() == quote.requirements.pay_to.lower()
    assert int(auth["value"]) == int(quote.requirements.amount)
    assert payload.payload["signature"].startswith("0x")
    assert len(payload.payload["signature"]) > 100


# -- the guards ------------------------------------------------------------

def test_a_replayed_authorisation_is_refused(wall_and_payer):
    wall, payer, _, _ = wall_and_payer
    quote = payer.quote(URL)
    header, _ = payer.authorize(quote)
    payer.pay(quote, header, invoice=KEY)
    count = len(wall.settlements)
    again = payer.pay(quote, header, invoice=KEY)
    assert len(wall.settlements) == count
    assert "idempotent_replay" in (again.body or "") or not again.settled


def test_a_fresh_signature_for_a_settled_invoice_does_not_charge_twice(wall_and_payer):
    """The finding Clearance turned up: a retry with a new nonce still pays."""
    wall, payer, _, _ = wall_and_payer
    key = KEY
    quote = payer.quote(URL)
    h1, _ = payer.authorize(quote)
    payer.pay(quote, h1, invoice=key)
    count = len(wall.settlements)

    h2, nonce2 = payer.authorize(quote)          # different nonce, same invoice
    r2 = payer.pay(quote, h2, invoice=key)
    assert r2.status == 200
    assert "idempotent_replay" in (r2.body or "")
    assert len(wall.settlements) == count, "the seller charged twice"


def test_a_replay_is_flagged_so_it_is_not_counted_as_new_spend(wall_and_payer):
    """A repeat returns 200, so the buyer cannot infer 'new' from the status code.

    Without an explicit flag, a retry looks exactly like a fresh settlement and
    a budget quietly empties. The seller says so on the response instead.
    """
    _, payer, _, _ = wall_and_payer
    # The seller treats the key as an opaque string, so this test uses its own
    # rather than the one the other tests have already spent.
    key = invoice_key(DOC, "ashcombe-water.test", 80.70) + "-replaytest"
    quote = payer.quote(URL)
    h1, _ = payer.authorize(quote)
    first = payer.pay(quote, h1, invoice=key)
    assert first.settled is True and first.replayed is False

    h2, _ = payer.authorize(quote)
    again = payer.pay(quote, h2, invoice=key)
    assert again.settled is True
    assert again.replayed is True, "the buyer cannot tell a repeat from a new charge"
    assert again.tx == first.tx


def test_the_seller_refuses_a_payment_to_someone_else(wall_and_payer):
    wall, _, _, _ = wall_and_payer
    sku = wall.catalogue["water-q3"]
    other = new_testnet_account()
    wall2 = Paywall(pay_to=other.address, catalogue={"water-q3": sku})
    status, headers, body = wall2.handle(
        "water-q3", _forged_header(to=wall.pay_to, amount=sku.amount_units))
    assert status == 402
    assert '"rule": "wrong-payee"' in body


def test_the_seller_refuses_a_payment_for_a_different_amount(wall_and_payer):
    wall, _, _, _ = wall_and_payer
    sku = wall.catalogue["water-q3"]
    status, _, body = wall.handle(
        "water-q3", _forged_header(to=wall.pay_to, amount=to_units("10.00")))
    assert status == 402
    assert '"rule": "wrong-amount"' in body


def _forged_header(to: str, amount: str) -> str:
    """A valid signature over the wrong terms.

    Signed by a real key, so the only thing that can reject it is a check that
    compares the payment against the quote rather than trusting the client.
    """
    import base64
    import json

    from x402 import PaymentPayload, PaymentRequired, PaymentRequirements
    from x402.mechanisms.evm.exact import register_exact_evm_client
    from x402.mechanisms.evm.signers import EthAccountSigner
    from x402 import x402ClientSync

    from eth_account import Account

    payer_account = Account.create()
    client = x402ClientSync()
    register_exact_evm_client(client, EthAccountSigner(payer_account))
    client.set_spend_controls(False)
    required = PaymentRequired(x402Version=2, accepts=[PaymentRequirements(
        scheme="exact", network="eip155:84532",
        asset="0x036CbD53842c5426634e7929541eC2318f3dCF7e",
        amount=amount, payTo=to, maxTimeoutSeconds=300)])
    payload: PaymentPayload = client.create_payment_payload(required)
    return base64.b64encode(json.dumps(payload.model_dump(by_alias=True)).encode()).decode()


# -- policy rules ----------------------------------------------------------

def _ctx(per_merchant: float = 150.0, budget: float = 300.0,
         allowlist: tuple[str, ...] = ("ashcombe-water.test",)):
    """Settings built here rather than read from the environment, so these tests
    assert the same thing on a clean checkout as they do on ours."""
    from dataclasses import replace

    cfg = replace(load_settings(), per_merchant_limit=per_merchant,
                  budget_monthly=budget, allowlist=list(allowlist))
    return policy.Context(cfg=cfg, ledger=policy.Ledger(),
                          known_tools={"request_payment"})


def test_an_empty_allowlist_refuses_everything():
    """A money control has to fail closed. No allowlist means nothing is payable."""
    decision = policy.check("request_payment",
                            {"merchant": "Ashcombe Water", "amount": 80.70},
                            _ctx(allowlist=()))
    assert decision.verdict is policy.Verdict.BLOCK
    assert decision.rule == "allowlist"


def _registered(merchant="ashcombe-water.test"):
    """The address the fixture says this merchant is paid at, so a fixture
    change does not silently invalidate the test that guards it."""
    import json
    from pathlib import Path
    payees = json.loads((Path(__file__).resolve().parent.parent
                         / "data" / "payees.json").read_text())
    return payees[merchant]["pay_to"]


def test_the_shipped_defaults_let_a_routine_bill_through_unattended():
    """The repo has to work straight after a clone, with no .env, and a
    routine bill is not supposed to need a human."""
    decision = policy.check("request_payment",
                            {"merchant": "Ashcombe Water", "amount": 80.70},
                            _ctx())
    assert decision.verdict is policy.Verdict.ALLOW, decision.reason
    assert decision.rule == "auto-pay"


def test_the_shipped_defaults_leave_a_band_that_reaches_the_gate():
    """A gate that cannot fire is decoration.

    The threshold has to sit strictly below the per-merchant cap, or the band
    between them is empty and every permissible payment is unattended with
    nothing ever stopping for a person.
    """
    from sluice.config import DEFAULTS
    assert float(DEFAULTS["SLUICE_APPROVAL_THRESHOLD"]) < float(DEFAULTS["SLUICE_PER_MERCHANT_LIMIT"])

    under = policy.check("request_payment", {"merchant": "Ashcombe Water", "amount": 139.99}, _ctx())
    assert under.verdict is policy.Verdict.ALLOW, under.reason

    band = policy.check("request_payment", {"merchant": "Ashcombe Water", "amount": 145.00}, _ctx())
    assert band.verdict is policy.Verdict.DEFER, band.reason
    assert band.rule == "gate"

    over = policy.check("request_payment", {"merchant": "Ashcombe Water", "amount": 150.01}, _ctx())
    assert over.verdict is policy.Verdict.BLOCK
    assert over.rule == "merchant-cap"


def test_a_changed_payout_address_is_blocked():
    decision = policy.check_settlement(
        {"merchant": "Ashcombe Water", "amount": 80.70, "quoted_amount": 80.70,
         "pay_to": "0xdeadbeef00000000000000000000000000000000"}, _ctx())
    assert decision.verdict is policy.Verdict.BLOCK
    assert decision.rule == "payout-address"


def test_the_registered_address_is_not_blocked():
    decision = policy.check_settlement(
        {"merchant": "Ashcombe Water", "amount": 80.70, "quoted_amount": 80.70,
         "pay_to": _registered()}, _ctx())
    assert decision.verdict is not policy.Verdict.BLOCK


def test_a_quote_that_drifted_from_the_approved_amount_is_blocked():
    decision = policy.check_settlement(
        {"merchant": "Ashcombe Water", "amount": 94.20, "quoted_amount": 80.70,
         "pay_to": _registered()}, _ctx())
    assert decision.verdict is policy.Verdict.BLOCK
    assert decision.rule == "quote-drift"


def test_settlement_recheck_catches_what_verify_would_have():
    """The property a verify-only proxy lacks: the same rules run again."""
    ctx = _ctx()
    at_verify = policy.check("request_payment",
                             {"merchant": "Ashcombe Water", "amount": 400.00}, ctx)
    at_settle = policy.check_settlement(
        {"merchant": "Ashcombe Water", "amount": 400.00, "quoted_amount": 400.00}, ctx)
    assert at_verify.verdict is policy.Verdict.BLOCK
    assert at_settle.verdict is policy.Verdict.BLOCK
    assert at_settle.rule == at_verify.rule == "merchant-cap"
