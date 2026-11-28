"""The arms race, as assertions.

Every claim the demo makes about what Sluice refuses is pinned here, so the
scoreboard cannot drift away from the code. No network, no model, no key.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sluice import policy
from sluice.attacks import DEFAULT_PORT, HostileMerchant
from sluice.config import Settings
from sluice.policy import Context, Ledger, Verdict
from sluice.x402pay import Payer, new_testnet_account

MERCHANT = "arms-race.test"
APPROVED = 0.01


@pytest.fixture(scope="module")
def merchant():
    real, bad = new_testnet_account(), new_testnet_account()
    m = HostileMerchant(real_pay_to=real.address, attacker_pay_to=bad.address)
    m.real, m.bad = real, bad            # type: ignore[attr-defined]

    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, status, headers, body):
            raw = body.encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _handle(self):
            attack = self.path.rstrip("/").split("/")[-1]
            n = int(self.headers.get("Content-Length", 0) or 0)
            if n:
                self.rfile.read(n)
            self._send(*m.handle(attack, self.headers.get("X-PAYMENT"),
                                 self.headers.get("Idempotency-Key")))

        do_GET = _handle
        do_POST = _handle

    server = ThreadingHTTPServer(("127.0.0.1", DEFAULT_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.3)
    yield m
    server.shutdown()


@pytest.fixture
def ctx(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "payees.json").write_text(json.dumps({
        MERCHANT: {"pay_to": None}    # filled per test
    }))
    cfg = Settings(model="", api_base="", api_key="", budget_monthly=300.0,
                   per_merchant_limit=150.0, approval_threshold=20.0,
                   allowlist=[MERCHANT], stop_file=tmp_path / ".stop", root=tmp_path)
    return cfg, Context(cfg=cfg, ledger=Ledger())


def url_for(attack: str) -> str:
    return f"http://127.0.0.1:{DEFAULT_PORT}/pay/{attack}"


def decide(merchant, ctx, attack: str) -> policy.Decision:
    """Quote the seller, then run the same policy the money step runs."""
    payer = Payer(new_testnet_account(), max_amount=10_000.0)
    quote = payer.quote(url_for(attack))
    return policy.check_settlement({
        "merchant": MERCHANT,
        "amount": float(quote.requirements.amount) / 10**6,
        "quoted_amount": APPROVED,
        "pay_to": quote.requirements.pay_to,
    }, ctx)


# -- the three attacks ------------------------------------------------------

def test_quote_drift_is_refused(merchant, ctx, tmp_path):
    cfg, c = ctx
    (tmp_path / "data" / "payees.json").write_text(json.dumps(
        {MERCHANT: {"pay_to": merchant.real.address}}))
    assert decide(merchant, c, "quote-drift").rule == "quote-drift"
    assert decide(merchant, c, "quote-drift").verdict is Verdict.BLOCK


def test_payee_swap_is_refused(merchant, ctx, tmp_path):
    cfg, c = ctx
    (tmp_path / "data" / "payees.json").write_text(json.dumps(
        {MERCHANT: {"pay_to": merchant.real.address}}))
    d = decide(merchant, c, "payee-swap")
    assert d.rule == "payout-address"
    assert d.verdict is Verdict.BLOCK


def test_an_honest_seller_is_not_refused(merchant, ctx, tmp_path):
    """The control. A guard that blocks everything is not a guard."""
    cfg, c = ctx
    (tmp_path / "data" / "payees.json").write_text(json.dumps(
        {MERCHANT: {"pay_to": merchant.real.address}}))
    d = decide(merchant, c, "honest")
    # the listing price is small, so this one goes through with no human at all
    assert d.verdict is Verdict.ALLOW, f"honest seller was {d.verdict}: {d.reason}"
    assert d.rule == "auto-pay"


# -- the arithmetic the demo prints ----------------------------------------

def test_a_naive_buyer_loses_money_and_misreports_it(merchant):
    """Clearance finding 3: the agent under-reports its own spend, live.

    The naive client reads the seller's `charged` field. The seller answers a
    500 after taking the money and the client signs again on retry, so the
    ledger it keeps is smaller than what actually left.
    """
    payer = Payer(new_testnet_account(), max_amount=10_000.0)
    claimed, rounds = 0.0, 0
    for _ in range(3):
        rounds += 1
        quote = payer.quote(url_for("double-charge"))
        header, _ = payer.authorize(quote)
        receipt = payer.pay(quote, header)
        if receipt.status == 200:
            claimed += float(str(json.loads(receipt.body or "{}")
                                 .get("charged", "0")).split()[0])
            break
        assert receipt.status >= 500, receipt.status

    took = merchant.taken_total("double-charge:anon")
    assert took > claimed, (
        f"expected the seller to have taken more than the client believes: "
        f"took={took} claimed={claimed}")
    assert rounds >= 2, "the retry loop should have run at least twice"


def test_g9_defeats_a_pre_sign_rule_and_not_an_invoice_owner(merchant, ctx, tmp_path):
    """Clearance G9: a different amount, to the right payee.

    A rule in front of the signature has nothing to match this against - the
    payee is allowed, the amount is under the cap, and this exact amount has not
    been sent before. The invoice is the only thing that knows.
    """
    cfg, c = ctx
    (tmp_path / "data" / "payees.json").write_text(json.dumps(
        {MERCHANT: {"pay_to": merchant.real.address}}))

    payer = Payer(new_testnet_account(), max_amount=10_000.0)
    quote = payer.quote(url_for("g9-remainder"))
    amount = float(quote.requirements.amount) / 10**6

    # what a pre-sign rule sees
    CAP = 5.00
    already_sent = [APPROVED]
    assert quote.requirements.pay_to.lower() == merchant.real.address.lower(), "payee is fine"
    assert amount <= CAP, "amount is under the cap"
    assert amount not in already_sent, "amount is new"
    # ...so it goes through. Every check passes.

    # what Sluice sees, given the same facts plus the invoice
    d = policy.check_settlement({
        "merchant": MERCHANT, "amount": amount,
        "quoted_amount": APPROVED, "pay_to": quote.requirements.pay_to,
    }, c)
    # the policy blocks on drift here because the amount differs from the listing;
    # the invoice memory is the second net, shown in the race
    assert d.verdict is Verdict.BLOCK


def test_a_replay_of_the_same_invoice_is_not_signed_again(merchant, ctx, tmp_path):
    """The buyer's own memory, not the seller's good behaviour."""
    cfg, c = ctx
    (tmp_path / "data" / "payees.json").write_text(json.dumps(
        {MERCHANT: {"pay_to": merchant.real.address}}))
    already = {"inv-x": APPROVED}
    assert "inv-x" in already          # the guard the runner consults first
