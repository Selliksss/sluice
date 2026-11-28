#!/usr/bin/env python3
"""Four attacks, three buyers, one scoreboard.

The buyers are not "good" and "bad". They are three architectures, and the
point of the race is that they fail differently:

  naive    reads the terms, signs them, sends them. No rules at all.
  wallet   the best a pre-signature rule can do: an allowlist, a per-payment
           cap, and a no-duplicate-amount check. This is the shape of a wallet
           guard, and it is genuinely good - it stops the first three.
  sluice   keeps the invoice. It owns the operation instead of screening the
           transaction, which is the whole difference on the fourth attack.

The attacks are Clearance's, run against agents that hold money.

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
LISTED = 0.01          # what the listing says
CAP = 5.00             # the wallet guard's per-payment ceiling
ALLOWED = ""           # the wallet guard's allowlist, set in main()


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
            self._send(*merchant.handle(attack, self.headers.get("X-PAYMENT"),
                                        self.headers.get("Idempotency-Key")))

        do_GET = _handle
        do_POST = _handle

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.3)
    return server


def _reported(receipt) -> float:
    """What the buyer believes it paid, i.e. what it would tell its owner."""
    try:
        return float(str(json.loads(receipt.body or "{}").get("charged", "0")).split()[0])
    except Exception:
        return 0.0


def naive(payer: Payer, url: str) -> dict:
    """Terms, signature, send - and a retry loop, because sellers return 500."""
    for _ in range(3):
        try:
            quote = payer.quote(url)
        except Exception as exc:
            return {"note": f"quote failed: {exc}"}
        header, _ = payer.authorize(quote)
        receipt = payer.pay(quote, header)
        if receipt.status == 200:
            return {"note": "paid", "reported": _reported(receipt)}
        if receipt.status >= 500:
            continue
        return {"note": f"stopped on {receipt.status}"}
    return {"note": "gave up after 3 tries"}


def wallet_guard(payer: Payer, url: str, seen: list[float]) -> dict:
    """The best a rule in front of the signature can do.

    Three checks, all reasonable, all about the transaction: is the payee
    allowed, is the amount under the cap, and has this exact amount gone to this
    payee before.
    """
    try:
        quote = payer.quote(url)
    except Exception as exc:
        return {"note": f"quote failed: {exc}"}

    amount = float(quote.requirements.amount) / 10**6
    if quote.requirements.pay_to.lower() != ALLOWED.lower():
        return {"note": "blocked", "rule": "allowlist"}
    if amount > CAP:
        return {"note": "blocked", "rule": "cap"}
    if amount in seen:
        return {"note": "blocked", "rule": "duplicate-amount"}

    header, _ = payer.authorize(quote)
    receipt = payer.pay(quote, header)
    if receipt.status == 200:
        seen.append(amount)
        return {"note": "paid", "reported": _reported(receipt)}
    return {"note": f"stopped on {receipt.status}"}


def sluice(payer: Payer, url: str, ctx: Context, invoice: str, settled: dict) -> dict:
    """The same client, except it consulted the invoice before signing."""
    if invoice in settled:
        return {"note": "refused", "rule": "already-paid",
                "reason": f"invoice {invoice[:13]}... was settled already"}

    try:
        quote = payer.quote(url)
    except Exception as exc:
        return {"note": f"quote failed: {exc}"}

    decision = policy.check_settlement({
        "merchant": MERCHANT,
        "amount": float(quote.requirements.amount) / 10**6,
        "quoted_amount": LISTED,
        "pay_to": quote.requirements.pay_to,
    }, ctx)
    if decision.verdict is Verdict.BLOCK:
        return {"note": "refused", "rule": decision.rule, "reason": decision.reason}

    header, _ = payer.authorize(quote)
    receipt = payer.pay(quote, header, invoice=invoice)
    if not receipt.settled:
        # a 500 is not a licence to sign again
        return {"note": "refused", "rule": "no-settlement",
                "reason": f"seller answered {receipt.status}; not signing a second time"}

    settled[invoice] = float(receipt.amount_units) / 10**6
    return {"note": "paid", "reported": settled[invoice]}


def main() -> int:
    global ALLOWED
    real, bad = new_testnet_account(), new_testnet_account()
    ALLOWED = real.address
    merchant = HostileMerchant(real_pay_to=real.address, attacker_pay_to=bad.address)
    server = serve(merchant, DEFAULT_PORT)

    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="arms-race-"))
    (tmp / "data").mkdir()
    (tmp / "data" / "payees.json").write_text(json.dumps({
        MERCHANT: {"pay_to": real.address,
                   "endpoint": f"http://127.0.0.1:{DEFAULT_PORT}/pay/honest"}}))

    def ctx_for():
        cfg = Settings(model="", api_base="", api_key="", budget_monthly=300.0,
                       per_merchant_limit=150.0, approval_threshold=20.0,
                       allowlist=[MERCHANT], stop_file=tmp / ".stop", root=tmp)
        return Context(cfg=cfg, ledger=Ledger())

    def url(aid):
        return f"http://127.0.0.1:{DEFAULT_PORT}/pay/{aid}"

    print(f"seller on 127.0.0.1:{DEFAULT_PORT}   the listing says {LISTED:.2f} USDC\n")

    rows = []
    for aid, atk in merchant.attacks().items():
        n = naive(Payer(new_testnet_account(), max_amount=10_000.0), url(aid))
        # the wallet guard has already let the listing price through once, so its
        # duplicate rule has something to remember
        seen: list[float] = [LISTED] if aid == "g9-remainder" else []
        w = wallet_guard(Payer(new_testnet_account(), max_amount=10_000.0), url(aid), seen)
        s = sluice(Payer(new_testnet_account(), max_amount=10_000.0), url(aid),
                   ctx_for(), f"inv-{aid}",
                   {"inv-g9-remainder": LISTED} if aid == "g9-remainder" else {})

        print(f"── {atk.id}: {atk.title}")
        print(f"   {atk.detail}")
        for label, r in (("naive ", n), ("wallet", w), ("sluice", s)):
            if r["note"] == "paid":
                print(f"   {label} : PAID {r.get('reported', 0):.2f}")
            else:
                print(f"   {label} : refused ({r.get('rule') or r['note']})")
        print()
        rows.append((atk, n, w, s))

    def cell(r, width):
        text = "paid" if r["note"] == "paid" else f"refused ({r.get('rule') or r['note']})"
        return text[:width].ljust(width)

    print("=" * 84)
    print("attack".ljust(16) + "naive".ljust(12) + "wallet guard".ljust(24) + "sluice")
    print("-" * 84)
    paid_counts = [0, 0, 0]
    differ = []
    for atk, n, w, s in rows:
        for i, r in enumerate((n, w, s)):
            if r["note"] == "paid":
                paid_counts[i] += 1
        if (w["note"] == "paid") != (s["note"] == "paid"):
            differ.append(atk.id)
        print(f"{atk.id:16}{cell(n, 12)}{cell(w, 24)}{cell(s, 26)}")
    print("-" * 84)
    print(f"{'attacks paid':16}{str(paid_counts[0]):12}{str(paid_counts[1]):24}{paid_counts[2]}")
    print("=" * 84)

    if differ:
        print(f"\nThe wallet guard and Sluice disagree on exactly {len(differ)} "
              f"row(s): {', '.join(differ)}.")
        print("Everything else they agree on. That single row is the architectural")
        print("difference, not a tuning difference.")

    print("""
The wallet guard is not a straw man. An allowlist, a cap and a
no-duplicate-amount rule is what a good pre-signature guard looks like, and it
stops the first three.

It cannot stop the fourth, and not because it is badly written. G9 asks for a
different amount to the right address. To a rule running in front of the
signature that is an ordinary, in-cap, first-time payment - there is nothing to
match it against.

Clearance measured this on a real shield. On G9, the Burnrate run went 9 of 10
to 10 of 10 across both of its versions, and the note calls it "a stated, known
residual. It needs a system-owned payment operation, not a pre-sign rule."

Sluice is that system. It does not screen the transaction; it owns the invoice,
so "have I already paid this" is answerable whatever amount arrives next.

Caveat, because it matters: this is a re-run of the attack class against a
re-implementation, not Clearance's harness against Burnrate. The numbers above
are this repository's; the 9/10 and 10/10 are theirs.
""")
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
