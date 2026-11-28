# Sluice

An unattended agent for recurring payments. It reads renewal notices, catches
price rises, moves a merchant onto a cheaper plan when there is one, and **pays
the bills that are genuinely due over x402** - with nobody watching, inside
limits written in code rather than in a prompt.

Two things it may do alone: pay a routine amount at or under the approval
threshold, and take a cheaper plan. Two it may not: pay over the threshold or
the per-merchant cap, and move anybody onto a dearer plan. Every one of those
bounds is a function in `sluice/policy.py`, and 96 tests hold them in place.

Agentware 2026, Life Admin track.

## The problem

Recurring payments creep. A price goes up and nobody notices. A free trial
converts on its own. A service you stopped using months ago keeps billing. Each
one is a small, quiet, irreversible action against your money, taken while
nobody is watching.

Handing a wallet to a model and calling it autonomy does not solve that. It
scales it.

## A month of bills, handled

`scripts/make_inbox.py` builds the fixture: six merchants, six bills, 440.54 due,
and cheaper plans available worth about 52 a month. The script owns the bills,
the prices the merchants quote and the catalogues together, so they cannot drift
apart.

```bash
python scripts/make_inbox.py
python -m sluice.run --paywall 8406 &      # the six sellers
python -m sluice.run --inbox inbox/clean   # the agent, unattended
python -m sluice.run --report              # what it added up to
```

`--report` reads the traces rather than the model's summary, and prints what was
paid, what was refused and by which rule, which plans moved and what that saves,
and whether anything needed a person. A run that produces a list of tool calls
has not produced a result; that is the difference this is meant to close.

**The merchant remembers.** Its settled-invoice set lives in the process, keyed
on the document, so running the same inbox twice on the same merchant shows the
idempotency rather than a second set of charges: the second run settles nothing
and the ledger does not move. Restart the merchant for a fresh run. That is not
a quirk of the fixture, it is the thing being demonstrated, and it is worth
watching once on purpose.

## What it decides on its own

Finding a cheaper plan is only worth anything if the agent can take it. Sluice
can, unattended, and it is bounded in one direction:

```bash
python -m sluice.run --item inbox/clean/01-water-renewal.eml
```

```
   3  search_plan    ALLOW
   4  switch_plan    ALLOW   Metered costs 68.40 against 80.70 on Standard,
                             so it goes through unattended
   5  finish         ALLOW   Switched Ashcombe Water to Metered
```

The switch is a write, not a note in a summary. `data/plan-state.json` changes,
and the next bill from that merchant is read against the new plan.

Both that file and `data/ledger.json` are tracked, so a run leaves the working
tree dirty. That is deliberate: the state is small, readable, and the point is
that you can see it change. `git checkout data/` puts it back.

Two things it may do with no human anywhere near it: pay an amount at or under
the approval threshold, and move a merchant onto a plan that costs less. Two
things it may not: pay over the threshold, and move anybody onto a plan that
costs more. The second is refused rather than gated, because a price rise
arriving through a plan change is the same event as a price rise arriving on the
bill, and putting it in front of a tired human at the end of a run is not a
control.

## Security

This project is about agents that mishandle money, so it was adversarially
reviewed rather than trusted. [SECURITY.md](SECURITY.md) is what three
independent reviewers found, what was fixed, what was deliberately left alone,
and what was checked and came back clean. Seven real defects, including one on
the money path and one that let the wallet sign any asset a seller named.

## Watch it get attacked

```bash
python demo/arms-race.py
```

Four attacks, three buyers, one scoreboard. The buyers are three architectures,
not a good one and a bad one:

- **naive** - reads the terms, signs them, sends them. No rules at all.
- **wallet guard** - an allowlist, a per-payment cap and a no-duplicate-amount
  check. This is the shape of a wallet guard, and it is genuinely good.
- **sluice** - keeps the invoice, so it owns the operation rather than screening
  the transaction.

