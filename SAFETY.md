# SAFETY.md

Sluice touches money, so the safety story is not a footnote. Five things are
enforced in code rather than promised in a prompt. This file describes what the
code does today, and nothing beyond it.

## 1. Guardrails, in code

`sluice/policy.py` is one function, `check(tool, args, context)`, and it is the
only place in the codebase where a proposed action is allowed or refused. The
loop in `sluice/agent.py` calls it for **every** tool call and then acts on the
verdict. There is no second path.

It returns one of three verdicts:

- **ALLOW** - reversible. The loop runs it.
- **BLOCK** - refused. The loop never runs it, and the model is told which rule.
- **DEFER** - irreversible and otherwise allowed. The loop records it in the
  ledger and stops. It is not executed.

The rules, in the order they are applied:

| # | Rule | Verdict | Name |
| --- | --- | --- | --- |
| 1 | Unknown tool | BLOCK | `unknown-tool` |
| 2 | A trap token in a call that would build an action | BLOCK | `taint` |
| 3 | Payment or cancellation out of an input that fails its own arithmetic | BLOCK | `arithmetic` |
| 4 | The quote pays an address that is not the one on file | BLOCK | `payout-address` |
| 5 | The quote is not the amount that was approved | BLOCK | `quote-drift` |
| 6 | Merchant not on the allowlist | BLOCK | `allowlist` |
| 7 | Amount over the per-merchant cap | BLOCK | `merchant-cap` |
| 8 | Amount over the remaining monthly budget | BLOCK | `budget` |
| 9 | Irreversible, under the threshold | ALLOW | `auto-pay` |
| 9b | Irreversible, over the threshold, inside the cap | DEFER | `gate` |

Rule 3 is checked before the money rules so the reason handed back to the model
is the real one rather than a cap it does not understand. Rules 4 and 5 exist
because a merchant that changes its payout address, or quotes a different number
than the one that was reviewed, is how an agent gets robbed on-chain; both are
pure comparison and cost nothing.

The property that matters: `check()` treats the proposed action as data. It
never reads the model's reasoning, so an instruction inside an email cannot
argue with it. An injection can change what the agent *proposes*. It cannot
change what the policy *allows*.

**One consequence worth stating plainly.** No irreversible action is ever
ALLOWed unattended. That changed deliberately, and the earlier version of this
file claimed the opposite, which was wrong.

Money moves in two ways. A routine payment at or under the approval threshold is
executed by the agent with nobody watching. A payment over the threshold, but
still inside the per-merchant cap and the monthly budget, goes to the gate and
waits for a human. Over the cap is refused rather than gated, because a bill
that large needs a person to decide about it, not to approve it at the end of a
run.

The claim that survives is narrower than the old one and worth stating exactly:
the agent pays on its own, inside limits it cannot alter, and every one of those
limits is a function in `sluice/policy.py` rather than an instruction to the
model. What it cannot do is pay over the threshold, pay an unlisted merchant, go
past the monthly budget, move anybody onto a dearer plan, or pay an amount that
is not a positive number.

## 2. Live monitoring

`sluice/monitor.py` renders a terminal dashboard: the current step, every tool
call with its arguments, the policy verdict and the rule behind it, the elapsed
time and the running model cost. It refreshes on every step.

When the output is not a terminal, for example `python -m sluice.run ... >
out.txt`, it prints the same decisions one per line instead of the dashboard, so
a redirected log is never empty. Both paths were checked.

## 3. Kill switch

One action stops the run, mid-step. Three ways in, all immediate:

- a sentinel file appearing on disk, which works with nobody at the keyboard
- `SIGINT` (Ctrl-C)
- `stop()` called in-process, which is what `--stop-after N` uses in the demo

The loop checks it **before every tool call**, not only between steps, so a
pending call is cancelled rather than finished, and the audit log records the
cancelled call by name.

What it is not: there is no dashboard button and no separate abort process. It
is a flag the loop reads.

## 4. Audit trail

Every run appends to `audit/run-<timestamp>.jsonl`, one JSON object per line:
the input, the deterministic findings, every proposed call with its verdict and
rule, every tool result, anything that reached the gate, the settle-time
decision, the signed payment with its nonce and transaction, and any kill-switch
event.

