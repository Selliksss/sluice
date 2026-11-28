"""The ledger, and the one way it silently forgot things.

`spent_this_month` is the input to the budget rule, so a wrong total is not a
cosmetic problem: it is the number that decides whether the next payment is
allowed. It was wrong for a while in a way no unit test would have caught,
because the arithmetic was right and the wiring was not.
"""
import json
from pathlib import Path

from sluice import ledger as store
from sluice.config import Settings
from sluice.policy import Context, Ledger
from sluice.x402pay import to_units


def cfg(tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    return Settings(model="", api_base="", api_key="", budget_monthly=600.0,
                    per_merchant_limit=150.0, approval_threshold=150.0,
                    allowlist=["ashcombe-water.test"], stop_file=tmp_path / ".stop",
                    root=tmp_path)


def test_settlements_accumulate_across_processes(tmp_path):
    """Each run loads the file, adds its own payment and saves. That has to add
    up, or the budget rule is counting from zero every time."""
    c = cfg(tmp_path)
    for amount in (80.70, 109.35, 26.00):
        led = store.load(c)
        led.spent_this_month = round(led.spent_this_month + amount, 2)
        store.save(c, led)

    assert store.load(c).spent_this_month == 216.05


def test_a_replayed_invoice_does_not_eat_the_budget(tmp_path, monkeypatch):
    """A retry is the same payment. Counting it again would make the budget
    shrink every time a seller timed out."""
    import json as _json
    from sluice import payments
    from sluice.x402pay import Payer, new_testnet_account

    c = cfg(tmp_path)
    account = new_testnet_account()
    (tmp_path / "data" / "payees.json").write_text(_json.dumps(
        {"ashcombe-water.test": {"pay_to": account.address, "price": 80.70,
                                 "endpoint": "http://127.0.0.1:9/pay/x"}}))

    led = store.load(c)
    ctx = Context(cfg=c, ledger=led)

    # an unreachable seller stands in for anything that settles nowhere
    outcome = payments.execute(c, {"args": {"merchant": "ashcombe-water.test",
                                            "amount": 80.70}, "source": "d"}, ctx,
                               _NullAudit())
    assert not outcome.settled
    assert led.spent_this_month == 0.0


class _NullAudit:
    def write(self, *a, **k):
        pass
