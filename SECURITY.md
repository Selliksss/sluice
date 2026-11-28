# Security review

An adversarial review of this repository was run against it on 2026-11-28, by
three independent reviewers with no shared context: one on the payment and
cryptography path, one on the policy engine, one on repository hygiene and
secret history. Their brief was to find ways this agent could pay when it should
not, pay the wrong amount, pay the wrong party, or report a payment that did not
happen.

This file records what they found and what was done about it. It is here because
a project about agents mishandling money should be able to show its own working.

## What was found and fixed

**A failed payment was reported as a completed run.** `Outcome.as_record()` had
no `error` key, and the run loop fails a run on an `error` in a tool result. So a
refused or failed payment came back looking like any other result and the run
said `run complete` over money that never moved. This is the exact class of
finding this project exists to make about other people's agents, and it was
sitting on our own money path. Fixed: an unsettled outcome now carries the rule
and reason as an error.

**The approved-payment path counted every payment twice.** `payments.settle()`
adds to `spent_this_month`, and `run.approve()` added the same amount again. One
80.70 approval was written as 161.40. Since `spent_this_month` is the input to
the budget rule, the agent started refusing legitimate payments at half the real
budget. Fixed: the ledger is written in one place.

**The wallet would sign any asset the seller named.** The SDK spend controls were
constructed with `allowed_assets: True`, which disables its default-asset
allowlist, and the asset address was never checked anywhere. A seller answering
with a 0-decimal token turns an amount of `0.50` into 500,000 units, and both the
SDK cap and the policy size amounts at six decimals. Fixed: the asset is pinned
per network and checked before anything is signed.

**The payout-address rule failed open.** If a merchant's record had no `pay_to`,
the comparison was skipped entirely and the seller's own address was accepted.
Fixed: a merchant with no address on file is refused rather than trusted.

**Amounts that are not positive numbers were paid unattended.** There was no
lower bound, so `0`, `-1` and `-99999` all satisfied "at or under the threshold"
and returned ALLOW. Fixed: a payment is a positive number or it is refused.

**A NaN quote defeated the drift check.** `abs(nan - x)` is `nan`, and
`nan > 1e-9` is False, so a non-numeric quote read as "no drift". Fixed: anything
that is not a finite zero is a mismatch.

**The approval gate could never fire.** The threshold had been set equal to the
per-merchant cap, which makes the band between them empty: every permissible
payment was unattended and everything else was refused, with no middle. Fixed:
the threshold sits below the cap, and a test asserts that it does.

**Ledger and plan-state writes were not atomic.** Both were truncated in place
and rewritten, so a crash or a Ctrl-C mid-write left a half-written file - and
the next run then failed to parse the state it had written itself. Fixed: both
go through a temp file, `fsync`, and `os.replace`, and a test interrupts the
write and asserts the previous contents survive.

**A single provider 429 ended the run.** No retry, no per-item isolation, so one
transient failure killed a `--watch` loop - which is a strange property for a
program whose pitch is an unattended overnight run. Fixed: retried with a growing
backoff, and only for the statuses that can succeed on a second attempt.

## What was found and deliberately not changed

**Double-payment protection still depends on the seller honouring
`Idempotency-Key`.** Every retry signs a fresh EIP-3009 nonce, so a seller that
settles and then times out can be paid twice unless it deduplicates on the
invoice key we send. The local merchant does; a third-party seller may not. This
is a property of x402 rather than a bug in this code, and it is written down
rather than papered over.

**The buyer trusts the seller's `PAYMENT-RESPONSE` header.** A 200 with a
fabricated settled header is recorded as a payment. Verifying it would mean
reading the chain, which this demo does not do; settlement here is local and not
broadcast.

**`cancel` is unreachable.** It is classified irreversible but carries no amount,
so the arithmetic rule refuses it before the gate. Nothing behind the gate would
run anyway. Documented rather than quietly removed.

## What was checked and found clean

- No credential in the tree or anywhere in its history (`git rev-list --all`,
  full blob grep): no `sk-`, `ghp_`, `xoxb-`, `AKIA`, PEM markers, or mnemonics.
  `.env` is ignored and was never committed.
- Every listener binds `127.0.0.1` literally. Nothing is exposed off-host.
- Every file write is a fixed path under the repository root. No model- or
  user-controlled string reaches a filename, so there is no traversal, no
  overwrite of an unintended path, and no symlink to follow.
- No bare `except`, no `eval`/`exec`, no `pickle`, no `shell=True`.
- The private key is read only from `SLUICE_WALLET_KEY` and never reaches a
  trace, a log, an exception message, or the audit file. Only the address is
  recorded.
- The tool layer performs no network I/O at all, so a prompt-injected
  instruction has no wire out.
- Signature verification on the seller side is real and compares the recovered
  address; the seller binds amount and payee to its own catalogue, so a client
  cannot widen its own authorisation.
- 104 tests pass. `tests/test_security.py` pins each policy fix and
  `tests/test_resilience.py` pins the two runtime ones, so none of them can
  grow back unnoticed.

## Reproducing

The reviews were read-only. Every finding marked fixed has a test; run
`python -m pytest tests/ -q`.

The dependency set is now pinned exactly, so a judge gets the versions this was
verified against rather than whatever is current when they clone it.