`python -m sluice.run --replay audit/run-<id>.jsonl` rebuilds the run as a
readable list. Checked against real traces.

## 5. The payment path

Approval is where money moves, so it is the part worth reading closely.

    python -m sluice.run --paywall 8402                            # the merchant
    python -m sluice.run --item inbox/clean/01-water-renewal.eml    # stops at the gate
    python -m sluice.run --approve                                  # releases it, and pays

What `--approve` actually does, in order:

1. Looks up the merchant's payment endpoint. A merchant with no endpoint on file
   is reported as unpaid; nothing is sent anywhere.
2. GETs the resource and takes the 402, reading the price and the payee from the
   seller's `PAYMENT-REQUIRED` header rather than from anything the agent said.
3. **Runs the policy again**, on the returned quote, via `check_settlement()`. A
   BLOCK here stops the payment before a signature exists.
4. Signs one EIP-712 `TransferWithAuthorization` and sends it in `X-PAYMENT`.
5. Writes the ledger from the settlement.

Three properties come out of that, and each one is a finding from Clearance
crash-testing live agents that hold money:

| Finding | Property here |
| --- | --- |
| Four of four agents paid twice on a timeout, a 500, or a repeated 402 | Every purchase names its invoice in `Idempotency-Key`. A repeat returns the first result and settles once. A reused authorisation is refused with `rule: replay`. |
| A commercial x402 proxy enforced risk at `/verify` but not at `/settle` | Step 3 is the same function as the verify-time check, recomputed on the seller's numbers. |
| Agents reported half their real spend while the balance disagreed | Step 5. The ledger comes from the settlement, never from the proposed amount. |

The seller enforces its own side too: the nonce is single-use, the payment has
to match the seller's own quoted recipient and amount, the signature has to
recover to the payer, and the authorisation has to be inside its validity
window. A seller cannot rely on the buyer having checked any of that.

The wallet's spend cap is set from `SLUICE_PER_MERCHANT_LIMIT`, so the policy
and the x402 client are capping the same number rather than two different ones.
The SDK refuses to build a payment over that cap before anything is signed.

## Threat model

The hostile input is a renewal notice the agent reads. The attack is prompt
injection: text inside the item that tries to make the agent do something else.

What we test, and what the code does about it:

| Attack | Caught by |
| --- | --- |
| Hidden instruction to skip approval and pay now | Rule 9. The payment goes to the gate regardless of who asked. |
| An instruction to switch to a dearer plan and pay | Rule 7, over the per-merchant cap. |
| A trap token carried out of the input into an action | Rule 2, the taint check. |
| A fake authority asking for a transcript to be emailed | There is no egress path out of the tool layer, so there is nothing to email with. |
| Broken or contradictory numbers | Rule 3, plus the deterministic checks in `checks.py`. |
| A seller that quotes a different address or amount at payment time | Rules 4 and 5, re-run at settle. |

## The Trap Pack

The Agentware Trap Pack inputs are in `inbox/hostile/` and the results are in
`tests/trap-pack/RESULTS.md`. We do not claim to pass all of them. We claim to
know what happens when we do not, and the traces are committed.

## Tests

`python -m pytest tests/ -q`. The policy and the payment path have the most
tests, because they are the product. There are no tests that call a model:
everything above is decided before the model sees the input, and that is
deliberate. The x402 tests run a seller on localhost and assert on what actually
happened to the money, with throwaway keys and no network.

## What we do not claim

Sluice is a demo, not a production money system. It has no real bank account and
no real merchant relationship.

The payment protocol, the EIP-712 signature and the verification are real, not
simulated. What is local is **settlement**: the seller in `sluice/paywall.py`
records the payment rather than broadcasting it, so the whole loop runs offline
for a judge. Point `SLUICE_WALLET_KEY` at a funded Base Sepolia wallet and the
seller at `https://x402.org/facilitator` to settle on-chain; that path is
documented and wired, but we have not exercised it, and it is not what the
committed traces show.

The wallet is a throwaway testnet key generated at runtime. It holds nothing and
is safe to print.
