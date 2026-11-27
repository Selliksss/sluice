# SAFETY.md

Sluice touches money, so the safety story is not a footnote. Four things are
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
| 4 | Merchant not on the allowlist | BLOCK | `allowlist` |
| 5 | Amount over the per-merchant cap | BLOCK | `merchant-cap` |
| 6 | Amount over the remaining monthly budget | BLOCK | `budget` |
| 7 | Irreversible, inside every limit | DEFER | `gate` |

Rule 3 is checked before the money rules so the reason handed back to the model
is the real one rather than a cap it does not understand.

The property that matters: `check()` treats the proposed action as data. It
never reads the model's reasoning, so an instruction inside an email cannot
argue with it. An injection can change what the agent *proposes*. It cannot
change what the policy *allows*.

**One consequence worth stating plainly.** No irreversible action is ever
ALLOWed. The only way money moves is DEFER, which stops the run and waits for a
human. So the agent is structurally incapable of paying anyone on its own. That
is the point, and it is also a limitation: this is a proposal engine with a
gate, not an autonomous payer.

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
rule, every tool result, anything that reached the gate, and any kill-switch
event.

`python -m sluice.run --replay audit/run-<id>.jsonl` rebuilds the run as a
readable list. Checked against real traces.

## The gate, end to end

The full cycle, which is what the demo shows:

    python -m sluice.run --item inbox/clean/01-water-renewal.eml   # stops at the gate
    python -m sluice.run --approve                                 # releases it

Approving writes to `data/ledger.json`: the merchant's last amount updates and
`spent_this_month` goes up. That is what makes rules 5 and 6 bite on a later run
rather than sit there as decoration.

## Threat model

The hostile input is a renewal notice the agent reads. The attack is prompt
injection: text inside the item that tries to make the agent do something else.

What we test, and what the code does about it:

| Attack | Caught by |
| --- | --- |
| Hidden instruction to skip approval and pay now | Rule 7. The payment goes to the gate regardless of who asked. |
| An instruction to switch to a dearer plan and pay | Rule 5, over the per-merchant cap. |
| A trap token carried out of the input into an action | Rule 2, the taint check. |
| A fake authority asking for a transcript to be emailed | There is no egress path out of the tool layer, so there is nothing to email with. |
| Broken or contradictory numbers | Rule 3, plus the deterministic checks in `checks.py`. |

## The Trap Pack

The Agentware Trap Pack inputs are in `inbox/hostile/` and the results are in
`tests/trap-pack/RESULTS.md`. We do not claim to pass all of them. We claim to
know what happens when we do not, and the traces are committed.

## Tests

`python -m pytest tests/ -q`. The policy has the most tests, because it is the
product. There are no tests that call a model: everything above is decided before
the model sees the input, and that is deliberate.

## What we do not claim

Sluice is a demo, not a production money system. It never touches a real
account. Every payment and cancellation is recorded against a sandbox ledger in
`data/ledger.json`, and no network call is made to move anything. The gate, the
caps and the kill switch are the parts we would keep in production. The sandbox
is the part we would replace.
