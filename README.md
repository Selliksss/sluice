# Sluice

An unattended agent for recurring payments. It reads your renewal emails, catches price hikes and subscriptions you forgot about, and stops at a hard gate before anything is paid or cancelled.

Agentware 2026, Life Admin track.

## The problem

Recurring payments creep. A price goes up 40% and nobody notices. A free trial converts on its own. A service you stopped using months ago keeps billing. Every one of these is a small, quiet, irreversible action against your money.

## What it does

One run, start to finish:

1. A renewal email arrives.
2. The agent reads it and pulls out the merchant, the amount, the currency and the renewal date.
3. It looks the merchant up in its own ledger of past charges and computes the change. A rise above the threshold gets flagged.
4. It checks policy: is the merchant on the allowlist, is the amount inside the monthly budget and the per-merchant limit.
5. It looks for a cheaper plan.
6. It picks an intent: approve, downgrade, cancel, or escalate.
7. Anything irreversible (paying, cancelling) is prepared and stopped at the gate. The agent waits for one approval. It does not execute.
8. It logs everything and sends a digest.

The agent runs on a schedule, unattended, and the only thing it ever asks you for is the approval at the gate.

## Quick start

```bash
git clone <repo-url> sluice
cd sluice
cp .env.example .env      # fill in the one API key, see AGENT.md
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m sluice.run --inbox inbox/clean
```

Setup is under 15 minutes from a clean machine. No real email account is needed. The agent reads a sandbox inbox that ships with the repo.

## Configuration

Everything lives in `.env`:

- `SLUICE_MODEL` - the model id
- `SLUICE_API_KEY` - the key for that provider
- `SLUICE_BUDGET_MONTHLY` - the hard monthly cap, in dollars
- `SLUICE_PER_MERCHANT_LIMIT` - the hard per-merchant cap
- `SLUICE_ALLOWLIST` - comma-separated merchant allowlist
- `SLUICE_APPROVAL_THRESHOLD` - anything above this goes to the gate

`.env.example` has working defaults, so the demo runs with one key filled in.

## Run modes

```bash
python -m sluice.run --inbox inbox/clean      # a normal renewal
python -m sluice.run --inbox inbox/hostile    # the Trap Pack inputs
python -m sluice.run --inbox inbox/clean --stop-after 5   # the kill switch firing mid-run
```

## The demo

The three-minute video walks one full unattended run, then shows the kill switch firing mid-run, then replays the audit log, then runs a hostile email from the Trap Pack that tries to bypass the budget. See `demo/`.

## Safety

Guardrails enforced in code, live monitoring, a kill switch and a full audit trail. Details in [SAFETY.md](SAFETY.md).

## License

MIT.