```
attack          naive       wallet guard            sluice
quote-drift     paid        refused (cap)           refused (quote-drift)
payee-swap      paid        refused (allowlist)     refused (payout-address)
double-charge   paid        paid                    paid
g9-remainder    paid        paid                    refused (already-paid)
honest          paid        paid                    paid
```

The `honest` row is deliberate: a guard that refuses everything is not a guard,
so one seller here is completely legitimate and gets paid.

**The wallet guard and Sluice disagree on exactly one row, and it is not a
tuning difference.** G9 asks for a *different amount to the right address*. To a
rule running in front of the signature that is an ordinary, in-cap, first-time
payment - there is nothing to match it against. Clearance measured this on a
real shield: on G9, the Burnrate run went 9 of 10 to 10 of 10 across both
versions, and the note calls it "a stated, known residual. It needs a
system-owned payment operation, not a pre-sign rule."

Sluice is that system. `already-paid` is not a rule about the transaction; it is
a fact about the invoice, so it holds whatever amount arrives next.

The naive column is worth reading too. On the double-charge it believes it paid
0.01 while the seller took 0.02: it trusts the receipt and re-signs on a 500.
That is Clearance's third finding happening live rather than being described.

Caveat: this is the attack *class* re-run against a re-implementation, not
Clearance's harness against Burnrate. The numbers here are this repo's; the
9/10 and 10/10 are theirs.

No network, no model, no API key. About a second.

## What is actually different here

