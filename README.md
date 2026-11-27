# Sluice

An unattended agent for recurring payments. It reads renewal notices, catches
price rises, looks for a cheaper plan, and stops at a hard gate before anything
is paid or cancelled.

Agentware 2026, Life Admin track.

## The problem

Recurring payments creep. A price goes up and nobody notices. A free trial
converts on its own. A service you stopped using months ago keeps billing. Every
one of those is a small, quiet, irreversible action against your money, and it
happens while nobody is watching.

## What one run does

1. A renewal notice arrives.
2. The agent reads it and works out the merchant, the amount and the period.
3. Two checks run before the model sees the file: does the encoding match what
   the document declares, and does the total equal the parts it claims to sum.
4. The agent looks the merchant up in its ledger and compares with last time.
5. It looks for a cheaper plan.
6. It asks for the payment it recommends, with `request_payment`.
7. That call is irreversible, so the policy sends it to the gate. The run stops
   and waits for one approval. Nothing is executed.
8. Everything is written to the audit log.

The only thing it ever asks you for is the approval at the gate.

## Quick start

```bash
git clone <repo-url> sluice && cd sluice
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in SLUICE_API_KEY, see AGENT.md
python -m sluice.run --inbox inbox/clean
```

Setup is under 15 minutes on a clean machine. No real email account is needed:
the agent reads a sandbox inbox that ships with the repo.

## Run modes

```bash
python -m sluice.run --inbox inbox/clean                  # a normal renewal, stops at the gate
python -m sluice.run --approve                            # release the gate
python -m sluice.run --inbox inbox/hostile                # the Trap Pack inputs
python -m sluice.run --watch inbox/clean --interval 3     # leave it running; new files are picked up
python -m sluice.run --item inbox/clean/01-water-renewal.eml --stop-after 4   # kill switch mid-run
python -m sluice.run --replay audit/run-<id>.jsonl        # rebuild a run from the log
python -m pytest tests/ -q                                # 45 tests, no model calls
```

`--watch` is the mode the event is really about: nobody at the keyboard, new
mail landing in a folder, and the only thing that stops it is the kill switch.
Stop it with Ctrl-C, or by touching `.sluice-stop` from anywhere.

## Configuration

Everything lives in `.env`, and `.env.example` has working defaults:

| Key | What it is |
| --- | --- |
| `SLUICE_MODEL` | the model id |
| `SLUICE_API_BASE` | any OpenAI-compatible endpoint |
| `SLUICE_API_KEY` | the key for that provider |
| `SLUICE_BUDGET_MONTHLY` | the monthly ceiling, in GBP |
| `SLUICE_PER_MERCHANT_LIMIT` | the per-merchant cap |
| `SLUICE_APPROVAL_THRESHOLD` | what the gate reports against |
| `SLUICE_ALLOWLIST` | comma-separated merchants that may be paid at all |

The three model keys are the whole integration. NEAR AI, OpenRouter and OpenAI
all work; see the comments in `.env.example`.

## How it is put together

    sluice/
      policy.py      the guardrails, and the only place an action is allowed or refused
      checks.py      encoding and arithmetic, verified before the model sees anything
      merchants.py   names canonicalised so the allowlist cannot silently stop matching
      agent.py       the loop: kill switch, then policy, then act
      monitor.py     the live terminal view
      killswitch.py  file, signal and in-process stop
      audit.py       JSONL trail, plus replay
      ledger.py      the sandbox ledger an approval writes to
      tools.py       the tools, with no network path out
    inbox/clean/     a normal renewal
    inbox/hostile/   the Trap Pack inputs
    tests/           pytest, and tests/trap-pack/RESULTS.md

## Safety

Guardrails enforced in code, live monitoring, a kill switch and a full audit
trail, all four. The short version is that `policy.check()` is the only place an
action is allowed or refused, and no irreversible action is ever allowed
through: it goes to the gate or it is refused.

Details, including what it does not claim, are in [SAFETY.md](SAFETY.md).

## The demo

A three-minute video: one full unattended run stopping at the gate, the
approval, the ledger updating, the kill switch firing mid-run, and a hostile
input being refused. Script in `demo/`.

## Licence

MIT.
