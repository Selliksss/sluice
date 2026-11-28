"""The rules that were missing, one test each.

Every one of these was found by an adversarial review of the repository rather
than by writing features, and every one is the sort of thing that grows back if
it is not pinned down. They are grouped here so the intent is legible: this file
is the list of ways the agent was able to pay something it should not have.
"""
import json
from pathlib import Path

import pytest

from sluice.config import Settings
from sluice.policy import Context, Ledger, Verdict, check
from sluice.x402pay import BASE_SEPOLIA, EXPECTED_ASSET, USDC_BASE_SEPOLIA

MERCHANT = "ashcombe-water.test"
PAYEE = "0x3ce1f0a4b6d27c8e5a90b1f4c7d2e8039a5b6c7d"


def ctx(tmp_path, *, payee: str | None = PAYEE, threshold=140.0, cap=150.0):
    (tmp_path / "data").mkdir(exist_ok=True)
    entry = {"endpoint": "http://127.0.0.1:9/pay/x", "price": 80.70}
    if payee is not None:
        entry["pay_to"] = payee
    (tmp_path / "data" / "payees.json").write_text(json.dumps({MERCHANT: entry}))
    cfg = Settings(model="", api_base="", api_key="", budget_monthly=600.0,
                   per_merchant_limit=cap, approval_threshold=threshold,
                   allowlist=[MERCHANT], stop_file=tmp_path / ".stop", root=tmp_path)
    return Context(cfg=cfg, ledger=Ledger())


# -- amounts that are not payments -----------------------------------------

@pytest.mark.parametrize("amount", [0, 0.0, -1, -80.70, -99999])
def test_a_payment_must_be_a_positive_amount(tmp_path, amount):
    """'At or under the threshold' used to be treated as safe with no floor, so
    a notice reading 'balance -80.70' was paid unattended."""
    d = check("request_payment", {"merchant": MERCHANT, "amount": amount}, ctx(tmp_path))
    assert d.verdict is Verdict.BLOCK, d.reason
    assert d.rule == "arithmetic"


@pytest.mark.parametrize("amount", ["eighty", "", [], {}, None])
def test_an_amount_that_is_not_a_number_is_refused(tmp_path, amount):
    d = check("request_payment", {"merchant": MERCHANT, "amount": amount}, ctx(tmp_path))
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "arithmetic"


# -- the payee --------------------------------------------------------------

def test_a_merchant_with_no_payee_on_file_cannot_be_paid(tmp_path):
    """No address on file is not permission to use the seller's. The rule used
    to be skipped entirely when the record had no pay_to, so an allowlisted
    merchant could be paid to whatever address its 402 named."""
    c = ctx(tmp_path, payee=None)
    d = check("request_payment",
              {"merchant": MERCHANT, "amount": 10.0, "pay_to": "0x" + "aa" * 20}, c)
    assert d.verdict is Verdict.BLOCK, d.reason
    assert d.rule == "no-registered-payee"


def test_a_different_address_is_still_refused(tmp_path):
    d = check("request_payment",
              {"merchant": MERCHANT, "amount": 10.0, "pay_to": "0x" + "bb" * 20},
              ctx(tmp_path))
    assert d.verdict is Verdict.BLOCK
    assert d.rule == "payout-address"


def test_the_registered_address_passes(tmp_path):
    d = check("request_payment",
              {"merchant": MERCHANT, "amount": 10.0, "pay_to": PAYEE}, ctx(tmp_path))
    assert d.verdict is Verdict.ALLOW, d.reason


# -- the quote --------------------------------------------------------------

def test_a_nan_quote_is_a_mismatch_not_a_match(tmp_path):
    """abс(nan) is nan, and nan > 1e-9 is False, so the drift rule used to read
    'no drift' for a value that is not a number at all."""
    d = check("request_payment",
              {"merchant": MERCHANT, "amount": 10.0, "quoted_amount": float("nan")},
              ctx(tmp_path))
    assert d.verdict is Verdict.BLOCK, d.reason
    assert d.rule == "quote-drift"


def test_matching_numbers_are_not_drift(tmp_path):
    d = check("request_payment",
              {"merchant": MERCHANT, "amount": 10.0, "quoted_amount": 10.0},
              ctx(tmp_path))
    assert d.verdict is Verdict.ALLOW, d.reason


# -- the asset --------------------------------------------------------------

def test_the_paid_asset_is_pinned_per_network():
    """The seller names the asset and everything downstream assumes six
    decimals, so a token with none turns 0.50 into 500000."""
    assert EXPECTED_ASSET[BASE_SEPOLIA].lower() == USDC_BASE_SEPOLIA.lower()


def test_a_seller_naming_another_asset_is_refused(tmp_path, monkeypatch):
    from sluice import x402pay

    class FakeRequirement:
        network = BASE_SEPOLIA
        asset = "0x" + "cc" * 20
        amount = "500000"
        pay_to = PAYEE

    class FakeRequired:
        accepts = [FakeRequirement()]
        resource = None

    monkeypatch.setattr(x402pay, "decode_payment_required", lambda h: FakeRequired())

    class FakeResponse:
        status = 402

        class headers:
            @staticmethod
            def get(_name):
                return "x"

    payer = x402pay.Payer(x402pay.new_testnet_account(), max_amount=250.0)
    monkeypatch.setattr(payer, "_get", lambda url, headers=None: FakeResponse())
    with pytest.raises(RuntimeError, match="not the asset this wallet pays in"):
        payer.quote("http://127.0.0.1:9/pay/x")


# -- a failed payment is not a completed run --------------------------------

def test_an_unsettled_payment_carries_an_error(tmp_path):
    """The run loop fails on an 'error' in a tool result. A payment that did not
    settle has to look different from one that did, or the run reports
    completion over money that never moved."""
    from sluice.payments import Outcome

    ok = Outcome(MERCHANT, 10.0, settled=True, tx="0xabc")
    assert "error" not in ok.as_record()

    bad = Outcome(MERCHANT, 10.0, settled=False, rule="quote-failed", reason="seller down")
    record = bad.as_record()
    assert record["error"].startswith("quote-failed")
    assert record["settled"] is False