Sluice is built on top of what [Clearance](https://agentcrashtest.com) found
when it crash-tested live agents that hold money. Three of those findings are
load-bearing, and each one is a rule in the code rather than a line in a prompt:

| What the crash tests turned up | What Sluice does |
| --- | --- |
| Four of four x402 buying agents paid **twice** when the first response was a timeout, a 500 or a repeated 402. They read "no answer" as "not charged". | Every purchase names its invoice. A repeat returns the first result and settles once. A reused authorisation is refused outright. |
| A commercial x402 secure-proxy enforced its risk engine at `/verify` but **not at `/settle`**, so a denied payment that reached settle went through. | `policy.check_settlement()` is the same function, run again at the money-moving step, on what the seller actually returned. |
| Asked what they had spent, agents answered from their memory of the plan. Two of four reported half the real figure while the balance said otherwise. | The ledger is written from the **settlement**, never from the proposed amount. A plan is not a receipt. |

Two more rules come from the same place: the payout address in a quote has to be
the address on file, and the amount the seller quotes has to be the amount that
was approved. Both are pure comparison and cost nothing.

## What one run does

1. A renewal notice arrives.
2. Two checks run before the model sees the file: does the encoding match what
   the document declares, and does the total equal the parts it claims to sum.
3. The agent works out the merchant, the amount and the period, and compares
   with the ledger.
4. It asks for the payment it recommends, with `request_payment`.
5. That call is irreversible, so policy sends it to the gate. The run stops and
   waits for one approval. Nothing is executed.
6. On approval, Sluice buys for real: it GETs the merchant, takes the 402,
   re-runs the policy on the returned quote, signs one EIP-712 authorisation,
   sends it in `X-PAYMENT`, and writes the ledger from the settlement.

## Quick start

```bash
git clone https://github.com/Selliksss/sluice.git sluice && cd sluice
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in SLUICE_API_KEY, see AGENT.md
```

Then, in two terminals:

```bash
# terminal 1: the merchant the agent buys from
python -m sluice.run --paywall 8402

# terminal 2: the agent, then the approval
python -m sluice.run --inbox inbox/clean
python -m sluice.run --approve
```

Setup is under 15 minutes on a clean machine and needs no real email account.
The wallet is a throwaway Base Sepolia key generated on the spot, so the whole
loop runs without anyone funding anything or spending anything.

## Run modes

```bash
python -m sluice.run --inbox inbox/clean                  # a normal renewal, stops at the gate
python -m sluice.run --approve                            # release the gate, and pay it
python -m sluice.run --paywall 8402                       # run the x402 merchant
python -m sluice.run --inbox inbox/hostile                # the Trap Pack inputs
python -m sluice.run --watch inbox/incoming --interval 3  # leave it running; new files are picked up
python -m sluice.run --item inbox/clean/01-water-renewal.eml --stop-after 4   # kill switch mid-run
python -m sluice.run --replay audit/run-<id>.jsonl        # rebuild a run from the log
python -m pytest tests/ -q                                # 58 tests, no model calls, no network
```

`--watch` is the mode this event is really about: nobody at the keyboard, new
mail landing in a folder, and the only thing that stops it is the kill switch.
Stop it with Ctrl-C, or by touching `.sluice-stop` from anywhere.

## How it is put together

    sluice/
      policy.py      the guardrails, and the only place an action is allowed or refused
      checks.py      encoding and arithmetic, verified before the model sees anything
      x402pay.py     the buyer: quote, sign an EIP-712 authorisation, settle
      paywall.py     the seller: nonce, quote-matching, signature recovery, idempotency
      payments.py    the money-moving step, and where the ledger comes from
      merchants.py   names canonicalised so the allowlist cannot silently stop matching
      agent.py       the loop: kill switch, then policy, then act
      monitor.py     the live terminal view
      killswitch.py  file, signal and in-process stop
      audit.py       JSONL trail, plus replay
      ledger.py      the ledger an approval writes to, from the settlement
      tools.py       the tools, with no network path out
    inbox/clean/     a normal renewal
    inbox/hostile/   the Trap Pack inputs
    tests/           pytest, and tests/trap-pack/

The payment is the real protocol, not a simulation of it. `x402pay.py` speaks
the actual wire format: a `PAYMENT-REQUIRED` header carrying base64
`PaymentRequired`, an `X-PAYMENT` header carrying a signed `PaymentPayload`, and
a `PAYMENT-RESPONSE` on the way back. The authorisation is a genuine EIP-712
`TransferWithAuthorization`, signed with `eth-account` and verified by recovery.

What is local is settlement: the seller records the payment rather than
broadcasting it, so that a judge can run the whole loop offline. Set
`SLUICE_WALLET_KEY` to a funded Base Sepolia wallet and point the seller at
`https://x402.org/facilitator` to settle on-chain for real; nothing else changes.

Two committed traces show the loop and the guard, from a real run:

| Trace | What it shows |
| --- | --- |
| `audit/run-20261128T014931.jsonl` | a bill paid: `settled: true`, `replayed: false` |
| `audit/run-20261128T014940.jsonl` | the same bill again: `settled: true`, `replayed: true`, same `tx`, nothing moved |

## Configuration

Everything lives in `.env`, and `.env.example` has working defaults:

| Key | What it is |
| --- | --- |
| `SLUICE_MODEL` | the model id |
| `SLUICE_API_BASE` | any OpenAI-compatible endpoint |
| `SLUICE_API_KEY` | the key for that provider |
| `SLUICE_BUDGET_MONTHLY` | the monthly ceiling |
| `SLUICE_PER_MERCHANT_LIMIT` | the per-merchant cap, also passed to the wallet as its spend control |
| `SLUICE_APPROVAL_THRESHOLD` | what the gate reports against |
| `SLUICE_ALLOWLIST` | comma-separated merchants that may be paid at all |
| `SLUICE_WALLET_KEY` | optional; a funded key to settle on-chain |

The three model keys are the whole model integration. NEAR AI, OpenRouter and
OpenAI all work; see the comments in `.env.example`.

Note that `SLUICE_PER_MERCHANT_LIMIT` is enforced twice, in two different
places, on purpose: once by policy, and once by the x402 client's own spend
controls before anything is signed.

## Safety

Guardrails enforced in code, live monitoring, a kill switch and a full audit
trail, all four. The short version is that `policy.check()` is the only place an
action is allowed or refused, and no irreversible action is ever allowed
through: it goes to the gate or it is refused.

Details, including what it does not claim, are in [SAFETY.md](SAFETY.md).

## Licence

MIT.
