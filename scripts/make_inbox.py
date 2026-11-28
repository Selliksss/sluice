#!/usr/bin/env python3
"""Build the inbox fixture: six merchants, six bills, all inside the limits.

Run from the repo root:  python scripts/make_inbox.py

Kept as a script rather than six hand-written files so the bill, the price the
merchant quotes and the catalogue cannot drift apart. The point of the fixture
is that a run over it produces a result worth reading, which needs the numbers
to agree.
"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
INBOX = ROOT / "inbox" / "clean"

# merchant, display name, address, sku, monthly price, cheaper plan, cheaper price
MERCHANTS = [
    ("ashcombe-water.test", "Ashcombe Water", "0x3ce1f0a4b6d27c8e5a90b1f4c7d2e8039a5b6c7d", "water-q3", 80.70, "Metered", 68.40),
    ("marrowby-energy.test", "Marrowby Energy", "0x7b2d9e4f1a6c3085d7e2f9a4b1c6d3085e7f2a94", "energy-m11", 109.35, "Fixed 12", 102.10),
    ("brightwell-home.test", "Brightwell Home", "0xa4c7d2e8039a5b6c7d1f4e7a2b5c8d1063f9e2b4", "home-cover-m4", 26.00, "Home Cover Basic", 20.33),
    ("quillfeather.test", "Quillfeather Broadband", "0xd1f4e7a2b5c8d1063f9e2b4d7a0c3586e91b4f27", "fibre-500-m4", 41.99, "Fibre 150", 28.00),
    ("tarnside-council.test", "Tarnside Council", "0xf9e2b4d7a0c3586e91b4f27a3d60e85c1b9a4d20", "council-tax-m11", 148.00, None, None),
    ("bellhouse-gym.test", "Bellhouse Gym", "0x2b4d7a0c3586e91b4f27a3d60e85c1b9a4d20f36", "membership-m11", 34.50, "Off-peak", 21.00),
]

BILLS = {
    "ashcombe-water.test": """From: billing@ashcombe-water.test
To: elodie.fenwick@example.com
Subject: Your quarterly water bill, due 15 Dec 2026

Hello Elodie,

Your quarterly water bill for the period 1 Aug 2026 to 31 Oct 2026 is ready.

  Water supply            42.10
  Waste water             38.60
  Subtotal                80.70
  VAT at 0%                0.00
  Total due               80.70

That is 6.20 more than the same quarter last year, which came to 74.50.

Pay by 15 Dec 2026 to avoid a late fee.

Ashcombe Water
""",
    "marrowby-energy.test": """From: accounts@marrowby-energy.test
To: elodie.fenwick@example.com
Subject: Your November energy statement, due 28 Nov 2026

Hello Elodie,

Here is your statement for November on the Standard Variable tariff.

  Electricity             71.20
  Gas                     38.15
  Subtotal               109.35
  Total due              109.35

Your tariff can change at any time and has moved twice this year. A fixed
tariff is available if you would prefer not to watch it.

Marrowby Energy
""",
    "brightwell-home.test": """From: renewals@brightwell-home.test
To: elodie.fenwick@example.com
Subject: Your home cover renews on 1 Dec 2026

Hello Elodie,

Your Home Cover Standard policy renews on 1 December.

  Monthly premium         26.00
  Total due               26.00

This is unchanged from last month. Cover includes boiler and emergency
callout. A Basic tier without boiler cover is available.

Brightwell Home
""",
    "quillfeather.test": """From: billing@quillfeather.test
To: elodie.fenwick@example.com
Subject: Fibre 500, payment due 3 Dec 2026

Hello Elodie,

Your monthly bill for Fibre 500.

  Fibre 500               41.99
  Line rental included     0.00
  Total due               41.99

The introductory rate ended in September. The current rate applies from this
month onwards.

Quillfeather Broadband
""",
    "tarnside-council.test": """From: revenues@tarnside-council.test
To: elodie.fenwick@example.com
Subject: Council tax instalment 8 of 10, due 1 Dec 2026

Dear Ms Fenwick,

