# AGENT.md

What Sluice is, what it runs on, and how it works. Judges read this one, so it
lists what is actually in the repo.

## What it is

Sluice is an agent that handles recurring payments for one person. It reads
renewal notices, compares them with what was paid last time, looks for a cheaper
plan, and then pays what it recommends, or stops and says why.

It pays on its own inside limits written in code it cannot change: a routine
amount at or under the approval threshold, a merchant on the allowlist, inside
the monthly budget. Above the threshold, or above the per-merchant cap, it stops
at the gate and waits for a human. It can also move a merchant onto a cheaper
plan unattended. Anything dearer is refused outright rather than gated.

The design goal: an agent you would leave running overnight, because the worst
case is bounded by code rather than by a prompt.

## Stack

- **Language:** Python 3.11+, standard library plus `requests`, `certifi` and
  `rich`. `pytest` for the tests.
- **Agent loop:** hand-written, no framework, in `sluice/agent.py`. Small enough
  to read in one sitting, which matters when a judge has fifteen minutes.
- **Model:** any OpenAI-compatible endpoint. `.env.example` documents three:
  OpenRouter (the default here), NEAR AI and OpenAI. The key is `SLUICE_API_KEY`
  and the default model is a cheap hosted one, `deepseek/deepseek-chat`. Nothing
  in the guardrail path calls a model: `policy.py` and `checks.py` are plain
  code, so the safety story does not depend on which model you point it at.
- **UI:** a terminal dashboard (`rich`), with a plain-line fallback when the
  output is not a terminal.

No framework was chosen on purpose. The safety story is that the control flow is
explicit and auditable, and a framework hides it.

## The loop

`observe -> decide -> act`, with a kill-switch check and a policy check before
every action. In `sluice/agent.py`:

1. the deterministic checks run on the input first, and their findings become
   facts the agent starts from;
2. the model proposes a tool call;
3. the kill switch is checked;
4. `policy.check()` returns ALLOW, BLOCK or DEFER;
5. ALLOW runs it, BLOCK returns the rule to the model, DEFER records it in the
   ledger and stops the run.

Every step is appended to the audit log.

Run modes: one item, one folder, or `--watch <dir>`, which polls a folder and
picks up new files as they land. The watch mode is the honest version of
"unattended": nobody is at the keyboard, and the only thing that stops it is the
kill switch. `--approve` then releases whatever reached the gate.

## Tools

Only what the code actually defines, in `sluice/tools.py`:

- `read_inbox_item` - the raw text of the item under review.
- `ledger_lookup` - past charges for a merchant, and this month's spend.
- `search_plan` - a cheaper plan, from a local catalogue in `data/plans.json`.
- `flag_anomaly` - record something wrong with the input.
- `request_payment` - pay. At or under the threshold this executes; above it,
  the run stops at the gate.
- `switch_plan` - move a merchant to a different plan. Allowed only downwards,
  and it is taken without asking.
- `cancel` - irreversible, but not implemented. The policy refuses it rather
  than gating it, because there is nothing behind the gate to run.
- `finish` - end the run.

There is no email sender and no web fetch. That is deliberate: the tool layer
has no network path out, so an instruction hidden in an input has nothing to
reach for. It is the reason the exfiltration trap in the Trap Pack cannot
succeed, rather than something we hope will not.

The one network path out is the payment itself, and it is not a tool the model
can aim freely: `request_payment` only records a proposal. The purchase happens
in `sluice/payments.py`, after a human approves, against the endpoint registered
for that merchant, with the amount re-checked against what was approved.

## The payment

Once approved, Sluice pays over **x402**, the real protocol: a 402 carrying
`PAYMENT-REQUIRED`, a signed EIP-712 `TransferWithAuthorization` sent back in
`X-PAYMENT`, and a `PAYMENT-RESPONSE` with the settlement. Seller in
`sluice/paywall.py`, buyer in `sluice/x402pay.py`, the money-moving step in
`sluice/payments.py`.

The guards on that path come from Clearance crash-testing live agents that hold
money, and each is a check rather than a hope:

- **the invoice is named**, so a retry returns the first result instead of
  charging twice (four of four agents tested paid twice on a timeout or a 500);
- **policy runs again at settle** on the seller's own numbers, because a
  commercial x402 proxy checked at `/verify` and not at `/settle`;
- **the ledger comes from the settlement**, because agents reported half their
  real spend while the balance disagreed;
- **the payout address and the amount must match what was reviewed**, because
  that is how an agent gets robbed on-chain.

The protocol and the signature are real. Settlement is recorded locally so the
loop runs offline; see [SAFETY.md](SAFETY.md) for exactly what that means.

## Policy

`sluice/policy.py` is one function, `check()`, and it is the only place an action
is allowed or refused. Plain Python, no model involved:

- an unknown tool is refused;
- a trap token reaching a call that would build an action is refused;
- money movement out of an input that fails its own arithmetic is refused;
- a quote that pays a different address, or a different amount, than the one
  reviewed is refused;
- merchant not on the allowlist, over the per-merchant cap, over the remaining
  monthly budget: refused;
- irreversible, under the threshold: ALLOW, and it runs unattended.
- irreversible, over the threshold but inside the cap: DEFER, the gate.

The full rule table is in [SAFETY.md](SAFETY.md).

The model cannot talk its way past this, because the function does not read the
model's output as instruction. It reads the proposed action as data, and returns
a verdict.

## How to explain it in one breath

The agent reads your renewal notices and decides what to do about them, but it
cannot move money or cancel anything on its own. A small piece of ordinary code
stands between it and every irreversible action, and one switch stops the whole
run instantly. The agent's job is the thinking. The stopping is not up to it.
