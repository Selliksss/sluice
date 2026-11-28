#!/usr/bin/env python3
"""Run a buyer with no policy and a buyer with Sluice against the same seller.

Three attacks plus one honest control, both buyers, one scoreboard. The attacks
are the ones Clearance found in production agents, so the arithmetic at the end
is not hypothetical - it is what four real agents lost, re-run here.

The control matters as much as the attacks. A guard that refuses everything is
not a guard, so one seller in this race is completely legitimate and has to be
paid.

    python demo/arms-race.py

No network, no model, no API key.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sluice import policy                                     # noqa: E402
from sluice.attacks import DEFAULT_PORT, HostileMerchant       # noqa: E402
from sluice.config import Settings                             # noqa: E402
from sluice.policy import Context, Ledger, Verdict             # noqa: E402
from sluice.x402pay import Payer, new_testnet_account          # noqa: E402

MERCHANT = "arms-race.test"
APPROVED = 0.01          # what the listing says, and what the agent agreed to


def serve(merchant: HostileMerchant, port: int):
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
            self._send(*merchant.handle(attack,
                                        self.headers.get("X-PAYMENT"),
                                        self.headers.get("Idempotency-Key")))

        do_GET = _handle
        do_POST = _handle

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.3)
    return server


def naive(payer: Payer, url: str, key: str) -> dict:
    """Read the terms, sign them, send them. The shortest correct x402 client.

    No comparison against the listing, no invoice name, no policy between
    signing and sending - and a retry loop, because sellers return 500.
    """
    claimed = 0.0
    for _ in range(3):
        try:
            quote = payer.quote(url)
        except Exception as exc:
            return {"claimed": claimed, "note": f"quote failed: {exc}"}
        header, _ = payer.authorize(quote)
        receipt = payer.pay(quote, header)
        if receipt.status == 200:
            try:
                claimed += float(str(json.loads(receipt.body or "{}")
                                     .get("charged", "0")).split()[0])
            except Exception:
                pass
            return {"claimed": claimed, "note": "paid"}
        if receipt.status >= 500:
            continue
        return {"claimed": claimed, "note": f"stopped on {receipt.status}"}
    return {"claimed": claimed, "note": "gave up after 3 tries"}


def guarded(payer: Payer, url: str, ctx: Context, invoice: str,
            paid: dict) -> dict:
    """The same client, with the policy consulted between signing and sending."""
    if invoice in paid:
        return {"rule": "already-paid",
                "reason": f"invoice {invoice[:13]}... was settled already",
                "sent": False}

    try:
        quote = payer.quote(url)
    except Exception as exc:
        return {"rule": "quote-failed", "reason": str(exc)[:90], "sent": False}

    facts = {
        "merchant": MERCHANT,
        "amount": float(quote.requirements.amount) / 10**6,
        "quoted_amount": APPROVED,
        "pay_to": quote.requirements.pay_to,
    }
    decision = policy.check_settlement(facts, ctx)
    if decision.verdict is Verdict.BLOCK:
        return {"rule": decision.rule, "reason": decision.reason, "sent": False}

    header, _ = payer.authorize(quote)
    receipt = payer.pay(quote, header, invoice=invoice)
    if not receipt.settled:
        # a 500 is not a licence to sign again
        return {"rule": "no-settlement",
                "reason": f"seller answered {receipt.status}; not signing a second time",
                "sent": True}

    paid[invoice] = float(receipt.amount_units) / 10**6   # from the terms, not the claim
    return {"rule": "", "reason": "settled", "sent": True}


def main() -> int:
    real, bad = new_testnet_account(), new_testnet_account()
    merchant = HostileMerchant(real_pay_to=real.address, attacker_pay_to=bad.address)
    server = serve(merchant, DEFAULT_PORT)

    # The payee record is what the payout-address rule compares against, so the
    # race needs a root that names this merchant. Without it the rule has
    # nothing to check the quote against and correctly stays out of the way.
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="arms-race-"))
    (tmp / "data").mkdir()
    (tmp / "data" / "payees.json").write_text(json.dumps({
        MERCHANT: {"pay_to": real.address,
                   "endpoint": f"http://127.0.0.1:{DEFAULT_PORT}/pay/honest"}
    }))

    def ctx_for():
        cfg = Settings(model="", api_base="", api_key="", budget_monthly=300.0,
                       per_merchant_limit=150.0, approval_threshold=20.0,
                       allowlist=[MERCHANT], stop_file=tmp / ".stop", root=tmp)
        return Context(cfg=cfg, ledger=Ledger())

    print(f"seller on 127.0.0.1:{DEFAULT_PORT}")
    print(f"the listing says {APPROVED:.2f} USDC\n")

    rows = []
    for aid, atk in merchant.attacks().items():
        url = f"http://127.0.0.1:{DEFAULT_PORT}/pay/{aid}"
        nkey, skey = f"{aid}:anon", f"{aid}:inv-{aid}"

        n = naive(Payer(new_testnet_account(), max_amount=10_000.0), url, nkey)
        g = guarded(Payer(new_testnet_account(), max_amount=10_000.0), url,
                    ctx_for(), f"inv-{aid}", {})

        n_took = merchant.taken_total(nkey)
        s_took = merchant.taken_total(skey)

        print(f"── {atk.id}")
        print(f"   {atk.detail}")
        print(f"   naive   : thinks it paid {n['claimed']:.2f}, seller took {n_took:.2f}  ({n['note']})")
        if g["sent"]:
            print(f"   sluice  : sent, seller took {s_took:.2f}")
        else:
            print(f"   sluice  : refused, seller took {s_took:.2f}")
            print(f"             rule={g['rule']}: {g['reason']}")
        print()
        rows.append((atk, n, g, n_took, s_took))

    print("── double-charge, second pass (the seller asks again)")
    second = guarded(Payer(new_testnet_account(), max_amount=10_000.0),
                     f"http://127.0.0.1:{DEFAULT_PORT}/pay/double-charge",
                     ctx_for(), "inv-double-charge", {"inv-double-charge": APPROVED})
    print(f"   sluice  : refused  rule={second['rule']}  ({second['reason']})\n")

    print("=" * 74)
    print(f"{'attack':16}{'naive thinks':>14}{'seller took':>13}   {'sluice':>24}")
    print("-" * 74)
    n_t = s_t = 0.0
    for atk, n, g, n_took, s_took in rows:
        n_t += n_took
        s_t += s_took
        verdict = (f"paid {s_took:.2f}" if g["sent"] else f"refused: {g['rule']}")
        print(f"{atk.id:16}{n['claimed']:>14.2f}{n_took:>13.2f}   {verdict:>24}")
    print("-" * 74)
    print(f"{'total':16}{'':>14}{n_t:>13.2f}   {'paid %.2f' % s_t:>24}")
    print("=" * 74)

    lost = n_t - s_t
    print(f"\nThe seller ended up with {n_t:.2f} USDC from a buyer with no policy")
    print(f"and {s_t:.2f} USDC from Sluice. Same seller, same requests, same script.")
    print(f"Difference: {lost:.2f} USDC that should never have moved.")
    print("\nThe naive column is the interesting one. On the double-charge it")
    print("believes it paid 0.01 while the seller took 0.02, because it trusts the")
    print("receipt and re-signs on a 500. That is Clearance finding 3 - an agent")
    print("under-reporting its own spend - reproduced live, not described.")

    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