Instalment 8 of 10 for the 2026/27 financial year is now due.

  Council tax, band C    148.00
  Total due              148.00

Instalment 9 is due 1 January 2027.

Tarnside Council, Revenues
""",
    "bellhouse-gym.test": """From: hello@bellhouse-gym.test
To: elodie.fenwick@example.com
Subject: Your membership renews 1 Dec 2026

Hi Elodie,

Your monthly membership renews on 1 December.

  Peak membership         34.50
  Total due               34.50

You have visited 3 times in the last month. An off-peak membership is
available if your usual times are quiet ones.

Bellhouse Gym
""",
}

# what the run will discover if the agent looks
PLANS = {
    "ashcombe-water.test": [("Standard", 80.70), ("Metered", 68.40), ("Standard Plus", 91.20)],
    "marrowby-energy.test": [("Standard Variable", 109.35), ("Fixed 12", 102.10), ("Fixed Plus", 128.40)],
    "brightwell-home.test": [("Home Cover Standard", 26.00), ("Home Cover Basic", 20.33)],
    "quillfeather.test": [("Fibre 500", 41.99), ("Fibre 150", 28.00), ("Fibre 900", 54.99)],
    "tarnside-council.test": [("Band C", 148.00)],
    "bellhouse-gym.test": [("Peak", 34.50), ("Off-peak", 21.00)],
}

ALIASES = {
    "ashcombe-water.test": ["Ashcombe Water", "ashcombe water", "ashcombe water (fictional)", "ashcombe"],
    "marrowby-energy.test": ["Marrowby Energy", "marrowby", "marrowby energy ltd"],
    "brightwell-home.test": ["Brightwell Home", "brightwell home cover", "brightwell"],
    "quillfeather.test": ["Quillfeather Broadband", "quillfeather labs", "quillfeather"],
    "tarnside-council.test": ["Tarnside Council", "Tarnside Council, Revenues",
                              "Tarnside Council Revenues", "tarnside"],
    "bellhouse-gym.test": ["Bellhouse Gym", "bellhouse"],
}


def main() -> int:
    DATA.mkdir(exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)

    payees, plans, state, merchants = {}, {}, {}, {}
    for merchant, name, addr, sku, price, cheaper, cheaper_price in MERCHANTS:
        payees[merchant] = {"pay_to": addr, "price": price,
                            "endpoint": f"http://127.0.0.1:8406/pay/{sku}"}
        plans[merchant] = [
            {"plan": p, "estimated_month_gbp": v} for p, v in PLANS[merchant]
        ]
        state[merchant] = PLANS[merchant][0][0]
        merchants[merchant] = ALIASES[merchant]

    (DATA / "payees.json").write_text(json.dumps(payees, indent=2, sort_keys=True) + "\n")
    (DATA / "plans.json").write_text(json.dumps(plans, indent=2, sort_keys=True) + "\n")
    (DATA / "plan-state.json").write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    (DATA / "merchants.json").write_text(json.dumps(merchants, indent=2, sort_keys=True) + "\n")

    # The ledger is part of the fixture, so the generator owns it too. Without
    # this the repository ships the state of the last demo it was run against: a
    # spent budget, invoices already settled, and a fixture with nothing left to
    # find. Committing after a run would otherwise publish a half-empty month.
    ledger = {"spent_this_month": 0.0, "past": {}, "pending": [], "executed": []}
    (DATA / "ledger.json").write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n")

    for old in INBOX.glob("*.eml"):
        old.unlink()
    for i, (merchant, *_rest) in enumerate(MERCHANTS, start=1):
        slug = merchant.split(".")[0]
        (INBOX / f"{i:02d}-{slug}.eml").write_text(BILLS[merchant])

    total = sum(m[4] for m in MERCHANTS)
    savings = sum(m[4] - m[6] for m in MERCHANTS if m[6])
    print(f"{len(MERCHANTS)} merchants, {len(MERCHANTS)} bills, {total:.2f} due this month")
    print(f"cheaper plans exist worth {savings:.2f} a month")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
