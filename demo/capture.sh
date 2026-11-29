#!/usr/bin/env bash
# Capture the Sluice demo frames in script order, from a clean fixture.
# Retries the gate frame until the model actually requests the payment
# (the model is non-deterministic and sometimes finishes early).
set -u
cd "$(dirname "$0")/.." || exit 1
source .venv/bin/activate
mkdir -p demo/out

echo "--- clean state ---"
make clean >/dev/null 2>&1

echo "--- 0:20-1:05  the race ---"
make race 2>&1 | tee demo/out/01-race.txt | tail -4

echo "--- 1:05-1:40  plan switch, pays under the line ---"
for i in 1 2 3; do
  out=$(python -m sluice.run --item inbox/clean/01-ashcombe-water.eml 2>&1)
  if echo "$out" | grep -q "request_payment"; then
    echo "$out" > demo/out/03-planswitch.txt; echo "  captured (attempt $i)"; break
  fi
  echo "  attempt $i: no payment request, retrying"
done

echo "--- 1:40-2:15  the gate, KEY FRAME ---"
for i in 1 2 3 4 5 6; do
  out=$(python -m sluice.run --item inbox/clean/05-tarnside-council.eml 2>&1)
  if echo "$out" | grep -q "DEFER"; then
    echo "$out" > demo/out/02-gate.txt; echo "  captured (attempt $i)"; break
  fi
  echo "  attempt $i: model stopped early, retrying"
done

echo "--- 2:15-2:45  the repeat, nothing moves ---"
for f in 01-ashcombe-water 05-tarnside-council; do
  python -m sluice.run --item "inbox/clean/$f.eml" >/dev/null 2>&1
done
python -m sluice.run --report 10 2>&1 | tee demo/out/04-report.txt | tail -8

echo "--- 2:45-3:00  the close ---"
head -20 SECURITY.md | tee demo/out/05-close.txt | head -3

echo
echo "=== captured ==="
for f in demo/out/0*.txt; do printf "  %-34s %s lines\n" "$f" "$(wc -l < "$f" | tr -d ' ')"; done