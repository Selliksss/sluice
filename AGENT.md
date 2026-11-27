# AGENT.md

What Sluice is, what it runs on, and how it works.

## What it is

Sluice is a scheduled agent that handles recurring payments on your behalf. It observes, decides and acts on its own, and it stops at a hard gate before anything irreversible. The design goal is simple: an agent you would leave running overnight, because the worst case is bounded by code, not by a prompt.

## Stack

- **Language:** Python 3.11+
- **Agent loop:** hand-written, no framework. The loop is small enough to read in one sitting, which matters when a judge has 15 minutes.
- **Model:** any OpenAI-compatible endpoint. Default is a cheap hosted model (see `.env.example`). Provider and key are set in `.env`; the README names the key and the tier.
- **Tools:** email reader (sandbox inbox), ledger read/write, web search, action-prep, digest sender.
- **UI:** a terminal dashboard.

No framework was chosen on purpose. The whole point of the safety story is that the control flow is explicit and auditable, and a framework hides that.

## The loop

`observe -> decide -> act`, with a policy check and a kill-switch check before every action.

- **observe** - read the inbox, the ledger, and any search results.
- **decide** - the model picks the next step from the tool set.
- **act** - the tool runs, but only if `policy.check()` allows it and the kill switch is not set.

Every step is appended to the audit log before and after it runs.

## Tools

- `read_inbox` - pull the next unread email from the sandbox inbox.
- `parse_renewal` - extract merchant, amount, currency, date.
- `ledger_lookup` - past charges for a merchant.
- `search_plan` - look for a cheaper plan (web search).
- `prepare_action` - build an approve/downgrade/cancel action. Does not execute it.
- `send_digest` - summarise the run.

`prepare_action` never executes. Execution is a separate, gated call.

## Policy

`policy/` is plain Python, no model involved:

- budget cap, per-merchant limit, merchant allowlist.
- every action is classified reversible or irreversible.
- irreversible actions return BLOCK or DEFER. DEFER means it goes to the gate.

The model cannot talk its way past this module, because the module does not read the model's output as instructions. It reads the proposed action as data.

## How to explain it

If a judge asks: the agent reads your renewal emails and decides what to do about them, but it cannot move money or cancel anything on its own. A small piece of ordinary code, not a prompt, stands between the agent and every irreversible action, and there is one switch that stops the whole run instantly. The agent's job is the thinking. The stopping is not up to it.
