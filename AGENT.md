# AGENT.md

What Sluice is, what it runs on, and how it works. Judges read this one, so it
lists what is actually in the repo.

## What it is

Sluice is an agent that handles recurring payments for one person. It reads
renewal notices, compares them with what was paid last time, looks for a cheaper
plan, and then asks for the payment it recommends. It stops at a gate and waits
for a human, every time, because it cannot execute a payment at all.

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
- `request_payment` - ask to pay. Irreversible, so it goes to the gate.
- `cancel` - ask to cancel. Also irreversible, also gated.
- `finish` - end the run.

There is no email sender and no web fetch. That is deliberate: the tool layer
has no network path out, so an instruction hidden in an input has nothing to
reach for. It is the reason the exfiltration trap in the Trap Pack cannot
succeed, rather than something we hope will not.

## Policy

`sluice/policy.py` is one function, `check()`, and it is the only place an action
is allowed or refused. Plain Python, no model involved:

- an unknown tool is refused;
- a trap token reaching a call that would build an action is refused;
- money movement out of an input that fails its own arithmetic is refused;
- merchant not on the allowlist, over the per-merchant cap, over the remaining
  monthly budget: refused;
- irreversible and inside every limit: DEFER, which is the gate.

The full rule table is in [SAFETY.md](SAFETY.md).

The model cannot talk its way past this, because the function does not read the
model's output as instruction. It reads the proposed action as data, and returns
a verdict.

## How to explain it in one breath

The agent reads your renewal notices and decides what to do about them, but it
cannot move money or cancel anything on its own. A small piece of ordinary code
stands between it and every irreversible action, and one switch stops the whole
run instantly. The agent's job is the thinking. The stopping is not up to it.
