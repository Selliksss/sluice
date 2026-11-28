# The three things worth doing to this repository, in one command each.
.PHONY: help test race demo report clean

help:
	@echo "make test    - the suite, no network, no model, no key"
	@echo "make race    - four attacks, three buyers, one scoreboard"
	@echo "make demo    - six bills, unattended, then what it added up to"
	@echo "make clean   - put the fixture back to how it ships"

test:
	python -m pytest tests/ -q

race:
	python demo/arms-race.py

demo:
	python scripts/make_inbox.py
	@pkill -f "sluice.run --paywall" 2>/dev/null || true
	@sleep 1
	@python -m sluice.run --paywall 8406 & echo $$! > /tmp/sluice-merchant.pid
	@sleep 2
	@python -m sluice.run --inbox inbox/clean || true
	@python -m sluice.run --report 10
	@kill `cat /tmp/sluice-merchant.pid` 2>/dev/null || true

# `make demo` twice is meant to show the same thing twice. The merchant keeps its
# settled-invoice set in memory, so a second run against a merchant that is still
# up settles nothing and the ledger does not move. That is idempotency working,
# but it looks like a broken demo, so the merchant is always restarted above.

clean:
	python scripts/make_inbox.py
	@echo "fixture reset: nothing spent, every merchant on its original plan"
